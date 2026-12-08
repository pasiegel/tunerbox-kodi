"""Kodi's own TV section (guide grid, channel numbers, catch-up) from TunerBox, through PVR IPTV Simple Client.

Kodi 20+ keeps each IPTV Simple "instance" in addon_data/pvr.iptvsimple/instance-settings-N.xml. Ours is the one
named TunerBox (or pointing at this server's playlist): rewritten with this server's /playlist.m3u and /epg.xml,
with IPTV Simple turned off while it's written so Kodi doesn't write its old copy back over it."""
import os
import re
from xml.sax.saxutils import escape

ADDON = "pvr.iptvsimple"
NAME = "TunerBox"
# Kodi numbers channels 1, 2, 3... unless told to use the PVR's own (TunerBox's tvg-chno)
KODI_SETTINGS = ("pvrmanager.usebackendchannelnumbers",)


def settings(playlist_url, epg_url, name=NAME):
    """IPTV Simple's settings for TunerBox. The playlist has tvg-chno numbers, logos and catch-up attributes."""
    return {
        "kodi_addon_instance_name": name,
        "kodi_addon_instance_enabled": "true",
        "m3uPathType": "1",                 # remote
        "m3uUrl": playlist_url,
        "m3uCache": "true",
        "m3uRefreshMode": "1",              # every m3uRefreshIntervalMins
        "m3uRefreshIntervalMins": "60",
        "numberByOrder": "false",           # TunerBox's numbers (tvg-chno), not the playlist's order
        "epgPathType": "1",
        "epgUrl": epg_url,
        "epgCache": "true",
        "logoPathType": "1",
        "logoFromEpg": "1",                 # the playlist's logos, else the guide's
        "catchupEnabled": "true",
    }


def to_xml(values):
    rows = "".join(f'    <setting id="{k}">{escape(str(v))}</setting>\n' for k, v in values.items())
    return f'<settings version="2">\n{rows}</settings>\n'


def read_xml(text):
    return {m.group(1): _unescape(m.group(2)) for m in
            re.finditer(r'<setting id="([^"]+)"(?:\s+default="true")?\s*>(.*?)</setting>', text, re.S)}


def pick_file(folder, playlist_url, name=NAME):
    """The instance file to write: ours if there is one (by name, or this playlist), else the next free number."""
    taken = []
    if os.path.isdir(folder):
        for f in sorted(os.listdir(folder)):
            m = re.fullmatch(r"instance-settings-(\d+)\.xml", f)
            if not m:
                continue
            taken.append(int(m.group(1)))
            try:
                with open(os.path.join(folder, f), encoding="utf-8") as fh:
                    vals = read_xml(fh.read())
            except OSError:
                continue
            if vals.get("kodi_addon_instance_name") == name or vals.get("m3uUrl") == playlist_url:
                return os.path.join(folder, f), True
    n = 1
    while n in taken:
        n += 1
    return os.path.join(folder, f"instance-settings-{n}.xml"), False


def write(folder, playlist_url, epg_url):
    """-> (path, replaced an existing one)"""
    os.makedirs(folder, exist_ok=True)
    path, existed = pick_file(folder, playlist_url)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(to_xml(settings(playlist_url, epg_url)))
    return path, existed


def _unescape(s):
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&amp;", "&")
