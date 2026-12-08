from resources.lib.tunerbox import pvr

PL, EPG = "http://192.168.1.20:8642/playlist.m3u", "http://192.168.1.20:8642/epg.xml"


def test_a_new_instance_gets_the_next_free_number(tmp_path):
    (tmp_path / "instance-settings-1.xml").write_text(pvr.to_xml({"kodi_addon_instance_name": "My IPTV",
                                                                  "m3uUrl": "http://other/list.m3u"}))
    path, existed = pvr.write(str(tmp_path), PL, EPG)
    assert path.endswith("instance-settings-2.xml") and not existed
    vals = pvr.read_xml((tmp_path / "instance-settings-2.xml").read_text())
    assert vals["kodi_addon_instance_name"] == "TunerBox" and vals["m3uUrl"] == PL and vals["epgUrl"] == EPG
    assert vals["m3uPathType"] == "1" and vals["numberByOrder"] == "false"
    # the other one is left alone
    assert pvr.read_xml((tmp_path / "instance-settings-1.xml").read_text())["m3uUrl"] == "http://other/list.m3u"


def test_setting_up_again_rewrites_ours(tmp_path):
    pvr.write(str(tmp_path), "http://old:8642/playlist.m3u", "http://old:8642/epg.xml")
    path, existed = pvr.write(str(tmp_path), PL, EPG)
    assert existed and path.endswith("instance-settings-1.xml")
    assert len(list(tmp_path.iterdir())) == 1
    assert pvr.read_xml(open(path, encoding="utf-8").read())["m3uUrl"] == PL


def test_addresses_with_ampersands_survive():
    url = "http://box:8642/playlist.m3u?a=1&b=2"
    assert pvr.read_xml(pvr.to_xml({"m3uUrl": url}))["m3uUrl"] == url
    # as Kodi writes them back: default="true" on untouched settings
    assert pvr.read_xml('<settings version="2"><setting id="x" default="true">1</setting></settings>') == {"x": "1"}
