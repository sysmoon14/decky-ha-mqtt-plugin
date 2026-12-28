"""Which games Unifideck has put in Steam, and which of those are on this PC.

Unifideck (another Decky plugin) adds the games of other shops to Steam as non-Steam games, whether they are installed or not. To
Steam a non-Steam game is always installed, and Unifideck's own mark on it comes some seconds after Steam starts. What it
keeps on disk is right from the start.
"""

import json
import os

import decky


class Unifideck:
    def __init__(self, folder: str = None):
        self._dir = folder or os.path.join(decky.DECKY_USER_HOME, ".local", "share", "unifideck")
        self._mark = ()  # of the file when it was last read
        # {what Steam calls it: whether it's installed}. None: there is a Unifideck, but what it has can't be read.
        self.games = {}

    def look(self) -> bool:
        """Reads it again if it was written since. Whether anything is different."""
        path = os.path.join(self._dir, "library_cache.json")
        try:
            st = os.stat(path)
            mark = (st.st_mtime_ns, st.st_size, st.st_ino)
        except OSError:
            mark = None
        if mark == self._mark:
            return False
        before, self._mark = self.games, mark
        self.games = self._read(path) if os.path.isdir(self._dir) else {}
        return self.games != before

    @staticmethod
    def _read(path: str):
        try:
            with open(path) as f:
                shops = json.load(f)["libraries"].values()
            # the number is written with a sign, and is 0 or missing for one that Steam hasn't got
            return {int(g["app_id"]) & 0xFFFFFFFF: bool(g.get("installed")) for shop in shops for g in shop if g.get("app_id")}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            decky.logger.warning(f"Games: Unifideck's games can't be read ({type(exc).__name__})")
            return None

    @property
    def missing(self) -> set:
        """The ones that aren't on this PC."""
        return {app for app, here in (self.games or {}).items() if not here}
