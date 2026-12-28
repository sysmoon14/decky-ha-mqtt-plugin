"""The games: Steam's library in, Sunshine's list, covers and Harbour out. Run: python3 -B tests/test_games.py"""
import asyncio
import json
import os
import struct
import subprocess
import tempfile
import threading
import unittest
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import fakes  # noqa: F401  (first: it stands in for Decky)
import decky

import game_info
import games
import listener
import plugin_settings
import sunshine_api
import virtual_display

PORT = 47996
OVER = {"id": "2929250", "app": 2929250, "name": "over the hill", "installed": True, "steam": True, "played": 1792512801, "couch": True}
KART = {"id": "15013955706812366848", "app": 3495708971, "name": "Mario Kart World", "installed": True, "steam": False}
GONE = {"id": "1942280", "app": 1942280, "name": "Brotato", "installed": False, "steam": True, "cover": "a" * 40 + "/library_600x900.jpg"}


def picture(path: Path, size="300x450", colour="red"):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color={colour}:s={size}", "-frames:v", "1", str(path)], check=True)


def chunks(png: bytes):
    at = 8
    while at < len(png):
        n, kind = struct.unpack(">I4s", png[at : at + 8])
        body = png[at + 8 : at + 8 + n]
        assert zlib.crc32(kind + body) == struct.unpack(">I", png[at + 8 + n : at + 12 + n])[0]
        yield kind, body
        at += 12 + n


async def ask(method, path, key="", body=b"", more=""):
    """One request on its own line: (status, headers, body)."""
    reader, writer = await asyncio.open_connection("127.0.0.1", PORT)
    writer.write(f"{method} {path} HTTP/1.1\r\nHost: x\r\nConnection: close\r\nX-Harbour: {key}\r\nContent-Length: {len(body)}\r\n{more}\r\n".encode() + body)
    data = await asyncio.wait_for(reader.read(), 10)
    writer.close()
    head, _, rest = data.partition(b"\r\n\r\n")
    lines = head.decode().split("\r\n")
    return int(lines[0].split()[1]), dict(line.lower().split(": ", 1) for line in lines[1:]), rest


class GamesTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.settings = {**plugin_settings.DEFAULTS, "games_enabled": True, "device_name": "Snug PC"}
        self.given = []

        async def give(folder):
            self.given.append(folder)
            if folder is None:
                return {"games": 0, "changed": True, "names": {}}
            listed = json.loads(Path(folder, "games.json").read_text())["games"]
            return {"games": len(listed), "changed": True, "names": {g["id"]: g["name"] for g in listed}}

        for what in (
            mock.patch.multiple(decky, DECKY_USER_HOME=str(self.home), DECKY_PLUGIN_SETTINGS_DIR=str(self.home / "set")),
            mock.patch.object(plugin_settings, "SETTINGS_FILE", str(self.home / "set/settings.json")),
            mock.patch.object(virtual_display, "give_games", give),
            mock.patch.object(sunshine_api, "read_list_again", mock.Mock(return_value=True)),
            mock.patch.object(listener, "PORT", PORT),
        ):
            what.start()
            self.addCleanup(what.stop)
        self.grid = self.home / ".local/share/Steam/userdata/1/config/grid"
        self.cache = self.home / ".local/share/Steam/appcache/librarycache"
        picture(self.cache / "2929250/abc/library_600x900.jpg")
        picture(self.grid / "3495708971p.png", colour="blue")
        picture(self.grid / "3495708971_hero.png", "3840x1240")
        picture(self.grid / "3495708971_logo.png", "1600x400")
        fakes.emitted.clear()
        self.games = games.Games(asyncio.get_running_loop(), lambda: self.settings)
        self.games.listener._port = PORT
        await self.games.start()
        self.addAsyncCleanup(self.games.stop)
        self.key = self.settings["harbour_key"]

    async def until(self, true, seconds=5):
        for _ in range(int(seconds * 50)):
            if true():
                return
            await asyncio.sleep(0.02)
        self.fail("it never happened")

    async def fill(self, *library):
        await self.games.set_library([dict(g) for g in library])
        await self.games.sync()

    # -- Sunshine's list --
    async def test_installed_games_go_in_the_list_with_covers(self):
        await self.fill(OVER, KART, GONE)
        folder = Path(self.given[-1])
        self.assertEqual([g["id"] for g in json.loads((folder / "games.json").read_text())["games"]], [OVER["id"], KART["id"]])
        png = (folder / f"{KART['id']}.png").read_bytes()
        found = dict(chunks(png))
        self.assertEqual(struct.unpack(">II", found[b"IHDR"][:8]), (600, 900))
        word, _, note = found[b"tEXt"].partition(b"\0")
        self.assertEqual((word, json.loads(note)), (b"Harbour", {"game": KART["id"], "port": PORT, "key": self.key}))
        self.assertEqual(subprocess.run(["ffmpeg", "-v", "error", "-i", str(folder / f"{KART['id']}.png"), "-f", "null", "-"], capture_output=True).stderr, b"")
        self.assertFalse((folder / f"{GONE['id']}.png").exists())
        sunshine_api.read_list_again.assert_called_with(47989)

    async def test_a_cover_is_only_made_again_when_its_picture_changed(self):
        await self.fill(OVER, KART)
        cover = Path(self.given[-1], f"{KART['id']}.png")
        first = cover.stat().st_mtime_ns
        await self.games.sync()
        self.assertEqual(cover.stat().st_mtime_ns, first)
        picture(self.grid / "3495708971p.png", colour="green")
        await self.games.sync()
        self.assertNotEqual(cover.stat().st_mtime_ns, first)
        await self.fill(OVER)
        self.assertFalse(cover.exists())

    async def test_the_library_outlives_a_restart_and_an_empty_answer(self):
        await self.fill(OVER, KART)
        await self.games.set_library([])
        self.assertEqual(len(self.games.library), 2)
        again = games.Games(asyncio.get_running_loop(), lambda: self.settings)
        self.assertEqual([g["name"] for g in again.library], ["over the hill", "Mario Kart World"])

    async def test_odd_ids_and_names_are_left_out(self):
        await self.fill(OVER, {**KART, "id": "../../x"}, {**KART, "name": "  "})
        self.assertEqual([g["id"] for g in self.games.library], [OVER["id"]])

    async def test_switching_off_takes_them_away_and_stops_listening(self):
        await self.fill(OVER)
        await self.games.turn(False)
        self.assertIsNone(self.given[-1])
        self.assertFalse(json.loads((self.home / "set/settings.json").read_text())["games_enabled"])
        with self.assertRaises(OSError):
            await ask("GET", "/")
        await self.games.turn(True)
        self.assertEqual((await ask("GET", "/"))[0], 200)

    # -- playing --
    async def test_play_holds_until_the_game_is_over(self):
        await self.fill(OVER, KART)
        fakes.emitted.clear()
        line = asyncio.create_task(ask("POST", f"/play/{KART['id']}"))
        await self.until(lambda: ("game_play", KART["id"], KART["app"]) in fakes.emitted)
        await asyncio.sleep(0.2)
        self.assertFalse(line.done())
        self.assertEqual(self.games.pending(), [[KART["id"], KART["app"]]])
        await self.games.game_over(KART["id"])
        status, _, body = await line
        self.assertEqual((status, body.endswith(b"0\r\n\r\n")), (200, True))
        self.assertEqual(self.games.pending(), [])

    async def test_a_line_that_drops_closes_nothing(self):
        await self.fill(KART)
        fakes.emitted.clear()
        _, writer = await asyncio.open_connection("127.0.0.1", PORT)
        writer.write(f"POST /play/{KART['id']} HTTP/1.1\r\nX-Harbour: 1\r\n\r\n".encode())
        await self.until(lambda: self.games.pending())
        writer.close()
        await asyncio.sleep(0.2)
        self.assertEqual([e[0] for e in fakes.emitted if e[0].startswith("game_")], ["game_play"])
        self.assertEqual((await ask("POST", f"/close/{KART['id']}"))[0], 200)
        self.assertIn(("game_close", KART["id"], KART["app"]), fakes.emitted)
        self.assertEqual(self.games.pending(), [])

    async def test_the_plugin_going_away_is_not_the_game_being_over(self):
        await self.fill(KART)
        line = asyncio.create_task(ask("POST", f"/play/{KART['id']}"))
        await self.until(lambda: self.games.pending())
        await self.games.stop()
        self.assertFalse((await line)[2].endswith(b"0\r\n\r\n"))

    async def test_unknown_games_and_no_steam(self):
        self.assertEqual((await ask("POST", "/play/1"))[0], 404)
        self.games._take([KART])
        with mock.patch.object(games, "_STEAM_WAIT", 0.1):
            self.assertEqual((await ask("POST", f"/play/{KART['id']}"))[0], 503)

    async def test_only_this_machine_can_start_games(self):
        await self.fill(KART)
        with mock.patch.object(listener.Request, "local", False):
            self.assertEqual((await ask("POST", f"/play/{KART['id']}"))[0], 403)
            self.assertEqual((await ask("POST", f"/close/{KART['id']}"))[0], 403)

    # -- Harbour --
    async def test_the_library_needs_the_key(self):
        await self.fill(OVER, KART, GONE)
        self.assertEqual((await ask("GET", "/library", "wrong"))[0], 401)
        self.assertEqual((await ask("GET", f"/art/{KART['id']}/hero", ""))[0], 401)
        status, headers, body = await ask("GET", "/library", self.key)
        self.assertEqual(status, 200)
        over, kart, gone = json.loads(body)["games"]
        self.assertEqual((over["name"], over["in"], over["installed"], over["steam"], over["couch"], over["played"]),
                         ("over the hill", "over the hill", True, True, True, 1792512801))
        self.assertEqual((kart["in"], kart["art"].split("-")[0], "steam" in kart), ("Mario Kart World", "chl", False))
        self.assertEqual((gone.get("in"), gone.get("installed"), gone["art"].split("-")[0]), (None, None, "c"))
        self.assertEqual((await ask("GET", "/library", self.key, more=f"If-None-Match: {headers['etag']}\r\n"))[0], 304)

    async def test_pictures_come_at_a_size_for_a_tv(self):
        await self.fill(OVER, KART, GONE)
        for kind, size, start in (("cover", "300,450", b"\xff\xd8"), ("hero", "1920,620", b"\xff\xd8"), ("logo", "800,200", b"\x89PNG")):
            status, headers, body = await ask("GET", f"/art/{KART['id']}/{kind}", self.key)
            self.assertEqual((status, body.startswith(start)), (200, True), kind)
            (self.home / "got").write_bytes(body)
            seen = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(self.home / "got")],
                                  capture_output=True, text=True).stdout.strip()
            self.assertEqual(seen, size, kind)
        self.assertEqual((await ask("GET", f"/art/{OVER['id']}/hero", self.key))[0], 404)
        self.assertEqual((await ask("GET", f"/art/{KART['id']}/../../x", self.key))[0], 404)
        with mock.patch.object(game_info, "_fetch", return_value=b"\xff\xd8\xffcover") as fetch:
            for _ in range(2):
                self.assertEqual((await ask("GET", f"/art/{GONE['id']}/cover", self.key))[2], b"\xff\xd8\xffcover")
            fetch.assert_called_once()

    async def test_no_header_no_answer(self):
        reader, writer = await asyncio.open_connection("127.0.0.1", PORT)
        writer.write(b"GET / HTTP/1.1\r\n\r\n")
        self.assertIn(b"404", await reader.readline())
        writer.close()
        for junk in (b"\x16\x03\x01\x02\x00\r\n\r\n", b"GET / HTTP/1.1\r\nX-Harbour: 1\r\nContent-Length: 99999999\r\n\r\n", b"x" * 40000):
            reader, writer = await asyncio.open_connection("127.0.0.1", PORT)
            writer.write(junk)
            try:
                self.assertNotIn(b"200", await asyncio.wait_for(reader.read(), 5))
            except ConnectionError:
                pass
            writer.close()
        self.assertEqual((await ask("GET", "/"))[0], 200)

    async def test_about_asks_steam_once(self):
        await self.fill(OVER)
        line = asyncio.create_task(ask("GET", f"/about/{OVER['id']}", self.key))
        await self.until(lambda: any(e[0] == "game_about" for e in fakes.emitted))
        token, app = next(e[1:] for e in fakes.emitted if e[0] == "game_about")
        self.assertEqual(app, OVER["app"])
        await self.games.answer(token, {"text": "Drive.", "by": "Funselektor", "tags": ["Co-op"], "odd": 1})
        self.assertEqual(json.loads((await line)[2]), {"text": "Drive.", "by": "Funselektor", "tags": ["Co-op"]})
        self.assertEqual(json.loads((await ask("GET", f"/about/{OVER['id']}", self.key))[2])["by"], "Funselektor")

    # -- pairing --
    async def pair(self, answer, **body):
        self.games._steam.set()
        fakes.emitted.clear()
        line = asyncio.create_task(ask("POST", "/pair", body=json.dumps({"pin": "0412", "name": "Snug <TV>", **body}).encode()))
        await self.until(lambda: line.done() or any(e[0] == "pair_ask" for e in fakes.emitted))
        for e in list(fakes.emitted):
            if e[0] == "pair_ask":
                self.assertEqual(e[2:], ("Snug TV", "0412"))
                await self.games.answer(e[1], answer)
        status, _, body = await line
        return status, json.loads(body) if status == 200 else None

    async def test_one_press_lets_a_tv_in(self):
        with mock.patch.object(sunshine_api, "signed_in", return_value=True), mock.patch.object(sunshine_api, "pair") as pair:
            self.assertEqual(await self.pair(True), (200, {"ok": True}))
            pair.assert_called_once_with(47989, "0412", "Snug TV", "127.0.0.1")
            self.assertEqual(await self.pair(True, pin="12345"), (400, None))
            pair.side_effect = sunshine_api.Trouble("Try again")
            self.assertEqual(await self.pair(True), (200, {"ok": False, "why": "Try again"}))
            self.assertIn(("pair_failed", "Try again"), fakes.emitted)

    async def test_not_now_is_not_asked_again_at_once(self):
        with mock.patch.object(sunshine_api, "signed_in", return_value=True), mock.patch.object(sunshine_api, "pair") as pair:
            self.assertEqual(await self.pair(False), (200, {"ok": False, "why": "no"}))
            self.assertEqual((await self.pair(True))[0], 429)
            pair.assert_not_called()

    async def test_no_question_without_a_sign_in(self):
        with mock.patch.object(sunshine_api, "signed_in", return_value=False):
            self.assertEqual(await self.pair(True), (200, {"ok": False, "why": "sign-in"}))


class AboutTest(unittest.TestCase):
    def test_titles(self):
        for a, b in (("Mario Kart™ World", "mario kart world"), ("Hades - Game of the Year Edition", "Hades"), ("Death Stranding (2019)", "DEATH STRANDING"),
                     ("Ratchet & Clank", "Ratchet and Clank"), ("Pokémon Pokopia", "Pokemon Pokopia")):
            self.assertEqual(game_info.plain(a), game_info.plain(b))
        self.assertNotEqual(game_info.plain("Portal"), game_info.plain("Portal 2"))

    def test_store(self):
        items = json.dumps({"items": [{"id": 1, "name": "Portal 2"}, {"id": 2, "name": "Portal"}]}).encode()
        details = json.dumps({"2": {"success": True, "data": {"short_description": "A &quot;puzzle&quot; <b>game</b>", "developers": ["Valve"], "genres": [{"description": "Puzzle"}]}}}).encode()
        with mock.patch.object(game_info, "_fetch", side_effect=[items, details, items]):
            self.assertEqual(game_info.find_in_store("Portal"), 2)
            self.assertEqual(game_info.store_about(2), {"text": 'A "puzzle" game', "by": "Valve", "tags": ["Puzzle"]})
            self.assertIsNone(game_info.find_in_store("Halo"))

    def test_wikipedia_only_about_games(self):
        def page(text):
            return json.dumps({"query": {"pages": [{"extract": text}]}}).encode()

        world = "Mario Kart World is a 2025 kart racing game developed by Nintendo EPD. " + "It sold well. " * 60
        with mock.patch.object(game_info, "_fetch", side_effect=[page(world)]):
            found = game_info.find_in_wikipedia("Mario Kart World")
        self.assertTrue(found["text"].startswith("Mario Kart World is a 2025") and found["text"].endswith("well.") and len(found["text"]) < 450)
        with mock.patch.object(game_info, "_fetch", side_effect=[page("Celeste is a given name."), page("")]):
            self.assertIsNone(game_info.find_in_wikipedia("Celeste"))


class SunshineTest(unittest.TestCase):
    """Against a stand-in with the answers of both kinds of Sunshine."""

    def setUp(self):
        self.said, test = [], self

        class Page(BaseHTTPRequestHandler):
            def answer(self):
                size = int(self.headers.get("Content-Length") or 0)
                test.said.append((self.command, self.path, json.loads(self.rfile.read(size) or b"null"), self.headers["Authorization"]))
                reply = test.replies.get((self.command, self.path))
                self.send_response(200 if reply is not None else 404)
                self.end_headers()
                self.wfile.write(json.dumps(reply or {}).encode())

            do_GET = do_POST = answer

            def log_message(self, *a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_port - 1
        self.replies = {}
        home = Path(tempfile.mkdtemp())
        keep = home / "homebrew/settings/Decky Sunshine"
        keep.mkdir(parents=True)
        (keep / "decky-sunshine.json").write_text(json.dumps({"lastAuthHeader": "Basic eDp5"}))
        for what in (mock.patch.object(decky, "DECKY_USER_HOME", str(home)),
                     mock.patch.object(sunshine_api.urllib.request, "Request", lambda url, **k: PLAIN(url.replace("https:", "http:"), **k))):
            what.start()
            self.addCleanup(what.stop)

    def test_new_pairing_picks_the_tv_that_is_waiting(self):
        self.replies = {("GET", "/api/pin"): {"pairings": [{"id": "a", "address": "10.0.0.8"}, {"id": "b", "address": "::ffff:10.0.0.9"}]}, ("POST", "/api/pin"): {"status": True}}
        sunshine_api.pair(self.port, "0412", "TV", "10.0.0.9")
        self.assertEqual(self.said[-1], ("POST", "/api/pin", {"pairing_id": "b", "pin": "0412", "name": "TV"}, "Basic eDp5"))
        with self.assertRaises(sunshine_api.Trouble):
            sunshine_api.pair(self.port, "0412", "TV", "10.0.0.7")

    def test_old_pairing(self):
        self.replies = {("POST", "/api/pin"): {"status": "true"}}
        sunshine_api.pair(self.port, "0412", "TV", "10.0.0.9")
        self.assertEqual(self.said[-1][2], {"pin": "0412", "name": "TV"})
        self.replies = {("POST", "/api/pin"): {"status": False}}
        with self.assertRaises(sunshine_api.Trouble):
            sunshine_api.pair(self.port, "0412", "TV", "10.0.0.9")

    def test_only_an_old_sunshine_needs_a_nudge(self):
        apps = [{"name": "Desktop"}, {"name": "Kart", "cmd": "bash /home/deck/.config/streamdisplay/play.sh 5"}]
        self.replies = {("GET", "/api/config"): {"version": "2026.516.143833"}, ("GET", "/api/apps"): {"apps": apps}, ("POST", "/api/apps"): {"status": True}}
        self.assertTrue(sunshine_api.read_list_again(self.port))
        self.assertEqual(self.said[-1][2], {**apps[1], "index": 1})
        self.replies[("GET", "/api/config")] = {"version": "2026.1227.43211"}
        self.assertFalse(sunshine_api.read_list_again(self.port))


PLAIN = sunshine_api.urllib.request.Request

if __name__ == "__main__":
    unittest.main()
