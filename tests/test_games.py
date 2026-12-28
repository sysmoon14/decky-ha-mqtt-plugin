"""The games: Steam's library in, Harbour out, for devices paired with Rubylight. Run: python3 -B tests/test_games.py"""
import asyncio
import json
import os
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import fakes  # noqa: F401  (first: it stands in for Decky)
import decky

import game_info
import games
import listener
import plugin_settings
import rubylight

PORT = 20000 + os.getpid() % 12000  # several runs at once don't meet
OVER = {"id": "2929250", "app": 2929250, "name": "over the hill", "installed": True, "steam": True, "played": 1792512801, "couch": True}
KART = {"id": "15013955706812366848", "app": 3495708971, "name": "Mario Kart World", "installed": True, "steam": False}
GONE = {"id": "1942280", "app": 1942280, "name": "Brotato", "installed": False, "steam": True, "cover": "a" * 40 + "/library_600x900.jpg"}


def picture(path: Path, size="300x450", colour="red"):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color={colour}:s={size}", "-frames:v", "1", str(path)], check=True)


def certificate(folder: Path, name: str, subject="NVIDIA GameStream Client", *more) -> Path:
    """One that signs itself, as Moonlight's and Harbour's do: they all have the same name."""
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", "3650", "-subj", f"/CN={subject}",
                    "-keyout", str(folder / f"{name}.key"), "-out", str(folder / f"{name}.pem"), *more], check=True, capture_output=True)
    return folder / f"{name}.pem"


KEYS = Path(tempfile.mkdtemp())
for one in ("pc", "tv", "thor", "stranger"):
    certificate(KEYS, one, "Sunshine Gamestream Host" if one == "pc" else "NVIDIA GameStream Client")
certificate(KEYS, "page", "Rubylight", "-addext", "subjectAltName=DNS:localhost")


def device(name, **more):
    return {"name": name, "uuid": name, "cert": (KEYS / f"{name}.pem").read_text(), "perm": 0x07131F00, "enabled": True, **more}


def rubylight_has(home: Path, *devices, port=48123):
    folder = home / ".config/rubylight"
    (folder / "credentials").mkdir(parents=True, exist_ok=True)
    for here, there in (("pc.pem", "cacert.pem"), ("pc.key", "cakey.pem"), ("page.pem", "console-root.pem")):
        shutil.copy(KEYS / here, folder / "credentials" / there)
    (folder / "sunshine.conf").write_text(f"port = {port}\nsunshine_name = PC\n")
    (folder / "sunshine_state.tmp").write_text(json.dumps({"username": "x", "root": {"uniqueid": "y", "named_devices": list(devices)}}))
    (folder / "sunshine_state.tmp").replace(folder / "sunshine_state.json")
    return folder


def line_as(who):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.load_verify_locations(KEYS / "pc.pem")  # it must be Rubylight's own certificate
    if who:
        context.load_cert_chain(KEYS / f"{who}.pem", KEYS / f"{who}.key")
    return asyncio.open_connection("127.0.0.1", PORT, ssl=context)


async def ask(method, path, who="tv", body=b"", more="X-Harbour: 1\r\n"):
    """One request on its own line: (status, headers, body)."""
    reader, writer = await line_as(who)
    writer.write(f"{method} {path} HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: {len(body)}\r\n{more}\r\n".encode() + body)
    data = await asyncio.wait_for(reader.read(), 10)
    writer.close()
    head, _, rest = data.partition(b"\r\n\r\n")
    lines = head.decode().split("\r\n")
    return int(lines[0].split()[1]), dict(line.lower().split(": ", 1) for line in lines[1:]), rest


class GamesTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.settings = {**plugin_settings.DEFAULTS, "games_enabled": True, "device_name": "Snug PC"}
        rubylight_has(self.home, device("thor"), device("tv"))
        for what in (
            mock.patch.multiple(decky, DECKY_USER_HOME=str(self.home), DECKY_PLUGIN_SETTINGS_DIR=str(self.home / "set")),
            mock.patch.object(plugin_settings, "SETTINGS_FILE", str(self.home / "set/settings.json")),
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

    async def until(self, true, seconds=5):
        for _ in range(int(seconds * 50)):
            if true():
                return
            await asyncio.sleep(0.02)
        self.fail("it never happened")

    async def fill(self, *library, hidden=()):
        await self.games.set_library([dict(g) for g in library], hidden)

    # -- the library --
    async def test_the_library_outlives_a_restart_and_an_empty_answer(self):
        await self.fill(OVER, KART)
        await self.games.set_library([])
        self.assertEqual(len(self.games.library), 2)
        again = games.Games(asyncio.get_running_loop(), lambda: self.settings)
        self.assertEqual([g["name"] for g in again.library], ["over the hill", "Mario Kart World"])

    async def test_odd_ids_and_names_are_left_out(self):
        await self.fill(OVER, {**KART, "id": "../../x"}, {**KART, "name": "  "})
        self.assertEqual([g["id"] for g in self.games.library], [OVER["id"]])

    async def test_switching_off_stops_listening(self):
        await self.games.turn(False)
        self.assertFalse(json.loads((self.home / "set/settings.json").read_text())["games_enabled"])
        with self.assertRaises(OSError):
            await ask("GET", "/")
        await self.games.turn(True)
        self.assertEqual((await ask("GET", "/"))[0], 200)

    async def test_without_rubylight_it_says_so(self):
        await self.games.stop()
        shutil.rmtree(self.home / ".config/rubylight")
        await self.games.start()
        self.assertIn("Rubylight", self.games.state()["trouble"])
        self.assertFalse(self.games.listener.running)

    # -- who may ask --
    async def test_only_paired_devices_see_the_library(self):
        await self.fill(OVER, KART)
        for who in ("tv", "thor"):
            self.assertEqual((await ask("GET", "/library", who))[0], 200, who)
        for path in ("/library", f"/art/{KART['id']}/hero", f"/about/{KART['id']}"):
            self.assertEqual((await ask("GET", path, None))[0], 401)
        with self.assertRaises((ssl.SSLError, OSError, IndexError)):
            await ask("GET", "/", "stranger")

    async def test_pairing_and_taking_off_count_at_once(self):
        await self.fill(OVER)
        reader, writer = await line_as("tv")
        rubylight_has(self.home, device("thor"), device("stranger"))
        self.assertEqual((await ask("GET", "/library", "stranger"))[0], 200)
        self.assertEqual((await ask("GET", "/library", "tv"))[0], 401)
        writer.write(b"GET /library HTTP/1.1\r\nX-Harbour: 1\r\n\r\n")  # nor does an old line help
        self.assertIn(b"401", await reader.readline())
        writer.close()

    async def test_devices_that_may_not_see_the_games(self):
        await self.fill(OVER)
        for no in ({"enabled": False}, {"enabled": "false"}, {"perm": 0}, {"perm": "50331648", "enabled": 0}, {"invited_guest": {"until": 9e9}}):
            rubylight_has(self.home, device("tv", **no))
            self.assertEqual((await ask("GET", "/library"))[0], 401, no)
        rubylight_has(self.home, device("tv", perm="50331648"))
        self.assertEqual((await ask("GET", "/library"))[0], 200)
        (self.home / ".config/rubylight/sunshine_state.json").write_text("{")
        self.assertEqual((await ask("GET", "/library"))[0], 401)

    # -- Harbour --
    async def test_the_whole_library(self):
        await self.fill(OVER, KART, GONE)
        status, headers, body = await ask("GET", "/library")
        self.assertEqual(status, 200)
        over, kart, gone = json.loads(body)["games"]
        self.assertEqual((over["name"], over["installed"], over["steam"], over["couch"], over["played"]), ("over the hill", True, True, True, 1792512801))
        self.assertEqual((kart["id"], kart["app"], kart["art"].split("-")[0], "steam" in kart), (KART["id"], KART["app"], "chl", False))
        self.assertEqual((gone.get("installed"), gone["art"].split("-")[0]), (None, "c"))
        self.assertEqual((await ask("GET", "/library", more=f"X-Harbour: 1\r\nIf-None-Match: {headers['etag']}\r\n"))[0], 304)

    async def test_hidden_ones_are_told_apart(self):
        """Rubylight lists them, so Harbour has to know which to leave out."""
        await self.fill(OVER, hidden=[570, 400])
        first = await ask("GET", "/library")
        self.assertEqual(json.loads(first[2])["hidden"], [400, 570])
        again = games.Games(asyncio.get_running_loop(), lambda: self.settings)
        self.assertEqual(again.hidden, [400, 570])
        await self.fill(OVER, hidden=[570])
        status, headers, body = await ask("GET", "/library", more=f"X-Harbour: 1\r\nIf-None-Match: {first[1]['etag']}\r\n")
        self.assertEqual((status, json.loads(body)["hidden"]), (200, [570]))

    async def now(self, taken):
        fakes.emitted.clear()
        line = asyncio.create_task(ask("GET", "/now"))
        await self.until(lambda: any(e[0] == "games_taken" for e in fakes.emitted))
        await self.games.answer(next(e[1] for e in fakes.emitted if e[0] == "games_taken"), taken)
        return json.loads((await line)[2])

    async def test_what_is_so_just_now(self):
        await self.fill(OVER, KART)
        tag = (await ask("GET", "/library"))[1]["etag"].strip('"')
        # Steam's own interface isn't there to ask yet.
        self.games._steam = False
        self.assertEqual(json.loads((await ask("GET", "/now"))[2]), {"library": tag, "taken": {}})
        self.games._steam = True
        self.assertEqual(await self.now({OVER["id"]: " Al\n ex "}), {"library": tag, "taken": {OVER["id"]: "Al ex"}})
        fakes.emitted.clear()
        self.assertEqual(json.loads((await ask("GET", "/now"))[2])["taken"], {OVER["id"]: "Al ex"})
        self.assertEqual(fakes.emitted, [])  # it has only just been looked at
        with mock.patch.object(games, "_LOOK_AGAIN", -1):
            self.assertEqual((await self.now({}))["taken"], {})
            await self.now({OVER["id"]: ""})
            with mock.patch.object(games, "_LOOK_WAIT", 0.05):
                self.assertEqual(json.loads((await ask("GET", "/now"))[2])["taken"], {})  # no answer isn't a yes
        await self.fill(OVER)
        now = json.loads((await ask("GET", "/now"))[2])
        self.assertNotEqual(now["library"], tag)
        self.assertEqual((await ask("GET", "/now", None))[0], 401)

    async def test_pictures_come_at_a_size_for_a_tv(self):
        await self.fill(OVER, KART, GONE)
        for kind, size, start in (("cover", "300,450", b"\xff\xd8"), ("hero", "1920,1080", b"\xff\xd8"), ("logo", "800,200", b"\x89PNG")):
            status, headers, body = await ask("GET", f"/art/{KART['id']}/{kind}")
            self.assertEqual((status, body.startswith(start)), (200, True), kind)
            (self.home / "got").write_bytes(body)
            seen = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(self.home / "got")],
                                  capture_output=True, text=True).stdout.strip()
            self.assertEqual(seen, size, kind)
        self.assertEqual((await ask("GET", f"/art/{OVER['id']}/hero"))[0], 404)
        self.assertEqual((await ask("GET", f"/art/{KART['id']}/../../x"))[0], 404)
        with mock.patch.object(game_info, "_fetch", return_value=b"\xff\xd8\xffcover") as fetch:
            for _ in range(2):
                self.assertEqual((await ask("GET", f"/art/{GONE['id']}/cover"))[2], b"\xff\xd8\xffcover")
            fetch.assert_called_once()

    async def test_no_header_no_answer(self):
        self.assertEqual((await ask("GET", "/", more=""))[0], 404)
        for junk in (b"GET / HTTP/1.1\r\nX-Harbour: 1\r\nContent-Length: 99999999\r\n\r\n", b"x" * 40000):
            reader, writer = await line_as("tv")
            writer.write(junk)
            try:
                self.assertNotIn(b"200", await asyncio.wait_for(reader.read(), 5))
            except OSError:
                pass
            writer.close()
        reader, writer = await asyncio.open_connection("127.0.0.1", PORT)
        writer.write(b"GET / HTTP/1.1\r\nX-Harbour: 1\r\n\r\n")  # in the clear
        self.assertNotIn(b"200", await asyncio.wait_for(reader.read(), 5))
        writer.close()
        self.assertEqual((await ask("GET", "/"))[0], 200)

    async def test_about_asks_steam_once(self):
        await self.fill(OVER)
        line = asyncio.create_task(ask("GET", f"/about/{OVER['id']}"))
        await self.until(lambda: any(e[0] == "game_about" for e in fakes.emitted))
        token, app = next(e[1:] for e in fakes.emitted if e[0] == "game_about")
        self.assertEqual(app, OVER["app"])
        await self.games.answer(token, {"text": "Drive.", "by": "Funselektor", "tags": ["Co-op"], "odd": 1})
        self.assertEqual(json.loads((await line)[2]), {"text": "Drive.", "by": "Funselektor", "tags": ["Co-op"]})
        self.assertEqual(json.loads((await ask("GET", f"/about/{OVER['id']}"))[2])["by"], "Funselektor")

    # -- pairing --
    async def pair(self, answer, **body):
        self.games._steam = True
        fakes.emitted.clear()
        line = asyncio.create_task(ask("POST", "/pair", None, json.dumps({"pin": "0412", "name": "Snug <TV>", **body}).encode()))
        await self.until(lambda: line.done() or any(e[0] == "pair_ask" for e in fakes.emitted))
        for e in list(fakes.emitted):
            if e[0] == "pair_ask":
                self.assertEqual(e[2:], ("Snug TV", "0412"))
                await self.games.answer(e[1], answer)
        status, _, body = await line
        return status, json.loads(body) if status == 200 else None

    async def test_one_press_lets_a_tv_in(self):
        await self.games.turn_pairing(True)
        with mock.patch.object(self.games.host, "signed_in", return_value=True), mock.patch.object(self.games.host, "let_in") as let_in:
            self.assertTrue(json.loads((await ask("GET", "/", None))[2])["pairs"])
            self.assertEqual(await self.pair(True), (200, {"ok": True}))
            let_in.assert_called_once_with("0412", "Snug TV", "127.0.0.1")
            self.assertEqual(await self.pair(True, pin="12345"), (400, None))
            let_in.side_effect = rubylight.Trouble("Try again")
            self.assertEqual(await self.pair(True), (200, {"ok": False, "why": "Try again"}))
            self.assertIn(("pair_failed", "Try again"), fakes.emitted)

    async def test_not_now_is_not_asked_again_at_once(self):
        await self.games.turn_pairing(True)
        with mock.patch.object(self.games.host, "signed_in", return_value=True), mock.patch.object(self.games.host, "let_in") as let_in:
            self.assertEqual(await self.pair(False), (200, {"ok": False, "why": "no"}))
            self.assertEqual((await self.pair(True))[0], 429)
            let_in.assert_not_called()

    async def test_no_question_unless_the_owner_switched_it_on(self):
        with mock.patch.object(self.games.host, "signed_in", return_value=True), mock.patch.object(self.games.host, "let_in") as let_in:
            self.assertFalse(json.loads((await ask("GET", "/", None))[2])["pairs"])
            self.assertEqual(await self.pair(True), (200, {"ok": False, "why": "off"}))
            let_in.assert_not_called()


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


class PageTest(unittest.TestCase):
    """Letting a device in, against a stand-in for Rubylight's own page."""

    def setUp(self):
        self.said, test = [], self

        class Page(BaseHTTPRequestHandler):
            def answer(self):
                size = int(self.headers.get("Content-Length") or 0)
                test.said.append((self.command, self.path, json.loads(self.rfile.read(size) or b"null"), self.headers["Authorization"], self.headers["Origin"]))
                status, reply = test.replies.get((self.command, self.path), (404, {}))
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "/elsewhere")
                self.end_headers()
                self.wfile.write(json.dumps(reply).encode())

            do_GET = do_POST = answer

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(KEYS / "page.pem", KEYS / "page.key")
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        home = Path(tempfile.mkdtemp())
        self.folder = rubylight_has(home, port=self.server.server_port - 1)
        self.host = rubylight.Host(str(self.folder))
        (self.folder / "console-login").write_text("x:y\n")
        self.replies = {}

    def test_it_picks_the_tv_that_is_waiting(self):
        self.assertTrue(self.host.signed_in())
        a = {"uniqueid": "A", "request_id": "1", "name": "a", "address": "10.0.0.8", "internet": False, "webrtc": False}
        b = {**a, "uniqueid": "B", "request_id": "2", "address": "::ffff:10.0.0.9"}
        self.replies = {("GET", "/api/clients/pending"): (200, {"status": True, "requests": [a, b]}), ("POST", "/api/pin"): (200, {"status": True})}
        self.host.let_in("0412", "TV", "10.0.0.9")
        self.assertEqual(self.said[-1], ("POST", "/api/pin", {"pin": "0412", "name": "TV", "uniqueid": "B", "request_id": "2", "access": "play"}, "Basic eDp5", None))
        for waiting in ([a], [b, b], [{**b, "internet": True}], []):
            self.replies[("GET", "/api/clients/pending")] = (200, {"requests": waiting})
            with self.assertRaisesRegex(rubylight.Trouble, "Try again"):
                self.host.let_in("0412", "TV", "10.0.0.9")

    def test_what_can_go_wrong(self):
        ask = ("GET", "/api/clients/pending")
        for reply, words in (((401, {}), "sign-in"), ((500, {}), "500"), ((302, {}), "302")):
            self.replies = {ask: reply}
            with self.assertRaisesRegex(rubylight.Trouble, words):
                self.host.let_in("0412", "TV", "10.0.0.9")
        self.assertNotIn("/elsewhere", [s[1] for s in self.said])
        said = len(self.said)
        shutil.copy(KEYS / "stranger.pem", self.folder / "credentials/console-root.pem")
        with self.assertRaisesRegex(rubylight.Trouble, "isn't answering"):
            self.host.let_in("0412", "TV", "10.0.0.9")
        self.assertEqual(len(self.said), said)  # the sign-in isn't given to something else on that port
        (self.folder / "console-login").unlink()
        self.assertFalse(self.host.signed_in())


if __name__ == "__main__":
    unittest.main()
