"""Kodi runs this when TunerBox TV is opened: the app runs until it's closed."""
from resources.lib.tbtv import app

if __name__ == "__main__":
    app.App().run()
