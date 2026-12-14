"""script.tunerbox.tv's client behind a proxy that asks for a login (nginx auth_basic in front of TunerBox, for
watching from outside): the add-on's own requests carry it, and the streams it gives Kodi have it in the address."""
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tbtv.client import Client, LoginError, bare

USER, PASSWORD = "paul", "p@ss:w/rd 1"


@pytest.fixture()
def proxy():
    """A server that answers like TunerBox only with the right basic-auth login, as nginx's auth_basic does."""
    want = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Authorization") != want:
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="TunerBox"')
                self.end_headers()
                self.wfile.write(b"<html>401 Authorization Required</html>")
                return
            body = json.dumps({"BaseURL": "x", "FriendlyName": "TunerBox - Test"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_the_login_is_sent_with_the_add_ons_own_requests(proxy):
    assert Client(proxy, user=USER, password=PASSWORD).check() == "TunerBox - Test"


def test_no_login_or_a_wrong_one_says_so(proxy):
    with pytest.raises(LoginError, match="asks for a username and password"):
        Client(proxy).check()
    with pytest.raises(LoginError, match="wasn't accepted"):
        Client(proxy, user=USER, password="nope").check()


def test_streams_for_kodi_have_the_login_in_the_address_encoded():
    c = Client("https://tv.example.com", "kodi-1", user=USER, password=PASSWORD)
    url = c.stream_url(5)
    play = c.play(url, seekable=0)
    assert play.startswith("https://paul:p%40ss%3Aw%2Frd%201@tv.example.com/api/stream/5?")
    assert play.endswith("|seekable=0&auth=basic")
    assert bare(play) == url


def test_without_a_login_addresses_are_left_as_they_were():
    c = Client("192.168.1.20:8642", "kodi-1")
    url = c.stream_url(5)
    assert c.play(url) == url
    assert c.play(url, seekable=0) == url + "|seekable=0"
    assert bare(url + "|seekable=0") == url


def test_only_this_servers_addresses_get_the_login():
    c = Client("https://tv.example.com", user=USER, password=PASSWORD)
    assert c.play("https://elsewhere.example/x.ts") == "https://elsewhere.example/x.ts"
