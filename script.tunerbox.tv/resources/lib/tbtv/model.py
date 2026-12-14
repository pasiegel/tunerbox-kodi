"""What TunerBox's screens show, as plain data: Home's rows, the guide's grid, the channel banner, the menu.
No Kodi imports, so tests/test_tv_model.py checks it; ui.py draws it."""
import time

EXTRA_FROM = 20000          # playlist channels that aren't on the lineup are numbered from here (TunerBox setting)
GENRES = ("movie", "sports", "news", "kids")
GENRE_LABEL = {"": "All", "fav": "★ Favorites", "movie": "Movies", "sports": "Sports", "news": "News", "kids": "Kids"}
GUIDE_SPAN = 2 * 3600       # the grid shows two hours, in half-hour columns
SLOT = 1800


# ------------------------------------------------------------------ text
def clock(t):
    return time.strftime("%I:%M %p", time.localtime(t)).lstrip("0")


def day(t):
    return time.strftime("%a, %b %d", time.localtime(t)).replace(" 0", " ")


def span(p):
    return f"{clock(p['start'])} – {clock(p['stop'])}"


def length(seconds):
    m = int(seconds or 0) // 60
    return f"{m // 60}h {m % 60}m" if m >= 60 else f"{m}m"


def hms(s):
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def num(n):
    try:
        return int(float(n))
    except (TypeError, ValueError):
        return 0


def show_title(p):
    """A game's teams when the guide says only "College Football"."""
    sub = p.get("matchup") or p.get("subtitle") or ""
    return p.get("title") or "", sub


def badges(p):
    out = []
    if p.get("is_live"):
        out.append("LIVE")
    if p.get("is_new"):
        out.append("NEW")
    if p.get("rating"):
        out.append(p["rating"])
    return out


def on_at(listings, t):
    for p in listings or []:
        if p["start"] <= t < p["stop"]:
            return p
    return None


def progress(p, t):
    if not p or p["stop"] <= p["start"]:
        return 0
    return max(0, min(100, int(100 * (t - p["start"]) / (p["stop"] - p["start"]))))


# ------------------------------------------------------------------ Home
NAV = [
    ("watch", "Watch TV", "Back to full-screen TV"),
    ("guide", "Guide", "What's on, channel by channel"),
    ("ondemand", "On Demand", "Movies and TV shows from your playlists"),
    ("sports", "Sports & Events", "Games on now and coming up"),
    ("recordings", "Recordings", "Everything recorded or scheduled"),
    ("search", "Search", "Channels, shows, movies and TV shows"),
    ("menu", "Menu", "Favorites, settings and more"),
]

ROWS = {
    "fav": "★ Favorites on now",
    "teams": "Your teams on now",
    "cont": "Continue Watching: On Demand",
    "contrec": "Continue Watching: Recordings",
    "libnew": "New in My Library",
    "sports": "Sports on now",
    "recent": "Recent channels",
    "recorded": "Recently recorded",
    "coming": "Coming up",
}


def tile(label, meta, kind, key, shape="wide", art="", badge="", number="", pct=0, plot="", poster=""):
    """One tile of a Home row. kind+key say what OK does: chan/game -> tune key, vod -> open key,
    rec -> play key, nav -> key is the screen."""
    return {"label": label, "meta": meta, "kind": kind, "key": str(key), "shape": shape, "art": art or "",
            "badge": badge, "number": str(number or ""), "pct": int(pct or 0), "plot": plot or "", "poster": poster or ""}


def chan_tile(c):
    now = c.get("now") or {}
    title, sub = show_title(now) if now else ("", "")
    meta = " · ".join(x for x in (f"{c.get('number')} {c.get('name') or ''}".strip(),
                                         span(now) if now else "") if x)
    return tile(title or c.get("name") or "", meta, "chan", c.get("number"), art=now.get("image") or c.get("logo"),
                badge="LIVE" if now.get("is_live") else "", number=c.get("number"),
                pct=progress(now, time.time()) if now else 0, plot=sub or now.get("descr") or "")


def game_tile(p):
    ch = p.get("ch") or {}
    title, sub = show_title(p)
    label = f"{title}: {sub}" if sub and sub not in title else title
    meta = " · ".join(x for x in (f"{ch.get('number')} {ch.get('name') or ''}".strip(),
                                         f"until {clock(p['stop'])}" if p.get("stop") else "") if x)
    return tile(label, meta, "chan", ch.get("number"), art=p.get("image") or ch.get("logo"),
                badge="LIVE" if p.get("is_live") else "", number=ch.get("number"),
                pct=progress(p, time.time()) if p.get("start") else 0, plot=p.get("descr") or "")


def vod_tile(x):
    kind = "Movie" if x.get("kind") == "movie" else "TV show"
    bits = [kind, x.get("year") or ""]
    if x.get("pct"):
        bits.append(f"{x['pct']}% watched")
    if x.get("episode_label"):
        bits.append(x["episode_label"])
    return tile(x.get("name") or "", " · ".join(b for b in bits if b), "vod", x.get("resume") or x.get("id"),
                shape="poster", art=x.get("poster"), pct=x.get("pct"), poster=x.get("poster"))


def rec_tile(r, kind="rec"):
    when = time.strftime("%a %b %d, ", time.localtime(r["start"])) + clock(r["start"]) if r.get("start") else ""
    title = r.get("title") or r.get("name") or ""
    sub = r.get("subtitle") or ""
    status = {"sched": "Scheduled", "remind": "Reminder"}.get(kind, "")
    meta = " · ".join(x for x in (status, when, f"{r.get('number', '')} {r.get('channel_name') or ''}".strip()) if x)
    return tile(f"{title}: {sub}" if sub else title, meta, "rec" if kind == "rec" else "info", r.get("id"),
                art=r.get("image") or r.get("logo"), pct=r.get("pct"), badge="REC" if r.get("status") == "recording" else "")


def home_rows(d):
    """/api/home -> [(row id, label, [tiles])], empty rows left out, in the server's order (Setup › Screens)."""
    makers = {
        "fav": lambda: [chan_tile(c) for c in d.get("favorites") or []],
        "teams": lambda: [game_tile(p) for p in d.get("teams") or []],
        "cont": lambda: [vod_tile(x) for x in d.get("continue") or [] if x.get("type") == "vod"],
        "contrec": lambda: [rec_tile(x) for x in d.get("continue") or [] if x.get("type") != "vod"],
        "libnew": lambda: [vod_tile(x) for x in d.get("library_new") or []],
        "sports": lambda: [game_tile(p) for p in d.get("sports") or []],
        "recent": lambda: [chan_tile(c) for c in d.get("recent") or []],
        "recorded": lambda: [rec_tile(r) for r in d.get("recorded") or []],
        "coming": lambda: [rec_tile(x, "sched" if x.get("type") == "rec" else "remind") for x in d.get("coming") or []],
    }
    out = []
    for rid in d.get("rows") or list(ROWS):
        if rid in makers:
            tiles = makers[rid]()
            if tiles:
                out.append((rid, ROWS[rid], tiles))
    return out


# ------------------------------------------------------------------ live TV
def lineup(channels, extras=False):
    """The channels the guide and channel up/down go through: the lineup, plus the extra playlist channels
    (20000+) when the setting says so."""
    return [c for c in channels if extras or num(c["number"]) < EXTRA_FROM]


def step(channels, number, delta):
    """Channel up/down from `number` through `channels` (in guide order), wrapping round."""
    if not channels:
        return None
    nums = [c["number"] for c in channels]
    if str(number) in nums:
        i = (nums.index(str(number)) + delta) % len(nums)
    else:   # not in the list (a 20000+ channel): the next one up or down by number
        n = num(number)
        later = [i for i, c in enumerate(channels) if num(c["number"]) > n]
        i = (later[0] if later else 0) if delta > 0 else ((later[0] - 1) if later else len(nums) - 1)
    return channels[i]


def find(channels, number):
    for c in channels:
        if c["number"] == str(number):
            return c
    return None


def nearest(channels, typed):
    """What a typed number tunes: that channel, or the next one up (as cable boxes do)."""
    exact = find(channels, typed)
    if exact:
        return exact
    n = num(typed)
    later = [c for c in channels if num(c["number"]) > n]
    return later[0] if later else None


def banner(ch, d, t):
    """/api/now/{n} -> the banner's text."""
    now, nxt = (d or {}).get("now"), (d or {}).get("next")
    title, sub = show_title(now) if now else ("", "")
    out = {
        "number": ch["number"], "name": ch.get("name") or "", "logo": ch.get("logo") or "",
        "title": title or ch.get("name") or "", "subtitle": sub if sub and sub != title else "",
        "time": span(now) if now else "", "descr": (now or {}).get("descr") or "",
        "badges": badges(now) if now else [], "pct": progress(now, t) if now else 0,
        "image": (now or {}).get("image") or "",
        "next": f"Next: {clock(nxt['start'])} {nxt['title']}" if nxt else "",
    }
    return out


class NumberEntry:
    """Digits typed on the remote: tunes after a pause, or at once when the number can't grow any more."""
    WAIT = 2.0

    def __init__(self, longest=5):
        self.digits, self.at, self.longest = "", 0.0, longest

    def press(self, d, t):
        self.digits = (self.digits + str(d))[-self.longest:]
        self.at = t
        return len(self.digits) >= self.longest

    def due(self, t):
        return bool(self.digits) and t - self.at >= self.WAIT

    def take(self):
        d, self.digits = self.digits, ""
        return d


# ------------------------------------------------------------------ guide
def guide_start(t):
    return int(t // SLOT * SLOT)


def guide_filter(channels, mode, favorites, genres):
    """mode: "" (all), "fav", or a genre (what the guide says is on now: movie, sports, news, kids)."""
    if mode == "fav":
        fav = set(str(f) for f in favorites)
        return [c for c in channels if c["number"] in fav]
    if mode in GENRES:
        return [c for c in channels if genres.get(c["number"]) == mode]
    return channels


def cells(listings, t0, x0, width, span_s=GUIDE_SPAN):
    """A row's programmes inside [t0, t0+span) -> [(prog, x, w, starts_before, ends_after)]; a gap where the
    guide has nothing is left out (drawn as "No information")."""
    t1 = t0 + span_s
    px = width / span_s
    out = []
    for p in listings or []:
        if p["stop"] <= t0 or p["start"] >= t1:
            continue
        a, b = max(p["start"], t0), min(p["stop"], t1)
        out.append((p, int(x0 + (a - t0) * px), max(1, int((b - a) * px)), p["start"] < t0, p["stop"] > t1))
    return out


def pick_cell(listings, t0, at, span_s=GUIDE_SPAN):
    """The programme the highlight is on at time `at`, clamped into the window."""
    t1 = t0 + span_s
    at = max(t0, min(at, t1 - 1))
    shown = [p for p in listings or [] if p["stop"] > t0 and p["start"] < t1]
    for p in shown:
        if p["start"] <= at < p["stop"]:
            return p
    return None


def guide_move(listings, t0, at, delta, span_s=GUIDE_SPAN):
    """Left/right in the guide: -> (new window start, new focus time). Moves to the next programme, and scrolls
    half an hour when it runs off the edge; never before the half hour that's on now."""
    cur = pick_cell(listings, t0, at, span_s)
    if delta > 0:
        nxt = cur["stop"] if cur else at + SLOT
        if nxt >= t0 + span_s:
            t0 += SLOT
        return t0, max(nxt, t0)
    prev = (cur["start"] - 1) if cur else at - SLOT
    floor = guide_start(time.time())
    if prev < t0:
        if t0 - SLOT < floor:
            return t0, max(t0, at)
        t0 -= SLOT
    return t0, max(prev, t0)


# ------------------------------------------------------------------ sports, recordings
def when(t, now=None):
    """A start time: "2:00 PM" today, "Mon, Dec 14 2:00 PM" on another day."""
    now = now or time.time()
    same_day = time.localtime(t)[:3] == time.localtime(now)[:3]
    return clock(t) if same_day else f"{day(t)} {clock(t)}"


def sports_rows(games, now=None):
    now = now or time.time()
    out = []
    for g in games:
        ch = g.get("ch") or {}
        title, sub = show_title(g)
        on = g.get("start", 0) <= now
        right = f"{ch.get('number')} {ch.get('label') or ch.get('name') or ''} \u00b7 " + (
            f"until {clock(g['stop'])}" if on else when(g["start"], now))
        out.append({"label": title, "sub": sub if sub and sub not in title else "", "right": right,
                    "badge": "LIVE" if g.get("is_live") and on else "", "number": str(ch.get("number") or ""),
                    "start": g.get("start"), "image": g.get("image") or ch.get("logo") or "", "plot": g.get("descr") or ""})
    return out


def recording_rows(recs):
    done = [r for r in recs if r.get("status") in ("done", "cancelled") and r.get("file")]
    later = [r for r in recs if r.get("status") in ("recording", "scheduled")]
    out = []
    for r in done:
        when = time.strftime("%a %b %d, ", time.localtime(r["start"])) + clock(r["start"])
        out.append({"label": r["title"], "sub": r.get("subtitle") or "", "right": f"{when} · {r.get('number')}",
                    "badge": "", "id": str(r["id"]), "kind": "rec", "plot": r.get("descr") or ""})
    for r in later:
        when = time.strftime("%a %b %d, ", time.localtime(r["start"])) + clock(r["start"])
        out.append({"label": r["title"], "sub": r.get("subtitle") or "", "right": f"{when} · {r.get('number')}",
                    "badge": "REC" if r["status"] == "recording" else "SET", "id": str(r["id"]), "kind": "later",
                    "plot": r.get("conflict") or ""})
    return out


def vod_meta(t):
    """The On Demand header's lines for a title (from /api/vod/title)."""
    bits = [t.get("year") or ""]
    if t.get("duration"):
        bits.append(length(num(t["duration"])))
    if t.get("rating"):
        bits.append(f"★ {t['rating']}")
    if t.get("genre"):
        bits.append(t["genre"])
    av = t.get("av") if isinstance(t.get("av"), dict) else {}
    tech = ["Movie" if t.get("kind") == "movie" else "TV show"]
    if av.get("h"):
        tech.append(f"{av['h']}p {(av.get('vcodec') or '').upper()}".strip())
    if t.get("source_name"):
        tech.append(f"from {t['source_name']}")
    cast = t.get("actors") or ""
    if t.get("director"):
        cast = (cast + " · " if cast else "") + f"Directed by {t['director']}"
    return {"meta": " · ".join(b for b in bits if b), "tech": " · ".join(tech), "plot": t.get("plot") or "",
            "cast": cast}


# ------------------------------------------------------------------ the menu
def menu(ch=None, fav=False, playing=False):
    """Main Menu: [(section or None, key, label)]. A section starts with a header row."""
    out = [("Watch", "home", "Home"), ("Watch", "guide", "TV Guide"), ("Watch", "ondemand", "On Demand"),
           ("Watch", "sports", "Sports & Events"), ("Watch", "recordings", "Recordings"), ("Watch", "search", "Search")]
    if ch:
        name = f"{ch['number']} {ch.get('name') or ''}".strip()
        out.append(("This channel", "fav", f"★ {'Remove' if fav else 'Add'} {name} {'from' if fav else 'to'} Favorites"))
        out.append(("This channel", "record", "Record the show on now"))
        if ch.get("alts"):
            n = int(ch["alts"])
            out.append(("This channel", "feeds", f"Switch feed ({n} backup{'' if n == 1 else 's'})"))
        out.append(("This channel", "last", "Last channel"))
    out += [("Settings", "settings", "Add-on settings (server address, device name)"),
            ("Settings", "keys", "Remote buttons and shortcuts")]
    if playing:
        out.append(("", "stop", "Stop watching"))
    out.append(("", "exit", "Close TunerBox"))
    return out


KEYS_HELP = [
    ("While watching", ""),
    ("Up / Down, Page Up / Down, Channel + / \u2013", "Change channel"),
    ("0\u20139", "Tune a channel"),
    ("OK", "Channel banner; OK again opens the guide"),
    ("Info (I)", "Channel banner"),
    ("Left, L", "Last channel"),
    ("Right, G", "TV Guide"),
    ("Menu, C (context menu)", "Main Menu: favorites, record, settings"),
    ("* or A", "Favorite: add / remove"),
    ("Back", "Home (the channel keeps playing)"),
    ("Anywhere", ""),
    ("H", "Home"), ("G", "Guide"), ("O", "On Demand"), ("T", "Sports & Events"), ("D", "Recordings"),
    ("/", "Search"), ("M", "Menu"),
    ("In the guide", ""),
    ("OK", "Watch, or record a later show"), ("Menu, C", "Options: favorite, record, genre filter"),
    ("V", "Favorites / all channels"), ("* or A", "Favorite: add / remove"), ("Page Up / Down", "Page"),
    ("On Demand", ""),
    ("OK", "Play, or open a TV show"), ("Menu, C", "Options"), ("* or A", "My List: add / remove"),
    ("Playing a movie, show or recording", ""),
    ("OK", "Pause / play"), ("Left / Right", "Back 10 s / ahead 30 s (hold: faster)"),
    ("Channel + / \u2013", "Back / ahead 5 minutes"), ("Menu, C", "Audio, subtitles, stop"), ("Back", "Stop"),
]


# ======================================================================= when live TV goes wrong
# As TunerBox's own TV screen: a feed that dropped mid-show is reconnected a few times, one that won't start
# goes on to the channel's backup feeds, and when none plays, the screen says why.
RETRIES = 3             # reconnects of a feed that dropped mid-show, before its backups are tried
FAILED_RETRIES = 1      # and of one that never started (Kodi can look idle while it's still opening one)
NO_PICTURE_WAIT = 4     # seconds of sound with no picture before the channel is asked for as H.264
STOP_CHECK = 5          # seconds between asking, while live TV plays, whether Setup stopped it
STOPPED_LIVE = "Someone stopped this in Setup › Tuners. Pick a channel to watch again."


def recover(event, alt, alts, retries):
    """A channel stopped. event: "failed" (never started) or "dropped" (was playing); alt: the feed playing
    (0 = main); alts: how many backups it has; retries: tries of this feed so far.
    -> ("retry", alt) reconnect the same feed, ("alt", alt + 1) its next backup, or ("nosignal", alt)."""
    if retries < (RETRIES if event == "dropped" else FAILED_RETRIES):
        return ("retry", alt)
    if alt < alts:
        return ("alt", alt + 1)
    return ("nosignal", alt)


def busy_text(full):
    """/api/busy's "full" -> (heading, line) when every connection a playlist allows is in use, else None."""
    if not full:
        return None
    f = full[0]
    n = f.get("limit") or 0
    using = [u for x in full for u in x.get("using") or []]
    what = [f"recording {u.get('title')}" if any(v.get("kind") == "dvr" for v in u.get("viewers") or [])
            else u.get("title") or "" for u in using]
    lim = f"{f.get('source') or 'The playlist'} allows {n} connection{'' if n == 1 else 's'} at a time"
    return ("All connections in use", f"{lim}: {', '.join(w for w in what if w) or 'in use'}.")


def feed_rows(feeds, watching):
    """/api/channels/{n}/feeds -> rows for the Switch feed panel."""
    rows = []
    for f in feeds:
        alt = num(f.get("alt"))
        tags = [f.get("source") or "", "Watching" if alt == watching else "",
                "Failed last scan" if f.get("status") == "dead" else ""]
        rows.append({"label": f.get("name") or f"Feed {alt + 1}", "badge": "MAIN" if alt == 0 else f"BACKUP {alt}",
                     "right": " · ".join(t for t in tags if t), "alt": alt})
    return rows


def rec_mark(p, now):
    """A guide cell's DVR mark: "● REC" recording now, "●" set to record, "●●" a series rule's title."""
    rec = p.get("rec") or ""
    if rec and now < p["stop"] and (rec == "recording" or p["start"] <= now):
        return "● REC"
    if rec:
        return "●"
    return "●●" if p.get("series") else ""


# ======================================================================= On Demand skipping
class SkipRun:
    """Left/Right as on TunerBox's TV: presses close together make one jump, and holding the button makes the
    steps bigger: the press's own step, then 60 s after 1.5 s held, 180 s after 4 s, 600 s after 8 s."""
    REPEAT = 0.12       # key repeats faster than this are left out
    GAP = 0.6           # a pause this long: the jump is made, and the next press starts afresh

    def __init__(self):
        self.dir, self.start, self.last = 0, 0.0, 0.0

    def step(self, delta, t):
        """-> seconds to move for this press (0: a repeat to leave out)."""
        d = 1 if delta > 0 else -1
        if d != self.dir or t - self.last > self.GAP:
            self.dir, self.start, self.last = d, t, 0.0
        if t - self.last < self.REPEAT:
            return 0
        self.last = t
        held = t - self.start
        big = abs(delta) if held < 1.5 else 60 if held < 4 else 180 if held < 8 else 600
        return d * max(abs(delta), big)


def skip_target(pos, delta, duration):
    """Where a skip lands: not before the start, nor within 10 s of the end."""
    to = max(0.0, pos + delta)
    return min(to, max(0.0, duration - 10)) if duration else to


def srt(cues, offset=0.0):
    """/api/vod/subs cues [[start, end, text]] -> SRT for Kodi, for a stream that starts `offset` seconds in."""
    def stamp(t):
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    out, n = [], 0
    for start, end, text in cues:
        start, end = start - offset, end - offset
        if end <= 0 or not text:
            continue
        n += 1
        out.append(f"{n}\n{stamp(max(0.0, start))} --> {stamp(end)}\n{text}\n")
    return "\n".join(out)
