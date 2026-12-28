import grp, json, os, socket, sys, tempfile, time, unittest, subprocess
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
T = Path(tempfile.mkdtemp()); os.environ.update(SD_SYS=str(T/"sys"), SD_PROC=str(T/"proc"), SD_COMM=str(T/"comm"), SD_STATE=str(T/"run/state.json"), SD_CONTROL=str(T/"run/control"), SD_CONFIG=str(T/"config.json"), SD_GROUP=grp.getgrgid(os.getgid()).gr_name)
import streamdisplay as sd, edid, apps


class Kernel:
    """Two cards; what the compositor does on a poke: it uses the real screen if one is connected, else the virtual one."""
    def __init__(self, tv=True):
        import shutil; shutil.rmtree(T, ignore_errors=True)
        self.ghost = set(); self.tv, self.force, self.over, self.writes, self.follow = tv, {}, {}, [], True
        for c, pci, vram, ports in (("card0", "0000:12:00.0", 5 << 28, ["DP-4", "HDMI-A-2"]), ("card1", "0000:03:00.0", 20 << 30, ["DP-1", "DP-2", "HDMI-A-1", "Writeback-1"])):
            dev = T/"sys/devices"/pci; dev.mkdir(parents=True); (dev/"mem_info_vram_total").write_text(str(vram))
            (T/"sys/class/drm"/c).mkdir(parents=True); (T/"sys/class/drm"/c/"device").symlink_to(dev)
            for p in ports:
                d = T/"sys/class/drm"/f"{c}-{p}"; d.mkdir(); (d/"status").write_text("disconnected"); (d/"enabled").write_text("disabled")
                g = T/"sys/kernel/debug/dri"/pci/p; g.mkdir(parents=True); (g/"edid_override").write_text("")
        (T/"proc/net").mkdir(parents=True); (T/"comm").mkdir(); self.stream(False); self.update(); self.poke()
    def stream(self, on):
        (T/"proc/net/udp").write_text("head\n" + ("  1: 00000000:BB7E 00000000:0000 07\n" if on else "  1: 00000000:BB75 0\n"))
    def st(self, p): return (T/"sys/class/drm"/f"card1-{p}"/"status").read_text()
    def en(self, p): return (T/"sys/class/drm"/f"card1-{p}"/"enabled").read_text()
    def update(self):
        for p in ("DP-1", "DP-2", "HDMI-A-1"):
            f = self.force.get(p); v = {"on": True, "off": False}.get(f, (self.tv and p == "HDMI-A-1") or p in self.ghost)
            (T/"sys/class/drm"/f"card1-{p}"/"status").write_text("connected" if v else "disconnected")
    def poke(self):
        if not self.follow: return
        on = [p for p in ("HDMI-A-1", "DP-1", "DP-2") if self.st(p) == "connected"][:1]
        for p in ("DP-1", "DP-2", "HDMI-A-1"): (T/"sys/class/drm"/f"card1-{p}"/"enabled").write_text("enabled" if p in on else "disabled")
    def write(self, p, data):
        p = Path(p); self.writes.append((p.parent.name, data if isinstance(data, str) else "edid"))
        if p.name == "edid_override": self.over[p.parent.name] = data
        elif p.name == "trigger_hotplug":
            if self.force.get(p.parent.name) not in ("on", "off"): self.ghost.discard(p.parent.name); self.update()
        else:
            if data == "on": self.ghost.add(p.parent.name.split("-", 1)[1])      # what amdgpu does
            self.force[p.parent.name.split("-", 1)[1]] = data; self.update()
    def clean(self):
        return self.st("DP-1") == "disconnected" and all(v == "detect" for v in self.force.values()) and all(v == "reset" for v in self.over.values())


class Case(unittest.TestCase):
    def up(self, **kw):
        self.now = 1000.0; self.k = Kernel(**kw)
        sd.write, sd.poke = self.k.write, self.k.poke
        sd.time = type("t", (), dict(monotonic=lambda: self.now, sleep=self.sleep, clock_gettime=lambda c: self.now + self.susp, CLOCK_BOOTTIME=7))
        self.susp = 0; sd.STANDBY = False; self.s = sd.Service()
    def sleep(self, n): self.now += n
    def ticks(self, n):
        for _ in range(n): self.now += 1; self.k.update(); self.s.poll_request(); self.s.tick()
    def ask(self, text): (T/"comm/request").write_text(text); self.s.poll_request()
    def connect(self): self.ask("connect a1 1920 1080 60 false"); return (T/"comm/reply").read_text().split()[:2]

    def test_normal(self):
        self.up(); self.assertEqual(self.connect(), ["a1", "ok"])
        self.assertEqual((self.k.st("HDMI-A-1"), self.k.en("DP-1")), ("disconnected", "enabled"))
        self.assertLess(self.now - 1000, 2)                     # no fixed wait
        self.k.stream(True); self.ticks(300); self.assertEqual(self.s.d.phase, "active")
        self.k.stream(False); self.ask("release 5"); self.ticks(3)
        self.assertEqual(self.s.d.phase, "idle"); self.assertEqual(self.k.en("HDMI-A-1"), "enabled"); self.assertTrue(self.k.clean())
        self.assertFalse(Path(os.environ["SD_STATE"]).exists())
    def test_replug_after_the_stream(self):
        self.up(); self.connect(); self.k.stream(True); self.ticks(30); self.k.stream(False); self.ask("release 5"); self.ticks(3)
        self.assertEqual(self.s.d.phase, "idle"); n = len(self.k.writes)
        self.ticks(int(sd.REPLUG) + 2)
        hp = [w for w in self.k.writes[n:] if w[0] == "HDMI-A-1"]
        self.assertEqual(hp, [("HDMI-A-1", "0"), ("HDMI-A-1", "1")]); self.assertEqual(self.k.en("HDMI-A-1"), "enabled")
        self.ticks(30); self.assertEqual(len([w for w in self.k.writes if w[0] == "HDMI-A-1" and w[1] in ("0", "1")]), 2)   # once only
    def test_no_replug_when_a_new_stream_starts(self):
        self.up(); self.connect(); self.k.stream(True); self.ticks(30); self.k.stream(False); self.ask("release 5"); self.ticks(3)
        self.assertEqual(self.connect(), ["a1", "ok"]); self.k.stream(True); self.ticks(int(sd.REPLUG) + 5)
        self.assertEqual(self.s.d.phase, "active"); self.assertFalse([w for w in self.k.writes if w[0] == "HDMI-A-1" and w[1] in ("0", "1")])
    def test_only_the_big_card(self):
        self.up(); self.connect(); self.assertFalse([w for w in self.k.writes if w[0].startswith("card0") or w[0] in ("DP-4", "HDMI-A-2")])
    def test_wifi_drop(self):
        self.up(); self.connect(); self.k.stream(True); self.ticks(60); self.k.stream(False)
        self.ticks(15); self.assertEqual(self.s.d.phase, "active")     # a blip
        self.k.stream(True); self.ticks(5); self.k.stream(False); self.ticks(25)
        self.assertEqual(self.s.d.phase, "idle"); self.assertTrue((T/"comm/stop").exists()); self.assertTrue(self.k.clean())
        self.ask("release 9"); self.assertEqual(self.s.d.phase, "idle")
        self.assertEqual(self.connect(), ["a1", "ok"]); self.assertFalse((T/"comm/stop").exists())
    def test_never_streamed(self):
        self.up(); self.connect(); self.ticks(55); self.assertEqual(self.s.d.phase, "active"); self.ticks(10); self.assertEqual(self.s.d.phase, "idle")
    def test_tv_off_at_the_end(self):
        self.up(); self.connect(); self.k.tv = False; self.ask("release 1"); self.ticks(600)
        self.assertEqual(self.s.d.phase, "returning"); self.assertEqual(self.k.en("DP-1"), "enabled")
        self.k.tv = True; self.ticks(4); self.assertEqual(self.s.d.phase, "idle"); self.assertEqual(self.k.en("HDMI-A-1"), "enabled"); self.assertTrue(self.k.clean())
    def test_reconnect_while_tv_off(self):
        self.up(); self.connect(); self.k.tv = False; self.ask("release 1"); self.ticks(30)
        self.assertEqual(self.connect(), ["a1", "ok"]); self.k.tv = True; self.k.stream(True); self.ticks(30)
        self.assertEqual(self.k.st("HDMI-A-1"), "disconnected"); self.k.stream(False); self.ask("release 2"); self.ticks(4); self.assertTrue(self.k.clean())
    def test_tv_off_at_the_start(self):
        self.up(tv=False); self.assertEqual(self.connect(), ["a1", "ok"]); self.ask("release 1"); self.k.tv = True; self.ticks(4); self.assertEqual(self.s.d.phase, "idle")
    def test_stubborn_compositor_on_the_way_back(self):
        self.up(); self.connect(); self.k.follow = False; self.ask("release 1"); self.ticks(10); self.k.follow = True; self.k.poke()
        self.assertEqual(self.s.d.phase, "idle"); self.assertTrue(self.k.clean())
    def test_screen_does_not_move(self):
        self.up(); self.k.follow = False; self.assertEqual(self.connect(), ["a1", "fail"]); self.assertEqual(self.s.d.phase, "idle"); self.assertTrue(self.k.clean())
    def test_write_refused(self):
        self.up(); w = self.k.write
        def bad(p, d):
            if d == "on": raise OSError("no")
            w(p, d)
        sd.write = bad; self.assertEqual(self.connect(), ["a1", "fail"]); self.assertTrue(self.k.clean())
    def test_killed_service(self):
        self.up(); self.connect(); s2 = sd.Service(); s2.d.restore(); self.assertTrue(self.k.clean()); self.assertEqual(self.k.en("HDMI-A-1"), "enabled")
    def test_new_size(self):
        self.up(); self.connect(); self.ask("connect a2 1280 800 90 true"); self.assertEqual((T/"comm/reply").read_text().split()[:2], ["a2", "ok"])
        self.assertEqual(self.k.st("DP-2"), "disconnected"); self.ask("release 1"); self.ticks(4); self.assertTrue(self.k.clean())
    def test_sleep(self):
        self.up(); self.connect(); self.k.stream(True); self.ticks(5); self.k.stream(False); self.susp = 3600; self.ticks(15); self.assertEqual(self.s.d.phase, "active")
        self.ticks(12); self.assertEqual(self.s.d.phase, "idle")
    def test_test_comes_back(self):
        self.up(); self.ask("connect test 1920 1080 60 false 20"); self.ticks(18); self.assertEqual(self.s.d.phase, "active"); self.ticks(5); self.assertEqual(self.s.d.phase, "idle")
    def test_junk(self):
        self.up()
        for t in ("", "connect", "connect x 1 2 3 4", "connect x a b c d", "connect x 99999 1 1 false", "release", "$(reboot)"): self.ask(t)
        self.assertEqual(self.s.d.phase, "idle"); self.assertEqual(self.k.writes, [])
    def test_standby(self):
        self.up(tv=False); self.s.standby = True; self.ticks(20); self.assertEqual((self.s.d.phase, self.k.en("DP-1")), ("returning", "enabled"))
        self.k.tv = True; self.ticks(4); self.assertEqual(self.s.d.phase, "idle"); self.assertTrue(self.k.clean())
    def test_panel_status(self):
        self.up(); self.assertEqual(self.s.control("status"), {"phase": "idle", "width": 0, "height": 0, "refresh": 0, "hdr": False, "standby": False, "streaming": False})
        self.ask("connect a1 3840 2160 120 true"); self.k.stream(True); s = self.s.control("status")
        self.assertEqual((s["phase"], s["width"], s["height"], s["refresh"], s["hdr"], s["streaming"]), ("active", 3840, 2160, 60, True, True))
    def test_panel_release(self):
        self.up(); self.connect(); self.k.stream(True); self.ticks(5); self.assertEqual(self.s.control("release")["phase"], "returning")
        self.assertTrue((T/"comm/stop").exists()); self.k.stream(False); self.ticks(4); self.assertEqual(self.s.d.phase, "idle"); self.assertTrue(self.k.clean())
        n = len(self.k.writes); self.assertEqual(self.s.control("release")["phase"], "idle"); self.assertEqual(len(self.k.writes), n)
    def test_panel_standby_is_kept(self):
        self.up(tv=False); self.assertTrue(self.s.control("standby on")["standby"]); self.assertTrue(sd.Service().standby)
        self.ticks(20); self.assertEqual(self.s.d.phase, "returning"); self.k.tv = True; self.ticks(4)
        self.assertFalse(self.s.control("standby off")["standby"]); sd.STANDBY = True; self.assertFalse(sd.Service().standby)     # the panel wins
    def test_panel_junk(self):
        self.up()
        for t in ("", "standby", "standby maybe", "connect a 1920 1080 60 false", "release now", "\ufffd"): self.assertEqual(self.s.control(t), {"error": "not understood"})
        Path(os.environ["SD_CONFIG"]).write_text("[1]"); self.assertFalse(sd.Service().standby); self.assertEqual(self.k.writes, [])
    def test_panel_socket(self):
        self.up(); self.s.open_control(); self.addCleanup(self.s.sock.close); p = os.environ["SD_CONTROL"]; self.assertEqual(os.stat(p).st_mode & 0o777, 0o660)
        c = socket.socket(socket.AF_UNIX); self.addCleanup(c.close); c.settimeout(2); c.connect(p); c.sendall(b"status\n"); self.s.poll_control()
        self.assertEqual(json.loads(c.recv(1000))["phase"], "idle"); self.s.poll_control()
        gone = socket.socket(socket.AF_UNIX); gone.connect(p); gone.close(); self.s.poll_control()       # a caller that hangs up
    def test_standby_off(self): self.up(tv=False); self.ticks(100); self.assertEqual(self.k.writes, [])
    def test_panel_games(self):
        self.up(); f = T/"in"; f.mkdir(); (f/"games.json").write_text(json.dumps({"games": [{"id": 5, "name": "A b"}]}))
        sd.APPS = T/"apps.json"; self.assertIn("error", self.s.control(f"games {f}")); sd.APPS.write_text(json.dumps({"apps": [{"name": "Desktop"}]}))
        self.assertEqual(self.s.control(f"games {f}\n"), {"games": 1, "changed": True, "names": {"5": "A b"}}); self.assertEqual(self.s.control(f"games {f}"), {"games": 1, "changed": False, "names": {"5": "A b"}})
        self.assertEqual(self.s.control("games off"), {"games": 0, "changed": True, "names": {}}); self.assertEqual(self.s.control("games"), {"error": "not understood"})
    def test_edid(self):
        for w, h, r in ((1920, 1080, 60), (1280, 800, 90), (3840, 2160, 120), (2796, 1290, 120), (1920, 1080, 240)):
            for d in (0, 1):
                e = edid.make(w, h, r, d); self.assertEqual(len(e), 256 if d else 128); self.assertEqual((sum(e[:128]) % 256, sum(e[128:]) % 256), (0, 0))
        self.assertEqual(edid.fit(3840, 2160, 120), (3840, 2160, 60))
    def test_apps(self):
        p = str(T/"apps.json"); doc = {"env": {"A": "b"}, "apps": [{"name": "Desktop"}, {"name": "Mine", "cmd": "x"}]}; Path(p).write_text(json.dumps(doc))
        apps.main("add", p, "/c"); apps.main("add", p, "/c"); self.assertEqual([a["name"] for a in json.load(open(p))["apps"]], ["Desktop", "Mine", "Virtual Display"])
        apps.main("remove", p, "/c"); self.assertEqual(json.load(open(p)), doc)
        Path(p).write_text("{bad"); self.assertRaises(ValueError, apps.main, "add", p, "/c"); self.assertEqual(Path(p).read_text(), "{bad")


if __name__ == "__main__": unittest.main()
