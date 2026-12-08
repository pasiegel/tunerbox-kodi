NOTIFICATION_INFO, NOTIFICATION_ERROR = "info", "error"
notes = []
answers = {"yesno": True, "input": "", "contextmenu": 0}


class InfoTag:
    def __init__(self):
        self.v = {}

    def __getattr__(self, name):
        if name.startswith("set"):
            return lambda *a, **k: self.v.__setitem__(name[3:].lower(), a[0] if len(a) == 1 else a)
        raise AttributeError(name)


class ListItem:
    def __init__(self, label="", path="", offscreen=False):
        self.label, self.path = label, path
        self.art, self.props, self.context, self.mime = {}, {}, [], ""
        self.tag = InfoTag()

    def setArt(self, a):
        self.art.update(a)

    def getVideoInfoTag(self):
        return self.tag

    def setProperty(self, k, v):
        self.props[k] = v

    def addContextMenuItems(self, items):
        self.context += items

    def setMimeType(self, m):
        self.mime = m

    def setContentLookup(self, on):
        pass


class Dialog:
    def notification(self, heading, msg, icon=None, time=0):
        notes.append((msg, icon))

    def yesno(self, *a, **k):
        return answers["yesno"]

    def ok(self, *a):
        notes.append((a[-1], "ok"))

    def input(self, *a, **k):
        return answers["input"]

    def contextmenu(self, items):
        return answers["contextmenu"]
