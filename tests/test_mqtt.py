import asyncio
import json
import types
import unittest
from unittest import mock

import fakes
import mqtt_client
import sunshine_monitor


def message(topic, payload, retain=False):
    return types.SimpleNamespace(topic=topic, payload=payload.encode(), retain=retain)


class Mqtt(unittest.TestCase):
    def setUp(self):
        self.commands = []

        async def on_power(action):
            self.commands.append(action)

        self.loop = asyncio.new_event_loop()
        self.addCleanup(self.loop.close)
        self.m = mqtt_client.MqttManager(self.loop, on_power)
        self.client = fakes.Client()
        with mock.patch.object(mqtt_client.mqtt, "Client", return_value=self.client):
            self.m.connect({"mqtt_host": "broker", "mqtt_base_topic": "t", "ha_discovery": False})
        self.client.published.clear()

    def last(self):
        return {t: p for t, p, _ in self.client.published}

    def online(self):
        self.m._on_connect(self.client, None, {}, 0)

    def run_loop(self):
        self.loop.run_until_complete(asyncio.sleep(0.01))

    def test_state_reported_offline_is_sent_on_connect(self):
        self.m.publish_streaming({"steam_link": False, "sunshine": True})
        self.m.publish_app(730, "Game", b"jpeg")
        self.assertEqual(self.client.published, [])
        self.online()
        sent = self.last()
        self.assertEqual((sent["t/streaming"], sent["t/streaming/sunshine"]), ("ON", "ON"))
        self.assertEqual(json.loads(sent["t/streaming/attributes"])["source"], "sunshine")
        self.assertEqual(sent["t/app/art"], b"jpeg")
        self.assertTrue(json.loads(sent["t/app"])["art"])

    def test_art_is_sent_before_the_app(self):
        self.m.publish_app(None, "")
        self.m.publish_app(730, "Game", b"jpeg")
        self.online()
        topics = [t for t, _, _ in self.client.published]
        self.assertLess(topics.index("t/app/art"), topics.index("t/app"))

    def test_any_source_counts_as_streaming(self):
        self.online()
        for steam, sun, want in ((0, 0, "OFF"), (1, 0, "ON"), (0, 1, "ON"), (1, 1, "ON")):
            self.m.publish_streaming({"steam_link": steam, "sunshine": sun})
            self.assertEqual(self.last()["t/streaming"], want)

    def test_power_command(self):
        self.online()
        self.m._on_message(self.client, None, message("t/power/set", "suspend"))
        self.run_loop()
        self.assertEqual(self.commands, ["suspend"])

    def test_old_power_command_is_ignored_and_cleared(self):
        self.online()
        self.client.published.clear()
        self.m._on_message(self.client, None, message("t/power/set", "reboot", retain=True))
        self.run_loop()
        self.assertEqual(self.commands, [])
        self.assertEqual(self.client.published, [("t/power/set", "", True)])


class Sunshine(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.ports, self.reports = set(), []

        async def changed(active):
            self.reports.append(active)

        patch = mock.patch.object(sunshine_monitor, "bound_udp_ports", lambda: self.ports)
        patch.start()
        self.addCleanup(patch.stop)
        self.changed = changed

    def monitor(self):
        return sunshine_monitor.SunshineMonitor(asyncio.get_running_loop(), self.changed)

    async def test_reload_during_a_stream_reports_nothing(self):
        self.ports = {47998}
        m = self.monitor()
        self.assertTrue(m.check_now())
        m.start()
        await asyncio.sleep(0.05)
        m.stop(report=False)
        await asyncio.sleep(0.05)
        self.assertEqual(self.reports, [])

    async def test_switching_it_off_reports_off(self):
        self.ports = {47998}
        m = self.monitor()
        m.start()
        await asyncio.sleep(0.05)
        m.stop()
        await asyncio.sleep(0.05)
        self.assertEqual(self.reports, [True, False])


if __name__ == "__main__":
    unittest.main()
