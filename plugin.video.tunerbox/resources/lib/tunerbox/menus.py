"""The add-on's pages as plain data: each builder takes what the server sent and returns items

    {"label", "query" (a page or action of this add-on), "folder", "playable", "art", "info", "context", "resume"}

which router.py turns into Kodi list items. Kept free of Kodi imports so tests/test_menus.py can check them."""
import time

EXTRA_FROM = 20000      # playlist channels that aren't on the lineup are numbered from here (TunerBox setting)


def item(label, query, folder=True, playable=False, art=None, info=None, context=None, resume=None):
    return {"label": label, "query": query, "folder": folder, "playable": playable, "art": art or {},
            "info": info or {}, "context": context or [], "resume": resume}


def root():
    # actions are folders too: Kodi would otherwise try to play them (router.ACTIONS answers "nothing to show")
    return [
        item("Live TV", {"a": "live"}, art={"icon": "DefaultTVShows.png"}),
        item("Set up Kodi's TV guide", {"a": "pvr_setup"},
             info={"plot": "Adds your TunerBox channels and guide to Kodi's own TV section (with PVR IPTV Simple "
                           "Client): the guide grid, channel numbers and catch-up."},
             art={"icon": "DefaultAddonPVRClient.png"}),
        item("On Demand", {"a": "vod"}, art={"icon": "DefaultMovies.png"}),
        item("Recordings", {"a": "recordings"}, art={"icon": "DefaultFolder.png"}),
        item("Sports", {"a": "sports"}, art={"icon": "DefaultAddonGame.png"}),
        item("Settings", {"a": "settings"}, art={"icon": "DefaultAddonProgram.png"}),
    ]


# ------------------------------------------------------------------ live TV
def live_groups(channels, favorites, extras=True):
    """Favorites first, then the lineup's groups in guide order; the extra playlist channels (20000+) last."""
    out = []
    if favorites:
        out.append(item(f"Favorites ({len(favorites)})", {"a": "channels", "group": "*fav"}))
    seen, extra = [], 0
    for c in channels:
        if _num(c["number"]) >= EXTRA_FROM:
            extra += 1
        elif c["group"] not in seen:
            seen.append(c["group"])
    counts = {g: sum(1 for c in channels if c["group"] == g and _num(c["number"]) < EXTRA_FROM) for g in seen}
    out += [item(f"{g or 'Channels'} ({counts[g]})", {"a": "channels", "group": g}) for g in seen]
    if extras and extra:
        out.append(item(f"More channels ({extra})", {"a": "extra_groups"}))
    return out


def extra_groups(channels):
    """The 20000+ channels by their playlist group."""
    groups = {}
    for c in channels:
        if _num(c["number"]) >= EXTRA_FROM:
            groups.setdefault(c["group"] or "Other", 0)
            groups[c["group"] or "Other"] += 1
    return [item(f"{g} ({n})", {"a": "channels", "group": g, "extra": "1"}) for g, n in sorted(groups.items())]


def pick_channels(channels, group, favorites=(), extra=False):
    if group == "*fav":
        fav = set(favorites)
        return [c for c in channels if c["number"] in fav]
    return [c for c in channels if (c["group"] or ("Other" if extra else "")) == group
            and (_num(c["number"]) >= EXTRA_FROM) == bool(extra)]


def channel_items(channels, guide, favorites=(), now=None):
    """One playable item per channel: "5  WXMI · Show on now", the show's details and picture."""
    now = now or time.time()
    fav = set(favorites)
    out = []
    for c in channels:
        on = _on_now(guide.get(c["number"]) or [], now)
        label = f"{c['number']}  {c['name']}" + (f"  ·  {on['title']}" if on else "")
        info = {"title": label, "mediatype": "video"}
        if on:
            sub = " - ".join(x for x in (on.get("episode"), on.get("subtitle")) if x)
            plot = "\n".join(x for x in (f"{_clock(on['start'])}-{_clock(on['stop'])}  {on['title']}", sub,
                                            on.get("descr") or "") if x)
            info.update(plot=plot, tagline=sub)
            if on.get("is_live"):
                info["title"] = label + "  [LIVE]"
        starred = c["number"] in fav
        ctx = [("Remove from Favorites" if starred else "Add to Favorites",
                {"a": "fav", "n": c["number"], "on": "0" if starred else "1"})]
        if on:
            ctx += [("Record this show", {"a": "record", "n": c["number"], "start": str(on["start"])}),
                    ("Record the series", {"a": "record", "n": c["number"], "start": str(on["start"]), "series": "1"})]
        art = {"icon": c["logo"], "thumb": (on or {}).get("image") or c["logo"]}
        out.append(item(info["title"], {"a": "play_live", "n": c["number"]}, folder=False, playable=True,
                        art=art, info=info, context=ctx))
    return out


def _on_now(listings, now):
    for p in listings:
        if p["start"] <= now < p["stop"]:
            return p
    return None


# ------------------------------------------------------------------ On Demand
def vod_root():
    return [
        item("Continue Watching", {"a": "vod_list", "kind": "movie", "tab": "continue"}),
        item("My List", {"a": "vod_list", "kind": "movie", "tab": "list"}),
        item("Movies", {"a": "vod_cats", "kind": "movie"}),
        item("TV Shows", {"a": "vod_cats", "kind": "series"}),
        item("Search", {"a": "vod_search"}),
    ]


def vod_categories(kind, cats):
    out = [item(f"All ({cats.get('total', 0)})", {"a": "vod_list", "kind": kind})]
    out += [item(f"{c['name']} ({c.get('count', 0)})", {"a": "vod_list", "kind": kind, "cat": c["name"]})
            for c in cats.get("cats") or []]
    return out


def title_items(titles, page=None):
    """Movies play, series open their seasons. `page` = {"next": query} adds a "Next page" item."""
    out = []
    for t in titles:
        info = {"title": t.get("name") or "", "year": _int(t.get("year")), "rating": _float(t.get("rating")),
                "mediatype": "movie" if t.get("kind") == "movie" else "tvshow"}
        art = {"poster": t.get("poster") or "", "thumb": t.get("poster") or ""}
        listed = t.get("in_list")
        ctx = [("Remove from My List" if listed else "Add to My List",
                {"a": "mylist", "id": t["id"], "on": "0" if listed else "1"})]
        label = info["title"] + (f" ({t['year']})" if t.get("year") else "")
        if t.get("kind") == "movie":
            out.append(item(label, {"a": "play_vod", "id": t["id"]}, folder=False, playable=True, art=art,
                            info=info, context=ctx))
        else:
            out.append(item(label, {"a": "vod_title", "id": t["id"]}, art=art, info=info, context=ctx))
    if page and page.get("next"):
        out.append(item("Next page", page["next"]))
    return out


def next_page(query, total, offset, limit):
    if offset + limit >= total:
        return None
    return {"next": dict(query, offset=str(offset + limit))}


def season_items(title):
    seasons = title.get("seasons") or []
    if len(seasons) == 1:            # one season: straight to its episodes
        return episode_items(title, seasons[0]["season"])
    art = {"poster": title.get("poster") or "", "thumb": title.get("poster") or ""}
    return [item(f"Season {s['season']}  ({s.get('watched', 0)}/{s.get('count', 0)} watched)",
                 {"a": "vod_season", "id": title["id"], "season": str(s["season"])}, art=art,
                 info={"title": f"Season {s['season']}", "plot": title.get("plot") or "", "mediatype": "season"})
            for s in seasons]


def episode_items(title, season):
    art = {"poster": title.get("poster") or "", "thumb": title.get("poster") or ""}
    out = []
    for e in title.get("episodes") or []:
        if int(e.get("season") or 0) != int(season):
            continue
        name = e.get("name") or f"Episode {e.get('episode')}"
        info = {"title": f"{e.get('episode')}. {name}", "plot": e.get("plot") or "", "season": _int(e.get("season")),
                "episode": _int(e.get("episode")), "tvshowtitle": title.get("name") or "",
                "aired": e.get("aired") or "", "duration": _int(e.get("duration")), "mediatype": "episode",
                "playcount": 1 if e.get("watched") else 0}
        resume = (e["position"], e["duration"]) if e.get("position") and e.get("duration") else None
        out.append(item(info["title"], {"a": "play_vod", "id": e["id"]}, folder=False, playable=True, art=art,
                        info=info, resume=resume))
    return out


# ------------------------------------------------------------------ recordings
def recording_items(recs):
    """Finished recordings to play (newest first), then what's recording or scheduled, as information."""
    done = [r for r in recs if r.get("status") in ("done", "cancelled") and r.get("file")]
    out = []
    for r in done:
        sub = r.get("subtitle") or ""
        label = r["title"] + (f": {sub}" if sub else "")
        when = time.strftime("%a %b %d, %I:%M %p", time.localtime(r["start"]))
        plot = f"{when} on {r.get('number')} {r.get('channel_name') or ''}".strip()
        if r.get("ads_removed"):
            plot += "\nCommercials removed"
        info = {"title": label, "plot": plot, "duration": _int(r.get("duration")), "mediatype": "video",
                "playcount": 1 if r.get("watched") else 0}
        resume = (r["position"], r["duration"]) if r.get("position") and r.get("duration") else None
        out.append(item(label, {"a": "play_rec", "id": str(r["id"])}, folder=False, playable=True,
                        art={"thumb": "", "icon": "DefaultVideo.png"}, info=info, resume=resume,
                        context=[("Delete recording", {"a": "rec_delete", "id": str(r["id"])})]))
    for r in recs:
        if r.get("status") in ("recording", "scheduled"):
            when = time.strftime("%a %b %d, %I:%M %p", time.localtime(r["start"]))
            tag = "[REC] " if r["status"] == "recording" else ""
            note = f"\n{r['conflict']}" if r.get("conflict") else ""
            out.append(item(f"{tag}{r['title']}  ·  {when}", {"a": "noop"},
                            info={"title": r["title"], "plot": f"{r['status'].title()} on {r.get('number')}{note}"}))
    return out


# ------------------------------------------------------------------ sports
def sports_items(d, now=None):
    """Games on now (play their channel), then coming up (to record)."""
    out = []
    for g in d.get("on_now") or []:
        ch = g.get("ch") or {}
        label = f"{g.get('subtitle') or g.get('title')}  ·  {ch.get('number')} {ch.get('name') or ''}"
        info = {"title": label, "plot": "\n".join(x for x in (g.get("title"), g.get("descr")) if x), "mediatype": "video"}
        out.append(item(label, {"a": "play_live", "n": str(ch.get("number"))}, folder=False, playable=True,
                        art={"thumb": g.get("image") or "", "icon": ch.get("logo") or ""}, info=info))
    return out


# ------------------------------------------------------------------ helpers
def _num(n):
    try:
        return int(float(n))
    except (TypeError, ValueError):
        return 0


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _clock(t):
    return time.strftime("%I:%M %p", time.localtime(t)).lstrip("0")
