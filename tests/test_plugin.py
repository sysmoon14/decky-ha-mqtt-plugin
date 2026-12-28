import json
import unittest
from unittest import mock

import fakes
import main
import plugin_settings


class Quiet:
    """A monitor that never reports anything."""

    def __init__(self, *args, **kwargs):
        pass

    def start(self):
        pass

    def stop(self):
        pass


class Startup(unittest.IsolatedAsyncioTestCase):
    async def start(self, ports):
        for target, new in (
            ("AudioVolumeMonitor", Quiet),
            ("GuideButtonMonitor", Quiet),
        ):
            patch = mock.patch.object(main, target, new)
            patch.start()
            self.addCleanup(patch.stop)
        for patch in (
            mock.patch.object(main.external_volume, "conf_exists", lambda: False),
            mock.patch.object(main.Plugin, "_update_loop", new=mock.AsyncMock()),
            mock.patch("sunshine_monitor.bound_udp_ports", lambda *a: ports),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        p = main.Plugin()
        await p._main()
        self.addAsyncCleanup(p._unload)
        return p

    async def test_a_running_sunshine_stream_is_never_reported_as_off(self):
        p = await self.start({47998})
        self.assertEqual(p.mqtt._state["streaming"], "ON")
        await p._unload()
        self.assertEqual(p.mqtt._state["streaming"], "ON")

    async def test_nothing_streaming(self):
        p = await self.start(set())
        self.assertEqual(p.mqtt._state["streaming"], "OFF")

    async def test_says_when_the_stream_is_a_virtual_display(self):
        p = await self.start(set())
        for phase, want in (("active", True), ("idle", False)):
            with mock.patch("virtual_display.ask", new=mock.AsyncMock(return_value={"phase": phase})):
                await p._set_stream_source("sunshine", True)
            self.assertEqual(p.mqtt._state["streaming"], "ON")
            self.assertIs(json.loads(p.mqtt._state["streaming/attributes"])["virtual_display"], want)
            await p._set_stream_source("sunshine", False)
            self.assertIs(json.loads(p.mqtt._state["streaming/attributes"])["virtual_display"], False)

    async def test_save_and_connect_keeps_the_volume_buttons(self):
        p = await self.start(set())
        plugin_settings.save({"volume_buttons_enabled": True})
        await p.save_settings({"volume_buttons_enabled": False, "device_name": "PC"})
        self.assertTrue(p.settings["volume_buttons_enabled"])
        self.assertEqual(p.settings["device_name"], "PC")


if __name__ == "__main__":
    unittest.main()
