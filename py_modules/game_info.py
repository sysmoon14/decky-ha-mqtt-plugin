"""What a game is about: a few lines of text, who made it, what kind of game it is.

Steam's own library page knows this for the games in it. A game from elsewhere is looked up by its name: first in Steam's
store, which has most of them, then on Wikipedia, which has the rest. Only the game's title is sent, once, when somebody
opens its page in Harbour; the answer is kept.
"""

import asyncio
import html
import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request

import decky

from update_check import _ssl_context

_FOUND_DAYS, _NOTHING_DAYS = 60, 7
_STORE = "https://store.steampowered.com/api/storesearch/?cc=US&l=english&term="
_DETAILS = "https://store.steampowered.com/api/appdetails?cc=US&l=english&appids="
_WIKI = "https://en.wikipedia.org/w/api.php?format=json&formatversion=2&redirects=1&action=query&prop=extracts&exintro=1&explaintext=1&"
_COVERS = "https://shared.steamstatic.com/store_item_assets/steam/apps/"


def _fetch(url: str, most: int = 1 << 20) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "decky-mqtt-status"})
    with urllib.request.urlopen(request, timeout=8, context=_ssl_context()) as reply:
        return reply.read(most)


def plain(name: str) -> str:
    """A title without what shops add to it, to tell whether two are the same game."""
    name = re.sub(r"[™®©]|\((tm|r)\)", "", name, flags=re.I)  # first: taken apart, ™ is the letters TM
    name = unicodedata.normalize("NFKD", name).casefold()
    name = re.sub(r"\s[-–—:]?\s*(game of the year|goty|definitive|complete|enhanced|gold|standard|deluxe|ultimate|remastered)"
                  r"( edition)?$|\s\(\d{4}\)$", "", name.strip())
    return re.sub(r"[^a-z0-9]+", "", name.replace("&", "and"))


def find_in_store(name: str):
    """The Steam app with this title, or None."""
    items = json.loads(_fetch(_STORE + urllib.parse.quote(name[:80]))).get("items") or []
    exact = [i for i in items if i.get("name", "").casefold() == name.casefold()]
    alike = exact or [i for i in items if plain(i.get("name", "")) == plain(name)]
    return int(alike[0]["id"]) if alike else None


def store_about(app: int):
    """The store's own few lines about an app, or None."""
    answer = (json.loads(_fetch(f"{_DETAILS}{int(app)}")) or {}).get(str(int(app))) or {}
    data = answer.get("data") if answer.get("success") else None
    if not data:
        return None
    text = html.unescape(re.sub(r"<[^>]+>", " ", data.get("short_description") or ""))
    return {"text": " ".join(text.split()), "by": ", ".join((data.get("developers") or [])[:2]),
            "tags": [g["description"] for g in (data.get("genres") or [])[:4] if g.get("description")]}


def find_in_wikipedia(name: str):
    """The start of the article about this game, or None. An article about something else of that name won't do."""
    for title in (name, f"{name} (video game)"):
        pages = json.loads(_fetch(_WIKI + "titles=" + urllib.parse.quote(title))).get("query", {}).get("pages") or []
        text = " ".join((pages[0].get("extract") or "").split()) if pages else ""
        if re.search(r"\b(is|was) (a|an|the) [^.]{0,200}\bgame\b", text[:600]):
            return {"text": first_sentences(text), "from": "Wikipedia"}
    return None


def first_sentences(text: str, most: int = 420) -> str:
    out = ""
    for part in re.findall(r".+?(?:[.!?](?=\s+[A-Z\"'])|$)", text):
        if out and len(out) + len(part) > most:
            break
        out += part
    return out.strip()[: most * 2]


def fetch_cover(app: int, filename: str, folder: str):
    """The path of a cover Steam hasn't kept on this PC yet, fetched from where Steam gets it. None if there's none."""
    if not re.fullmatch(r"([0-9a-f]{40}/)?library_[\w.]+\.jpg", filename):
        return None
    path = os.path.join(folder, f"steam-{int(app)}-{filename.replace('/', '-')}")
    if os.path.exists(path):
        return path if os.path.getsize(path) else None
    try:
        data = _fetch(f"{_COVERS}{int(app)}/{filename}", 4 << 20)
    except OSError as exc:
        if getattr(exc, "code", None) != 404:
            return None  # try again another time
        data = b""
    os.makedirs(folder, exist_ok=True)
    with open(path + ".tmp", "wb") as f:
        f.write(data if data.startswith(b"\xff\xd8\xff") else b"")
    os.replace(path + ".tmp", path)
    return path if os.path.getsize(path) else None


class GameInfo:
    def __init__(self, path: str, ask_steam):
        self._path, self._ask_steam = path, ask_steam  # ask_steam(app) -> {"text", "by", "tags"} or None
        self._kept = {}
        self._now = {}  # id -> the question that is being asked
        try:
            with open(path) as f:
                self._kept = json.load(f)
        except (OSError, ValueError):
            pass

    async def about(self, game: dict) -> dict:
        kept = self._kept.get(game["id"])
        if kept and kept.get("name") == game["name"] and kept.get("until", 0) > time.time():
            return kept["about"]
        if game["id"] not in self._now:
            self._now[game["id"]] = asyncio.ensure_future(self._find(game))
        try:
            return await asyncio.shield(self._now[game["id"]])
        finally:
            self._now.pop(game["id"], None)

    async def _find(self, game: dict) -> dict:
        run, found, sure = asyncio.get_running_loop().run_in_executor, None, True
        try:
            if game.get("steam"):
                found = await self._ask_steam(game["app"]) or await run(None, store_about, game["app"])
            else:
                app = await run(None, find_in_store, game["name"])
                found = await run(None, store_about, app) if app else None
                if not (found or {}).get("text"):
                    found = await run(None, find_in_wikipedia, game["name"]) or found
        except (OSError, ValueError, KeyError, TypeError) as exc:
            decky.logger.info(f"Games: nothing found out about {game['name']} ({type(exc).__name__})")
            sure = False
        about = {k: v for k, v in (found or {}).items() if k in ("text", "by", "tags", "from") and v}
        if about or sure:
            days = _FOUND_DAYS if about else _NOTHING_DAYS
            self._kept[game["id"]] = {"name": game["name"], "until": time.time() + days * 86400, "about": about}
            await run(None, self._save)
        return about

    def _save(self):
        os.makedirs(os.path.dirname(self._path), exist_ok=True)
        with open(self._path + ".tmp", "w") as f:
            json.dump(self._kept, f)
        os.replace(self._path + ".tmp", self._path)
