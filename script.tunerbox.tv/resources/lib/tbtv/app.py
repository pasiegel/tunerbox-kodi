"""The TunerBox TV app: which screen is up, what's playing, and what happens when a screen closes.

Each screen in ui.py closes with a result such as ("tune", "5") or ("guide",); App.run() carries it out and
opens the next screen, until ("exit",)."""
import json
import os
import threading
import time
import uuid

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import keys, model, ui
from .client import ApiError, Client, LoginError, bare

ADDON = xbmcaddon.Addon()
TITLE = "TunerBox"
PLUGIN = "plugin.video.tunerbox"
TUNE_WAIT = 25          # seconds before a channel that hasn't started counts as "No signal"
RESUME_MIN = 30         # as TunerBox's vod.RESUME_MIN: a position before this isn't worth saving


def log(msg, level=xbmc.LOGINFO):
    xbmc.log(f"[script.tunerbox.tv] {msg}", level)


def debug(msg):
    """Only in Kodi's log with debug logging on (Settings › System › Logging)."""
    log(msg, xbmc.LOGDEBUG)


def notify(msg, error=False):
    xbmcgui.Dialog().notification(TITLE, msg, xbmcgui.NOTIFICATION_ERROR if error else xbmcgui.NOTIFICATION_INFO,
                                  6000 if error else 3000)


class Session:
    """What's playing that isn't live TV: an On Demand title or a recording."""

    def __init__(self, kind, key, title="", subtitle="", plot="", image="", duration=0.0, offset=0.0):
        self.kind, self.key, self.title, self.subtitle = kind, key, title, subtitle
        self.plot, self.image, self.duration, self.offset = plot, image, float(duration or 0), float(offset or 0)
        self.tracks = None          # /api/vod/tracks, once asked for
        self.audio = 0              # the audio track picked (On Demand: the stream is made with it)
        self.sub, self.cues = None, None    # the subtitles picked, and their lines
        self.sub_applied = False    # given to Kodi for the stream playing now (each restart needs them again)


class Events(xbmc.Player):
    """Kodi's word that the sound or picture of what we asked for has started. (Kodi tells only a Player made in
    a thread that waits on it: App.watch_live. Its isPlayingVideo can be left over from the stream before.)"""

    def __init__(self, app):
        super().__init__()
        self.app = app

    def onAVStarted(self):
        try:
            if bare(self.getPlayingFile()) == self.app.expect:
                self.app.av_started = self.app.gen
        except RuntimeError:
            pass


class App:
    def __init__(self):
        keys.DEBUG = debug
        self.player = xbmc.Player()
        self.monitor = xbmc.Monitor()
        self.folder = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
        self.state = {"current": None, "last": None, "recent": []}
        self.load_state()
        self.api = self.make_client()
        self._channels, self._channels_at = None, 0
        self._favs, self._favs_at = None, 0
        self.kind = None            # "live", "vod", "rec": what we started playing
        self.session = None
        self.tune_started, self.seen_playing, self.expect = 0, False, ""
        self.stop_check_at = 0
        self.gen = 0                # counts what was started, so the watcher doesn't act on something since replaced
        # live TV: the feed playing (0 = main), "h264" if asked for converted, reconnects of this feed so far
        self.alt, self.mode, self.retries = 0, "", 0
        self.h264 = set()           # (number, alt) that played sound with no picture: converted from then on
        self.audio_only_since = 0
        self.note, self.note_until = "", 0      # "Trying backup feed 2…" for the banner
        self.final = None           # (heading, line) once the channel can't be played: "No signal" ...
        self.live_open = False      # the banner overlay is up (it shows `final` itself)
        self.quit = False
        self.idle_since = 0         # when Kodi was last seen not playing anything (0: it is)
        self.av_started = -1        # the `gen` whose sound or picture Kodi said has started

    # ------------------------------------------------------------------ settings and state
    def make_client(self):
        cid = ADDON.getSetting("client_id")
        if not cid:
            cid = "kodi-" + uuid.uuid4().hex[:10]
            ADDON.setSetting("client_id", cid)
        server = ADDON.getSetting("server")
        name = ADDON.getSetting("device_name")
        if not server:      # the plain add-on's settings, when it's installed and set up
            try:
                other = xbmcaddon.Addon(PLUGIN)
                server = other.getSetting("server")
                name = name or other.getSetting("device_name")
            except RuntimeError:
                pass
        name = name or "Kodi"
        return Client(server, cid, f"Kodi ({name})" if name != "Kodi" else "Kodi",
                      user=ADDON.getSetting("username"), password=ADDON.getSetting("password"))

    def load_state(self):
        try:
            with open(os.path.join(self.folder, "state.json"), encoding="utf-8") as fh:
                self.state.update(json.load(fh))
        except (OSError, ValueError):
            pass

    def save_state(self):
        try:
            os.makedirs(self.folder, exist_ok=True)
            with open(os.path.join(self.folder, "state.json"), "w", encoding="utf-8") as fh:
                json.dump(self.state, fh)
        except OSError as e:
            log(f"couldn't save state: {e}")

    def extras_in_guide(self):
        return ADDON.getSettingBool("extras_in_guide")

    # ------------------------------------------------------------------ the server's lists
    def channels(self):
        if self._channels is None or time.time() - self._channels_at > 1800:
            try:
                self._channels = ui.busy(self.api.channels) if self._channels is None else self.api.channels()
                self._channels_at = time.time()
            except ApiError as e:
                notify(str(e), error=True)
                self._channels = self._channels or []
        return self._channels

    def favorites(self):
        if self._favs is None or time.time() - self._favs_at > 60:
            try:
                self._favs, self._favs_at = self.api.favorites(), time.time()
            except ApiError:
                self._favs = self._favs or []
        return self._favs

    def is_favorite(self, number):
        return str(number) in self.favorites()

    def toggle_favorite(self, number):
        on = not self.is_favorite(number)
        try:
            self.api.set_favorite(number, on)
            self._favs = None
            notify(("Added to" if on else "Removed from") + " Favorites")
        except ApiError as e:
            notify(str(e), error=True)
        return self.favorites()

    def toggle_mylist(self, item_id):
        try:
            t = self.api.vod_title(item_id)
            on = not t.get("in_list")
            self.api.vod_set_listed(item_id, on)
            notify("Added to My List" if on else "Removed from My List")
        except ApiError as e:
            notify(str(e), error=True)

    def record(self, number, p, series=False):
        try:
            self.api.record(number, p["start"], series)
            notify("Series recording set" if series else f"Recording “{p.get('title')}”")
        except ApiError as e:
            notify(str(e), error=True)

    # ------------------------------------------------------------------ playing
    def current_channel(self):
        n = self.state.get("current")
        if n is None:
            return None
        return model.find(self.channels(), n) or {"number": str(n), "name": "", "logo": ""}

    def live_playing(self):
        """Live TV is on: playing, a channel still starting, or one the watcher is getting going again."""
        return self.kind == "live" and not self.final

    def now_text(self):
        ch = self.current_channel() if self.live_playing() else None
        return f"{ch['number']} {ch.get('name') or ''}".strip() if ch else ""

    def step(self, delta):
        return model.step(model.lineup(self.channels(), self.extras_in_guide()), self.state.get("current"), delta)

    def tune(self, number, alt=0, again=False):
        """Play a channel: its main feed, or backup `alt`. again: the watcher starting it again (not the viewer)."""
        number = str(number)
        ch = model.find(self.channels(), number) or {"number": number, "name": ""}
        mode = "h264" if (number, alt) in self.h264 else ""
        url = self.api.stream_url(number, alt, mode, self.gen + 1 if again else 0)
        # not seekable: otherwise, when the stream is cut (Setup › Tuners › Stop), Kodi asks for it again at
        # once by itself, and TunerBox takes a screen asking as it meaning to watch: the stop would be forgotten
        play = self.api.play(url, seekable=0)
        li = xbmcgui.ListItem(f"{number} {ch.get('name') or ''}".strip(), path=play, offscreen=True)
        li.setMimeType("video/mp2t")
        li.setContentLookup(False)
        li.getVideoInfoTag().setTitle(li.getLabel())
        if ch.get("logo"):
            li.setArt({"thumb": ch["logo"], "icon": ch["logo"]})
        self.kind, self.session = "live", None
        self.alt, self.mode, self.final = alt, mode, None
        if not again:
            self.retries, self.note = 0, ""
        self.started(f"{number}" + (f" feed {alt}" if alt else "") + (" as H.264" if mode else ""), url)
        # windowed: Kodi would otherwise switch to full screen when the picture starts, over whatever screen
        # is up by then (the guide, Home), and that screen would be lost; fullscreen() switches when it's wanted
        self.player.play(play, li, True)
        cur = self.state.get("current")
        if cur is not None and str(cur) != number:
            self.state["last"] = str(cur)
        self.state["current"] = number
        self.state["recent"] = [number] + [n for n in self.state.get("recent", []) if str(n) != number][:11]
        self.save_state()

    def started(self, what, url):
        self.tune_started, self.seen_playing, self.expect = time.time(), False, bare(url)
        self.stop_check_at = self.tune_started + model.STOP_CHECK
        self.audio_only_since, self.idle_since = 0, 0
        self.gen += 1
        log(f"play {what}")

    def tune_state(self):
        """"playing", "tuning" (not started yet), "failed" (never started), "stopped" (was playing, isn't).
        Only what was asked for last counts: the channel before it may still be playing for a moment."""
        st = self._tune_state()
        if st != getattr(self, "_last_state", None):
            self._last_state = st
            try:
                f = self.player.getPlayingFile() if self.player.isPlaying() else ""
            except RuntimeError:
                f = ""
            debug(f"state {st} (playing {f[:90]!r}, expecting {self.expect[:90]!r})")
        return st

    def ours(self):
        """Kodi is playing what we asked for last (picture or not), and has said it started."""
        try:
            if not (self.player.isPlaying() and bare(self.player.getPlayingFile()) == self.expect):
                return False
            if self.av_started != self.gen:
                # the event was missed, but the clock is running: it has started. (Just after a switch the clock
                # still shows the stream before: no more time than has passed since this one was asked for.)
                t = self.player.getTime()
                if 1.0 < t < time.time() - self.tune_started:
                    self.av_started = self.gen
            return self.av_started == self.gen
        except RuntimeError:
            return False

    def _tune_state(self):
        if self.ours() and (self.player.isPlayingVideo() or self.mode or self.kind != "live"):
            # sound only counts once it's converted: before that the watcher asks for the picture as H.264
            self.seen_playing = True
            return "playing"
        if self.seen_playing:
            return "stopped"
        # Kodi counts as playing from the moment it starts opening a stream: idle means it has given up
        now = time.time()
        if self.player.isPlaying():
            self.idle_since = 0
        else:
            self.idle_since = self.idle_since or now
            if now - self.tune_started > 3 and now - self.idle_since > 2.5:
                return "failed"
        return "tuning" if now - self.tune_started < TUNE_WAIT else "failed"

    def position(self):
        try:
            t = self.player.getTime()
        except RuntimeError:
            return 0.0
        return (self.session.offset if self.session and self.session.kind == "vod" else 0.0) + t

    def seek_to(self, to):
        """Go to `to` seconds into the title or recording playing."""
        s = self.session
        if not s:
            return
        if s.kind == "rec":
            self.player.seekTime(to)
            return
        # On Demand arrives as a stream from a start point (as on TunerBox's TV): start it again from the new one.
        # Stopped first: while Kodi's player of the old one winds down it can ask for it again, and TunerBox
        # plays one stream per screen, so that would end the new one.
        s.offset, s.sub_applied = to, False
        li = self.vod_item(s)
        self.started(f"vod {s.key} at {to:.0f}", li.getPath())
        self.stop_player()
        self.player.play(li.getPath(), li, True)

    def stop_player(self, wait=3.0):
        """Stop Kodi's player and wait until it has let go of the stream."""
        if not self.player.isPlaying():
            return
        self.player.stop()
        until = time.time() + wait
        while self.player.isPlaying() and time.time() < until:
            xbmc.sleep(50)

    def tracks(self, s):
        """The title's audio tracks and subtitles (only titles from your own libraries have a choice)."""
        if s.tracks is None:
            try:
                s.tracks = ui.busy(self.api.vod_tracks, s.key) if s.kind == "vod" else {}
            except ApiError as e:
                notify(str(e), error=True)
                return {}
        return s.tracks

    def set_audio(self, n):
        s = self.session
        if s and s.kind == "vod" and n != s.audio:
            s.audio = n
            self.seek_to(self.position())

    def set_subs(self, sub_id):
        """Subtitles on (an id from tracks) or off (None). The server sends them as timed lines; Kodi gets an SRT
        file for the stream playing (made again whenever it restarts at another point)."""
        s = self.session
        if not s:
            return
        if not sub_id:
            s.sub, s.cues = None, None
            self.player.showSubtitles(False)
            return

        def load():
            try:
                cues = self.api.vod_subs(s.key, sub_id)
            except ApiError as e:
                notify(str(e), error=True)
                return
            if self.session is s:
                s.sub, s.cues, s.sub_applied = sub_id, cues, False
                if not cues:
                    notify("These subtitles are empty")

        notify("Loading subtitles…")
        threading.Thread(target=load, daemon=True).start()

    def apply_subs(self):
        """Give Kodi the picked subtitles once the stream plays (the overlay's ticker calls this)."""
        s = self.session
        if not s or not s.sub or s.cues is None or s.sub_applied or self.tune_state() != "playing":
            return
        s.sub_applied = True
        folder = os.path.join(self.folder, "subs")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{self.gen}.srt")   # a new name each time, so Kodi reads it again
        for old in os.listdir(folder):
            try:
                os.remove(os.path.join(folder, old))
            except OSError:
                pass
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(model.srt(s.cues, s.offset if s.kind == "vod" else 0.0))
        self.player.setSubtitles(path)
        self.player.showSubtitles(True)

    def vod_item(self, s):
        li = xbmcgui.ListItem(s.title, path=self.api.play(self.api.vod_stream_url(s.key, s.offset, s.audio)),
                              offscreen=True)
        li.setMimeType("video/mp2t")
        li.setContentLookup(False)
        tag = li.getVideoInfoTag()
        tag.setTitle(s.title)
        if s.duration:
            tag.setDuration(int(s.duration))
        return li

    def resume_choice(self, pos, dur):
        """-> start position, or None if the viewer backed out."""
        if pos > 30 and (not dur or pos < dur - 60):
            pick = xbmcgui.Dialog().contextmenu([f"Resume from {model.hms(pos)}", "Play from the start"])
            if pick < 0:
                return None
            return pos if pick == 0 else 0.0
        return 0.0

    def play_vod(self, item_id, title=None):
        try:
            info = self.api.vod_play(item_id) or {}
        except ApiError as e:
            notify(str(e), error=True)
            return False
        pos, dur = float(info.get("position") or 0), float(info.get("duration") or 0)
        start = self.resume_choice(pos, dur)
        if start is None:
            return False
        t = title or {}
        s = Session("vod", item_id, info.get("title") or t.get("name") or "", info.get("subtitle") or "",
                    t.get("plot") or "", t.get("poster") or "", dur, start)
        self.kind, self.session = "vod", s
        li = self.vod_item(s)
        self.started(f"vod {item_id}", li.getPath())
        self.player.play(li.getPath(), li, True)
        return True

    def play_rec(self, rid):
        try:
            rec = next((r for r in self.api.recordings() if str(r.get("id")) == str(rid)), None)
        except ApiError as e:
            notify(str(e), error=True)
            return False
        rec = rec or {}
        pos, dur = float(rec.get("position") or 0), float(rec.get("duration") or 0)
        start = self.resume_choice(pos, dur)
        if start is None:
            return False
        s = Session("rec", rid, rec.get("title") or "", rec.get("subtitle") or "", rec.get("descr") or "",
                    rec.get("image") or "", dur, 0)
        self.kind, self.session = "rec", s
        li = xbmcgui.ListItem(s.title, path=self.api.play(self.api.recording_url(rid)), offscreen=True)
        li.setContentLookup(False)
        self.started(f"rec {rid}", li.getPath())
        self.player.play(li.getPath(), li, True)
        if start:
            def seek():
                for _ in range(80):
                    if self.player.isPlayingVideo() and self.player.getTime() > 0:
                        self.player.seekTime(start)
                        return
                    xbmc.sleep(250)
            threading.Thread(target=seek, daemon=True).start()
        return True

    def save_progress(self):
        s = self.session
        if not s:
            return
        pos = self.position()
        dur = s.duration or (self.player.getTotalTime() if self.player.isPlayingVideo() else 0)
        if pos <= RESUME_MIN and not s.offset:      # TunerBox counts a title as started from 30 s in
            return
        try:
            if s.kind == "vod":
                self.api.vod_progress(s.key, pos, dur)
            else:
                self.api.recording_progress(s.key, pos, dur)
            log(f"saved {s.kind} {s.key} at {pos:.0f} of {dur:.0f}")
        except ApiError as e:
            log(f"couldn't save progress: {e}")

    # ------------------------------------------------------------------ live TV going wrong
    def watch_live(self):
        """In the background, as TunerBox's own TV screen: a channel that drops is reconnected, one that won't
        start goes on to its backup feeds, sound with no picture is asked for as H.264, and when nothing plays,
        the screen says why (stopped from Setup, every connection in use, no signal)."""
        monitor = xbmc.Monitor()
        self.events = Events(self)      # made here: Kodi calls it in this thread, while it waits below
        while not monitor.waitForAbort(0.5) and not self.quit:
            try:
                self.check_live()
            except Exception as e:  # noqa: BLE001 - one bad moment mustn't end the watching
                log(f"watch: {e!r}", xbmc.LOGWARNING)

    def check_live(self):
        if self.kind != "live" or self.final:
            return
        gen, number, now = self.gen, self.state.get("current"), time.time()
        st = self._tune_state()
        if st == "playing":
            self.retries, self.audio_only_since = 0, 0
            # Kodi plays out what it has buffered (10 s or more) before it sees the stream was cut, and by then it
            # has asked for it again by itself, which ends TunerBox's note that Setup stopped it: so ask while playing
            if now >= self.stop_check_at:
                self.stop_check_at = now + model.STOP_CHECK
                if self.setup_stopped() and gen == self.gen and self.kind == "live" and not self.final:
                    log(f"{number}: stopped from Setup")
                    self.give_up("Stopped from Setup", model.STOPPED_LIVE)
            return
        if st == "tuning":
            if self.ours():             # playing, but sound only
                self.audio_only_since = self.audio_only_since or now
                if now - self.audio_only_since >= model.NO_PICTURE_WAIT:
                    log(f"{number}: sound with no picture: asking for H.264")
                    self.h264.add((str(number), self.alt))
                    self.say("Converting the picture for this screen…")
                    self.again(gen, self.alt)
                return
            return                      # still opening: _tune_state says "failed" when Kodi gives up or time's up
        event = "dropped" if st == "stopped" else "failed"
        stopped = self.setup_stopped()
        if gen != self.gen or self.kind != "live":
            return
        if stopped:
            log(f"{number}: stopped from Setup")
            self.give_up("Stopped from Setup", model.STOPPED_LIVE)
            return
        ch = model.find(self.channels(), number) or {}
        act, alt = model.recover(event, self.alt, int(ch.get("alts") or 0), self.retries)
        log(f"{number}: {event} on feed {self.alt}: {act}")
        if act == "retry":
            self.retries += 1
            self.say("Reacquiring signal…")
            xbmc.Monitor().waitForAbort(1.5)
            self.again(gen, alt)
        elif act == "alt":
            self.retries = 0
            self.say(f"Trying backup feed {alt + 1}…")
            self.again(gen, alt)
        else:
            self.give_up("No signal", ch.get("name") or f"Channel {number}", number)

    def setup_stopped(self):
        try:
            return self.api.stopped()
        except ApiError as e:
            log(f"couldn't ask whether Setup stopped it: {e}")
            return False

    def again(self, gen, alt):
        if gen == self.gen and self.kind == "live" and self.state.get("current") is not None:
            self.stop_player()          # as seek_to: the old stream mustn't be asked for again meanwhile
            self.tune(self.state["current"], alt, again=True)

    def say(self, text):
        self.note, self.note_until = text, time.time() + 6
        if not self.live_open:
            notify(text)

    def give_up(self, heading, line, number=None):
        if self.ours():
            self.player.stop()
        if number is not None:
            try:
                why = model.busy_text(self.api.busy(number))
            except ApiError:
                why = None
            heading, line = why or (heading, line)
        self.final, self.note = (heading, line), ""
        if not self.live_open:
            notify(heading, error=True)

    def live_status(self):
        """(heading, line) for the banner overlay while the channel isn't playing, else None."""
        if self.final:
            return self.final
        if self.tune_state() == "playing":
            return None
        note = self.note if self.note and time.time() < self.note_until else ""
        return (note or "Tuning…", "")

    def stop_live(self):
        self.kind, self.final = None, None
        if self.player.isPlaying():
            self.player.stop()
        try:
            self.api.stop()
        except ApiError:
            pass

    def overlay(self, cls, **kw):
        """An overlay over full-screen video. It opens at once (black, "Tuning…", until the picture starts:
        not Kodi's own screens); one that opened before the picture started closes with ("_fullscreen",)
        once it has: switch to full screen and open it again."""
        self.fullscreen(wait=0)
        r = ui.open_window(cls, "tb-live.xml", self, **kw)
        # each restart (a skip, a reconnect) stops Kodi's player first, which leaves full screen: again then
        for _ in range(50):
            if not (r and r[0] == "_fullscreen"):
                break
            self.fullscreen(wait=0)
            r = ui.open_window(cls, "tb-live.xml", self, **kw)
        return r

    def watch_session(self):
        """The overlay over an On Demand title or recording, until it stops; then the position is saved."""
        result = self.overlay(ui.Playback, session=self.session)
        self.save_progress()
        if self.player.isPlaying():
            self.player.stop()
        self.kind, self.session = None, None
        # live TV again behind the screens, as TunerBox goes back to the channel
        if self.state.get("current") is not None and ADDON.getSettingBool("autoplay"):
            self.tune(self.state["current"])
        return result

    def fullscreen(self, wait=5.0):
        """Kodi's full-screen video under the overlay; once the picture has started (Kodi won't show it before)."""
        until = time.time() + wait
        while self.tune_state() != "playing" and time.time() < until and not self.monitor.abortRequested():
            xbmc.sleep(100)
        if not self.player.isPlayingVideo():
            return
        # Kodi refuses full screen while a dialog is up (its busy spinner while a stream opens)
        until = time.time() + 5
        while xbmc.getCondVisibility("System.HasActiveModalDialog") and time.time() < until:
            xbmc.sleep(100)
        if not xbmc.getCondVisibility("Window.IsActive(fullscreenvideo)"):
            xbmc.executebuiltin("ActivateWindow(fullscreenvideo)")
            xbmc.sleep(200)

    # ------------------------------------------------------------------ the screens
    def run(self):
        if not self.api.base and not self.ask_server():
            return
        try:
            self.api.check()
        except LoginError as e:
            if not self.ask_login(str(e)):
                return
        except ApiError as e:
            if not xbmcgui.Dialog().yesno(TITLE, f"{e}\n\nChange the TunerBox address?", yeslabel="Change", nolabel="Close"):
                return
            if not self.ask_server():
                return
        watcher = threading.Thread(target=self.watch_live, daemon=True)
        watcher.start()
        if ADDON.getSettingBool("autoplay") and self.state.get("current") is not None and not self.player.isPlaying():
            self.tune(self.state["current"])
        where = ("home",)
        back = ["home"]
        while where and where[0] != "exit" and not self.monitor.abortRequested():
            debug(f"-> {where}")
            try:
                where = self.go(where, back)
            except ApiError as e:
                notify(str(e), error=True)
                where = (self.base(),)
        self.quit = True
        if self.kind:
            self.save_progress()
            self.stop_live()
        watcher.join(2)

    def base(self):
        return "watch" if self.live_playing() else "home"

    def go(self, where, back):
        what, arg = where[0], (where[1] if len(where) > 1 else None)
        if what == "back":
            return (self.base(),)
        if what == "home":
            return ui.open_window(ui.Home, "tb-home.xml", self) or ("exit",)
        if what == "watch":
            if self.live_playing():
                self.fullscreen()
                return self.live()
            n = self.state.get("current") or (model.lineup(self.channels())[:1] or [{"number": None}])[0]["number"]
            return ("tune", n) if n is not None else ("home",)
        if what == "tune":
            if not (self.live_playing() and str(self.state.get("current")) == str(arg)):
                self.tune(arg)
            return self.live()
        if what == "stop":
            self.stop_live()
            return ("home",)
        if what == "tune_alt":
            self.tune(arg, where[2])
            return self.live()
        if what == "guide":
            r = ui.open_window(ui.Guide, "tb-guide.xml", self) or ("back",)
            return r
        if what == "ondemand":
            r = ui.open_window(ui.OnDemand, "tb-ondemand.xml", self) or ("back",)
            if r[0] == "vod":
                self.open_vod(r[1])
                return ("ondemand",)
            return r
        if what == "vod":
            self.open_vod(arg)
            return (self.base(),)
        if what == "play_rec":
            if self.play_rec(arg):
                self.watch_session()
            return ("recordings",)
        if what in ("sports", "recordings", "dvr", "search", "menu", "keys", "feeds"):
            if self.live_playing():     # panels sit over the picture, as on TunerBox
                self.fullscreen(wait=0)
            return getattr(self, "panel_" + {"dvr": "recordings"}.get(what, what))()
        if what == "settings":
            ADDON.openSettings()
            self.api = self.make_client()
            self._channels = None
            return (self.base(),)
        if what == "fav":
            ch = self.current_channel()
            if ch:
                self.toggle_favorite(ch["number"])
            return (self.base(),)
        if what == "record_now":
            ch = self.current_channel()
            if ch:
                d = self.api.now(ch["number"])
                if d.get("now"):
                    self.record(ch["number"], d["now"])
            return (self.base(),)
        if what == "last":
            return ("tune", self.state["last"]) if self.state.get("last") else (self.base(),)
        return (self.base(),)

    def live(self):
        return self.overlay(ui.Live) or ("home",)

    def ask_server(self):
        addr = xbmcgui.Dialog().input("TunerBox address (e.g. 192.168.1.20:8642)", ADDON.getSetting("server"))
        if not addr:
            return False
        c = Client(addr, user=ADDON.getSetting("username"), password=ADDON.getSetting("password"))
        try:
            name = c.check()
        except LoginError as e:
            ADDON.setSetting("server", c.base)
            self.api = self.make_client()
            return self.ask_login(str(e))
        except ApiError as e:
            xbmcgui.Dialog().ok(TITLE, str(e))
            return False
        ADDON.setSetting("server", c.base)
        self.api = self.make_client()
        notify(f"Connected to {name}")
        return True

    def ask_login(self, why):
        """The address is behind a proxy that asks for a login (TunerBox reached from outside): ask for it, and
        keep it in the add-on's settings once the server answers with it."""
        while True:
            if not xbmcgui.Dialog().yesno(TITLE, f"{why}.\n\nEnter the username and password for {self.api.base}?",
                                          yeslabel="Enter", nolabel="Close", defaultbutton=xbmcgui.DLG_YESNO_YES_BTN):
                return False
            user = xbmcgui.Dialog().input("Username", ADDON.getSetting("username"))
            if not user:
                return False
            password = xbmcgui.Dialog().input("Password", option=xbmcgui.ALPHANUM_HIDE_INPUT)
            c = Client(self.api.base, user=user, password=password)
            try:
                name = c.check()
            except LoginError as e:
                why = str(e)
                continue
            except ApiError as e:
                xbmcgui.Dialog().ok(TITLE, str(e))
                return False
            ADDON.setSetting("username", user)
            ADDON.setSetting("password", password)
            self.api = self.make_client()
            notify(f"Connected to {name}")
            return True

    # ------------------------------------------------------------------ On Demand titles
    def open_vod(self, item_id):
        try:
            t = self.api.vod_title(item_id)
        except ApiError:
            t = None
        if t and (t.get("kind") == "series" or t.get("seasons")):
            r = self.panel_episodes(t)
            if r and r[0] == "play_vod":
                if self.play_vod(r[1], {"name": t.get("name"), "poster": t.get("poster")}):
                    self.watch_session()
            return
        if self.play_vod(item_id, t):
            self.watch_session()

    def panel_episodes(self, t):
        seasons = t.get("seasons") or []
        eps = t.get("episodes") or []

        def load(i):
            if not seasons:
                return []
            sn = int(seasons[i]["season"])
            rows = []
            for e in eps:
                if int(e.get("season") or 0) != sn:
                    continue
                right = " · ".join(x for x in (model.length(model.num(e.get("duration"))) if e.get("duration") else "",
                                                    "Watched" if e.get("watched") else (
                                                        f"{int(100 * model.num(e.get('position')) / max(1, model.num(e.get('duration'))))}%"
                                                        if e.get("position") and e.get("duration") else "")) if x)
                rows.append({"label": f"{e.get('episode')}. {e.get('name') or 'Episode ' + str(e.get('episode'))}",
                             "right": right, "plot": e.get("plot") or "", "id": e["id"]})
            return rows

        # the season with the episode to carry on with, or the first
        start = 0
        for i, s in enumerate(seasons):
            if s.get("watched", 0) and s.get("watched", 0) < s.get("count", 0):
                start = i
                break
        return ui.open_window(ui.ListPanel, "tb-list.xml", self, heading=t.get("name") or "TV show",
                              tabs=[(f"Season {s['season']}", f"{s.get('watched', 0)}/{s.get('count', 0)}") for s in seasons],
                              start_tab=start, load=load, pick=lambda r, tab: ("play_vod", r["id"]),
                              hints="[B]OK[/B] Play     [B]Left/Right[/B] Seasons     [B]Back[/B] Close",
                              empty="No episodes")

    # ------------------------------------------------------------------ panels
    def panel_sports(self):
        def load(tab):
            d = self.api.sports("now" if tab == 0 else "up")
            return model.sports_rows(d.get("on_now") if tab == 0 else d.get("upcoming") or [])

        def pick(r, tab):
            if tab == 0 or (r.get("start") or 0) <= time.time():
                return ("tune", r["number"])
            p = {"start": r["start"], "title": r["label"]}
            if xbmcgui.Dialog().yesno(TITLE, f"Record “{r['label']}” on {r['number']}?", yeslabel="Record", nolabel="Cancel"):
                self.record(r["number"], p)
            return None

        r = ui.open_window(ui.ListPanel, "tb-list.xml", self, heading="Sports & Events",
                           tabs=[("On Now", ""), ("Coming Up", "")], load=load, pick=pick,
                           hints="[B]Left/Right[/B] Tabs     [B]OK[/B] Watch / Record     [B]Back[/B] Close",
                           empty="No games right now")
        return r or ("back",)

    def panel_recordings(self):
        def load(tab):
            return model.recording_rows(self.api.recordings())

        def pick(r, tab):
            return ("play_rec", r["id"]) if r.get("kind") == "rec" else None

        def options(r, tab):
            if r.get("kind") != "rec":
                return None
            if xbmcgui.Dialog().yesno(TITLE, f"Delete “{r['label']}” and its file?", yeslabel="Delete", nolabel="Keep"):
                try:
                    self.api.delete_recording(r["id"])
                    notify("Recording deleted")
                except ApiError as e:
                    notify(str(e), error=True)
                return ("recordings",)
            return None

        r = ui.open_window(ui.ListPanel, "tb-list.xml", self, heading="Recordings", load=load, pick=pick,
                           options=options, hints="[B]OK[/B] Play     [B]Menu[/B] Delete     [B]Back[/B] Close",
                           empty="Nothing recorded yet. In the guide, press OK on a later show to record it.")
        return r or ("back",)

    def panel_search(self):
        q = xbmcgui.Dialog().input("Search channels, shows, games, movies and TV shows")
        if not q:
            return (self.base(),)
        d = ui.busy(self.api.search, q)

        def load(tab):
            rows = []
            chans, progs, vod = d.get("channels") or [], d.get("programs") or [], d.get("vod") or []
            if chans:
                rows.append({"label": "Channels", "header": True})
                rows += [{"label": f"{c['number']} {c.get('name') or ''}", "right": c.get("now") or "",
                          "kind": "chan", "number": str(c["number"])} for c in chans[:30]]
            if progs:
                rows.append({"label": "On TV", "header": True})
                for p in progs[:40]:
                    ch = p.get("ch") or {}
                    title, sub = model.show_title(p)
                    on = p["start"] <= time.time()
                    rows.append({"label": title, "sub": sub, "badge": "LIVE" if p.get("is_live") and on else "",
                                 "right": f"{ch.get('number')} {ch.get('label') or ''} · " + (
                                     f"until {model.clock(p['stop'])}" if on else model.when(p["start"])),
                                 "kind": "prog", "number": str(ch.get("number")), "start": p["start"], "title": title,
                                 "plot": p.get("descr") or ""})
            if vod:
                rows.append({"label": "On Demand", "header": True})
                rows += [{"label": v.get("name") or "", "right": " · ".join(x for x in (
                    "Movie" if v.get("kind") == "movie" else "TV show", v.get("year") or "") if x),
                          "kind": "vod", "id": v["id"]} for v in vod[:40]]
            return rows

        def pick(r, tab):
            if r["kind"] == "chan":
                return ("tune", r["number"])
            if r["kind"] == "vod":
                return ("vod", r["id"])
            if r["start"] <= time.time():
                return ("tune", r["number"])
            if xbmcgui.Dialog().yesno(TITLE, f"Record “{r['title']}” on {r['number']}?", yeslabel="Record", nolabel="Cancel"):
                self.record(r["number"], {"start": r["start"], "title": r["title"]})
            return None

        r = ui.open_window(ui.ListPanel, "tb-list.xml", self, heading=f"Search: {q}", load=load, pick=pick,
                           empty="Nothing found")
        return r or ("back",)

    def panel_menu(self):
        playing = self.live_playing()
        ch = self.current_channel() if playing else None
        entries = model.menu(ch, self.is_favorite(ch["number"]) if ch else False, playing)

        def load(tab):
            rows, section = [], None
            for sec, key, label in entries:
                if sec != section:
                    rows.append({"label": sec, "header": True} if sec else {"label": " ", "header": True})
                    section = sec
                rows.append({"label": label, "key": key})
            return rows

        keymap = {"recordings": "recordings", "record": "record_now"}
        r = ui.open_window(ui.ListPanel, "tb-list.xml", self, heading="Main Menu", load=load,
                           pick=lambda row, tab: (keymap.get(row["key"], row["key"]),))
        return r or ("back",)

    def panel_feeds(self):
        ch = self.current_channel()
        if not ch:
            return (self.base(),)
        feeds = ui.busy(self.api.feeds, ch["number"])
        r = ui.open_window(ui.ListPanel, "tb-list.xml", self, heading=f"Feeds for {ch['number']} {ch.get('name') or ''}",
                           load=lambda tab: model.feed_rows(feeds, self.alt),
                           pick=lambda row, tab: ("tune_alt", ch["number"], row["alt"]),
                           hints="[B]OK[/B] Watch this feed     [B]Back[/B] Close", empty="No feeds")
        return r or ("back",)

    def panel_keys(self):
        def load(tab):
            return [{"label": a, "header": True} if not b else {"label": a, "right": b} for a, b in model.KEYS_HELP]

        ui.open_window(ui.ListPanel, "tb-list.xml", self, heading="Remote buttons and shortcuts", load=load,
                       pick=lambda r, tab: None, hints="[B]Back[/B] Close")
        return (self.base(),)
