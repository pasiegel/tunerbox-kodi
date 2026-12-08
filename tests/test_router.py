"""The add-on as Kodi runs it (plugin://...?a=...), with the stand-in xbmc modules and a fake TunerBox."""
import importlib

import pytest
import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs
from fakeserver import Server

BASE = "plugin://plugin.video.tunerbox/"


@pytest.fixture
def kodi(tmp_path):
    srv = Server()
    xbmcaddon.settings.update(server=srv.base, device_name="Den", extras="true", client_id="")
    for lst in (xbmcplugin.items, xbmcplugin.resolved, xbmcplugin.ended, xbmcgui.notes, xbmc.calls, xbmc.json_calls):
        lst.clear()
    xbmcgui.answers.update(yesno=True, input="", contextmenu=0)
    xbmc.has_addons.clear()
    xbmcvfs.profile = str(tmp_path) + "/"
    from resources.lib.tunerbox import router
    importlib.reload(router)
    yield srv, router
    srv.close()


def run(router, query=""):
    xbmcplugin.items.clear()
    router.run([BASE, "1", "?" + query if query else ""])
    return [(li.label, url, folder) for url, li, folder in xbmcplugin.items]


def test_the_main_menu(kodi):
    srv, router = kodi
    assert [label for label, _, _ in run(router)] == ["Live TV", "Set up Kodi's TV guide", "On Demand", "Recordings",
                                                      "Sports", "Settings"]


def test_live_tv_down_to_a_channel_playing(kodi):
    srv, router = kodi
    groups = run(router, "a=live")
    assert [g[0] for g in groups] == ["Favorites (1)", "Local Lineup (2)", "More channels (2)"]
    chans = run(router, "a=channels&group=Local+Lineup")
    assert chans[0][0].startswith("5  WXMI") and chans[0][2] is False
    asked = [q for m, p, q, b, c in srv.log if p == "/api/guide"][-1]
    assert asked["numbers"] == "5,9"
    run(router, "a=play_live&n=5")
    ok, li = xbmcplugin.resolved[-1]
    cid = xbmcaddon.settings["client_id"]
    assert ok and li.path == f"{srv.base}/api/stream/5?client={cid}&name=Kodi+%28Den%29" and li.mime == "video/mp2t"
    assert cid.startswith("kodi-") and len(cid) == 15


def test_on_demand_resumes_where_it_was(kodi):
    srv, router = kodi
    assert [x[0] for x in run(router, "a=vod_cats&kind=movie")] == ["All (278)", "35mm (278)"]
    xbmcgui.answers["contextmenu"] = 0                          # "Resume from 30:00"
    run(router, "a=play_vod&id=L3%3Am1")
    ok, li = xbmcplugin.resolved[-1]
    assert ok and "/api/vod/stream/L3:m1?ss=1800.0&" in li.path
    xbmcgui.answers["contextmenu"] = 1                          # from the start
    run(router, "a=play_vod&id=L3%3Am1")
    assert "ss=" not in xbmcplugin.resolved[-1][1].path
    xbmcgui.answers["contextmenu"] = -1                         # backed out
    run(router, "a=play_vod&id=L3%3Am1")
    assert xbmcplugin.resolved[-1][0] is False


def test_a_series_opens_to_seasons_then_episodes(kodi):
    srv, router = kodi
    assert [x[0] for x in run(router, "a=vod_title&id=L2%3As1")][0] == "Season 1  (1/2 watched)"
    assert [x[0] for x in run(router, "a=vod_season&id=L2%3As1&season=1")] == ["1. Splinter", "2. Mentally Divergent"]


def test_recordings_play_their_file_and_can_be_deleted(kodi):
    srv, router = kodi
    assert run(router, "a=recordings")[0][0] == "Chicago Fire: The Wrong Guy"
    run(router, "a=play_rec&id=4")
    assert xbmcplugin.resolved[-1][1].path == srv.base + "/api/recordings/4/file"
    run(router, "a=rec_delete&id=4")
    assert ("DELETE", "/api/recordings/4", {"delete": "1"}) in [l[:3] for l in srv.log]
    assert "Container.Refresh" in xbmc.calls


def test_a_server_error_is_shown_not_a_crash(kodi):
    srv, router = kodi
    srv.answers[("GET", "/channels.json")] = (500, {"detail": "Guide is updating"})
    run(router, "a=live")
    assert ("Guide is updating", "error") in xbmcgui.notes and xbmcplugin.ended[-1] is False
    srv.answers[("POST", "/api/recordings")] = (409, {"detail": "DVR is off: turn it on in Setup"})
    run(router, "a=record&n=5&start=1")
    assert ("DVR is off: turn it on in Setup", "error") in xbmcgui.notes


def test_no_address_yet_asks_for_one(kodi):
    srv, router = kodi
    xbmcaddon.settings["server"] = ""
    xbmcgui.answers.update(yesno=True, input=srv.base.replace("http://", ""))
    run(router)
    assert xbmcaddon.settings["server"] == srv.base and ("Connected to TunerBox - Test", "info") in xbmcgui.notes
    xbmcaddon.settings["server"] = ""
    xbmcgui.answers.update(input="127.0.0.1:9")
    run(router)
    assert xbmcaddon.settings["server"] == "" and "Can't reach TunerBox" in xbmcgui.notes[-1][0]


def test_kodis_tv_guide_is_set_up(kodi, tmp_path):
    srv, router = kodi
    xbmc.has_addons.add("pvr.iptvsimple")
    run(router, "a=pvr_setup")
    f = tmp_path / "addon_data" / "pvr.iptvsimple" / "instance-settings-1.xml"
    assert f.exists() and srv.base + "/playlist.m3u?names=plain" in f.read_text()
    toggles = [j for j in xbmc.json_calls if "SetAddonEnabled" in j]
    assert ['"enabled": false' in j for j in toggles] == [True, False]                # off while written, then on
    # TunerBox's channel numbers in Kodi's TV section, not 1, 2, 3...: set before IPTV Simple loads the channels
    kinds = ["numbers" if "usebackendchannelnumbers" in j else "off" if '"enabled": false' in j else "on"
             for j in xbmc.json_calls]
    assert kinds == ["off", "numbers", "on"]
    assert "Added TunerBox" in xbmcgui.notes[-1][0]


def test_without_iptv_simple_it_is_installed_first(kodi, tmp_path):
    srv, router = kodi
    xbmcgui.answers["yesno"] = False                            # "Install it now?" -> no
    run(router, "a=pvr_setup")
    assert not (tmp_path / "addon_data").exists() and "InstallAddon(pvr.iptvsimple)" not in xbmc.calls
    xbmcgui.answers["yesno"] = True
    run(router, "a=pvr_setup")                                  # the fake never installs it
    assert "InstallAddon(pvr.iptvsimple)" in xbmc.calls and "wasn't installed" in xbmcgui.notes[-1][0]


def test_actions_from_a_menu_leave_it_as_it_was(kodi):
    srv, router = kodi
    xbmc.has_addons.add("pvr.iptvsimple")
    xbmcplugin.ended.clear()
    run(router, "a=pvr_setup")
    assert xbmcplugin.ended == [False]                          # answered once: nothing to show, no error
    xbmcplugin.ended.clear()
    router.run([BASE, "-1", "?a=fav&n=5&on=1"])                 # from a context menu: no listing to answer
    assert xbmcplugin.ended == [] and ("POST", "/api/favorites") in [l[:2] for l in srv.log]
    root = {label: folder for label, _, folder in run(router)}
    assert root["Set up Kodi's TV guide"] is True and root["Settings"] is True
