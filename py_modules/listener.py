"""A very small HTTP server on the home network, for Harbour (the TV) and for the games' own commands.

Nothing here can change the PC by itself: whoever has the key can read the games list and its pictures; starting and
closing games only works from this machine; and pairing needs a press on this PC. Every request needs the X-Harbour header, which a web page can't send to another site by itself.
"""

import asyncio
import hmac
import json

import decky

PORT = 47995
_MOST_HEAD, _MOST_BODY = 16 * 1024, 4 * 1024
_MOST_LINES = 40  # at once
_IDLE = 30


class Refused(Exception):
    """An HTTP status instead of an answer."""

    def __init__(self, status: int, why: str = ""):
        super().__init__(why)
        self.status, self.why = status, why


class Request:
    def __init__(self, method, path, query, headers, body, address, writer, reader):
        self.method, self.path, self.query, self.headers = method, path, query, headers
        self.body, self.address, self.reader, self.writer = body, address, reader, writer

    @property
    def local(self) -> bool:
        return self.address in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def json(self) -> dict:
        try:
            data = json.loads(self.body or b"{}")
        except ValueError:
            raise Refused(400, "not JSON")
        if not isinstance(data, dict):
            raise Refused(400, "not an object")
        return data

    async def gone(self):
        """Returns once the other side has hung up."""
        while await self.reader.read(1024):
            pass

    async def hold(self, over: asyncio.Event, beat: float = 15):
        """Answers "yes", then keeps the line open until `over`. True if it was, False if the other side hung up first."""
        self.writer.write(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n")
        gone, done = asyncio.ensure_future(self.gone()), asyncio.ensure_future(over.wait())
        try:
            while not done.done() and not gone.done():
                await self.writer.drain()
                await asyncio.wait((gone, done), timeout=beat, return_when=asyncio.FIRST_COMPLETED)
                if not done.done() and not gone.done():
                    self.writer.write(b"1\r\n.\r\n")  # finds out about a line that died without a word
            if done.done():
                self.writer.write(b"0\r\n\r\n")
                await self.writer.drain()
                return True
        except OSError:
            pass
        finally:
            gone.cancel()
            done.cancel()
        return False


class Listener:
    """routes: {(method, first part of the path): (coroutine(request, rest of the path), "key" | "local" | "open")}."""

    def __init__(self, routes: dict, key, port: int = PORT):
        self._routes, self._key, self._port = routes, key, port
        self._server = None
        self._lines = set()
        self.error = ""

    @property
    def running(self) -> bool:
        return self._server is not None

    async def start(self):
        if self._server is not None:
            return
        try:
            self._server = await asyncio.start_server(self._line, None, self._port, limit=_MOST_HEAD, reuse_address=True)
            self.error = ""
            decky.logger.info(f"Games: listening on port {self._port}")
        except OSError as exc:
            self.error = f"Port {self._port} can't be used: {exc.strerror or exc}"
            decky.logger.error(f"Games: {self.error}")

    async def stop(self):
        server, self._server = self._server, None
        if server is None:
            return
        server.close()
        for task in list(self._lines):
            task.cancel()
        await asyncio.gather(*self._lines, return_exceptions=True)

    async def _line(self, reader, writer):
        task = asyncio.current_task()
        if len(self._lines) >= _MOST_LINES:
            writer.close()
            return
        self._lines.add(task)
        try:
            while await self._one(reader, writer):
                pass
        except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError):
            pass  # hung up, or no HTTP
        except asyncio.CancelledError:
            pass  # stopping
        finally:
            self._lines.discard(task)
            writer.close()

    async def _one(self, reader, writer) -> bool:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), _IDLE)
        first, *lines = head.decode("latin-1").split("\r\n")
        method, target, version = first.split(" ")
        headers = {}
        for line in lines:
            name, colon, value = line.partition(":")
            if colon:
                headers[name.strip().lower()] = value.strip()
        size = int(headers.get("content-length") or 0)
        if not 0 <= size <= _MOST_BODY or "transfer-encoding" in headers:
            await self._answer(writer, Refused(413), False)
            return False
        body = await asyncio.wait_for(reader.readexactly(size), _IDLE) if size else b""
        path, _, query = target.partition("?")
        keep = version == "HTTP/1.1" and headers.get("connection", "").lower() != "close"
        request = Request(method, path, dict(p.partition("=")[::2] for p in query.split("&") if p), headers, body,
                          (writer.get_extra_info("peername") or ("",))[0], writer, reader)
        try:
            answer = await self._handle(request)
        except Refused as no:
            answer = no
        except (asyncio.CancelledError, OSError):
            raise
        except Exception:
            decky.logger.exception(f"Games: {method} {path} failed")
            answer = Refused(500)
        if answer is None:
            return False  # it has answered for itself, and the line is done
        await self._answer(writer, answer, keep)
        return keep

    async def _handle(self, request):
        _, _, rest = request.path.partition("/")
        first, _, rest = rest.partition("/")
        found = self._routes.get((request.method, first))
        if found is None or "x-harbour" not in request.headers:
            raise Refused(404)
        work, who = found
        if who == "local" and not request.local:
            raise Refused(403)
        if who == "key" and not hmac.compare_digest(request.headers["x-harbour"].encode(), self._key().encode()):
            raise Refused(401)
        return await work(request, rest)

    async def _answer(self, writer, answer, keep: bool):
        """answer: a dict or list (JSON), (bytes, type[, tag]) or a Refused."""
        status, extra = 200, ""
        if isinstance(answer, Refused):
            status, data, kind = answer.status, answer.why.encode(), "text/plain; charset=utf-8"
        elif isinstance(answer, tuple):
            data, kind, *tag = answer
            extra = f'ETag: "{tag[0]}"\r\n' if tag else ""
        else:
            data, kind = json.dumps(answer, ensure_ascii=False, separators=(",", ":")).encode(), "application/json"
        writer.write(
            f"HTTP/1.1 {status} {'OK' if status == 200 else 'No'}\r\nContent-Type: {kind}\r\nContent-Length: {len(data)}\r\n"
            f"{extra}Cache-Control: no-cache\r\nConnection: {'keep-alive' if keep else 'close'}\r\n\r\n".encode()
        )
        if status != 304:
            writer.write(data)
        await writer.drain()
