settings = {"server": "", "device_name": "Kodi", "extras": "true", "client_id": ""}


class Addon:
    def __init__(self, addon_id=None):
        pass

    def getSetting(self, k):
        return settings.get(k, "")

    def getSettingBool(self, k):
        return settings.get(k, "") == "true"

    def setSetting(self, k, v):
        settings[k] = v

    def openSettings(self):
        pass
