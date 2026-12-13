import hashlib
import os
import sys
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import build  # noqa: E402


def test_the_repository_is_built_as_kodi_reads_it(tmp_path):
    built = build.build(str(tmp_path))
    plugin_zip, ver = built["plugin.video.tunerbox"]
    names = zipfile.ZipFile(plugin_zip).namelist()
    assert "plugin.video.tunerbox/addon.xml" in names and "plugin.video.tunerbox/default.py" in names
    assert all(n.startswith("plugin.video.tunerbox/") for n in names)
    assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)
    xml = (tmp_path / "addons.xml").read_text(encoding="utf-8")
    assert f'id="plugin.video.tunerbox" name="TunerBox" version="{ver}"' in xml and 'id="repository.tunerbox"' in xml
    assert (tmp_path / "addons.xml.md5").read_text() == hashlib.md5(xml.encode()).hexdigest()
    assert os.path.exists(plugin_zip + ".sha256")
    repo = [f for f in os.listdir(tmp_path) if f.startswith("repository.tunerbox-") and f.endswith(".zip")]
    assert repo and "repository.tunerbox/icon.png" in zipfile.ZipFile(tmp_path / repo[0]).namelist()


def test_the_experimental_screens_add_on_is_built_with_its_skin(tmp_path):
    built = build.build(str(tmp_path))
    path, ver = built["script.tunerbox.tv"]
    names = zipfile.ZipFile(path).namelist()
    for f in ("addon.xml", "default.py", "resources/lib/tbtv/app.py", "resources/skins/Default/1080i/tb-guide.xml",
              "resources/skins/Default/media/round.png"):
        assert f"script.tunerbox.tv/{f}" in names, f
    assert f'id="script.tunerbox.tv" name="TunerBox TV (experimental)" version="{ver}"' in \
        (tmp_path / "addons.xml").read_text(encoding="utf-8")
