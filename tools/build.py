"""Builds the add-on zips and the Kodi repository that GitHub Pages serves.

    python tools/build.py            -> dist/

dist/ then holds, as Kodi expects a repository to look:
    addons.xml, addons.xml.md5                      every add-on's addon.xml, and its checksum
    zips/<id>/<id>-<version>.zip (+ .sha256)        what Kodi downloads
    repository.tunerbox-<version>.zip               the file people install once, with "Install from zip file"
"""
import hashlib
import os
import re
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# script.tunerbox.tv: the experimental TunerBox-screens add-on (branch experimental-screens)
ADDONS = ["plugin.video.tunerbox", "script.tunerbox.tv", "repository.tunerbox"]
SKIP_DIRS = {"__pycache__"}
SKIP_FILES = (".pyc", ".pyo")


def version(addon_dir):
    text = open(os.path.join(addon_dir, "addon.xml"), encoding="utf-8").read()
    return re.search(r'<addon\s[^>]*\bversion="([^"]+)"', text).group(1)


def zip_addon(addon_id, out_dir):
    src = os.path.join(ROOT, addon_id)
    ver = version(src)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{addon_id}-{ver}.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for folder, dirs, files in os.walk(src):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for f in sorted(files):
                if f.endswith(SKIP_FILES):
                    continue
                full = os.path.join(folder, f)
                # the folder inside the zip is the add-on's id, as Kodi requires
                z.write(full, os.path.join(addon_id, os.path.relpath(full, src)).replace(os.sep, "/"))
    with open(path + ".sha256", "w") as fh:
        fh.write(_sha256(path))
    return path, ver


def addons_xml(ids):
    parts = []
    for addon_id in ids:
        text = open(os.path.join(ROOT, addon_id, "addon.xml"), encoding="utf-8").read()
        parts.append(re.sub(r"^<\?xml[^>]*\?>\s*", "", text).strip())
    return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + "\n".join(parts) + "\n</addons>\n"


def build(out=None):
    out = out or os.path.join(ROOT, "dist")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    # the repository add-on carries the plugin's icon
    shutil.copy(os.path.join(ROOT, "plugin.video.tunerbox", "resources", "icon.png"),
                os.path.join(ROOT, "repository.tunerbox", "icon.png"))
    built = {}
    for addon_id in ADDONS:
        built[addon_id] = zip_addon(addon_id, os.path.join(out, "zips", addon_id))
    xml = addons_xml(ADDONS)
    with open(os.path.join(out, "addons.xml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(xml)
    with open(os.path.join(out, "addons.xml.md5"), "w") as fh:
        fh.write(hashlib.md5(xml.encode("utf-8")).hexdigest())
    repo_zip, repo_ver = built["repository.tunerbox"]
    shutil.copy(repo_zip, os.path.join(out, f"repository.tunerbox-{repo_ver}.zip"))
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(f'<!DOCTYPE html><meta charset="utf-8"><title>TunerBox for Kodi</title>'
                 f'<p><a href="repository.tunerbox-{repo_ver}.zip">repository.tunerbox-{repo_ver}.zip</a></p>\n')
    return built


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


if __name__ == "__main__":
    for addon_id, (path, ver) in build(sys.argv[1] if len(sys.argv) > 1 else None).items():
        print(f"{addon_id} {ver}: {os.path.relpath(path, ROOT)}")
