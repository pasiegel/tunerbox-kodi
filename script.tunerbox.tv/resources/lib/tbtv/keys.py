"""Kodi's remote and keyboard actions -> TunerBox's buttons (as in its web TV's Remote setup).

Kodi turns most buttons into actions before an add-on sees them. Letter keys that Kodi's keymap leaves free
arrive with only a button code, read here as TunerBox's keyboard shortcuts (G guide, O On Demand ...).
Keys Kodi maps to its own windows (S, E, H ...) never reach the add-on; the remote's buttons do the same jobs."""

LEFT, RIGHT, UP, DOWN, PAGE_UP, PAGE_DOWN, SELECT = 1, 2, 3, 4, 5, 6, 7
PARENT_DIR, PREVIOUS_MENU, SHOW_INFO, PAUSE, STOP, NEXT_ITEM, PREV_ITEM = 9, 10, 11, 12, 13, 14, 15
FORWARD, REWIND, STEP_FORWARD, STEP_BACK, BIG_STEP_FORWARD, BIG_STEP_BACK, SHOW_OSD = 16, 17, 20, 21, 22, 23, 24
REMOTE_0 = 58
PLAYER_FORWARD, PLAYER_REWIND, PLAYER_PLAY, NAV_BACK = 77, 78, 79, 92
CONTEXT_MENU, MENU, CHANNEL_UP, CHANNEL_DOWN, PLAYER_PLAYPAUSE = 117, 163, 184, 185, 229
MOUSE_FIRST, MOUSE_LAST = 100, 110

ACTIONS = {
    LEFT: "left", RIGHT: "right", UP: "up", DOWN: "down", PAGE_UP: "pgup", PAGE_DOWN: "pgdn", SELECT: "ok",
    PARENT_DIR: "back", PREVIOUS_MENU: "back", NAV_BACK: "back", SHOW_INFO: "info", SHOW_OSD: "info",
    PAUSE: "pause", PLAYER_PLAY: "pause", PLAYER_PLAYPAUSE: "pause", STOP: "stop",
    NEXT_ITEM: "ch+", PREV_ITEM: "ch-", CHANNEL_UP: "ch+", CHANNEL_DOWN: "ch-",
    FORWARD: "ff", PLAYER_FORWARD: "ff", STEP_FORWARD: "ff", BIG_STEP_FORWARD: "ff",
    REWIND: "rew", PLAYER_REWIND: "rew", STEP_BACK: "rew", BIG_STEP_BACK: "rew",
    CONTEXT_MENU: "menu", MENU: "menu",
}

# TunerBox's keyboard shortcuts (web/tv/60-input-remote.js), the ones Kodi's keyboard map leaves free.
# Checked on Kodi 21: C is Kodi's context menu (-> "menu"), I is Info, M is Menu, F and R are fast-forward and
# rewind, H runs a Kodi command but still arrives here.
LETTERS = {
    "G": "guide", "H": "home", "O": "ondemand", "T": "sports", "D": "dvr", "/": "search", "M": "menu",
    "L": "last", "*": "fav", "A": "fav", "V": "favview", "I": "info",
}
KEY_VKEY, KEY_ASCII, KEY_UNICODE = 0xF000, 0xF100, 0xF200
VK_NAMES = {0x2F: "/", 0x2A: "*", 0x62: "*"}       # Kodi's own key codes: / and *, the keypad's *


def letter(code):
    """A keyboard button code -> the key's character, or ""."""
    low = code & 0xFFFF
    if low & 0xFF00 == KEY_VKEY:
        vk = low & 0xFF
        if 0x41 <= vk <= 0x5A:
            return chr(vk)
        return VK_NAMES.get(vk, "")
    if low & 0xFF00 in (KEY_ASCII, KEY_UNICODE):
        ch = chr(low & 0xFF)
        return ch.upper() if ch.isprintable() else ""
    return ""


def name(action):
    """A Kodi action -> "up", "ok", "back", "digit:5", "guide" ... or "" for one TunerBox has no use for."""
    k = _name(action)
    if DEBUG:
        DEBUG(f"key {action.getId()} code {action.getButtonCode():#x} -> {k!r}")
    return k


DEBUG = None        # app.py sets a logger (Kodi's debug level) for every button


def _name(action):
    aid = action.getId()
    if REMOTE_0 <= aid <= REMOTE_0 + 9:
        return f"digit:{aid - REMOTE_0}"
    if aid in ACTIONS:
        return ACTIONS[aid]
    if MOUSE_FIRST <= aid <= MOUSE_LAST:
        return ""
    return LETTERS.get(letter(action.getButtonCode()), "")


def digit(k):
    return int(k[6:]) if k.startswith("digit:") else None
