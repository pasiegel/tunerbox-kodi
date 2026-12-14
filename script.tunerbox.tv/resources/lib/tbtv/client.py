"""Talks to a TunerBox server: the same /api/... calls the TV page and the Roku app make. No Kodi imports here.
A copy of plugin.video.tunerbox's client.py, plus what the screens need (Home, the banner, search).
Python 3.8, as Kodi 19-21 embeds."""
import base64
import json
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 15


class ApiError(Exception):
    """Something to show the user: the server's own message when it sent one."""


class LoginError(ApiError):
    """The address asks for a username and password (a proxy in front of TunerBox) and didn't take them."""


def normalize(address):
    """What someone types in the settings -> a base URL. "192.168.1.5" and "192.168.1.5:8642/" both become
    "http://192.168.1.5:8642"; a full address is kept as typed (https, another port, a reverse proxy path)."""
    a = (address or "").strip().rstrip("/")
    if not a:
        return ""
    if "://" not in a:
        a = "http://" + a
    parts = urllib.parse.urlsplit(a)
    if parts.port is None and not parts.path and parts.scheme == "http":
        a = a + ":8642"
    return a


class Client:
    def __init__(self, base, client_id="", name="Kodi", cookie="", timeout=TIMEOUT, user="", password=""):
        self.base = normalize(base)
        self.client_id = client_id
        self.name = name or "Kodi"
        self.cookie = cookie             # the pairing cookie, when Setup asks for paired devices
        self.timeout = timeout
        # a login for a proxy in front of TunerBox (nginx's auth_basic, when it's reached from outside):
        # TunerBox itself never asks for one
        self.user, self.password = user or "", password or ""

    # ------------------------------------------------------------------ plumbing
    def url(self, path, **params):
        q = {k: v for k, v in params.items() if v is not None and v != ""}
        return self.base + path + ("?" + urllib.parse.urlencode(q) if q else "")

    def play(self, url, **options):
        """An address of this server for Kodi itself to open (a stream): with the login in it when there is one,
        which Kodi sends as basic auth and leaves out when it logs the address. options: Kodi's own
        (seekable=0), after a "|"."""
        if self.user and url.startswith(self.base):
            scheme, _, rest = url.partition("://")
            q = lambda v: urllib.parse.quote(v, safe="")
            url = f"{scheme}://{q(self.user)}:{q(self.password)}@{rest}"
            options = dict(options, auth="basic")       # send it at once, not after a refusal
        if options:
            url += "|" + "&".join(f"{k}={urllib.parse.quote(str(v), safe='')}" for k, v in options.items())
        return url

    def _send(self, method, path, params=None, body=None):
        if not self.base:
            raise ApiError("Enter your TunerBox address in the add-on's settings")
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url(path, **(params or {})), data=data, method=method)
        req.add_header("Accept", "application/json")
        req.add_header("User-Agent", "TunerBox-Kodi")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.cookie:
            req.add_header("Cookie", self.cookie)
        if self.user:
            token = base64.b64encode(f"{self.user}:{self.password}".encode("utf-8")).decode("ascii")
            req.add_header("Authorization", "Basic " + token)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read()
                return json.loads(raw.decode("utf-8")) if raw else None
        except urllib.error.HTTPError as e:
            if e.code in (401, 407):
                raise LoginError("The username or password for this address wasn't accepted" if self.user else
                                 "This address asks for a username and password") from None
            raise ApiError(_detail(e)) from None
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise ApiError(f"Can't reach TunerBox at {self.base} ({reason})") from None
        except ValueError:
            raise ApiError(f"{self.base} didn't answer like a TunerBox server") from None

    def get(self, path, **params):
        return self._send("GET", path, params)

    def post(self, path, body=None, **params):
        return self._send("POST", path, params, body if body is not None else {})

    def delete(self, path, **params):
        return self._send("DELETE", path, params)

    # ------------------------------------------------------------------ the server
    def check(self):
        """-> the server's name (Setup's "TunerBox - ..."), or ApiError. Uses its HDHomeRun discover.json, which
        every TunerBox version has."""
        d = self.get("/discover.json")
        if not isinstance(d, dict) or "BaseURL" not in d:
            raise ApiError(f"{self.base} didn't answer like a TunerBox server")
        return d.get("FriendlyName") or "TunerBox"

    def me(self):
        return self.get("/api/me")

    # ------------------------------------------------------------------ the screens
    def home(self, recent=()):
        """Home's rows (TunerBox 1.9+); `recent` = this device's recent channels, newest first."""
        return self.get("/api/home", recent=",".join(str(n) for n in recent)) or {}

    def now(self, number):
        """{channel, now, next} for the channel banner."""
        return self.get(f"/api/now/{number}") or {}

    def search(self, q):
        """{channels, programs, feeds, vod}: what the TV page's Search shows."""
        return self.get("/api/search", q=q) or {}

    # ------------------------------------------------------------------ live TV
    def channels(self):
        """[{number, name, logo, group, url, alts}] in the guide's order."""
        d = self.get("/channels.json") or {}
        out = []
        for row in d.get("channels") or []:
            # [number, name, logo, group, url, tvg-id, short name, backups]
            row = list(row) + [None] * 8
            out.append({"number": str(row[0]), "name": row[1] or "", "logo": row[2] or "", "group": row[3] or "",
                        "url": row[4] or "", "alts": int(row[7] or 0)})
        return out

    def guide(self, start, stop, numbers=()):
        """{"5": [listing, ...]} for [start, stop): title, subtitle, descr, episode, image, is_live ..."""
        nums = ",".join(str(n) for n in numbers)
        return self.get("/api/guide", start=int(start), stop=int(stop), numbers=nums) or {}

    def favorites(self):
        return [str(n) for n in self.get("/api/favorites") or []]

    def set_favorite(self, number, on):
        return self.post("/api/favorites", {"number": int(number), "on": bool(on)})

    def stream_url(self, number, alt=0, mode="", attempt=0):
        """A live channel as MPEG-TS, named for Setup › Tuners ("Kodi (Living room)"). alt: a backup feed
        (/api/channels/{n}/feeds); mode "h264": the picture converted, for a stream Kodi plays with no picture.
        attempt: reconnecting, so the address differs from the stream that dropped (the server ignores it)."""
        return self.url(f"/api/stream/{number}", alt=alt or None, mode=mode or None, client=self.client_id,
                        name=self.name, attempt=attempt or None)

    def feeds(self, number):
        """[{alt, name, source, status}]: the channel's feeds in the order they're tried, main first."""
        return self.get(f"/api/channels/{int(number)}/feeds") or []

    def stopped(self):
        """True when Setup › Tuners › Stop ended this screen's stream (so don't reconnect)."""
        return bool((self.get("/api/stopped", client=self.client_id) or {}).get("stopped"))

    def busy(self, number):
        """After a channel wouldn't start: what is using every connection its playlists allow ([] if not that)."""
        return (self.get("/api/busy", number=int(number), client=self.client_id) or {}).get("full") or []

    def stop(self):
        """This screen has stopped watching: the server lets go of its streams now, not when they time out."""
        return self.post("/api/stop", {"client": self.client_id})

    def playlist_url(self):
        """names=plain: no number in front of the name, as Kodi shows the number itself (TunerBox 1.10.3+;
        an older server ignores it and the names keep their number)."""
        return self.base + "/playlist.m3u?names=plain"

    def epg_url(self):
        return self.base + "/epg.xml"

    # ------------------------------------------------------------------ On Demand
    def vod_categories(self, kind):
        return self.get("/api/vod/categories", kind=kind) or {}

    def vod_titles(self, kind="movie", cat=None, tab="", offset=0, limit=120):
        return self.get("/api/vod/titles", kind=kind, cat=cat, tab=tab, offset=offset, limit=limit) or {}

    def vod_search(self, q, limit=60):
        d = self.get("/api/vod/search", q=q, limit=limit)
        return d.get("items", d) if isinstance(d, dict) else (d or [])

    def vod_title(self, title_id):
        return self.get("/api/vod/title/" + urllib.parse.quote(title_id, safe=":"))

    def vod_play(self, item_id):
        return self.get("/api/vod/play/" + urllib.parse.quote(item_id, safe=":"))

    def vod_stream_url(self, item_id, start=0.0, audio=0):
        """audio: the track number from vod_tracks (0, the first, is what plays anyway)."""
        return self.url("/api/vod/stream/" + urllib.parse.quote(item_id, safe=":"),
                        ss=f"{start:.1f}" if start else None, a=audio or None, client=self.client_id, name=self.name)

    def vod_tracks(self, item_id):
        """{audio: [{n, label, default}], subs: [{id, label, lang, forced, default, picture}], library}:
        only titles in your own libraries have any."""
        return self.get("/api/vod/tracks/" + urllib.parse.quote(item_id, safe=":")) or {}

    def vod_subs(self, item_id, sub_id):
        """[[start, end, text]]. The first time, the server reads the file for them: a minute for a long film."""
        slow = Client(self.base, self.client_id, self.name, self.cookie, timeout=150, user=self.user,
                      password=self.password)
        return (slow.get("/api/vod/subs/" + urllib.parse.quote(item_id, safe=":") + "/" + urllib.parse.quote(sub_id))
                or {}).get("cues") or []

    def vod_progress(self, item_id, position, duration):
        return self.post("/api/vod/progress", {"id": item_id, "position": float(position), "duration": float(duration)})

    def vod_set_listed(self, item_id, on):
        return self.post("/api/vod/list", {"id": item_id, "on": bool(on)})

    # ------------------------------------------------------------------ recordings
    def recordings(self):
        return self.get("/api/recordings") or []

    def recording_url(self, rid):
        """The recording's file itself: seekable, so Kodi's own resume and skip work."""
        return self.base + f"/api/recordings/{int(rid)}/file"

    def recording_progress(self, rid, position, duration):
        return self.post(f"/api/recordings/{int(rid)}/progress", {"position": float(position), "duration": float(duration)})

    def delete_recording(self, rid):
        return self.delete(f"/api/recordings/{int(rid)}", delete=1)

    def record(self, number, start, series=False):
        return self.post("/api/recordings", {"number": int(number), "start": int(start), "series": bool(series)})

    # ------------------------------------------------------------------ sports
    def sports(self, tab="now"):
        return self.get("/api/sports", tab=tab) or {}


def bare(path):
    """A path Kodi is playing, as the add-on asked for it: without |options, or a login in the address."""
    path = (path or "").split("|", 1)[0]
    scheme, sep, rest = path.partition("://")
    host, slash, tail = rest.partition("/")
    return scheme + sep + host.rpartition("@")[2] + slash + tail if sep else path


def _detail(e):
    """A FastAPI error's {"detail": ...}, or the status."""
    try:
        d = json.loads(e.read().decode("utf-8"))
        msg = d.get("detail") if isinstance(d, dict) else None
        if isinstance(msg, str) and msg:
            return msg
    except Exception:  # noqa: BLE001
        pass
    if e.code == 401:
        return "TunerBox asks for this device to be paired first (Setup › Remote)"
    if e.code == 404:
        return "TunerBox doesn't have that (an older version, or it's gone)"
    return f"TunerBox answered {e.code}"
