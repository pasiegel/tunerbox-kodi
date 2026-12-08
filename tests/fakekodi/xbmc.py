"""A stand-in for Kodi's xbmc module: records what the add-on asks Kodi to do (fakekodi.calls)."""
calls = []
has_addons = set()
json_calls = []


def executebuiltin(cmd, wait=False):
    calls.append(cmd)


def executeJSONRPC(text):
    json_calls.append(text)
    return '{"jsonrpc":"2.0","id":1,"result":"OK"}'


def getCondVisibility(cond):
    if cond.startswith("System.HasAddon("):
        return cond[len("System.HasAddon("):-1] in has_addons
    return False


def sleep(ms):
    pass


class Player:
    def isPlayingVideo(self):
        return False


class Monitor:
    def abortRequested(self):
        return False

    def waitForAbort(self, t=0):
        return True

LOGINFO = 1
logged = []


def log(msg, level=0):
    logged.append(msg)
