import asyncio
import json
import os
import tempfile
import unittest
from unittest import mock

import fakes
import virtual_display

ACTIVE = {"phase": "active", "width": 1920, "height": 1080, "refresh": 60, "hdr": False, "standby": True}


class VirtualDisplay(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "control")
        for name, value in (("SOCKET", self.path), ("INSTALLED", "/nonexistent"), ("_TIMEOUT", 0.2)):
            patch = mock.patch.object(virtual_display, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    async def serve(self, answer):
        self.asked = []

        async def handle(reader, writer):
            self.asked.append((await reader.readline()).decode())
            if answer is not None:
                writer.write(answer)
                await writer.drain()
                writer.close()

        server = await asyncio.start_unix_server(handle, self.path)
        self.addCleanup(server.close)

    async def test_answer(self):
        await self.serve(json.dumps(ACTIVE).encode() + b"\n")
        state = await virtual_display.ask("standby on")
        self.assertEqual(self.asked, ["standby on\n"])
        self.assertEqual(state, {**ACTIVE, "installed": True, "available": True})

    async def test_not_running(self):
        self.assertEqual(await virtual_display.ask(), {"installed": False, "available": False})

    async def test_no_or_odd_answer(self):
        for answer in (None, b"", b"{\n", b"[]\n", b'{"error": "not understood"}\n'):
            await self.serve(answer)
            self.assertFalse((await virtual_display.ask("release"))["available"], answer)
            os.unlink(self.path)


if __name__ == "__main__":
    unittest.main()
