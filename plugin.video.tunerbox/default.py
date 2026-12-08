"""Kodi runs this for every page and action of the add-on: plugin://plugin.video.tunerbox/?..."""
import sys

from resources.lib.tunerbox import router

if __name__ == "__main__":
    router.run(sys.argv)
