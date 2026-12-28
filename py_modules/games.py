"""The PC's Steam games, for Moonlight and for Harbour.

The frontend reads the library from Steam itself (non-Steam games included, hidden ones left out) and hands it over.
From there it goes two ways:

- Games that are installed go in Sunshine's own list, with their covers, so every Moonlight has them. The list is
  root's, so the virtual display service writes it (stream-display/apps.py). An entry's command (play.sh) comes back
  here to have Steam start the game, and stays until it is over.
- Harbour gets the whole library with everything Steam knows about it, from the listener. It finds the port and the key
  for that inside a cover of Sunshine's list (a PNG text chunk), which only a paired device can fetch.
"""

import asyncio
import hashlib
import json
import os
import re
import secrets
import struct
import subprocess
import time
import zlib

import decky

import app_art
import game_info
import listener
import plugin_settings
import sunshine_api
import virtual_display
from listener import Refused
from proc_env import user_env

# How long a game's entry waits for Steam to be there (the PC may only just have started).
_STEAM_WAIT = 60
_PAIR_WAIT = 120
_ABOUT_WAIT = 12
# How often to look for new pictures when nothing else has changed.
_LOOK_AGAIN = 3600
_ART_AGAIN = 300
# After "Not now", the same device isn't asked about again for this long.
_PAIR_AGAIN = 120

_PNG = b"\x89PNG\r\n\x1a\n"
_TYPES = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"RIFF": "image/webp"}
# What a picture is made into for Harbour: ffmpeg filter, output. A logo keeps its see-through parts.
_FIT = "scale='min({w},iw)':'min({h},ih)':force_original_aspect_ratio=decrease"
_MADE = {
    "cover": (_FIT.format(w=400, h=600), "jpg"),
    "wide": (_FIT.format(w=920, h=430), "jpg"),
    "hero": (_FIT.format(w=1920, h=1080), "jpg"),
    "logo": (_FIT.format(w=800, h=400), "png"),
}
# Sunshine wants a PNG, and Moonlight shows 600x900. A wide picture is all some games have.
_COVER = "scale=600:900:force_original_aspect_ratio=increase:flags=lanczos,crop=600:900"
_COVER_OF_WIDE = "scale=600:900:force_original_aspect_ratio=decrease,pad=600:900:(ow-iw)/2:(oh-ih)/2:color=0x16202d"


def make_picture(source: str, target: str, how: str) -> bool:
    """Has ffmpeg make `target` from `source`. SteamOS comes with ffmpeg; without it there are only the originals."""
    made = f"{target}.tmp{os.path.splitext(target)[1]}"
    try:
        done = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", source, "-frames:v", "1", "-vf", how,
             *(["-q:v", "4", "-pix_fmt", "yuvj420p"] if target.endswith(".jpg") else []),
             *(["-pix_fmt", "rgb24"] if "crop" in how or "pad" in how else []), made],
            capture_output=True, timeout=30, env=user_env(),
        )
        if done.returncode == 0 and os.path.getsize(made) > 0:
            os.replace(made, target)
            return True
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        os.unlink(made)
    except OSError:
        pass
    return False


def with_note(png: bytes, note: str) -> bytes:
    """The same picture with a text chunk after its header. Anything that shows pictures skips it."""
    if not png.startswith(_PNG):
        raise ValueError("not a PNG")
    end = len(_PNG) + 12 + struct.unpack(">I", png[8:12])[0]
    body = b"tEXtHarbour\0" + note.encode("latin-1")
    return png[:end] + struct.pack(">I", len(body) - 4) + body + struct.pack(">I", zlib.crc32(body)) + png[end:]


class Games:
    def __init__(self, loop: asyncio.AbstractEventLoop, settings):
        self._loop = loop
        self._settings = settings  # () -> the plugin's settings
        self._dir = os.path.join(
            getattr(decky, "DECKY_PLUGIN_RUNTIME_DIR", None) or decky.DECKY_PLUGIN_SETTINGS_DIR, "games"
        )
        self.library = []  # as the frontend sent it
        self._by_id = {}
        self.names = {}  # id -> its name in Sunshine's list
        self.trouble = ""
        self._steam = asyncio.Event()  # set once the frontend has spoken: Steam can start games
        self._sync_lock = asyncio.Lock()
        self._sync_task = None
        self._synced = 0.0
        self._pictures = (None, 0.0, {})  # (library, when, {id: which pictures there are})
        self._making = asyncio.Semaphore(4)
        self._playing = {}  # id -> Event, set when the game is over
        self._asked = {}  # token -> Future, answers from the frontend
        self._pairing = False
        self._turned_down = {}  # address -> until when
        self.info = game_info.GameInfo(os.path.join(self._dir, "about.json"), self._ask_steam_about)
        self.listener = listener.Listener(
            {
                ("GET", ""): (self._hello, "open"),
                ("GET", "library"): (self._library, "key"),
                ("GET", "art"): (self._art, "key"),
                ("GET", "about"): (self._about, "key"),
                ("POST", "pair"): (self._pair, "open"),
                ("POST", "play"): (self._play, "local"),
                ("POST", "close"): (self._close, "local"),
            },
            self._key,
        )
        self._load()

    # -- on and off ----------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return bool(self._settings().get("games_enabled"))

    async def start(self):
        if not self.enabled:
            return
        self._key()
        await self.listener.start()
        self.sync_soon()

    async def stop(self):
        """The plugin is going: whoever is playing keeps their game, and Sunshine keeps its list."""
        if self._sync_task:
            self._sync_task.cancel()
            self._sync_task = None
        await self.listener.stop()

    async def turn(self, on: bool):
        plugin_settings.save({"games_enabled": bool(on)})
        self._settings()["games_enabled"] = bool(on)
        if on:
            await self.start()
            await decky.emit("games_read")
        else:
            await self.stop()
            async with self._sync_lock:
                reply = await virtual_display.give_games(None)
                self.names, self.trouble = {}, reply.get("error", "")
                if reply.get("changed"):
                    await self._run(sunshine_api.read_list_again, self._port())
        await self._tell()

    def state(self) -> dict:
        """For the panel."""
        return {
            "enabled": self.enabled,
            "library": len(self.library),
            "installed": sum(1 for g in self.library if g["installed"]),
            "listed": len(self.names),
            "trouble": self.listener.error or self.trouble if self.enabled else "",
            "signed_in": sunshine_api.signed_in(),
        }

    async def _tell(self):
        await decky.emit("games_changed", self.state())

    def _key(self) -> str:
        settings = self._settings()
        if not settings.get("harbour_key"):
            settings["harbour_key"] = secrets.token_urlsafe(24)
            plugin_settings.save({"harbour_key": settings["harbour_key"]})
        return settings["harbour_key"]

    def _port(self) -> int:
        return self._settings().get("sunshine_port", 47989)

    def _run(self, work, *args):
        return self._loop.run_in_executor(None, work, *args)

    # -- the library ---------------------------------------------------------
    def _load(self):
        try:
            with open(os.path.join(self._dir, "library.json")) as f:
                self._take(json.load(f))
        except (OSError, ValueError, KeyError, TypeError):
            pass  # the first time

    def _take(self, games):
        library = []
        for g in games:
            game_id = str(g["id"])
            if re.fullmatch(r"[1-9]\d{0,19}", game_id) and str(g["name"]).strip():
                library.append({**g, "id": game_id, "name": str(g["name"]).strip(), "installed": bool(g.get("installed"))})
        self.library = library
        self._by_id = {g["id"]: g for g in library}

    async def set_library(self, games) -> None:
        """From the frontend: every game Steam shows, whenever something about them changed."""
        self._steam.set()
        if not isinstance(games, list) or not games and self.library:
            return  # Steam is still loading
        before = self.library
        self._take(games)
        if self.library == before:
            if time.monotonic() - self._synced > _LOOK_AGAIN:
                self.sync_soon()  # there may be new pictures
            return
        await self._run(self._write, "library.json", self.library)
        self.sync_soon()
        await self._tell()

    def _write(self, name: str, data):
        os.makedirs(self._dir, exist_ok=True)
        path = os.path.join(self._dir, name)
        with open(path + ".tmp", "w") as f:
            json.dump(data, f)
        os.replace(path + ".tmp", path)

    # -- Sunshine's list -----------------------------------------------------
    def sync_soon(self):
        if self.enabled and self.library:
            if self._sync_task and not self._sync_task.done() and not self._sync_lock.locked():
                self._sync_task.cancel()
            self._sync_task = self._loop.create_task(self._sync_after(3))

    async def _sync_after(self, seconds: float):
        await asyncio.sleep(seconds)
        try:
            await self.sync()
        except Exception:
            decky.logger.exception("Games: Sunshine's list could not be brought up to date")

    async def sync(self):
        async with self._sync_lock:
            games = [g for g in self.library if g["installed"]]
            folder = os.path.join(self._dir, "sunshine")
            await self._run(os.makedirs, folder, 0o755, True)
            made = await asyncio.gather(*(self._cover(folder, g) for g in games))
            await self._run(self._tidy, folder, {g["id"] for g in games})
            await self._run(self._write, "sunshine/games.json", {"games": [{"id": g["id"], "name": g["name"]} for g in games]})
            reply = await virtual_display.give_games(folder)
            self.trouble = reply.get("error", "")
            self._synced = time.monotonic()
            if self.trouble:
                decky.logger.warning(f"Games: {self.trouble}")
            else:
                self.names = reply.get("names") or {}
                if reply.get("changed"):
                    decky.logger.info(f"Games: {len(self.names)} in Sunshine's list, {sum(made)} new covers")
                    await self._run(sunshine_api.read_list_again, self._port())
        await self._tell()

    async def _cover(self, folder: str, game: dict) -> bool:
        async with self._making:
            return await self._run(self._make_cover, folder, game)

    def _make_cover(self, folder: str, game: dict) -> bool:
        """<folder>/<id>.png, made again only when its source changed: a new picture gives the game a new number in
        Sunshine, which Moonlight takes for a new game."""
        home, target = decky.DECKY_USER_HOME, os.path.join(folder, game["id"] + ".png")
        source, how = app_art.find(game["app"], home, "cover"), _COVER
        if source is None:
            source, how = app_art.find(game["app"], home, "wide"), _COVER_OF_WIDE
        if source is None:
            return False
        note = json.dumps({"game": game["id"], "port": listener.PORT, "key": self._key()}, separators=(",", ":"))
        st = os.stat(source)
        mark = hashlib.sha256(f"{source}|{st.st_mtime_ns}|{st.st_size}|{how}|{note}".encode()).hexdigest()
        try:
            with open(target + ".from") as f:
                if f.read() == mark and os.path.getsize(target) > 0:
                    return False
        except OSError:
            pass
        if not make_picture(source, target, how):
            return False
        with open(target, "rb") as f:
            data = with_note(f.read(), note)
        with open(target, "wb") as f:
            f.write(data)
        with open(target + ".from", "w") as f:
            f.write(mark)
        return True

    @staticmethod
    def _tidy(folder: str, ids: set):
        for name in os.listdir(folder):
            if name != "games.json" and name.partition(".")[0] not in ids:
                os.unlink(os.path.join(folder, name))

    # -- playing -------------------------------------------------------------
    async def _play(self, request, game_id: str):
        """An entry's command: has Steam start the game, and answers when it is over."""
        game = self._by_id.get(game_id)
        if game is None:
            raise Refused(404, "no such game")
        try:
            await asyncio.wait_for(self._steam.wait(), _STEAM_WAIT)
        except asyncio.TimeoutError:
            raise Refused(503, "Steam isn't running in Gaming Mode")
        over = self._playing.get(game_id)
        if over is None:
            over = self._playing[game_id] = asyncio.Event()
        decky.logger.info(f"Games: play {game['name']}")
        await decky.emit("game_play", game_id, game["app"])
        if await request.hold(over) and self._playing.get(game_id) is over:
            del self._playing[game_id]
        return None

    def pending(self) -> list:
        """For the frontend when it (re)starts: the games streams are waiting on."""
        return [[i, self._by_id[i]["app"]] for i in self._playing if i in self._by_id]

    async def game_over(self, game_id: str, why: str = ""):
        """From the frontend: the game has ended, or never started."""
        decky.logger.info(f"Games: {game_id} is over{f' ({why})' if why else ''}")
        over = self._playing.pop(str(game_id), None)
        if over:
            over.set()

    async def _close(self, request, game_id: str):
        """The stream was quit, so the game goes too."""
        game = self._by_id.get(game_id)
        if game is None:
            raise Refused(404)
        decky.logger.info(f"Games: close {game['name']}")
        over = self._playing.pop(game_id, None)
        if over:
            over.set()
        await decky.emit("game_close", game_id, game["app"])
        return {}

    # -- Harbour -------------------------------------------------------------
    async def _hello(self, request, rest):
        if rest:
            raise Refused(404)
        return {"harbour": 1, "name": self._settings().get("device_name", ""), "pairs": sunshine_api.signed_in()}

    async def _library(self, request, rest):
        """Every game, with "in": its name in Sunshine's list, and "art": which pictures there are, and a mark that changes
        with them ("chl-1a2b3c": a cover, a hero and a logo)."""
        library, when, pictures = self._pictures
        if library is not self.library or time.monotonic() - when > _ART_AGAIN:
            library = self.library
            pictures = await self._run(self._look_for_pictures, library)
            self._pictures = (library, time.monotonic(), pictures)
        games = []
        for g in library:
            game = {"id": g["id"], "name": g["name"], "in": self.names.get(g["id"]), "art": pictures.get(g["id"])}
            for key in ("sort", "installed", "played", "minutes", "released", "score", "couch", "steam"):
                game[key] = g.get(key)
            games.append({k: v for k, v in game.items() if v})
        answer = {"games": games, "playing": next(iter(self._playing), None)}
        tag = hashlib.sha256(json.dumps(answer).encode()).hexdigest()[:20]
        if request.headers.get("if-none-match", "").strip('"') == tag:
            raise Refused(304)
        return json.dumps(answer, ensure_ascii=False, separators=(",", ":")).encode(), "application/json", tag

    @staticmethod
    def _look_for_pictures(library) -> dict:
        found = {}
        for g in library:
            kinds, marks = "", []
            for kind in _MADE:
                path = app_art.find(g["app"], decky.DECKY_USER_HOME, kind)
                if path:
                    st = os.stat(path)
                    kinds += kind[0]
                    marks.append(f"{path}|{st.st_mtime_ns}|{st.st_size}")
            if "c" not in kinds and g.get("steam") and g.get("cover"):
                kinds += "c"  # Steam has one, just not here yet
                marks.append(g["cover"])
            if kinds:
                found[g["id"]] = f"{kinds}-{hashlib.sha256('|'.join(marks).encode()).hexdigest()[:8]}"
        return found

    async def _art(self, request, rest):
        """/art/<id>/cover, wide, hero or logo, at a size for a TV."""
        game_id, _, kind = rest.partition("/")
        game = self._by_id.get(game_id)
        if game is None or kind not in _MADE:
            raise Refused(404)
        async with self._making:
            path = await self._run(self._picture, game, kind)
        if path is None and kind == "cover" and game.get("steam") and game.get("cover"):
            path = await self._run(game_info.fetch_cover, game["app"], game["cover"], os.path.join(self._dir, "art"))
        if path is None:
            raise Refused(404)
        with open(path, "rb") as f:
            data = f.read()
        kind = next((t for magic, t in _TYPES.items() if data.startswith(magic)), "application/octet-stream")
        return data, kind

    def _picture(self, game: dict, kind: str):
        source = app_art.find(game["app"], decky.DECKY_USER_HOME, kind)
        if source is None:
            return None
        how, ext = _MADE[kind]
        st = os.stat(source)
        mark = hashlib.sha256(f"{source}|{st.st_mtime_ns}|{st.st_size}|{how}".encode()).hexdigest()[:24]
        folder = os.path.join(self._dir, "art")
        target = os.path.join(folder, f"{mark}.{ext}")
        if os.path.exists(target):
            return target
        os.makedirs(folder, exist_ok=True)
        return target if make_picture(source, target, how) else source

    async def _about(self, request, game_id: str):
        game = self._by_id.get(game_id)
        if game is None:
            raise Refused(404)
        return await self.info.about(game)

    async def _ask_steam_about(self, app: int):
        """What Steam's library page says about an app: {"text", "by", "tags"}, or None."""
        if not self._steam.is_set():
            return None
        return await self._ask("game_about", _ABOUT_WAIT, app)

    # -- letting a TV in -----------------------------------------------------
    async def _pair(self, request, rest):
        """Harbour is waiting for its number to be typed in here: ask, and one press does it."""
        data = request.json()
        pin, name = str(data.get("pin", "")), " ".join(re.sub(r"[^\w .,'()+&-]", " ", str(data.get("name", ""))).split())[:40]
        if not re.fullmatch(r"\d{4}", pin):
            raise Refused(400)
        if not sunshine_api.signed_in():
            return {"ok": False, "why": "sign-in"}
        if self._pairing or self._turned_down.get(request.address, 0) > time.monotonic():
            raise Refused(429)
        if not self._steam.is_set():
            raise Refused(503)
        self._pairing = True
        gone = asyncio.ensure_future(request.gone())
        ask = asyncio.ensure_future(self._ask("pair_ask", _PAIR_WAIT, name or "A TV", pin))
        try:
            await asyncio.wait((gone, ask), return_when=asyncio.FIRST_COMPLETED)
            if not ask.done():
                await decky.emit("pair_over")
                raise Refused(408)
            answer = ask.result()
            if answer is None:
                await decky.emit("pair_over")
                return {"ok": False, "why": "late"}
            if not answer:
                self._turned_down[request.address] = time.monotonic() + _PAIR_AGAIN
                return {"ok": False, "why": "no"}
            try:
                await self._run(sunshine_api.pair, self._port(), pin, name or "Harbour", request.address.removeprefix("::ffff:"))
            except sunshine_api.Trouble as exc:
                await decky.emit("pair_failed", str(exc))
                return {"ok": False, "why": str(exc)}
            decky.logger.info(f"Games: {name or 'a TV'} was let in")
            return {"ok": True}
        finally:
            self._pairing = False
            gone.cancel()
            ask.cancel()

    # -- questions for the frontend ------------------------------------------
    async def _ask(self, event: str, seconds: float, *args):
        """Emits event(token, *args) and waits for answer(token, ...). None: no answer."""
        token = secrets.token_hex(8)
        future = self._asked[token] = self._loop.create_future()
        try:
            await decky.emit(event, token, *args)
            return await asyncio.wait_for(future, seconds)
        except asyncio.TimeoutError:
            return None
        finally:
            self._asked.pop(token, None)

    async def answer(self, token: str, value):
        future = self._asked.get(token)
        if future and not future.done():
            future.set_result(value)
