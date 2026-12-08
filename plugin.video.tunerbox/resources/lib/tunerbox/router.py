"""Kodi glue: reads the add-on's settings, runs the page or action in the URL, and shows menus.py's items."""
import json
import time
import urllib.parse
import uuid

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from . import menus, pvr
from .client import ApiError, Client

ADDON = xbmcaddon.Addon()
TITLE = "TunerBox"
PLAY = ("play_live", "play_vod", "play_rec")
ACTIONS = ("settings", "pvr_setup", "server", "fav", "record", "mylist", "rec_delete", "noop")


def run(argv):
    base, handle = argv[0], int(argv[1])
    q = {k: v[0] for k, v in urllib.parse.parse_qs((argv[2] if len(argv) > 2 else "").lstrip("?")).items()}
    Page(base, handle, q).go()


def client():
    cid = ADDON.getSetting("client_id")
    if not cid:
        cid = "kodi-" + uuid.uuid4().hex[:10]
        ADDON.setSetting("client_id", cid)
    name = ADDON.getSetting("device_name") or "Kodi"
    return Client(ADDON.getSetting("server"), cid, f"Kodi ({name})" if name != "Kodi" else "Kodi")


class Page:
    def __init__(self, base, handle, q):
        self.base, self.handle, self.q = base, handle, q
        self.api = client()

    def go(self):
        a = self.q.get("a", "")
        if not self.api.base and a not in ("settings",):
            self.first_run()
            return
        fn = getattr(self, "do_" + (a or "root"), None)
        if fn is None:
            return
        try:
            fn()
        except ApiError as e:
            notify(str(e), error=True)
            if a in PLAY:
                xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            elif a not in ACTIONS:
                xbmcplugin.endOfDirectory(self.handle, succeeded=False)
        # an action opened from a menu (as a folder, so Kodi doesn't try to play it): "nothing to show" leaves
        # the menu as it was; from a context menu (RunPlugin) there's no listing to answer (handle -1)
        if a in ACTIONS and self.handle >= 0:
            xbmcplugin.endOfDirectory(self.handle, succeeded=False)

    # ------------------------------------------------------------------ showing items
    def url(self, query):
        return self.base + "?" + urllib.parse.urlencode(query)

    def show(self, items, content="", sort=False, cache=True):
        if content:
            xbmcplugin.setContent(self.handle, content)
        for it in items:
            li = xbmcgui.ListItem(it["label"], offscreen=True)
            if it["art"]:
                li.setArt(it["art"])
            info = dict(it["info"])
            tag = li.getVideoInfoTag()
            _apply_info(tag, info)
            if it["resume"]:
                tag.setResumePoint(float(it["resume"][0]), float(it["resume"][1]))
            if it["playable"]:
                li.setProperty("IsPlayable", "true")
            if it["context"]:
                li.addContextMenuItems([(label, f"RunPlugin({self.url(q)})") for label, q in it["context"]])
            xbmcplugin.addDirectoryItem(self.handle, self.url(it["query"]), li, isFolder=it["folder"])
        if sort:
            xbmcplugin.addSortMethod(self.handle, xbmcplugin.SORT_METHOD_LABEL)
        xbmcplugin.endOfDirectory(self.handle, cacheToDisc=cache)

    def first_run(self):
        if xbmcgui.Dialog().yesno(TITLE, "Enter your TunerBox address to start: the one on its Setup page, "
                                          "like 192.168.1.20:8642.", yeslabel="Enter address", nolabel="Later"):
            self.do_server()
        xbmcplugin.endOfDirectory(self.handle, succeeded=False)

    # ------------------------------------------------------------------ pages
    def do_root(self):
        self.show(menus.root())

    def do_settings(self):
        ADDON.openSettings()

    def do_server(self):
        """Settings › Test connection, and the first run: ask for the address and check it."""
        addr = xbmcgui.Dialog().input("TunerBox address (e.g. 192.168.1.20:8642)", ADDON.getSetting("server"))
        if not addr:
            return
        c = Client(addr)
        try:
            name = c.check()
        except ApiError as e:
            xbmcgui.Dialog().ok(TITLE, str(e))
            return
        ADDON.setSetting("server", c.base)
        notify(f"Connected to {name}")
        xbmc.executebuiltin("Container.Refresh")

    def do_live(self):
        chans = self.api.channels()
        self.show(menus.live_groups(chans, self.api.favorites(), ADDON.getSettingBool("extras")), cache=False)

    def do_extra_groups(self):
        self.show(menus.extra_groups(self.api.channels()))

    def do_channels(self):
        favs = self.api.favorites()
        chans = menus.pick_channels(self.api.channels(), self.q.get("group", ""), favs, self.q.get("extra") == "1")
        now = time.time()
        guide = self.api.guide(now, now + 60, [c["number"] for c in chans]) if chans else {}
        self.show(menus.channel_items(chans, guide, favs, now), content="videos", cache=False)

    def do_play_live(self):
        n = self.q["n"]
        li = xbmcgui.ListItem(path=self.api.stream_url(n))
        li.setMimeType("video/mp2t")
        li.setContentLookup(False)
        xbmcplugin.setResolvedUrl(self.handle, True, li)

    def do_fav(self):
        self.api.set_favorite(self.q["n"], self.q.get("on") == "1")
        xbmc.executebuiltin("Container.Refresh")

    def do_record(self):
        series = self.q.get("series") == "1"
        self.api.record(self.q["n"], self.q["start"], series)
        notify("Series recording set" if series else "Recording set")

    # ------------------------------------------------------------------ On Demand
    def do_vod(self):
        self.show(menus.vod_root())

    def do_vod_cats(self):
        kind = self.q.get("kind", "movie")
        self.show(menus.vod_categories(kind, self.api.vod_categories(kind)))

    def do_vod_list(self):
        kind, cat, tab = self.q.get("kind", "movie"), self.q.get("cat"), self.q.get("tab", "")
        offset, limit = int(self.q.get("offset", 0)), 120
        d = self.api.vod_titles(kind, cat, tab, offset, limit)
        items = d.get("items") or []
        if tab:                 # Continue Watching and My List hold TV shows too
            more = self.api.vod_titles("series", cat, tab, 0, limit).get("items") or []
            items = items + more
        page = menus.next_page(dict(self.q), int(d.get("total") or 0), offset, limit) if not tab else None
        self.show(menus.title_items(items, page), content="movies" if kind == "movie" else "tvshows", cache=False)

    def do_vod_search(self):
        text = xbmcgui.Dialog().input("Search On Demand")
        if not text:
            xbmcplugin.endOfDirectory(self.handle, succeeded=False)
            return
        self.show(menus.title_items(self.api.vod_search(text)), content="movies", cache=False)

    def do_vod_title(self):
        self.show(menus.season_items(self.api.vod_title(self.q["id"])), content="seasons", cache=False)

    def do_vod_season(self):
        t = self.api.vod_title(self.q["id"])
        self.show(menus.episode_items(t, self.q["season"]), content="episodes", cache=False)

    def do_play_vod(self):
        """TunerBox sends On Demand as a stream from a start point (ss), so resuming is asked here, and Kodi's
        position is counted from that start when it's saved."""
        item_id = self.q["id"]
        info = self.api.vod_play(item_id) or {}
        pos, dur = float(info.get("position") or 0), float(info.get("duration") or 0)
        start = 0.0
        if pos > 30 and (not dur or pos < dur - 60):
            pick = xbmcgui.Dialog().contextmenu([f"Resume from {_hms(pos)}", "Play from the start"])
            if pick < 0:
                xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
                return
            start = pos if pick == 0 else 0.0
        li = xbmcgui.ListItem(info.get("title") or "", path=self.api.vod_stream_url(item_id, start))
        li.setMimeType("video/mp2t")
        li.setContentLookup(False)
        tag = li.getVideoInfoTag()
        tag.setTitle(info.get("title") or "")
        if dur:
            tag.setDuration(int(dur))
        xbmcplugin.setResolvedUrl(self.handle, True, li)
        watch(lambda p, d: self.api.vod_progress(item_id, p, d), offset=start, duration=dur)

    def do_mylist(self):
        self.api.vod_set_listed(self.q["id"], self.q.get("on") == "1")
        notify("Added to My List" if self.q.get("on") == "1" else "Removed from My List")
        xbmc.executebuiltin("Container.Refresh")

    # ------------------------------------------------------------------ recordings
    def do_recordings(self):
        self.show(menus.recording_items(self.api.recordings()), content="videos", cache=False)

    def do_play_rec(self):
        rid = self.q["id"]
        li = xbmcgui.ListItem(path=self.api.recording_url(rid))
        li.setContentLookup(False)
        xbmcplugin.setResolvedUrl(self.handle, True, li)
        watch(lambda p, d: self.api.recording_progress(rid, p, d))

    def do_rec_delete(self):
        if xbmcgui.Dialog().yesno(TITLE, "Delete this recording and its file?"):
            self.api.delete_recording(self.q["id"])
            notify("Recording deleted")
            xbmc.executebuiltin("Container.Refresh")

    # ------------------------------------------------------------------ sports
    def do_sports(self):
        self.show(menus.sports_items(self.api.sports("now")), content="videos", cache=False)

    def do_noop(self):
        pass

    # ------------------------------------------------------------------ Kodi's TV guide
    def do_pvr_setup(self):
        setup_pvr(self.api)


def setup_pvr(api):
    """Install PVR IPTV Simple Client if need be, point an instance of it at this TunerBox, and restart it."""
    api.check()
    if not xbmc.getCondVisibility(f"System.HasAddon({pvr.ADDON})"):
        if not xbmcgui.Dialog().yesno(TITLE, "Kodi's TV guide needs PVR IPTV Simple Client, from Kodi's own "
                                             "add-on repository. Install it now?"):
            return
        xbmc.executebuiltin(f"InstallAddon({pvr.ADDON})", True)
        for _ in range(120):
            if xbmc.getCondVisibility(f"System.HasAddon({pvr.ADDON})"):
                break
            xbmc.sleep(500)
        else:
            xbmcgui.Dialog().ok(TITLE, "PVR IPTV Simple Client wasn't installed. Install it from Add-ons › "
                                       "Install from repository › PVR clients, then try again.")
            return
    folder = xbmcvfs.translatePath(f"special://profile/addon_data/{pvr.ADDON}/")
    _enable(pvr.ADDON, False)               # so it doesn't write its old settings back over ours
    # TunerBox's channel numbers, not Kodi's 1, 2, 3...: Kodi only applies this when the channels are loaded,
    # so before IPTV Simple is turned back on
    for setting in pvr.KODI_SETTINGS:
        xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "Settings.SetSettingValue",
                                        "params": {"setting": setting, "value": True}}))
    _, existed = pvr.write(folder, api.playlist_url(), api.epg_url())
    _enable(pvr.ADDON, True)
    xbmcgui.Dialog().ok(TITLE, ("Updated" if existed else "Added") + " TunerBox in Kodi's TV section. The channels "
                        "and guide load in the background: open TV from Kodi's home screen in a minute.")


def _enable(addon_id, on):
    xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "Addons.SetAddonEnabled",
                                    "params": {"addonid": addon_id, "enabled": on}}))
    xbmc.sleep(1000)


def watch(save, offset=0.0, duration=0.0):
    """While Kodi plays what was just handed to it, note where it is; save that when it stops."""
    player, monitor = xbmc.Player(), xbmc.Monitor()
    for _ in range(60):                     # up to 30 s for it to start
        if player.isPlayingVideo() or monitor.abortRequested():
            break
        xbmc.sleep(500)
    pos, total = 0.0, duration
    log(f"watch: started={player.isPlayingVideo()}")
    while player.isPlayingVideo() and not monitor.abortRequested():
        try:
            pos = offset + player.getTime()
            total = duration or player.getTotalTime()
        except RuntimeError:
            break
        if monitor.waitForAbort(5):
            log("watch: abort requested")
            break
    log(f"watch: stopped at {pos:.0f} of {total:.0f}")
    if pos > 5:
        try:
            save(pos, total)
        except ApiError as e:
            log(f"watch: couldn't save: {e}")


def log(msg):
    xbmc.log(f"[plugin.video.tunerbox] {msg}", xbmc.LOGINFO)


def notify(msg, error=False):
    xbmcgui.Dialog().notification(TITLE, msg, xbmcgui.NOTIFICATION_ERROR if error else xbmcgui.NOTIFICATION_INFO, 4000)


def _apply_info(tag, info):
    """menus.py's info dict -> Kodi's InfoTagVideo (Kodi 20+)."""
    setters = {"title": tag.setTitle, "plot": tag.setPlot, "tagline": tag.setTagLine, "year": tag.setYear,
               "rating": tag.setRating, "season": tag.setSeason, "episode": tag.setEpisode,
               "tvshowtitle": tag.setTvShowTitle, "aired": tag.setFirstAired, "duration": tag.setDuration,
               "mediatype": tag.setMediaType, "playcount": tag.setPlaycount}
    for k, v in info.items():
        if k in setters and v not in (None, ""):
            setters[k](v)


def _hms(s):
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"
