"""The PC's Steam games, for Harbour.

Rubylight puts the games that are installed in its own list, for Moonlight and Harbour alike, and starts and closes them
through Steam. This gives Harbour what that list hasn't got: the whole library as Steam's own interface has it (games that
aren't installed too, non-Steam games too, hidden ones left out), which of them can't be played just now because somebody
else in the Steam Family has every copy, Steam's pictures or the owner's own at a size for a TV, and what a game is about. The frontend reads the library and hands it over; the listener passes it on, to paired devices only.
It is also how a new TV gets in with one press on the PC rather than a PIN typed there.

Rubylight can list non-Steam games as well, but only every one Steam has, and with Unifideck those are mostly games that aren't
here. If the owner says so, it is kept told which to leave out.
"""

import asyncio
import contextlib
import hashlib
import json
import os
import re
import secrets
import subprocess
import time

import decky

import app_art
import game_info
import listener
import plugin_settings
import rubylight
import unifideck
from listener import Refused
from proc_env import user_env

_PAIR_WAIT = 120
_ABOUT_WAIT = 12
_LOOK_WAIT = 4
_LOOK_AGAIN = 8
_ART_AGAIN = 300
# How often to see whether a game from Unifideck came or went, and how long to leave Rubylight alone after it said no.
_KEEP_UP = 20
_LIST_AGAIN = 600
# After "Not now", the same device isn't asked about again for this long.
_PAIR_AGAIN = 120

_SHORTCUT = 1 << 31  # what Steam calls a non-Steam game is a number from here on

_TYPES = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"RIFF": "image/webp"}
# What a picture is made into for Harbour: ffmpeg filter, output.
_FIT = "scale='min({w},iw)':'min({h},ih)':force_original_aspect_ratio=decrease"
_MADE = {
    "cover": (_FIT.format(w=400, h=600), "jpg"),
    "wide": (_FIT.format(w=920, h=430), "jpg"),
    # Behind everything, so the middle of it: much wider than a TV, it would be low and soft if it were shown whole.
    "hero": ("crop='min(iw,ih*16/9)':'min(ih,iw*9/16)',scale='min(1920,iw)':-2", "jpg"),
    # A logo keeps its see-through parts. ffmpeg fills them in when a PNG has a palette, unless it's told what to work in. What's under
    # them has a colour of its own that nobody is meant to see, and multiplied first it doesn't run into the rim.
    "logo": ("format=gbrap,premultiply=inplace=1," + _FIT.format(w=800, h=400) + ",unpremultiply=inplace=1,format=rgba", "png"),
}


def make_picture(source: str, target: str, how: str) -> bool:
    """Has ffmpeg make `target` from `source`. SteamOS comes with ffmpeg; without it there are only the originals."""
    made = f"{target}.tmp{os.path.splitext(target)[1]}"
    try:
        done = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", source, "-frames:v", "1", "-vf", how,
             *(["-q:v", "4", "-pix_fmt", "yuvj420p"] if target.endswith(".jpg") else []), made],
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


class Games:
    def __init__(self, loop: asyncio.AbstractEventLoop, settings):
        self._loop = loop
        self._settings = settings  # () -> the plugin's settings
        self._dir = os.path.join(
            getattr(decky, "DECKY_PLUGIN_RUNTIME_DIR", None) or decky.DECKY_PLUGIN_SETTINGS_DIR, "games"
        )
        self._sent = []  # the library as the frontend sent it
        self.library = []  # the same, but with what is installed put right
        self.collections = []  # the owner's own, and their favourites: {"name", "games": ids}
        self.hidden = []  # what Rubylight knows the hidden ones by: it lists those that are installed all the same
        self._taken = (float("-inf"), {})  # when it was looked at, {id of a game with no copy left just now: who has the last}
        self._looking = asyncio.Lock()
        self._by_id = {}
        self.unifideck = unifideck.Unifideck()
        self._list = {}  # what was done to Rubylight's list, so that it can be undone. Nothing: nothing
        self._listed = None  # what it was last told
        self._listing = asyncio.Lock()
        self._list_trouble = ("", 0.0)  # what is wrong, and until when to leave it alone
        self._keeping_up = None
        self._steam = False  # whether the frontend has spoken: it can be asked things
        self._told = (None, 0.0, b"", "")  # (library, when, the answer, its mark)
        self._making = asyncio.Semaphore(4)
        self._asked = {}  # token -> Future, answers from the frontend
        self._pairing = False
        self._turned_down = {}  # address -> until when
        self.info = game_info.GameInfo(os.path.join(self._dir, "about.json"), self._ask_steam_about)
        self.host = rubylight.Host()
        self.listener = listener.Listener(
            {
                ("GET", ""): (self._hello, "anyone"),
                ("GET", "library"): (self._library, "paired"),
                ("GET", "now"): (self._now, "paired"),
                ("GET", "art"): (self._art, "paired"),
                ("GET", "about"): (self._about, "paired"),
                ("POST", "pair"): (self._pair, "anyone"),
            },
            self.host,
        )
        self._load()

    # -- on and off ----------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return bool(self._settings().get("games_enabled"))

    @property
    def pairs(self) -> bool:
        """Whether a press here can let a TV in. It takes the sign-in for Rubylight's page, so only if the owner says so."""
        return bool(self._settings().get("games_pairing")) and self.host.signed_in()

    @property
    def lists(self) -> bool:
        """Whether Rubylight's list is to have the non-Steam games that are here."""
        return self.enabled and bool(self._settings().get("games_shortcuts"))

    async def start(self):
        if self.enabled:
            await self.listener.start()
        if self._keeping_up is None:
            self._keeping_up = self._loop.create_task(self._keep_up())

    async def stop(self):
        if self._keeping_up is not None:
            self._keeping_up.cancel()
            self._keeping_up = None
        await self.listener.stop()

    async def forget(self):
        """The plugin is being removed: Rubylight's list goes back to what it was."""
        self._settings()["games_shortcuts"] = False
        await self._tell_rubylight()

    async def turn(self, on: bool):
        plugin_settings.save({"games_enabled": bool(on)})
        self._settings()["games_enabled"] = bool(on)
        if on:
            await self.listener.start()
            await decky.emit("games_read")
        else:
            await self.listener.stop()
        await self._tell_rubylight()
        await self._tell()

    async def turn_pairing(self, on: bool):
        plugin_settings.save({"games_pairing": bool(on)})
        self._settings()["games_pairing"] = bool(on)
        await self._tell()

    async def turn_shortcuts(self, on: bool):
        plugin_settings.save({"games_shortcuts": bool(on)})
        self._settings()["games_shortcuts"] = bool(on)
        await self._run(self.unifideck.look)
        await self._tell_rubylight()
        await self._tell()

    def state(self) -> dict:
        """For the panel."""
        return {
            "enabled": self.enabled,
            "library": len(self.library),
            "installed": sum(1 for g in self.library if g["installed"]),
            "trouble": self.listener.error if self.enabled else "",
            "can_pair": self.host.signed_in(),
            "pairing": self.pairs,
            "shortcuts": self.lists,
            "listing": self._how_the_list_is(),
        }

    async def _tell(self):
        await decky.emit("games_changed", self.state())

    def _run(self, work, *args):
        return self._loop.run_in_executor(None, work, *args)

    # -- the library ---------------------------------------------------------
    def _load(self):
        self.unifideck.look()
        try:
            with open(os.path.join(self._dir, "library.json")) as f:
                kept = json.load(f)
            self._take(kept["games"], kept["hidden"], kept.get("collections"))
        except (OSError, ValueError, KeyError, TypeError):
            pass  # the first time
        try:
            with open(os.path.join(self._dir, "list.json")) as f:
                kept = json.load(f)
            self._list = {"was": kept["was"], "ours": [int(a) for a in kept["ours"]], "gone": [int(a) for a in kept["gone"]]}
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def _take(self, games, hidden, collections):
        library, missing = [], self.unifideck.missing
        for g in games:
            game_id = str(g["id"])
            if re.fullmatch(r"[1-9]\d{0,19}", game_id) and str(g["name"]).strip():
                library.append({**g, "id": game_id, "name": str(g["name"]).strip(),
                                "installed": bool(g.get("installed")) and (bool(g.get("steam")) or g["app"] not in missing)})
        self._sent = games
        self.library = library
        self.hidden = sorted({int(app) for app in hidden})
        self._by_id = {g["id"]: g for g in library}
        self.collections = self._sort_out(collections)

    def _sort_out(self, collections) -> list:
        """Those with something in them, of the games that are here. One that's called the same as another is one with it."""
        found = {}
        for c in collections or ():
            name = " ".join(str(c["name"]).split())[:80]
            games = [g for g in map(str, c["games"]) if g in self._by_id]
            if name and games:
                found.setdefault(name, {}).update(dict.fromkeys(games))
        return [{"name": name, "games": list(games)} for name, games in found.items()]

    async def set_library(self, games, hidden=(), collections=()) -> None:
        """From the frontend: every game Steam shows, whenever something about them changed, which it has been told to hide, and
        the collections they're in."""
        self._steam = True
        if not isinstance(games, list) or not games and self.library:
            return  # Steam is still loading
        await self._run(self.unifideck.look)
        if self._changed(games, hidden or (), collections or ()):
            await self._run(self._write, "library.json", {"games": self.library, "hidden": self.hidden, "collections": self.collections})
            await self._tell()

    def _changed(self, games, hidden, collections) -> bool:
        before = self.library, self.hidden, self.collections
        self._take(games, hidden, collections)
        if (self.library, self.hidden, self.collections) == before:
            return False
        self._told = (None, 0.0, b"", "")
        return True

    def _write(self, name: str, data):
        os.makedirs(self._dir, exist_ok=True)
        path = os.path.join(self._dir, name)
        with open(path + ".tmp", "w") as f:
            json.dump(data, f)
        os.replace(path + ".tmp", path)

    # -- Rubylight's list ----------------------------------------------------
    async def _keep_up(self):
        """Has Unifideck put a game on the PC or taken one off, and is Rubylight's list still right?"""
        last = None
        while True:
            try:
                if await self._run(self.unifideck.look) and self._changed(self._sent, self.hidden, self.collections):
                    await self._tell()
                now = self._to_leave_out()
                # Steam and Unifideck take a while to start, and to put a game on: only what stays so counts.
                wrong = now != self._listed or now is None and self._list
                if now == last and wrong and time.monotonic() > self._list_trouble[1]:
                    await self._tell_rubylight()
                    await self._tell()
                last = now
            except Exception:
                decky.logger.exception("Games: keeping up with Unifideck failed")
            await asyncio.sleep(_KEEP_UP)

    def _to_leave_out(self):
        """(which non-Steam games Rubylight is to leave out, which of those are Unifideck's). None: it isn't to list any for us."""
        if not self.lists:
            return None
        known, gone = self.unifideck.games or {}, self.unifideck.missing
        # One that Unifideck no longer speaks of hasn't come here for that: its shop may only be signed out.
        here = {g["app"] for g in self.library}
        gone |= {app for app in self._list.get("gone", ()) if app not in known and app in here}
        return gone | {app for app in self.hidden if app >= _SHORTCUT}, gone

    async def _tell_rubylight(self) -> None:
        async with self._listing:
            now = self._to_leave_out()
            try:
                if now is not None and self.unifideck.games is None and not self._list.get("gone"):
                    raise rubylight.Trouble("Unifideck's list of games can't be read, so nothing was changed")
                if now is not None and not self._sent:
                    raise rubylight.Trouble("Steam's library hasn't been read yet")
                if now is not None or self._list:
                    await self._run(self._match, now)
                self._listed, self._list_trouble = now, ("", 0.0)
            except rubylight.Trouble as exc:
                self._list_trouble = (str(exc), time.monotonic() + _LIST_AGAIN)
                decky.logger.warning(f"Games: Rubylight's list: {exc}")

    def _match(self, now) -> None:
        """Rubylight's list as it should be `now`, or for None as it was. What the owner had it leave out stays out."""
        out, gone = now or ((), ())
        on, left_out = self.host.shortcuts()
        done = self._list or {"was": on, "ours": []}
        ours = {str(app) for app in done["ours"]}
        # Ours are only ever numbers by themselves.
        theirs = [e for e in left_out if isinstance(e, dict) or str(e) not in ours]
        new = sorted(app for app in out if str(app) not in {str(e) for e in theirs})
        want = (True if now else done["was"]), theirs + [str(app) for app in new]
        # Written down before it is done, or after a crash it would look like the owner's.
        self._keep_list({"was": done["was"], "ours": sorted({*done["ours"], *new}), "gone": sorted(gone)})
        if (on, [str(e) for e in left_out]) != (want[0], [str(e) for e in want[1]]):
            self.host.set_shortcuts(*want)
            decky.logger.info(f"Games: Rubylight lists the non-Steam games but {len(new)}" if now else "Games: Rubylight's list is as it was")
        self._keep_list({"was": done["was"], "ours": new, "gone": sorted(gone)} if now else {})

    def _keep_list(self, done: dict) -> None:
        self._list = done
        if done:
            self._write("list.json", done)
        else:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(os.path.join(self._dir, "list.json"))

    def _how_the_list_is(self) -> str:
        """For the panel."""
        if self._list_trouble[0] or not self.lists:
            return self._list_trouble[0]
        if self._listed is None:
            return ""
        shortcuts = [g for g in self.library if not g.get("steam")]
        out = sum(1 for g in shortcuts if g["app"] in self._listed[0])
        return f"{len(shortcuts) - out} in Rubylight's list" + (f", and {out} left out as they aren't installed" if out else "")

    # -- Harbour -------------------------------------------------------------
    async def _hello(self, request, rest):
        if rest:
            raise Refused(404)
        return {"harbour": 2, "name": self._settings().get("device_name", ""), "pairs": self.pairs}

    async def _all(self):
        """Every game, with "app": Rubylight calls it steam:<app>, and "art": which pictures there are, and a mark that changes
        with them ("chl-1a2b3c": a cover, a hero and a logo). Then a mark for all of that together."""
        library, when, body, tag = self._told
        if library is not self.library or time.monotonic() - when > _ART_AGAIN:
            library, hidden, collections = self.library, self.hidden, self.collections
            pictures = await self._run(self._look_for_pictures, library)
            games = []
            for g in library:
                game = {"id": g["id"], "app": g["app"], "name": g["name"], "art": pictures.get(g["id"])}
                for key in ("sort", "installed", "played", "minutes", "released", "score", "couch", "steam"):
                    game[key] = g.get(key)
                games.append({k: v for k, v in game.items() if v})
            body = json.dumps({"games": games, "hidden": hidden, "collections": collections}, ensure_ascii=False, separators=(",", ":")).encode()
            tag = hashlib.sha256(body).hexdigest()[:20]
            if library is self.library:
                self._told = (library, time.monotonic(), body, tag)
        return body, tag

    async def _library(self, request, rest):
        body, tag = await self._all()
        if request.headers.get("if-none-match", "").strip('"') == tag:
            raise Refused(304)
        return body, "application/json", tag

    async def _now(self, request, rest):
        """What changes from one minute to the next, and whether the rest is still what it was."""
        return {"library": (await self._all())[1], "taken": await self._in_use()}

    async def _in_use(self) -> dict:
        """The games here that others in the Steam Family are playing every copy of, and who has the last. Only Steam knows."""
        async with self._looking:  # one look does for everybody who asks at about the same time
            if self._steam and time.monotonic() - self._taken[0] > _LOOK_AGAIN:
                said = await self._ask("games_taken", _LOOK_WAIT)
                taken = {str(k): " ".join(str(v or "").split())[:40] for k, v in said.items()} if isinstance(said, dict) else {}
                self._taken = (time.monotonic(), taken)
            return self._taken[1]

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
                    if kind == "logo":  # made another way since 0.12.1, and TVs keep what they have until this changes
                        marks.append(_MADE[kind][0])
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
        if not self._steam:
            return None
        return await self._ask("game_about", _ABOUT_WAIT, app)

    # -- letting a TV in -----------------------------------------------------
    async def _pair(self, request, rest):
        """Harbour is waiting for its number to be typed in here: ask, and one press does it."""
        data = request.json()
        pin, name = str(data.get("pin", "")), " ".join(re.sub(r"[^\w .,'()+&-]", " ", str(data.get("name", ""))).split())[:40]
        if not re.fullmatch(r"\d{4}", pin):
            raise Refused(400)
        if not self.pairs:
            return {"ok": False, "why": "off"}
        if self._pairing or self._turned_down.get(request.address, 0) > time.monotonic():
            raise Refused(429)
        if not self._steam:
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
                await self._run(self.host.let_in, pin, name or "Harbour", request.address.removeprefix("::ffff:"))
            except rubylight.Trouble as exc:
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
