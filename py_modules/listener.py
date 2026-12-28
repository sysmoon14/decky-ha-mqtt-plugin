"""A very small HTTPS server on the home network, for Harbour (the TV).

It shows the same certificate as Rubylight, and lets in who Rubylight lets in: a device that is paired there proves itself
here with the certificate it paired with, and one that is taken off there is out here too. A device that isn't paired can
only say hello and ask to be. Nothing here can change the PC by itself: pairing needs a press on it.
"""

import asyncio
import json
import ssl

import decky

PORT = 47995
_MOST_HEAD, _MOST_BODY = 16 * 1024, 4 * 1024
_MOST_LINES = 40  # at once
_IDLE = 30
_GREETING = 10  # for the TLS handshake


class Refused(Exception):
    """An HTTP status instead of an answer."""

    def __init__(self, status: int, why: str = ""):
        super().__init__(why)
        self.status, self.why = status, why


class Request:
    def __init__(self, method, path, headers, body, address, reader):
        self.method, self.path, self.headers, self.body, self.address, self._reader = method, path, headers, body, address, reader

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
        try:
            while await self._reader.read(1024):
                pass
        except OSError:
            pass


class Listener:
    """routes: {(method, first part of the path): (coroutine(request, rest of the path), "paired" | "anyone")}.
    host: rubylight.Host, or what stands in for it."""

    def __init__(self, routes: dict, host, port: int = PORT):
        self._routes, self._host, self._port = routes, host, port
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
            context = self._host.context()
        except (OSError, ssl.SSLError):
            self.error = "Rubylight has no certificate yet: start it once, then switch this off and on"
            decky.logger.error(f"Games: {self.error}")
            return
        try:
            self._server = await asyncio.start_server(
                self._line, None, self._port, limit=_MOST_HEAD, reuse_address=True, ssl=context, ssl_handshake_timeout=_GREETING
            )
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
        lines = list(self._lines)
        for task in lines:
            task.cancel()
        await asyncio.gather(*lines, return_exceptions=True)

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
        path = target.partition("?")[0]
        keep = version == "HTTP/1.1" and headers.get("connection", "").lower() != "close"
        request = Request(method, path, headers, body, (writer.get_extra_info("peername") or ("",))[0], reader)
        try:
            answer = await self._handle(request, writer.get_extra_info("ssl_object"))
        except Refused as no:
            answer = no
        except (asyncio.CancelledError, OSError):
            raise
        except Exception:
            decky.logger.exception(f"Games: {method} {path} failed")
            answer = Refused(500)
        await self._answer(writer, answer, keep)
        return keep

    async def _handle(self, request, tls):
        _, _, rest = request.path.partition("/")
        first, _, rest = rest.partition("/")
        found = self._routes.get((request.method, first))
        if found is None or "x-harbour" not in request.headers:  # a web page can't send that by itself
            raise Refused(404)
        work, who = found
        if who != "anyone" and not self._host.knows(tls.getpeercert(binary_form=True)):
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
