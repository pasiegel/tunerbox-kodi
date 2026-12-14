"""TunerBox's screens in Kodi: Home, the guide, On Demand, the banner over the picture, and the list panels
(Sports & Events, Recordings, Main Menu, search, episodes). Each one shows until the viewer picks something,
then closes with `result` = what to do next, which app.App carries out."""
import os
import threading
import time

import xbmc
import xbmcaddon
import xbmcgui

from . import keys, model
from .client import ApiError

ADDON = xbmcaddon.Addon()
PATH = ADDON.getAddonInfo("path")
MEDIA = os.path.join(PATH, "resources", "skins", "Default", "media")
WHITE = os.path.join(MEDIA, "white.png")

YELLOW, DARK, TEXT, DIM, CELL, CELL_NOW, ROW = "FFFFC83D", "FF141006", "FFEEF2FA", "FF8D97AD", "FF161B28", "FF1E2536", "FF121722"
GENRE_ACCENT = {"movie": "FF9B6BFF", "sports": "FF2ED47A", "news": "FFFF9F43", "kids": "FF22C3D6"}
SHORTCUTS = ("guide", "home", "ondemand", "sports", "dvr", "search")


def open_window(cls, xml, app, **kw):
    """Show a screen until it closes; -> its result."""
    w = cls(xml, PATH, "Default", "1080i")
    w.app, w.result = app, None
    for k, v in kw.items():
        setattr(w, k, v)
    w.doModal()
    result = w.result
    del w
    if xbmc.Monitor().abortRequested():     # Kodi is quitting: no next screen
        return ("exit",)
    return result


def busy(fn, *a, **kw):
    xbmc.executebuiltin("ActivateWindow(busydialognocancel)")
    try:
        return fn(*a, **kw)
    finally:
        xbmc.executebuiltin("Dialog.Close(busydialognocancel)")


def listitem(label, label2="", art="", **props):
    li = xbmcgui.ListItem(label, label2, offscreen=True)
    if art:
        li.setArt({"thumb": art})
    for k, v in props.items():
        li.setProperty(k, str(v))
    return li


def focus(win, cid):
    """Focus a control that has only just been filled: Kodi lets it take focus once it has seen the items."""
    for _ in range(20):
        win.setFocusId(cid)
        if win.getFocusId() == cid:
            return
        xbmc.sleep(50)


class Digits:
    """Numbers typed on the remote, shown in the window's "digits" property; `done(number)` runs after a pause."""

    def __init__(self, win, done):
        self.win, self.done, self.entry = win, done, model.NumberEntry()

    def press(self, d):
        full = self.entry.press(d, time.time())
        self.win.setProperty("digits", self.entry.digits + ("" if full else "_"))
        if full:
            self.fire()

    def tick(self):
        if self.entry.due(time.time()):
            self.fire()

    def fire(self):
        typed = self.entry.take()
        self.win.setProperty("digits", "")
        if typed:
            self.done(typed)

    def clear(self):
        if self.entry.digits:
            self.entry.take()
            self.win.setProperty("digits", "")
            return True
        return False


class Ticker(threading.Thread):
    """Calls fn every `every` seconds while the window is open, and closes the window when Kodi is quitting."""

    def __init__(self, fn, every=0.25, win=None):
        super().__init__(daemon=True)
        self.fn, self.every, self.win, self.stop = fn, every, win, threading.Event()

    def run(self):
        monitor = xbmc.Monitor()
        lost = 0.0
        while not self.stop.is_set():
            if monitor.abortRequested():
                if self.win is not None:
                    self.win.finish("exit")
                return
            # a full screen of ours that Kodi's own home screen has replaced: end rather than wait unseen
            if getattr(self.win, "GUARD", False) and xbmcgui.getCurrentWindowId() == 10000:
                lost += self.every
                if lost >= 3:
                    xbmc.log("[script.tunerbox.tv] Kodi's home screen took over: closing", xbmc.LOGINFO)
                    self.win.finish("exit")
                    return
            else:
                lost = 0.0
            try:
                self.fn()
            except Exception as e:  # noqa: BLE001 - a hiccup mustn't end the ticker
                xbmc.log(f"[script.tunerbox.tv] ticker: {e!r}", xbmc.LOGWARNING)
            self.stop.wait(self.every)


class Screen:
    """What every screen shares: close with a result, the shortcuts, typed channel numbers."""

    def finish(self, *result):
        self.result = result
        self.close()

    def need_fullscreen(self, st):
        """An overlay whose picture started after it opened: Kodi won't switch to full-screen video while a
        dialog is open, so close, and app.App switches and opens the overlay again."""
        if (st == "playing" and not self.result and time.time() - getattr(self, "opened", 0) > 1
                and not xbmc.getCondVisibility("Window.IsActive(fullscreenvideo)")):
            self.finish("_fullscreen")

    def shortcut(self, k):
        """TunerBox's own buttons (G, O, T ...) that open another screen. -> True when handled."""
        if k in SHORTCUTS or (k == "last" and self.app.state.get("last")):
            self.finish(k)
            return True
        return False


# ======================================================================= Home
class Home(xbmcgui.WindowXML, Screen):
    GUARD = True
    NAV_IDS = {101 + i: n for i, n in enumerate(model.NAV)}

    def onInit(self):
        self.digits = Digits(self, lambda n: self.finish("tune", n))
        self.ticker = Ticker(self.digits.tick, win=self)
        self.ticker.start()
        playing = self.app.live_playing()
        self.setProperty("backhint", "Back to TV" if playing else "Close TunerBox")
        self.setProperty("status", "Loading…")
        try:
            rows = model.home_rows(self.app.api.home(self.app.state["recent"]))
            self.setProperty("status", "")
        except ApiError as e:
            rows = []
            self.setProperty("status", str(e))
        first, self.order = None, []
        for i in range(9):
            # each row has a list for wide tiles (201-209) and one for posters (211-219): one of them is filled
            wide, poster = self.getControl(201 + i), self.getControl(211 + i)
            wide.reset()
            poster.reset()
            if i < len(rows):
                rid, label, tiles = rows[i]
                self.setProperty(f"row{i + 1}", label)
                lst = poster if tiles[0]["shape"] == "poster" else wide
                lst.addItems([listitem(t["label"], art=t["art"], **{k: t[k] for k in
                              ("meta", "kind", "key", "shape", "badge", "number", "pct", "plot")}) for t in tiles])
                first = first or lst.getId()
                self.order.append(lst.getId())
            else:
                self.setProperty(f"row{i + 1}", "")
        self.onFocus(101)
        focus(self, first or 101)

    def onFocus(self, cid):
        nav = self.NAV_IDS.get(cid)
        if nav:
            now = self.app.now_text() if nav[0] == "watch" else ""
            self.setProperty("hero.title", now or nav[1])
            self.setProperty("hero.meta", nav[2])
        else:
            self.setProperty("hero.title", "")
            self.setProperty("hero.meta", "")

    def onClick(self, cid):
        if cid in self.NAV_IDS:
            self.finish(self.NAV_IDS[cid][0])
        elif self.is_row(cid):
            li = self.getControl(cid).getSelectedItem()
            if li:
                self.open_tile(li)

    @staticmethod
    def is_row(cid):
        return 201 <= cid <= 209 or 211 <= cid <= 219

    def open_tile(self, li):
        kind, key = li.getProperty("kind"), li.getProperty("key")
        if kind == "chan" and key:
            self.finish("tune", key)
        elif kind == "vod":
            self.finish("vod", key)
        elif kind == "rec":
            self.finish("play_rec", key)

    def onAction(self, action):
        k = keys.name(action)
        d = keys.digit(k)
        cid = self.getFocusId()
        if k in ("up", "down") and cid in self.order:
            # rows sit in groups, which Kodi doesn't move between: up and down are done here
            i = self.order.index(cid) + (1 if k == "down" else -1)
            self.setFocusId(self.order[i] if 0 <= i < len(self.order) else (100 if i < 0 else cid))
        elif k == "down" and 101 <= cid <= 107 and self.order:
            self.setFocusId(self.order[0])
        elif d is not None:
            self.digits.press(d)
        elif k == "back":
            if self.digits.clear():
                return
            self.finish("watch" if self.app.live_playing() else "exit")
        elif k == "menu":
            cid = self.getFocusId()
            li = self.getControl(cid).getSelectedItem() if self.is_row(cid) else None
            self.tile_options(li) if li else self.finish("menu")
        elif k == "fav":
            cid = self.getFocusId()
            li = self.getControl(cid).getSelectedItem() if self.is_row(cid) else None
            if li and li.getProperty("kind") == "chan":
                self.app.toggle_favorite(li.getProperty("key"))
        elif k not in ("home", "info"):
            self.shortcut(k)

    def tile_options(self, li):
        kind, key = li.getProperty("kind"), li.getProperty("key")
        if kind == "chan":
            fav = self.app.is_favorite(key)
            pick = xbmcgui.Dialog().contextmenu(["Watch", "Remove from Favorites" if fav else "Add to Favorites", "Main Menu"])
            if pick == 0:
                self.finish("tune", key)
            elif pick == 1:
                self.app.toggle_favorite(key)
            elif pick == 2:
                self.finish("menu")
        elif kind == "vod":
            pick = xbmcgui.Dialog().contextmenu(["Play / Open", "Add to or remove from My List", "Main Menu"])
            if pick == 0:
                self.finish("vod", key)
            elif pick == 1:
                self.app.toggle_mylist(key)
            elif pick == 2:
                self.finish("menu")
        else:
            self.finish("menu")

    def close(self):
        if getattr(self, "ticker", None):
            self.ticker.stop.set()
        super().close()


# ======================================================================= the guide
class Guide(xbmcgui.WindowXML, Screen):
    GUARD = True
    ROWS, Y0, RH = 8, 492, 66
    X0, W = 376, 1496
    CELLS = 7

    def onInit(self):
        if getattr(self, "built", False):
            return
        self.built = True
        self.cache = {}             # (number, t0) -> listings
        self.lock = threading.Lock()
        self.mode = ""
        self.favs = self.app.favorites()
        self.all = model.lineup(self.app.channels(), self.app.extras_in_guide())
        self.genres = {}
        self.chans = self.all
        self.t0 = model.guide_start(time.time())
        self.at = time.time()
        cur = self.app.state.get("current")
        idx = next((i for i, c in enumerate(self.chans) if c["number"] == str(cur)), 0)
        self.idx, self.top = idx, max(0, idx - 2)
        self.digits = Digits(self, self.jump)
        self.build()
        self.render()
        self.ticker = Ticker(self.tick, 0.5, win=self)
        self.ticker.start()

    # ------------------------------------------------------------------ drawing
    def build(self):
        add = []
        self.rows = []
        for r in range(self.ROWS):
            y = self.Y0 + r * self.RH
            row = {
                "bg": xbmcgui.ControlImage(45, y, 327, self.RH - 6, WHITE, colorDiffuse=ROW),
                "num": xbmcgui.ControlLabel(56, y, 84, self.RH - 6, "", "font14", TEXT, alignment=4 | 8),
                "logo": xbmcgui.ControlImage(142, y + 10, 72, self.RH - 26, "", aspectRatio=2),
                "name": xbmcgui.ControlLabel(224, y, 140, self.RH - 6, "", "font10", DIM, alignment=4 | 8),
                "cells": [],
            }
            add += [row["bg"], row["num"], row["logo"], row["name"]]
            for _ in range(self.CELLS):
                img = xbmcgui.ControlImage(0, y, 10, self.RH - 6, WHITE, colorDiffuse=CELL)
                acc = xbmcgui.ControlImage(0, y, 4, self.RH - 6, WHITE, colorDiffuse=CELL)
                lab = xbmcgui.ControlLabel(0, y, 10, self.RH - 6, "", "font12", TEXT, alignment=4 | 8)
                row["cells"].append((img, acc, lab))
                add += [img, acc, lab]
            self.rows.append(row)
        self.nowline = xbmcgui.ControlImage(0, self.Y0 - 4, 3, self.ROWS * self.RH, WHITE, colorDiffuse="FFFF4757")
        add.append(self.nowline)
        self.addControls(add)

    def listings(self, numbers, t0):
        missing = [n for n in numbers if (n, t0) not in self.cache]
        if missing:
            try:
                got = self.app.api.guide(t0, t0 + model.GUIDE_SPAN, missing)
            except ApiError as e:
                self.setProperty("g.status", str(e))
                got = {}
            with self.lock:
                for n in missing:
                    self.cache[(n, t0)] = got.get(n) or []
        return {n: self.cache.get((n, t0), []) for n in numbers}

    def prefetch(self):
        """The next page down and the next half hour, so moving there doesn't wait."""
        def go():
            below = [c["number"] for c in self.chans[self.top + self.ROWS:self.top + 2 * self.ROWS]]
            shown = [c["number"] for c in self.chans[self.top:self.top + self.ROWS]]
            for nums, t0 in ((below, self.t0), (shown, self.t0 + model.SLOT)):
                if nums:
                    self.listings(nums, t0)
        threading.Thread(target=go, daemon=True).start()

    def render(self):
        shown = self.chans[self.top:self.top + self.ROWS]
        data = self.listings([c["number"] for c in shown], self.t0)
        self.setProperty("g.status", "" if self.chans else ("No favorites yet: press * on a channel to add one"
                                                           if self.mode == "fav" else "No channels"))
        self.setProperty("g.day", model.day(self.t0))
        for k in range(4):
            self.setProperty(f"g.t{k}", model.clock(self.t0 + k * model.SLOT))
        chips = ["fav", "", "movie", "sports", "news", "kids"]
        self.setProperty("g.chips", "     ".join(
            f"[COLOR {YELLOW}][B]{model.GENRE_LABEL[c]}[/B][/COLOR]" if c == self.mode else model.GENRE_LABEL[c] for c in chips))
        now = time.time()
        focus_prog = None
        for r, row in enumerate(self.rows):
            on = r < len(shown)
            for c in (row["bg"], row["num"], row["logo"], row["name"]):
                c.setVisible(on)
            if not on:
                for img, acc, lab in row["cells"]:
                    img.setVisible(False), acc.setVisible(False), lab.setVisible(False)
                continue
            ch = shown[r]
            focused_row = self.top + r == self.idx
            star = "★ " if ch["number"] in self.favs else ""
            row["num"].setLabel(f"[COLOR {YELLOW if focused_row else TEXT}][B]{star}{ch['number']}[/B][/COLOR]")
            row["logo"].setImage(ch.get("logo") or "", False)
            row["name"].setLabel(ch.get("name") or "")
            row["bg"].setColorDiffuse("FF1E2536" if focused_row else ROW)
            listings = data.get(ch["number"]) or []
            cells = model.cells(listings, self.t0, self.X0, self.W)
            pick = model.pick_cell(listings, self.t0, self.at) if focused_row else None
            if focused_row:
                focus_prog = pick
            for j, (img, acc, lab) in enumerate(row["cells"]):
                if j >= len(cells) and not (j == 0 and not cells):
                    img.setVisible(False), acc.setVisible(False), lab.setVisible(False)
                    continue
                if cells:
                    p, x, w, before, after = cells[j]
                    title, _ = model.show_title(p)
                    mark = model.rec_mark(p, now)
                    text = (("‹ " if before else "") + (f"[COLOR FFFF4757]{mark}[/COLOR] " if mark else "")
                            + title + (" ›" if after else ""))
                    is_focus = p is pick
                    airing = p["start"] <= now < p["stop"]
                    accent = GENRE_ACCENT.get(p.get("genre") or "")
                else:
                    x, w, text, is_focus, airing, accent = self.X0, self.W, "No information", focused_row, False, None
                img.setPosition(x + 2, self.Y0 + r * self.RH)
                img.setWidth(max(4, w - 4))
                img.setColorDiffuse(YELLOW if is_focus else (CELL_NOW if airing else CELL))
                acc.setPosition(x + 2, self.Y0 + r * self.RH)
                acc.setColorDiffuse(accent or CELL)
                acc.setVisible(bool(accent) and airing and not is_focus)
                lab.setPosition(x + 14, self.Y0 + r * self.RH)
                lab.setWidth(max(4, w - 24))
                lab.setLabel(f"[COLOR {DARK if is_focus else TEXT}][B]{text}[/B][/COLOR]" if w > 60 else "")
                img.setVisible(True), lab.setVisible(True)
        if self.t0 <= now < self.t0 + model.GUIDE_SPAN:
            self.nowline.setPosition(int(self.X0 + (now - self.t0) * self.W / model.GUIDE_SPAN), self.Y0 - 4)
            self.nowline.setVisible(True)
        else:
            self.nowline.setVisible(False)
        self.details(shown[self.idx - self.top] if shown and 0 <= self.idx - self.top < len(shown) else None, focus_prog)
        self.prefetch()

    def details(self, ch, p):
        if not ch:
            for k in ("title", "badges", "when", "descr", "image", "logo"):
                self.setProperty("g." + k, "")
            return
        self.setProperty("g.logo", ch.get("logo") or "")
        if not p:
            self.setProperty("g.title", ch.get("name") or "")
            self.setProperty("g.badges", "")
            self.setProperty("g.when", f"{ch['number']} {ch.get('name') or ''}")
            self.setProperty("g.descr", "")
            self.setProperty("g.image", "")
            return
        title, sub = model.show_title(p)
        self.setProperty("g.title", title)
        b = model.badges(p)
        colors = {"LIVE": "FFFF4757", "NEW": "FF2ED47A"}
        badge_text = "  ".join(f"[COLOR {colors.get(x, DIM)}][B]{x}[/B][/COLOR]" for x in b)
        mark = model.rec_mark(p, time.time())
        if mark:
            what = {"● REC": "● RECORDING", "●": "● SET TO RECORD", "●●": "●● SERIES"}[mark]
            badge_text += f"  [COLOR FFFF4757][B]{what}[/B][/COLOR]"
        self.setProperty("g.badges", badge_text)
        when = f"{time.strftime('%a, %b %d', time.localtime(p['start'])).replace(' 0', ' ')} {model.span(p)} · {ch['number']} {ch.get('name') or ''}"
        self.setProperty("g.when", when)
        self.setProperty("g.descr", "\n".join(x for x in (sub, p.get("descr") or "") if x))
        self.setProperty("g.image", p.get("image") or "")

    def tick(self):
        self.digits.tick()

    # ------------------------------------------------------------------ moving
    def current(self):
        if not self.chans:
            return None, None
        ch = self.chans[self.idx]
        data = self.listings([ch["number"]], self.t0)
        return ch, model.pick_cell(data.get(ch["number"]), self.t0, self.at)

    def move_row(self, delta):
        if not self.chans:
            return
        self.idx = max(0, min(len(self.chans) - 1, self.idx + delta))
        if self.idx < self.top:
            self.top = self.idx
        elif self.idx >= self.top + self.ROWS:
            self.top = self.idx - self.ROWS + 1
        self.render()

    def page(self, delta):
        if not self.chans:
            return
        last_top = max(0, len(self.chans) - self.ROWS)
        self.top = max(0, min(last_top, self.top + delta * self.ROWS))
        self.idx = max(0, min(len(self.chans) - 1, self.idx + delta * self.ROWS))
        self.idx = min(max(self.idx, self.top), self.top + self.ROWS - 1)
        self.render()

    def move_time(self, delta):
        ch, _ = self.current()
        if not ch:
            return
        listings = self.listings([ch["number"]], self.t0).get(ch["number"])
        self.t0, self.at = model.guide_move(listings, self.t0, self.at, delta)
        self.render()

    def jump(self, typed):
        c = model.nearest(self.chans, typed) or model.nearest(self.all, typed)
        if not c:
            return
        if c not in self.chans:
            self.set_mode("")
        self.idx = self.chans.index(c)
        self.top = max(0, min(self.idx - 2, len(self.chans) - self.ROWS))
        self.render()

    def set_mode(self, mode):
        if mode in model.GENRES and not self.genres:
            self.genres = busy(self.load_genres)
        keep = self.chans[self.idx]["number"] if self.chans else None
        self.mode = mode
        self.chans = model.guide_filter(self.all, mode, self.favs, self.genres)
        self.idx = next((i for i, c in enumerate(self.chans) if c["number"] == keep), 0)
        self.top = max(0, min(self.idx - 2, len(self.chans) - self.ROWS))
        self.render()

    def load_genres(self):
        now = time.time()
        out = {}
        nums = [c["number"] for c in self.all]
        for i in range(0, len(nums), 400):
            try:
                got = self.app.api.guide(now, now + 60, nums[i:i + 400])
            except ApiError:
                continue
            for n, progs in got.items():
                p = model.on_at(progs, now)
                if p and p.get("genre"):
                    out[n] = p["genre"]
        return out

    # ------------------------------------------------------------------ buttons
    def onAction(self, action):
        k = keys.name(action)
        d = keys.digit(k)
        if d is not None:
            self.digits.press(d)
        elif k == "up":
            self.move_row(-1)
        elif k == "down":
            self.move_row(1)
        elif k in ("pgup", "ch+"):
            self.page(-1)
        elif k in ("pgdn", "ch-"):
            self.page(1)
        elif k in ("left", "rew"):
            self.move_time(-1)
        elif k in ("right", "ff"):
            self.move_time(1)
        elif k == "ok":
            self.select()
        elif k == "menu":
            self.options()
        elif k == "favview":
            self.set_mode("" if self.mode == "fav" else "fav")
        elif k == "genre":
            order = ["", "movie", "sports", "news", "kids"]
            self.set_mode(order[(order.index(self.mode) + 1) % len(order)] if self.mode in order else "movie")
        elif k == "fav":
            ch, _ = self.current()
            if ch:
                self.favs = self.app.toggle_favorite(ch["number"])
                self.render()
        elif k == "record":
            ch, p = self.current()
            if ch and p:
                self.app.record(ch["number"], p)
                self.cache = {k2: v for k2, v in self.cache.items() if k2[0] != ch["number"]}
                self.render()
        elif k == "back":
            if not self.digits.clear():
                self.finish("back")
        elif k == "guide":
            self.finish("back")
        else:
            self.shortcut(k)

    def select(self):
        ch, p = self.current()
        if not ch:
            return
        if not p or p["start"] <= time.time():
            self.finish("tune", ch["number"])
            return
        title, _ = model.show_title(p)
        pick = xbmcgui.Dialog().contextmenu([f"Record “{title}”", "Record the series", f"Watch {ch['number']} now"])
        if pick in (0, 1):
            self.app.record(ch["number"], p, series=pick == 1)
            self.cache = {k: v for k, v in self.cache.items() if k[0] != ch["number"]}
            self.render()
        elif pick == 2:
            self.finish("tune", ch["number"])

    def options(self):
        ch, p = self.current()
        if not ch:
            return
        fav = ch["number"] in self.favs
        opts = [("tune", f"Watch {ch['number']} {ch.get('name') or ''}"),
                ("fav", "Remove from Favorites" if fav else "Add to Favorites")]
        if p:
            opts += [("rec", "Record this show"), ("series", "Record the series")]
        opts += [("favview", "Show all channels" if self.mode == "fav" else "Show Favorites only"),
                 ("genre", "Filter by genre…"), ("now", "Back to now")]
        pick = xbmcgui.Dialog().contextmenu([o[1] for o in opts])
        if pick < 0:
            return
        what = opts[pick][0]
        if what == "tune":
            self.finish("tune", ch["number"])
        elif what == "fav":
            self.favs = self.app.toggle_favorite(ch["number"])
            self.render()
        elif what in ("rec", "series"):
            self.app.record(ch["number"], p, series=what == "series")
        elif what == "favview":
            self.set_mode("" if self.mode == "fav" else "fav")
        elif what == "genre":
            order = ["", "movie", "sports", "news", "kids"]
            g = xbmcgui.Dialog().select("Show", [model.GENRE_LABEL[x] for x in order])
            if g >= 0:
                self.set_mode(order[g])
        elif what == "now":
            self.t0, self.at = model.guide_start(time.time()), time.time()
            self.render()

    def close(self):
        if getattr(self, "ticker", None):
            self.ticker.stop.set()
        super().close()


# ======================================================================= On Demand
class OnDemand(xbmcgui.WindowXML, Screen):
    GUARD = True
    TABS = [("movie", "", "Movies"), ("series", "", "TV Shows"), ("movie", "continue", "Continue Watching"),
            ("movie", "list", "My List"), ("", "search", "Search")]
    PAGE = 120

    def onInit(self):
        if getattr(self, "ready", False):
            return
        self.ready = True
        self.tab, self.cat, self.items, self.total, self.loading = 0, None, [], 0, False
        self.detail_for, self.detail_timer = None, None
        tabs = self.getControl(200)
        tabs.reset()
        counts = {}
        for kind in ("movie", "series"):
            try:
                counts[kind] = self.app.api.vod_categories(kind)
            except ApiError as e:
                self.setProperty("status", str(e))
                counts[kind] = {}
        self.cats = counts
        for t in ("continue", "list"):      # these hold movies and TV shows together, whatever the kind
            try:
                counts[t] = {"total": int(self.app.api.vod_titles("movie", None, t, 0, 1).get("total") or 0)}
            except ApiError:
                counts[t] = {}
        for kind, tab, label in self.TABS:
            n = (counts.get(tab or kind) or {}).get("total") if tab != "search" else ""
            tabs.addItem(listitem(label, f"{n:,}" if isinstance(n, int) else ""))
        tabs.getListItem(0).select(True)
        self.load_tab(0)
        focus(self, 400 if self.items else 200)
        self.ticker = Ticker(self.watch_focus, 0.3, win=self)
        self.ticker.start()

    def load_tab(self, i):
        self.tab = i
        tabs = self.getControl(200)
        for j in range(tabs.size()):
            tabs.getListItem(j).select(j == i)
        kind, tab, _ = self.TABS[i]
        catlist = self.getControl(300)
        catlist.reset()
        if tab == "search":
            text = xbmcgui.Dialog().input("Search On Demand")
            if not text:
                return
            try:
                found = busy(self.app.api.vod_search, text, 120)
            except ApiError as e:
                self.setProperty("status", str(e))
                return
            catlist.addItem(listitem(f"“{text}”", str(len(found))))
            self.show(found, len(found), append=False)
            return
        if tab:
            catlist.addItem(listitem(self.TABS[i][2], ""))
            self.cat = None
            self.fetch(reset=True)
            return
        c = self.cats.get(kind) or {}
        first = listitem("All Movies" if kind == "movie" else "All TV Shows", f"{c.get('total', 0):,}", cat="")
        catlist.addItem(first)
        if c.get("lib_new"):
            catlist.addItem(listitem("New in My Library", str(c["lib_new"]), cat="*libnew"))
        if c.get("recent"):
            catlist.addItem(listitem("Recently Added", str(c["recent"]), cat="*recent"))
        for cat in c.get("cats") or []:
            catlist.addItem(listitem(cat["name"], f"{cat.get('count', 0):,}", cat=cat["name"]))
        catlist.getListItem(0).select(True)
        self.cat = None
        self.fetch(reset=True)

    def fetch(self, reset=False):
        kind, tab, _ = self.TABS[self.tab]
        offset = 0 if reset else len(self.items)
        cat, sub = self.cat, ""
        if cat in ("*libnew", "*recent"):
            sub, cat = cat[1:].replace("libnew", "lib_new"), None
        try:
            self.loading = True
            d = self.app.api.vod_titles(kind, cat, tab or sub, offset, self.PAGE)
            items = d.get("items") or []
            self.show(items, int(d.get("total") or len(items)), append=not reset)
        except ApiError as e:
            self.setProperty("status", str(e))
        finally:
            self.loading = False

    def show(self, items, total, append):
        panel = self.getControl(400)
        if not append:
            panel.reset()
            self.items = []
        self.total = total
        self.items += items
        panel.addItems([listitem(t.get("name") or "", art=t.get("poster") or "", id=t["id"], kind=t.get("kind") or "",
                                 pct=t.get("pct") or 0, flag="NEW" if t.get("new") else "") for t in items])
        self.setProperty("status", "" if self.items else "Nothing here yet")

    def watch_focus(self):
        """Details for the highlighted poster (after it rests a moment), and the next page near the end."""
        if self.getFocusId() != 400:
            return
        panel = self.getControl(400)
        pos = panel.getSelectedPosition()
        if pos < 0 or pos >= len(self.items):
            return
        t = self.items[pos]
        if t["id"] != self.detail_for:
            self.detail_for = t["id"]
            self.setProperty("d.meta", " · ".join(x for x in (t.get("year") or "", f"★ {t['rating']}" if t.get("rating") else "") if x))
            for k in ("tech", "plot", "cast"):
                self.setProperty("d." + k, "")
            self.detail_at = time.time()
        elif getattr(self, "detail_at", 0) and time.time() - self.detail_at > 0.5:
            self.detail_at = 0
            try:
                full = self.app.api.vod_title(t["id"])
            except ApiError:
                return
            if self.detail_for == t["id"]:
                m = model.vod_meta(full)
                for k, v in m.items():
                    self.setProperty("d." + k, v)
        if not self.loading and pos > len(self.items) - 24 and len(self.items) < self.total and not self.TABS[self.tab][1]:
            self.fetch()

    def onClick(self, cid):
        if cid == 200:
            self.load_tab(self.getControl(200).getSelectedPosition())
            if self.getControl(400).size():
                focus(self, 400)
        elif cid == 300:
            li = self.getControl(300).getSelectedItem()
            catlist = self.getControl(300)
            for j in range(catlist.size()):
                catlist.getListItem(j).select(j == catlist.getSelectedPosition())
            self.cat = (li.getProperty("cat") or None) if li else None
            self.fetch(reset=True)
            focus(self, 400)
        elif cid == 400:
            pos = self.getControl(400).getSelectedPosition()
            if 0 <= pos < len(self.items):
                self.finish("vod", self.items[pos]["id"])

    def onAction(self, action):
        k = keys.name(action)
        if k == "back":
            self.finish("back")
        elif k in ("menu", "fav") and self.getFocusId() == 400:
            pos = self.getControl(400).getSelectedPosition()
            if not 0 <= pos < len(self.items):
                return
            t = self.items[pos]
            if k == "fav":          # *: My List at once, as on TunerBox
                self.app.toggle_mylist(t["id"])
                return
            pick = xbmcgui.Dialog().contextmenu(["Play" if t.get("kind") == "movie" else "Open",
                                                 "Add to or remove from My List"])
            if pick == 0:
                self.finish("vod", t["id"])
            elif pick == 1:
                self.app.toggle_mylist(t["id"])
        elif k == "search":
            self.getControl(200).selectItem(4)
            self.load_tab(4)
        elif k == "ondemand":
            pass
        else:
            self.shortcut(k)

    def close(self):
        if getattr(self, "ticker", None):
            self.ticker.stop.set()
        super().close()


# ======================================================================= over the picture
class Live(xbmcgui.WindowXMLDialog, Screen):
    """Live TV: channel up/down, typed numbers, the banner. Opened over Kodi's full-screen video."""
    BANNER_SECS = 6

    def onInit(self):
        self.banner_until = 0
        self.toast_until = 0
        self.nowinfo, self.nowinfo_at = None, 0
        self.digits = Digits(self, self.tune_typed)
        self.started = self.opened = time.time()
        self.app.live_open = True
        self.ticker = Ticker(self.tick, 0.25, win=self)
        self.ticker.start()
        self.setProperty("b.hints", "[B]OK[/B] Guide     [B]Up/Down[/B] Channel     [B]Left[/B] Last channel     "
                                    "[B]0-9[/B] Tune     [B]Menu[/B] Options     [B]Back[/B] Home")
        self.show_banner()

    # ------------------------------------------------------------------ the banner
    def show_banner(self, refresh=False):
        ch = self.app.current_channel()
        if not ch:
            return
        if refresh or not self.nowinfo or self.nowinfo.get("number") != ch["number"] or time.time() - self.nowinfo_at > 60:
            try:
                d = self.app.api.now(ch["number"])
            except ApiError:
                d = {}
            self.nowinfo, self.nowinfo_at = model.banner(ch, d, time.time()), time.time()
            self.nowinfo["number"] = ch["number"]
        b = self.nowinfo
        colors = {"LIVE": "FFFF4757", "NEW": "FF2ED47A"}
        self.setProperty("b.number", ("★" if self.app.is_favorite(ch["number"]) else "") + str(b["number"]))
        for k in ("name", "logo", "title", "subtitle", "time", "descr", "next", "image"):
            self.setProperty("b." + k, b[k])
        self.setProperty("b.pct", str(b["pct"]))
        self.setProperty("b.badges", "  ".join(f"[COLOR {colors.get(x, DIM)}][B]{x}[/B][/COLOR]" for x in b["badges"]))
        self.setProperty("banner", "1")
        self.banner_until = time.time() + self.BANNER_SECS

    def hide_banner(self):
        self.setProperty("banner", "")
        self.banner_until = 0

    def toast(self, text):
        self.setProperty("toast", text)
        self.toast_until = time.time() + 3

    def tick(self):
        now = time.time()
        self.digits.tick()
        if self.banner_until and now > self.banner_until:
            self.hide_banner()
        if self.toast_until and now > self.toast_until:
            self.setProperty("toast", "")
            self.toast_until = 0
        # app.App's watcher reconnects, tries backup feeds, or says why nothing plays: this shows it
        st = self.app.tune_state()
        status = self.app.live_status()
        if status:
            self.setProperty("status", status[0])
            self.setProperty("s.sub", status[1])
        else:
            self.setProperty("status", "")
            self.need_fullscreen(st)
        ch = self.app.current_channel()
        self.setProperty("s.number", ch["number"] if ch else "")

    # ------------------------------------------------------------------ buttons
    def tune(self, number):
        self.app.tune(number)
        self.nowinfo = None
        self.show_banner()

    def tune_typed(self, typed):
        c = model.nearest(self.app.channels(), typed)
        if c:
            self.tune(c["number"])
        else:
            self.toast(f"No channel {typed}")

    def onAction(self, action):
        k = keys.name(action)
        d = keys.digit(k)
        if d is not None:
            self.digits.press(d)
        elif k in ("up", "ch+", "pgup"):
            c = self.app.step(1)
            c and self.tune(c["number"])
        elif k in ("down", "ch-", "pgdn"):
            c = self.app.step(-1)
            c and self.tune(c["number"])
        elif k == "ok":
            if self.digits.entry.digits:
                self.digits.fire()
            elif self.banner_until:
                self.finish("guide")
            else:
                self.show_banner()
        elif k == "info":
            self.hide_banner() if self.banner_until else self.show_banner(refresh=True)
        elif k in ("left", "last"):
            last = self.app.state.get("last")
            if last:
                self.tune(last)
        elif k == "right":
            self.finish("guide")
        elif k == "menu":
            self.finish("menu")
        elif k == "fav":
            ch = self.app.current_channel()
            if ch:
                on = ch["number"] in self.app.toggle_favorite(ch["number"])
                self.toast(("★ Added to" if on else "Removed from") + " Favorites")
                self.show_banner()
        elif k == "record":
            ch = self.app.current_channel()
            if ch and self.nowinfo:
                d = self.app.api.now(ch["number"])
                if d.get("now"):
                    self.app.record(ch["number"], d["now"])
        elif k == "back":
            if self.digits.clear():
                return
            if self.banner_until:
                self.hide_banner()
            else:
                self.finish("home")
        elif k == "stop":
            self.finish("stop")
        elif k == "pause":
            self.toast("Live TV can't be paused here yet")
        else:
            self.shortcut(k)

    def close(self):
        self.app.live_open = False
        if getattr(self, "ticker", None):
            self.ticker.stop.set()
        super().close()


class Playback(xbmcgui.WindowXMLDialog, Screen):
    """On Demand and recordings: OK pauses, left/right skip, Back stops (and the position is saved)."""

    SEEK_WAIT = 0.6     # after the last press: several presses make one jump (On Demand restarts the stream)

    def onInit(self):
        self.banner_until = 0
        self.toast_until = 0
        self.run, self.target, self.seek_at = model.SkipRun(), None, 0
        self.opened = time.time()
        self.ticker = Ticker(self.tick, 0.2, win=self)
        self.ticker.start()
        self.setProperty("b.hints", "[B]OK[/B] Pause     [B]Left/Right[/B] Back 10 s / ahead 30 s (hold: faster)     "
                                    "[B]Ch +/\u2013[/B] 5 min     [B]Menu[/B] Audio, subtitles     [B]Back[/B] Stop")
        self.show_banner()

    def show_banner(self):
        self.fill_banner()
        self.setProperty("banner", "1")
        self.banner_until = time.time() + 5

    def fill_banner(self):
        s = self.session
        pos, dur = (self.target if self.target is not None else self.app.position()), s.duration
        self.setProperty("b.number", "")
        self.setProperty("b.title", s.title)
        self.setProperty("b.subtitle", s.subtitle)
        self.setProperty("b.time", f"{model.hms(pos)} / {model.hms(dur)}" if dur else model.hms(pos))
        self.setProperty("b.pct", str(int(100 * pos / dur)) if dur else "0")
        self.setProperty("b.descr", s.plot)
        self.setProperty("b.image", s.image)
        self.setProperty("b.badges", "[COLOR FFFFC83D][B]SKIPPING…[/B][/COLOR]" if self.target is not None else (
            "[COLOR FF8D97AD][B]PAUSED[/B][/COLOR]" if xbmc.getCondVisibility("Player.Paused") else ""))

    def skip(self, delta, hold=True):
        if hold:
            delta = self.run.step(delta, time.time())
            if not delta:
                return
        at = self.target if self.target is not None else self.app.position()
        self.target = model.skip_target(at, delta, self.session.duration)
        self.seek_at = time.time() + self.SEEK_WAIT
        self.show_banner()

    def tick(self):
        now = time.time()
        if self.target is not None and now >= self.seek_at:
            to, self.target = self.target, None
            self.app.seek_to(to)
        self.app.apply_subs()
        if self.banner_until:
            if now > self.banner_until and not xbmc.getCondVisibility("Player.Paused"):
                self.setProperty("banner", "")
                self.banner_until = 0
            else:
                self.fill_banner()      # the position moves on
        if self.toast_until and now > self.toast_until:
            self.setProperty("toast", "")
            self.toast_until = 0
        st = self.app.tune_state()
        self.setProperty("status", "Starting…" if st == "tuning" else ("Couldn't play this" if st == "failed" else ""))
        self.need_fullscreen(st)
        self.setProperty("s.number", "")
        if st == "stopped":
            xbmc.log("[script.tunerbox.tv] playback stopped: closing the overlay", xbmc.LOGINFO)
            self.finish("ended")

    def onAction(self, action):
        k = keys.name(action)
        if k in ("ok", "pause"):
            xbmc.Player().pause()
            xbmc.sleep(150)
            self.show_banner()
        elif k in ("left", "rew"):
            self.skip(-10)
        elif k in ("right", "ff"):
            self.skip(30)
        elif k in ("ch+", "pgup"):      # as TunerBox's TV: Channel Up goes back 5 minutes, Down ahead
            self.skip(-300, hold=False)
        elif k in ("ch-", "pgdn"):
            self.skip(300, hold=False)
        elif k in ("up", "down", "info"):
            if self.banner_until:
                self.setProperty("banner", "")
                self.banner_until = 0
            else:
                self.show_banner()
        elif k in ("back", "stop"):
            xbmc.log(f"[script.tunerbox.tv] {k}: stop playback", xbmc.LOGINFO)
            self.finish("stopped")
        elif k == "menu":
            self.menu()

    def menu(self):
        """Audio tracks and subtitles (titles from your own libraries), and Stop."""
        s = self.session
        tr = self.app.tracks(s)
        audio = tr.get("audio") or []
        subs = [x for x in tr.get("subs") or [] if not x.get("picture")]     # picture subtitles can't be sent
        entries = []
        if len(audio) > 1:
            entries += [(("audio", a["n"]), f"Audio: {a.get('label') or 'Track ' + str(a['n'] + 1)}"
                         + ("   [B](playing)[/B]" if a["n"] == s.audio else "")) for a in audio]
        if subs:
            entries.append((("subs", None), "Subtitles: Off" + ("" if s.sub else "   [B](on)[/B]")))
            for x in subs:
                name = " · ".join(v for v in (x.get("label"), x.get("lang") if x.get("lang") not in (x.get("label") or "") else "",
                                               "forced" if x.get("forced") else "") if v)
                entries.append((("subs", x["id"]), f"Subtitles: {name or x['id']}" + ("   [B](on)[/B]" if s.sub == x["id"] else "")))
        if not entries and s.kind == "vod":
            entries.append((("none", None), "No other audio or subtitles for this title"))
        entries.append((("stop", None), "Stop"))
        pick = xbmcgui.Dialog().contextmenu([label for _, label in entries])
        if pick < 0:
            return
        (what, val), _ = entries[pick]
        if what == "audio":
            self.app.set_audio(val)
            self.show_banner()
        elif what == "subs":
            self.app.set_subs(val)
        elif what == "stop":
            self.finish("stopped")

    def close(self):
        if getattr(self, "ticker", None):
            self.ticker.stop.set()
        super().close()


# ======================================================================= list panels
class ListPanel(xbmcgui.WindowXMLDialog, Screen):
    """heading, tabs [(label, count)], load(tab index) -> [row dict], pick(row, tab) -> result or None (stay).
    A row: {label, sub, right, badge, plot, header}."""

    def onInit(self):
        if getattr(self, "ready", False):
            return
        self.ready = True
        self.setProperty("heading", self.heading)
        self.setProperty("hints", getattr(self, "hints", "[B]OK[/B] Select     [B]Back[/B] Close"))
        tabs = self.getControl(100)
        tabs.reset()
        for label, count in getattr(self, "tabs", None) or []:
            tabs.addItem(listitem(label, str(count) if count not in (None, "") else ""))
        self.tab = getattr(self, "start_tab", 0)
        self.fill(self.tab)
        self.ticker = Ticker(lambda: None, 1.0, win=self)
        self.ticker.start()

    def fill(self, tab):
        self.tab = tabs_sel = tab
        tl = self.getControl(100)
        for j in range(tl.size()):
            tl.getListItem(j).select(j == tabs_sel)
        self.setProperty("status", "Loading…")
        try:
            self.rows = self.load(tab)
            self.setProperty("status", "" if self.rows else getattr(self, "empty", "Nothing here"))
        except ApiError as e:
            self.rows = []
            self.setProperty("status", str(e))
        lst = self.getControl(200)
        lst.reset()
        lst.addItems([listitem(f"[COLOR {DIM}][B]{(r.get('label') or '').upper()}[/B][/COLOR]" if r.get("header")
                               else r.get("label") or "", r.get("right") or "", art=r.get("image") or "",
                               sub=r.get("sub") or "", badge=r.get("badge") or "", plot=r.get("plot") or "",
                               header="1" if r.get("header") else "") for r in self.rows])
        first = next((i for i, r in enumerate(self.rows) if not r.get("header")), 0)
        if self.rows:
            lst.selectItem(first)
            self.setFocusId(200)
        elif tl.size() > 1:
            self.setFocusId(100)

    def onClick(self, cid):
        if cid == 100:
            self.fill(self.getControl(100).getSelectedPosition())
        elif cid == 200:
            pos = self.getControl(200).getSelectedPosition()
            if 0 <= pos < len(self.rows) and not self.rows[pos].get("header"):
                r = self.pick(self.rows[pos], self.tab)
                if r:
                    self.finish(*r)

    def skip_headers(self, k):
        lst = self.getControl(200)
        pos = lst.getSelectedPosition()
        if 0 <= pos < len(self.rows) and self.rows[pos].get("header"):
            step = 1 if k == "down" else -1
            n = pos + step
            while 0 <= n < len(self.rows) and self.rows[n].get("header"):
                n += step
            if 0 <= n < len(self.rows):
                lst.selectItem(n)
            elif step < 0 and self.getControl(100).size() > 1:
                self.setFocusId(100)

    def onAction(self, action):
        k = keys.name(action)
        if k == "back":
            self.finish("back")
        elif k in ("up", "down") and self.getFocusId() == 200:
            self.skip_headers(k)
        elif k in ("left", "right") and self.getFocusId() == 200 and self.getControl(100).size() > 1:
            n = self.tab + (1 if k == "right" else -1)
            if 0 <= n < self.getControl(100).size():
                self.getControl(100).selectItem(n)
                self.fill(n)
        elif k == "menu" and getattr(self, "options", None):
            pos = self.getControl(200).getSelectedPosition()
            if 0 <= pos < len(self.rows):
                r = self.options(self.rows[pos], self.tab)
                if r:
                    self.finish(*r)
        elif k == "menu":
            self.finish("menu")
        else:
            self.shortcut(k)

    def close(self):
        if getattr(self, "ticker", None):
            self.ticker.stop.set()
        super().close()
