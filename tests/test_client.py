import pytest
from fakeserver import Server

from resources.lib.tunerbox.client import ApiError, Client, normalize


@pytest.fixture
def srv():
    s = Server()
    yield s
    s.close()


def test_an_address_as_typed_becomes_a_base_url():
    assert normalize("192.168.1.20") == "http://192.168.1.20:8642"
    assert normalize(" 192.168.1.20:8646/ ") == "http://192.168.1.20:8646"
    assert normalize("tunerbox.local") == "http://tunerbox.local:8642"
    assert normalize("https://tv.example.com") == "https://tv.example.com"          # a proxy: kept as typed
    assert normalize("http://box/tunerbox") == "http://box/tunerbox"
    assert normalize("") == ""


def test_channels_come_from_channels_json(srv):
    chans = Client(srv.base).channels()
    assert chans[0] == {"number": "5", "name": "WXMI", "logo": "http://logo/5.png", "group": "Local Lineup",
                        "url": "http://x/api/stream/5", "alts": 1}
    assert [c["number"] for c in chans] == ["5", "9", "20001", "20002"]


def test_streams_name_this_device_for_setup_tuners(srv):
    c = Client(srv.base, "kodi-abc", "Kodi (Den)")
    assert c.stream_url(5) == srv.base + "/api/stream/5?client=kodi-abc&name=Kodi+%28Den%29"
    assert c.vod_stream_url("L3:m1", 1800) == srv.base + "/api/vod/stream/L3:m1?ss=1800.0&client=kodi-abc&name=Kodi+%28Den%29"
    assert "ss=" not in c.vod_stream_url("L3:m1")
    assert c.recording_url(4) == srv.base + "/api/recordings/4/file"


def test_the_server_is_checked_and_its_errors_shown(srv):
    assert Client(srv.base).check() == "TunerBox - Test"
    with pytest.raises(ApiError, match="Not Found"):
        Client(srv.base).get("/api/nothing")
    srv.answers[("POST", "/api/recordings")] = (400, {"detail": "No guide data for that program"})
    with pytest.raises(ApiError, match="No guide data"):
        Client(srv.base).record(5, 1, series=True)
    with pytest.raises(ApiError, match="Can't reach TunerBox"):
        Client("http://127.0.0.1:9", timeout=2).check()
    with pytest.raises(ApiError, match="Enter your TunerBox address"):
        Client("").channels()


def test_what_is_sent(srv):
    c = Client(srv.base, cookie="tb_device=xyz")
    c.record(5, 123, series=True)
    c.vod_progress("L3:m1", 61.5, 5720)
    c.delete_recording(4)
    c.set_favorite("9", False)
    sent = [(m, p, q, b, ck) for m, p, q, b, ck in srv.log]
    assert ("POST", "/api/recordings", {}, {"number": 5, "start": 123, "series": True}, "tb_device=xyz") in sent
    assert ("POST", "/api/vod/progress", {}, {"id": "L3:m1", "position": 61.5, "duration": 5720.0}, "tb_device=xyz") in sent
    assert ("DELETE", "/api/recordings/4", {"delete": "1"}, None, "tb_device=xyz") in sent
    assert ("POST", "/api/favorites", {}, {"number": 9, "on": False}, "tb_device=xyz") in sent
