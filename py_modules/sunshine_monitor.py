"""Detect active Sunshine (Moonlight) streaming sessions without root or credentials.

Sunshine opens its stream sockets only while at least one session is live
(src/stream.cpp: start_broadcast/end_broadcast via a shared broadcast context
that each session holds a reference to). The video socket is UDP on
base port + 9 (47998 with the default base port 47989). When the client
disconnects or stops answering pings, the session is stopped, cleaned up
within ~500 ms by the RTSP loop, the last reference drops and the socket is
closed.

The kernel lists every UDP socket in /proc/net/udp and /proc/net/udp6, which
any user can read, regardless of which user (root, for Decky Sunshine) or
sandbox (Flatpak shares the host network namespace) owns it. So no log access,
special permissions or Sunshine web credentials are needed, and it works the
same for native, Flatpak and root-run installs.
"""

import asyncio

import decky

DEFAULT_BASE_PORT = 47989
_VIDEO_PORT_OFFSET = 9  # stream::VIDEO_STREAM_PORT
_PROC_NET_FILES = ("/proc/net/udp", "/proc/net/udp6")
_POLL_SECONDS = 2


def bound_udp_ports(files=_PROC_NET_FILES) -> set:
    """Local ports of all UDP sockets on this host's network namespace."""
    ports = set()
    for path in files:
        try:
            with open(path, "r") as f:
                next(f, None)  # header
                for line in f:
                    fields = line.split()
                    if len(fields) < 2:
                        continue
                    # local_address is "<hex addr>:<hex port>"
                    _, _, port_hex = fields[1].rpartition(":")
                    try:
                        ports.add(int(port_hex, 16))
                    except ValueError:
                        continue
        except OSError:
            continue  # e.g. no IPv6
    return ports


def parse_base_port(value) -> int:
    try:
        port = int(str(value).strip() or DEFAULT_BASE_PORT)
    except (TypeError, ValueError):
        return DEFAULT_BASE_PORT
    return port if 1024 <= port <= 65535 - _VIDEO_PORT_OFFSET else DEFAULT_BASE_PORT


class SunshineMonitor:
    def __init__(self, loop: asyncio.AbstractEventLoop, on_change, base_port=DEFAULT_BASE_PORT):
        self._loop = loop
        self._on_change = on_change
        self._base_port = parse_base_port(base_port)
        self._task = None
        self._active = False
        self._report_stop = True

    @property
    def active(self) -> bool:
        return self._active

    @property
    def video_port(self) -> int:
        return self._base_port + _VIDEO_PORT_OFFSET

    def set_base_port(self, value):
        self._base_port = parse_base_port(value)  # picked up on the next poll

    def check_now(self) -> bool:
        """Read the state once, without reporting it through on_change."""
        self._active = self.video_port in bound_udp_ports()
        return self._active

    def start(self):
        self._report_stop = True
        if self._task is None:
            self._task = self._loop.create_task(self._run())

    def stop(self, report=True):
        """report=False: stop watching without announcing that streaming ended."""
        self._report_stop = report
        if self._task:
            self._task.cancel()
            self._task = None

    def status(self) -> dict:
        return {
            "active": self._active,
            "running": self._task is not None,
            "base_port": self._base_port,
            "video_port": self.video_port,
        }

    async def _set_active(self, active: bool):
        if active == self._active:
            return
        self._active = active
        decky.logger.info(f"Sunshine streaming: {'ON' if active else 'OFF'}")
        try:
            await self._on_change(active)
        except Exception:
            decky.logger.exception("Sunshine state callback failed")

    async def _run(self):
        try:
            while True:
                try:
                    ports = await self._loop.run_in_executor(None, bound_udp_ports)
                    await self._set_active(self.video_port in ports)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    decky.logger.exception("Sunshine monitor iteration failed")
                await asyncio.sleep(_POLL_SECONDS)
        except asyncio.CancelledError:
            pass
        finally:
            # Disabled: don't leave a stale ON behind.
            if self._report_stop:
                await self._set_active(False)
