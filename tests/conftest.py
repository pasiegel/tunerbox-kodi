"""The add-ons' code on the path, and stand-in xbmc* modules (tests/fakekodi) so router.py imports outside Kodi.
script.tunerbox.tv's Kodi-free modules (tbtv.model, tbtv.keys) import as the package tbtv."""
import os
import sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "fakekodi"))
sys.path.insert(0, os.path.join(HERE, "..", "plugin.video.tunerbox"))
sys.path.insert(0, os.path.join(HERE, "..", "script.tunerbox.tv", "resources", "lib"))
