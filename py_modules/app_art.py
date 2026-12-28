"""Cover art for the running app, read from Steam's own files on this machine.

Works the same for Steam games and non-Steam shortcuts, and picks the art the
library shows: custom art the user set (e.g. from SteamGridDB) first, then
the art Steam downloaded itself. Nothing is fetched from the internet.

Preference order, tall (portrait) art first since Home Assistant cards and
small displays usually crop to a square from the middle:

1. custom portrait grid:   userdata/<id>/config/grid/<appid>p.<ext>
2. Steam's portrait cache:  appcache/librarycache/<appid>/[<hash>/]library_600x900.jpg
3. custom wide grid:       userdata/<id>/config/grid/<appid>.<ext>
4. Steam's header cache:    appcache/librarycache/<appid>/[<hash>/]header.jpg

Older Steam clients kept the cache flat (librarycache/<appid>_library_600x900.jpg),
so that layout is checked too.
"""

import glob
import os

# Anything bigger is skipped (a huge or animated custom grid): it's sent over
# MQTT on every game start and only ever shown small.
MAX_BYTES = 4 * 1024 * 1024

_GRID_EXTENSIONS = ("png", "jpg", "jpeg", "webp")
_STEAM_DIRS = (".local/share/Steam", ".steam/steam", ".steam/root")


def normalize_appid(appid):
    """The 32-bit app ID Steam names its art files by, or None.

    Non-Steam shortcuts can arrive as a negative (signed) 32-bit number or
    as a 64-bit game ID (app ID in the top 32 bits); both are mapped back.
    """
    try:
        value = int(appid)
    except (TypeError, ValueError):
        return None
    if value == 0:
        return None
    if value < 0:
        value += 1 << 32
    if value >= 1 << 32:
        value >>= 32
    return value or None


def steam_root(home: str):
    """Steam's install folder under `home`, or None."""
    for relative in _STEAM_DIRS:
        path = os.path.join(home, relative)
        if os.path.isdir(os.path.join(path, "userdata")) or os.path.isdir(
            os.path.join(path, "appcache")
        ):
            return os.path.realpath(path)
    return None


def _usable(path: str) -> bool:
    try:
        return os.path.isfile(path) and 0 < os.path.getsize(path) <= MAX_BYTES
    except OSError:
        return False


def _newest(paths):
    """The most recently changed usable file, or None."""
    usable = [p for p in paths if _usable(p)]
    if not usable:
        return None
    return max(usable, key=lambda p: os.path.getmtime(p))


def _custom_grid(root: str, appid: int, suffix: str):
    # Every Steam account on the machine has its own grid folder; the newest
    # matching file wins if more than one account has art for this game.
    paths = []
    for ext in _GRID_EXTENSIONS:
        paths += glob.glob(
            os.path.join(root, "userdata", "*", "config", "grid", f"{appid}{suffix}.{ext}")
        )
    return _newest(paths)


def _library_cache(root: str, appid: int, name: str):
    cache = os.path.join(root, "appcache", "librarycache")
    stem, ext = os.path.splitext(name)
    candidates = [
        os.path.join(cache, str(appid), name),
        *glob.glob(os.path.join(cache, str(appid), "*", name)),
        os.path.join(cache, f"{appid}_{name}"),
        # Only the high-res version cached: still fine, just bigger.
        os.path.join(cache, str(appid), f"{stem}_2x{ext}"),
        *glob.glob(os.path.join(cache, str(appid), "*", f"{stem}_2x{ext}")),
        os.path.join(cache, f"{appid}_{stem}_2x{ext}"),
    ]
    for path in candidates:
        if _usable(path):
            return path
    return None


def find_art(appid, home: str):
    """Path to the best cover art for `appid`, or None if there's none."""
    appid = normalize_appid(appid)
    root = steam_root(home) if appid else None
    if root is None:
        return None
    return (
        _custom_grid(root, appid, "p")
        or _library_cache(root, appid, "library_600x900.jpg")
        or _custom_grid(root, appid, "")
        or _library_cache(root, appid, "header.jpg")
    )


def read_art(path):
    """The bytes of an art file find_art chose, or None."""
    if not path:
        return None
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError:
        return None
    # The file may have grown or emptied since find_art looked at it.
    return data if 0 < len(data) <= MAX_BYTES else None
