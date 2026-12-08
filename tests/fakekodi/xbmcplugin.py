SORT_METHOD_LABEL = 1
items = []
resolved = []
ended = []


def addDirectoryItem(handle, url, li, isFolder=False):
    items.append((url, li, isFolder))


def endOfDirectory(handle, succeeded=True, cacheToDisc=True):
    ended.append(succeeded)


def setResolvedUrl(handle, ok, li):
    resolved.append((ok, li))


def setContent(handle, c):
    pass


def addSortMethod(handle, m):
    pass
