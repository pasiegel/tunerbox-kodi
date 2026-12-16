"""Kodi runs this when it starts (xbmc.service, start="login"): with "Open when Kodi starts" on, it opens
TunerBox TV once Kodi's Home is up, as a cable box comes on showing TV.

Only once per Kodi session: Kodi also starts services again when the add-on is updated or re-enabled, and
that mustn't open the screens over whatever someone is doing. Python 3.8, as Kodi 19-21 embeds."""
import xbmc
import xbmcaddon
import xbmcgui

ADDON = xbmcaddon.Addon()
ID = ADDON.getAddonInfo("id")
RAN = ID + ".service_ran"           # a property of Home (window 10000): it lasts until Kodi quits
HOME_WAIT = 60                      # seconds to wait for Home (the skin loading, a profile being picked)
SETTLE = 2                          # then a moment more, so Home has finished opening


def main():
    home = xbmcgui.Window(10000)
    if home.getProperty(RAN):
        return
    home.setProperty(RAN, "1")
    if not ADDON.getSettingBool("start_with_kodi"):
        return
    monitor = xbmc.Monitor()
    for _ in range(HOME_WAIT * 2):
        if xbmc.getCondVisibility("Window.IsActive(home) + !System.HasActiveModalDialog"):
            break
        if monitor.waitForAbort(0.5):
            return
    else:
        xbmc.log(f"[{ID}] Kodi's Home didn't come up: not opening TunerBox TV", xbmc.LOGINFO)
        return
    if monitor.waitForAbort(SETTLE):
        return
    if xbmc.Player().isPlaying() or not xbmc.getCondVisibility("Window.IsActive(home)"):
        xbmc.log(f"[{ID}] something else started first: not opening TunerBox TV", xbmc.LOGINFO)
        return
    xbmc.log(f"[{ID}] opening TunerBox TV as Kodi starts", xbmc.LOGINFO)
    xbmc.executebuiltin(f"RunScript({ID})")


main()
