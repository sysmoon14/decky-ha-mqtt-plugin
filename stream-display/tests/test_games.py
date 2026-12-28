"""The games in Sunshine's list, and the commands their entries run."""
import http.server, json, os, shutil, struct, subprocess, sys, tempfile, threading, time, unittest, zlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
import apps


def png(n=1):
    def chunk(k, d): return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    return apps.PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(bytes([0, n, n, n]))) + chunk(b"IEND", b"")


class List(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.t)
        self.comm, self.folder, self.path = self.t/"comm", self.t/"in", self.t/"apps.json"
        self.comm.mkdir(); self.folder.mkdir()
        self.mine = {"name": "DREDGE", "cmd": "mine", "output": "x"}
        self.path.write_text(json.dumps({"env": {"PATH": "$(PATH):$(HOME)/.local/bin"}, "apps": [{"name": "Desktop", "image-path": "desktop.png"}, self.mine]}))
    def give(self, *games, covers=()):
        (self.folder/"games.json").write_text(json.dumps({"games": [{"id": i, "name": n} for i, n in games]}))
        for i, data in covers: (self.folder/f"{i}.png").write_bytes(data)
        n, c = apps.sync(str(self.path), str(self.comm), str(self.folder)); self.its = n; return len(n), c
    def names(self): return [a["name"] for a in json.loads(self.path.read_text())["apps"]]

    def test_games_beside_the_others(self):
        self.assertEqual(self.give((20, "Zelda"), (10, "Aerial"), covers=[(20, png())]), (2, True))
        doc = json.loads(self.path.read_text()); self.assertEqual(self.names(), ["Desktop", "DREDGE", "Aerial", "Zelda"]); self.assertEqual(doc["apps"][1], self.mine)
        z, a = doc["apps"][3], doc["apps"][2]
        self.assertEqual((z["cmd"], z["image-path"], a["image-path"]), (f"bash {self.comm}/play.sh 20", f"{self.comm}/covers/20.png", "steam.png"))
        self.assertEqual(doc["env"]["PATH"], f"{self.comm}/bin:$(PATH):$(HOME)/.local/bin")
        self.assertEqual(self.give((20, "Zelda"), (10, "Aerial")), (2, False))                       # nothing new, nothing written
        doc["apps"].reverse(); self.path.write_text(json.dumps(doc)); self.assertFalse(self.give((20, "Zelda"), (10, "Aerial"))[1])
    def test_two_of_a_name_keep_theirs(self):
        self.give((30, "DREDGE"), (20, "Dredge")); by = {a.get("cmd", "")[-2:]: a["name"] for a in json.loads(self.path.read_text())["apps"]}
        self.assertEqual((by["20"], by["30"]), ("Dredge (2)", "DREDGE (3)")); self.assertEqual(self.its, {"20": "Dredge (2)", "30": "DREDGE (3)"})
        self.give((20, "Dredge"), (30, "DREDGE"), (5000, "Other")); self.assertIn("DREDGE (3)", self.names())
    def test_gone_again(self):
        apps.main("add", str(self.path), str(self.comm)); self.give((20, "Zelda"), (10, "Aerial"), covers=[(20, png()), (10, png())])
        self.assertEqual(self.give((10, "Aerial")), (1, True)); self.assertEqual(os.listdir(self.comm/"covers"), ["10.png"])
        self.assertEqual(apps.sync(str(self.path), str(self.comm), None), ({}, True)); self.assertEqual(self.names(), ["Desktop", "DREDGE", "Virtual Display"])
        self.give((10, "Aerial")); apps.main("remove", str(self.path), str(self.comm)); self.assertEqual(self.names(), ["Desktop", "DREDGE"])
        self.assertEqual(json.loads(self.path.read_text())["env"]["PATH"], "$(PATH):$(HOME)/.local/bin")
    def test_a_new_cover_is_noticed(self):
        self.give((20, "Zelda"), covers=[(20, png())]); self.assertEqual(self.give((20, "Zelda"), covers=[(20, png(9))]), (1, True))
        self.assertEqual((self.comm/"covers/20.png").read_bytes(), png(9))
    def test_the_other_side_is_not_trusted(self):
        secret = self.t/"secret"; secret.write_bytes(png()); (self.folder/"7.png").symlink_to(secret); os.mkfifo(self.folder/"8.png")
        self.give((7, "a"), (8, "b"), (9, "c"), ("../../x", "d"), ("12; reboot", "e"), (0, "f"), (13, "$(HOME)\n  x"), (14, " "), covers=[(9, b"\x89PNG not really")])
        a = json.loads(self.path.read_text())["apps"][2:]
        self.assertEqual(sorted((x["name"], x["cmd"].split()[-1], x["image-path"]) for x in a), [("(HOME) x", "13", "steam.png"), ("a", "7", "steam.png"), ("b", "8", "steam.png"), ("c", "9", "steam.png")])
        self.assertFalse(list((self.comm/"covers").iterdir()))
    def test_unreadable_is_left_alone(self):
        self.path.write_text("{bad"); self.assertRaises(ValueError, self.give, (1, "a")); self.assertEqual(self.path.read_text(), "{bad")


class Plugin(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_POST(self):
        s = self.server; s.asked.append((self.path, self.headers.get("X-Harbour")))
        if self.path.startswith("/close/"): self.send_response(204); self.end_headers(); return
        if s.refuse: self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
        self.send_response(200); self.send_header("Transfer-Encoding", "chunked"); self.end_headers(); self.close_connection = True
        try:
            while not s.over.wait(0.05): self.wfile.write(b"1\r\n.\r\n")
            if s.over_well: self.wfile.write(b"0\r\n\r\n")
        except OSError: s.dropped.set()


class Commands(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.t, True); shutil.copy(ROOT/"play.sh", self.t)
        s = self.s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Plugin); s.daemon_threads = True
        s.asked, s.refuse, s.over, s.over_well, s.dropped = [], False, threading.Event(), True, threading.Event()
        threading.Thread(target=s.serve_forever, daemon=True).start(); self.addCleanup(s.server_close); self.addCleanup(s.shutdown)
    def play(self, port=None):
        p = subprocess.Popen(["bash", str(self.t/"play.sh"), "42"], env={**os.environ, "PLUGIN_AT": f"http://127.0.0.1:{port or self.s.server_port}"}, stderr=subprocess.DEVNULL, start_new_session=True)
        self.addCleanup(lambda: p.poll() is None and p.kill()); return p
    def until(self, what, n=8):
        end = time.time() + n
        while not what():
            self.assertLess(time.time(), end, "took too long"); time.sleep(0.02)
    def test_the_game_ends(self):
        p = self.play(); self.until(lambda: self.s.asked); self.assertEqual(self.s.asked, [("/play/42", "1")]); time.sleep(0.6); self.assertIsNone(p.poll())
        self.s.over.set(); self.assertEqual(p.wait(5), 0); self.assertEqual(len(self.s.asked), 1)
    def test_the_stream_is_quit(self):
        p = self.play(); self.until(lambda: self.s.asked); p.terminate(); self.assertEqual(p.wait(5), 0); self.assertTrue(self.s.dropped.wait(5)); self.assertEqual([a for a, _ in self.s.asked], ["/play/42", "/close/42"])
    def test_the_client_is_gone(self):
        p = self.play(); self.until(lambda: self.s.asked); (self.t/"stop").touch(); self.assertEqual(p.wait(5), 0); self.assertTrue(self.s.dropped.wait(5)); self.assertEqual(len(self.s.asked), 1)       # not closed
    def test_it_can_not_start(self):
        self.s.refuse = True; self.assertEqual(self.play().wait(5), 1)
    def test_the_plugin_restarts(self):
        p = self.play(); self.until(lambda: self.s.asked); self.s.over_well = False; self.s.over.set(); self.until(lambda: len(self.s.asked) > 1); self.assertIsNone(p.poll())
        self.s.over_well = True; self.assertEqual(p.wait(5), 0)
    def test_our_flatpak_spawn(self):
        b = self.t/"bin"; b.mkdir(); shutil.copy(ROOT/"flatpak-spawn", b); (self.t/"connect.sh").write_text('echo "$SUNSHINE_CLIENT_HDR $*"')
        env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "SUNSHINE_CLIENT_HDR": "true"}
        r = subprocess.run(["flatpak-spawn", "--host", "--env=SUNSHINE_CLIENT_WIDTH=1", "sh", f"{self.t}/connect.sh", "a", "--b"], env=env, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, "true a --b\n"))
        r = subprocess.run(["flatpak-spawn", "--host", "steam"], env=env, capture_output=True, text=True); self.assertIn("/usr/bin/flatpak-spawn", r.stderr)     # somebody else's


if __name__ == "__main__": unittest.main()
