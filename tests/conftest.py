"""The add-on's code on the path, and stand-in xbmc* modules (tests/fakekodi) so router.py imports outside Kodi."""
import os
import sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "fakekodi"))
sys.path.insert(0, os.path.join(HERE, "..", "plugin.video.tunerbox"))
