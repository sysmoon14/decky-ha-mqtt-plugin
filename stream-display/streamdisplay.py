#!/usr/bin/env python3
"""Virtual monitor for Sunshine on SteamOS (AMD): a root service, no dependencies.

While Moonlight runs the "Virtual Display" entry, a spare DisplayPort of the graphics card gets a made-up EDID and is
forced on, the real screens are forced off, and Gaming Mode (or the desktop) moves over. It moves back when the session
is quit, when no stream has run for END_GRACE s, or when this service stops. Sunshine (sandboxed) talks to it through
files in COMM, so nothing can hang if the service is down. The Decky plugin asks and steers it through the socket CONTROL,
and hands over the Steam games for Sunshine's list there (apps.py): the list is root's, so the plugin can't write it itself.
Idea and the poke/ordering findings: SteamOS-VD-Sunshine by
joonashamunen and sunshine_virt_display by frostplexx (both MIT).
"""
import json, os, re, shutil, signal, socket, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import apps, edid

SYS = Path(os.environ.get("SD_SYS", "/sys"))
PROC = Path(os.environ.get("SD_PROC", "/proc"))
COMM = Path(os.environ.get("SD_COMM", "/root/.var/app/dev.lizardbyte.app.Sunshine/config/streamdisplay"))
APPS = Path(os.environ.get("SD_APPS", str(COMM.parent / "sunshine/apps.json")))      # Sunshine's list
STATE = Path(os.environ.get("SD_STATE", "/run/streamdisplay/state.json"))
CONTROL = Path(os.environ.get("SD_CONTROL", "/run/streamdisplay/control"))
CONTROL_GROUP = os.environ.get("SD_GROUP", "deck")              # who may use it, besides root
CONFIG = Path(os.environ.get("SD_CONFIG", "/opt/streamdisplay/config.json"))   # what was set from the panel
VIDEO_PORT = int(os.environ.get("SD_BASE_PORT", "47989")) + 9   # Sunshine holds it only while a client streams
START_GRACE, END_GRACE = 60, 20                                 # seconds without a stream: before the first, after it
STANDBY = os.environ.get("SD_STANDBY", "0") == "1"   # unless set from the panel; no screen detected at all (TV off): a 1080p virtual one, so streams can start
READY, BACK = 12, 5                                             # seconds to wait for the compositor to move over / back
# seconds after the virtual screen is gone: the real one is unplugged and plugged back in once (0 = never). A TV that is
# switched on as the stream ends (Home Assistant) can still be waking when the screen comes back, miss the new link and
# stay dark while it shows as connected (12-17); a fresh link fixes it, and costs a TV that was fine one blink.
REPLUG = float(os.environ.get("SD_REPLUG", "10"))


def log(*a):
    print(*a, flush=True)


# --- the kernel's side -------------------------------------------------------------------------------------------
def read(p):
    try:
        return Path(p).read_text().strip()
    except OSError:
        return ""


def write(p, data):
    if isinstance(data, str):
        data = data.encode()
    fd = os.open(p, os.O_WRONLY)
    try:
        os.write(fd, data)           # one write: debugfs takes an EDID whole
    finally:
        os.close(fd)


def poke():
    """Makes the compositor read its connectors again."""
    subprocess.run(["udevadm", "trigger", "--subsystem-match=drm", "--action=change"], check=False, timeout=10)


def card():
    """The graphics card with the most memory of its own."""
    best = None
    for c in sorted((SYS / "class/drm").glob("card[0-9]*")):
        if not re.fullmatch(r"card\d+", c.name):
            continue
        n = int(read(c / "device/mem_info_vram_total") or 0)
        if best is None or n > best[0]:
            best = (n, c.name)
    if best is None:
        raise RuntimeError("no graphics card found")
    return best[1]


def connectors(c):
    """{port: status} of a card's outputs."""
    return {d.name[len(c) + 1:]: read(d / "status") for d in sorted((SYS / "class/drm").glob(c + "-*"))
            if re.match(r"(e?DP|HDMI-A|DVI-[ADI]|VGA)-", d.name[len(c) + 1:])}


def status_file(c, port):
    return SYS / "class/drm" / f"{c}-{port}" / "status"


def in_use(c, port):
    return read(SYS / "class/drm" / f"{c}-{port}" / "enabled") == "enabled"


def override_file(c, port):
    pci = os.path.basename(os.path.realpath(SYS / "class/drm" / c / "device"))
    for d in (pci, c[4:]):
        f = SYS / "kernel/debug/dri" / d / port / "edid_override"
        if f.exists():
            return f
    return None


def streaming():
    for f in ("net/udp", "net/udp6"):
        for line in read(PROC / f).splitlines()[1:]:
            x = line.split()
            if len(x) > 1 and int(x[1].rpartition(":")[2], 16) == VIDEO_PORT:
                return True
    return False


# --- the virtual monitor -----------------------------------------------------------------------------------------
class Display:
    """phase: idle, active (virtual on, real off), returning (real ones back on detection, virtual kept until one shows)."""

    def __init__(self):
        self.s = {"phase": "idle"}
        try:
            self.s = json.loads(STATE.read_text())
        except (OSError, ValueError):
            pass
        self.back_since = None
        self.replug_at, self.replug_ports = None, ("", [])

    @property
    def phase(self):
        return self.s["phase"]

    def save(self, **kw):
        self.s.update(kw)
        if self.phase == "idle":
            self.s = {"phase": "idle"}
            STATE.unlink(missing_ok=True)
            return
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.s))
        tmp.replace(STATE)

    def connect(self, w, h, hz, hdr):
        w, h, hz = edid.fit(w, h, hz)
        data = edid.make(w, h, hz, hdr)
        self.back_since = None
        if self.phase == "idle":
            c = card()
            outs = connectors(c)
            port = next((p for p, st in outs.items() if p.startswith("DP-") and st == "disconnected" and override_file(c, p)), None)
            if not port:
                raise RuntimeError("no spare DisplayPort")
            known = []
        else:
            c, port, known = self.s["card"], self.s["port"], self.s["real"]
            outs = connectors(c)
            write(status_file(c, port), "off")
            poke()
            time.sleep(1.5)              # the compositor lets go of the old mode, or "enabled" below is the old one's
        real = sorted(set(known) | {p for p, st in outs.items() if st == "connected" and p != port})
        self.save(phase="active", card=c, port=port, real=real, mode=[w, h, hz, bool(hdr)])      # before anything is switched: a crash can be undone
        try:
            write(override_file(c, port), data)
            for p in real:
                write(status_file(c, p), "off")
            write(status_file(c, port), "on")
            end = time.monotonic() + READY
            while not in_use(c, port):
                if time.monotonic() > end:
                    raise RuntimeError(f"the screen did not move to {port} within {READY} s")
                poke()
                time.sleep(0.5)
        except Exception:
            self.restore()
            raise
        log(f"virtual display on {c}-{port}: {w}x{h}@{hz}{' HDR' if hdr else ''}; switched off: {', '.join(real) or 'none'}")

    def give_back(self):
        """Real screens back to detection; the virtual one goes once a real one is there (step)."""
        if self.phase != "active":
            return
        self.save(phase="returning")
        self.back_since = None
        self._detect_real()
        poke()
        log("giving the real screen back")

    def _detect_real(self):
        for p in self.s["real"]:
            try:
                write(status_file(self.s["card"], p), "detect")
            except OSError as e:
                log(f"{p}: {e}")

    def step(self):
        if self.phase != "returning":
            return
        c, port = self.s["card"], self.s["port"]
        there = [p for p, st in connectors(c).items() if st == "connected" and p != port]
        if not there:
            self.back_since = None
            return                       # the TV is off: keep the virtual one, so the game has a screen
        now = time.monotonic()
        if self.back_since is None:
            self.back_since = now
        if any(in_use(c, p) for p in there) or now - self.back_since > BACK:
            self.drop()
        else:
            poke()

    def drop(self):
        c, port = self.s["card"], self.s["port"]
        f = override_file(c, port)
        # amdgpu keeps the made-up monitor on "detect" until it sees an unplug
        steps = [(status_file(c, port), "off"), (f, "reset"), (status_file(c, port), "detect"), (f and f.with_name("trigger_hotplug"), "0")]
        for path, what in steps:
            try:
                write(path, what)
            except (OSError, TypeError) as e:
                log(f"{port} {what}: {e}")
        if connectors(c).get(port) == "connected":
            log(f"{port} still shows as connected: forced off")
            try:
                write(status_file(c, port), "off")
            except OSError as e:
                log(f"{port}: {e}")
        poke()
        real = [p for p in self.s.get("real", []) if p != port]
        if REPLUG > 0 and real:
            self.replug_at, self.replug_ports = time.monotonic() + REPLUG, (c, real)
        self.save(phase="idle")
        log("virtual display removed")

    def replug(self):
        """Once, REPLUG s after drop: each real screen in use is unplugged and plugged back in (a fresh link)."""
        if self.replug_at is None or time.monotonic() < self.replug_at:
            return
        (c, ports), self.replug_at = self.replug_ports, None
        if self.phase != "idle":
            return                       # a new stream has the screen again
        for p in ports:
            f = override_file(c, p)
            if not f or connectors(c).get(p) != "connected" or not in_use(c, p):
                continue
            try:
                write(f.with_name("trigger_hotplug"), "0")
                time.sleep(2)
                write(f.with_name("trigger_hotplug"), "1")
                log(f"{p} unplugged and plugged back in: a fresh link, in case the TV was still waking")
            except OSError as e:
                log(f"{p} replug: {e}")
        poke()

    def restore(self):
        """Everything back at once, whatever the state (stop, failure)."""
        if self.phase == "idle":
            return
        self._detect_real()
        self.drop()


# --- the service -------------------------------------------------------------------------------------------------
class Service:
    def __init__(self):
        self.d = Display()
        self.seen, self.since, self.until = False, 0.0, None
        self.slept, self.pokes = self._slept(), 0
        self.dark = None
        self.standby, self.sock = STANDBY, None
        try:
            self.standby = json.loads(CONFIG.read_text())["standby"] is True
        except (OSError, ValueError, KeyError, TypeError):
            pass

    @staticmethod
    def _slept():
        return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()

    def request(self, text):
        x = text.split()
        if len(x) == 2 and x[0] == "release":
            self.until = None
            self.d.give_back()
        elif len(x) in (6, 7) and x[0] == "connect":
            ok, why = "ok", ""
            (COMM / "stop").unlink(missing_ok=True)
            try:
                self.d.connect(int(float(x[2])), int(float(x[3])), round(float(x[4])), x[5] == "true")
                self.seen, self.since = False, time.monotonic()
                self.until = self.since + min(120, float(x[6])) if len(x) == 7 else None
            except Exception as e:
                ok, why = "fail", str(e)
                log(f"connect failed: {e}")
            tmp = COMM / "reply.tmp"
            tmp.write_text(f"{x[1]} {ok} {why}\n")
            tmp.replace(COMM / "reply")
        else:
            log(f"request not understood: {text[:80]!r}")

    def poll_request(self):
        f = COMM / "request"
        if not f.exists():
            return
        taken = COMM / "request.taken"
        try:
            f.replace(taken)
            text = taken.read_text()
        except OSError:
            return
        self.request(text)

    def end(self, why):
        log(why)
        self.until = None
        (COMM / "stop").touch()          # ends the entry's command, so Sunshine ends the paused session
        self.d.give_back()

    # the panel's side: one line in, one line of JSON back
    def open_control(self):
        CONTROL.parent.mkdir(parents=True, exist_ok=True)
        CONTROL.unlink(missing_ok=True)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(str(CONTROL))
        os.chmod(CONTROL, 0o600)
        try:
            shutil.chown(CONTROL, group=CONTROL_GROUP)
            os.chmod(CONTROL, 0o660)
        except (LookupError, OSError) as e:
            log(f"control: only root can use it ({e})")
        s.listen(4)
        s.setblocking(False)
        self.sock = s

    def poll_control(self):
        if self.sock is None:
            return
        for _ in range(4):
            try:
                c, _addr = self.sock.accept()
            except BlockingIOError:
                return
            with c:
                try:
                    c.settimeout(0.5)
                    c.sendall(json.dumps(self.control(c.recv(1000).decode("ascii", "replace"))).encode() + b"\n")
                except OSError:
                    pass                 # gone again

    def games(self, folder):
        """The games of <folder>/games.json in Sunshine's list, each with <folder>/<id>.png; None: no games."""
        try:
            names, changed = apps.sync(str(APPS), str(COMM), folder)
        except (OSError, ValueError, KeyError, TypeError) as e:
            log(f"games: {e!r}")
            return {"error": f"{type(e).__name__}: {e}"}
        if changed:
            log(f"games in Sunshine's list: {len(names)}")
        return {"games": len(names), "changed": changed, "names": names}

    def control(self, text):
        x = text.split()
        if x[:1] == ["games"] and len(x) > 1:
            folder = text.strip()[len("games "):]
            return self.games(None if folder == "off" else folder)
        if x == ["release"]:
            if self.d.phase == "active":
                self.end("screen asked back from the panel")
        elif len(x) == 2 and x[0] == "standby" and x[1] in ("on", "off"):
            self.standby, self.dark = x[1] == "on", None
            tmp = CONFIG.with_suffix(".tmp")
            try:
                tmp.write_text(json.dumps({"standby": self.standby}))
                tmp.replace(CONFIG)
            except OSError as e:
                log(f"standby is {x[1]} until the next start: {e}")
        elif x != ["status"]:
            return {"error": "not understood"}
        w, h, hz, hdr = self.d.s.get("mode") or (0, 0, 0, False)
        return {"phase": self.d.phase, "width": w, "height": h, "refresh": hz, "hdr": hdr, "standby": self.standby,
                "streaming": streaming()}

    def tick(self):
        now = time.monotonic()
        s = self._slept()
        if s - self.slept > 2 and self.d.phase != "idle":
            self.pokes, self.since = 3, now
        self.slept = s
        if self.pokes:
            self.pokes -= 1
            poke()
        if self.d.phase == "active":
            if self.until is not None:
                if now > self.until:
                    self.end("test over")
            elif streaming():
                self.seen, self.since = True, now
            elif now - self.since > (END_GRACE if self.seen else START_GRACE):
                self.end("no stream")
        elif self.d.phase == "idle" and self.standby:
            if "connected" in connectors(card()).values():
                self.dark = None
            elif self.dark is None:
                self.dark = now
            elif now - self.dark > 15:
                self.dark = now + 60     # if it fails: again in over a minute
                self.d.connect(1920, 1080, 60, False)
                self.d.give_back()
        self.d.step()
        self.d.replug()

    def run(self):
        COMM.mkdir(parents=True, exist_ok=True)
        (COMM / "request").unlink(missing_ok=True)
        (COMM / "stop").touch()
        self.d.restore()                 # what a killed service left behind

        def quit_(*_):
            raise SystemExit
        signal.signal(signal.SIGTERM, quit_)
        signal.signal(signal.SIGINT, quit_)
        try:
            self.open_control()
        except OSError as e:
            log(f"control: {e}")         # streams work without the panel
        log("ready")
        next_tick = 0.0
        try:
            while True:
                try:
                    self.poll_request()
                    self.poll_control()
                    if time.monotonic() >= next_tick:
                        next_tick = time.monotonic() + 1
                        self.tick()
                except Exception as e:
                    log(f"error: {e!r}")
                time.sleep(0.25 if self.d.phase == "idle" else 0.5)
        finally:
            CONTROL.unlink(missing_ok=True)
            (COMM / "stop").touch()
            self.d.restore()


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "daemon":
        Service().run()
    elif cmd == "restore":
        Display().restore()
    elif cmd == "test":                  # test [w h hz seconds]: on this PC, without Moonlight; comes back by itself
        w, h, hz, secs = (argv[2:6] + ["1920", "1080", "60", "20"][len(argv) - 2:])[:4]
        tmp = COMM / "request.tmp"
        (COMM / "reply").unlink(missing_ok=True)
        tmp.write_text(f"connect test {w} {h} {hz} false {secs}\n")
        tmp.replace(COMM / "request")
        for _ in range(80):
            time.sleep(0.25)
            if (r := read(COMM / "reply")).startswith("test "):
                print(r)
                return 0 if r.startswith("test ok") else 1
        print("no answer from the service")
        return 1
    elif cmd == "status":
        c = card()
        print(json.dumps({"state": Display().s, "card": c, "ports": connectors(c), "streaming": streaming()}, indent=1))
    else:
        print("streamdisplay.py daemon | restore | test [w h hz seconds] | status")
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
