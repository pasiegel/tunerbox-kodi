"""A tiny stand-in TunerBox: canned answers shaped like the real server's (checked against v1.10.2), and a log of
every request so tests can see what the add-on asked for."""
import json
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NOW = int(time.time()) // 1800 * 1800

CHANNELS = {"channels": [
    ["5", "WXMI", "http://logo/5.png", "Local Lineup", "http://x/api/stream/5", "ch5", "WXMI", 1],
    ["9", "ESPN", "http://logo/9.png", "Local Lineup", "http://x/api/stream/9", "ch9", "ESPN", 0],
    ["20001", "Pluto Movies", "", "Movies", "http://x/api/stream/20001", "", "Pluto", 0],
    ["20002", "Pluto News", "", "News", "http://x/api/stream/20002", "", "Pluto", 0],
]}
GUIDE = {"5": [{"start": NOW, "stop": NOW + 1800, "title": "Name That Tune", "subtitle": "Holiday Jams",
                "descr": "Music lovers get scrappy.", "episode": "S06E11", "image": "http://img/ntt.jpg", "is_live": 0}],
         "9": [{"start": NOW, "stop": NOW + 10800, "title": "NFL Football", "subtitle": "Cowboys at Seahawks",
                "descr": "", "episode": "", "image": "", "is_live": 1}]}
MOVIE = {"id": "L3:m1", "kind": "movie", "name": "11 Harrowhouse", "year": "1974", "rating": "5.8",
         "poster": "http://img/p.jpg", "in_list": False}
SERIES = {"id": "L2:s1", "kind": "series", "name": "12 Monkeys", "year": "2015", "poster": "http://img/m.jpg",
          "plot": "Time travel.", "seasons": [{"season": 1, "count": 2, "watched": 1}, {"season": 2, "count": 1, "watched": 0}],
          "episodes": [{"id": "L2:e1", "season": 1, "episode": 1, "name": "Splinter", "duration": 2806, "position": 0, "watched": True},
                       {"id": "L2:e2", "season": 1, "episode": 2, "name": "Mentally Divergent", "duration": 2700, "position": 600, "watched": False},
                       {"id": "L2:e3", "season": 2, "episode": 1, "name": "Year of the Monkey", "duration": 2600, "position": 0, "watched": False}]}
RECS = [{"id": 4, "status": "done", "number": 8, "channel_name": "WOOD", "title": "Chicago Fire", "subtitle": "The Wrong Guy",
         "start": NOW - 86400, "file": "/rec/cf.mp4", "duration": 2737, "position": 1200, "watched": 0, "ads_removed": 1},
        {"id": 5, "status": "scheduled", "number": 9, "title": "Game Night", "start": NOW + 3600, "file": "", "conflict": ""},
        {"id": 6, "status": "failed", "number": 9, "title": "Broken", "start": NOW - 7200, "file": ""}]


class Server:
    def __init__(self):
        self.log, self.answers = [], {}
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self, method):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode()) if n else None
                u = urllib.parse.urlsplit(self.path)
                q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
                outer.log.append((method, u.path, q, body, self.headers.get("Cookie")))
                status, data = outer.route(method, u.path, q, body)
                raw = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                self._reply("GET")

            def do_POST(self):
                self._reply("POST")

            def do_DELETE(self):
                self._reply("DELETE")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def route(self, method, path, q, body):
        if (method, path) in self.answers:
            return self.answers[(method, path)]
        table = {
            "/discover.json": {"FriendlyName": "TunerBox - Test", "BaseURL": self.base},
            "/channels.json": CHANNELS,
            "/api/favorites": [9],
            "/api/guide": {k: v for k, v in GUIDE.items() if not q.get("numbers") or k in q["numbers"].split(",")},
            "/api/vod/categories": {"total": 278, "cats": [{"name": "35mm", "count": 278}]},
            "/api/vod/titles": {"total": 1, "items": [MOVIE] if q.get("kind") == "movie" else [SERIES]},
            "/api/vod/search": [MOVIE, SERIES],
            "/api/vod/title/L2:s1": SERIES,
            "/api/vod/play/L3:m1": {"id": "L3:m1", "title": "11 Harrowhouse", "duration": 5720, "position": 1800},
            "/api/recordings": RECS,
            "/api/sports": {"on_now": [{"title": "College Basketball", "subtitle": "Indiana at Iowa", "image": "http://img/b.jpg",
                                         "ch": {"number": 223, "name": "FS1 HD", "logo": "http://logo/fs1.png"}}]},
        }
        if method == "GET" and path in table:
            return 200, table[path]
        if method in ("POST", "DELETE"):
            return 200, {"ok": True}
        return 404, {"detail": "Not Found"}

    def close(self):
        self.httpd.shutdown()
