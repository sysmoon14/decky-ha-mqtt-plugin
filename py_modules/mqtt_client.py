import asyncio
import json
import os
import re
import sys

import paho.mqtt.client as mqtt

import decky

import ca_certs

ONLINE = "online"
OFFLINE = "offline"


def _sanitize(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", text or "")


def _ca_file(settings: dict):
    """CA bundle to verify the broker against: the user's own file if set
    (e.g. for a broker with a self-signed certificate), else the system one."""
    custom = (settings.get("mqtt_ca_cert") or "").strip()
    if custom:
        # The plugin may run with a different HOME than the desktop user.
        if custom == "~" or custom.startswith("~/"):
            custom = os.path.join(decky.DECKY_USER_HOME, custom[2:])
        return custom
    return ca_certs.system_ca_bundle()


class MqttManager:
    """Wraps a paho-mqtt client: connection lifecycle, publishing and HA discovery."""

    def __init__(self, loop: asyncio.AbstractEventLoop, on_power_command=None):
        self._loop = loop
        self._on_power_command = on_power_command
        self._client: mqtt.Client = None
        self._settings = {}
        self._connected = False
        self._last_error = None
        self.has_battery = True
        # Last value of every retained state topic (suffix -> payload), kept
        # even while disconnected and replayed on every (re)connect.
        self._state = {}

    # -- topic helpers --------------------------------------------------
    @property
    def base_topic(self):
        return self._settings.get("mqtt_base_topic", "decky/steamdeck").strip("/")

    @property
    def device_id(self):
        return _sanitize(self.base_topic)

    def topic(self, suffix: str) -> str:
        return f"{self.base_topic}/{suffix}"

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def last_error(self):
        return self._last_error

    # -- lifecycle --------------------------------------------------------
    def connect(self, settings: dict):
        self.disconnect()
        self._settings = dict(settings)
        host = self._settings.get("mqtt_host")
        if not host:
            self._last_error = "No MQTT broker configured."
            return

        client = mqtt.Client()
        username = self._settings.get("mqtt_username")
        password = self._settings.get("mqtt_password")
        if username:
            client.username_pw_set(username, password or None)
        if self._settings.get("mqtt_use_tls"):
            # Plain tls_set() relies on Python's default CA lookup, which
            # finds nothing under Decky's bundled Python (see ca_certs), so
            # every broker certificate would fail verification.
            try:
                client.tls_set(ca_certs=_ca_file(self._settings))
            except Exception as exc:
                decky.logger.exception("Failed to set up MQTT TLS")
                self._last_error = f"TLS setup failed: {exc}"
                return

        client.will_set(self.topic("availability"), OFFLINE, qos=1, retain=True)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_connect_fail = self._on_connect_fail
        client.on_message = self._on_message

        self._client = client
        default_port = 8883 if self._settings.get("mqtt_use_tls") else 1883
        port = int(self._settings.get("mqtt_port") or default_port)
        try:
            # Short keepalive so the broker flags us offline quickly on suspend.
            client.connect_async(host, port, keepalive=10)
            client.loop_start()
        except Exception as exc:
            decky.logger.exception("Failed to start MQTT connection")
            self._last_error = str(exc)

    def disconnect(self):
        if self._client is None:
            return
        try:
            if self._connected:
                self._client.publish(self.topic("availability"), OFFLINE, qos=1, retain=True)
            self._client.loop_stop()
            self._client.disconnect()
        except Exception:
            decky.logger.exception("Error while disconnecting MQTT client")
        finally:
            self._client = None
            self._connected = False

    # -- callbacks (run on paho's network thread) --------------------------
    def _on_connect(self, client, userdata, flags, rc):
        if rc != 0:
            self._connected = False
            self._last_error = f"Connection failed (rc={rc})"
            decky.logger.error(f"MQTT connect failed with rc={rc}")
            return
        self._connected = True
        self._last_error = None
        decky.logger.info("MQTT connected")
        client.publish(self.topic("availability"), ONLINE, qos=1, retain=True)
        client.subscribe(self.topic("power/set"), qos=1)
        if self._settings.get("ha_discovery"):
            self._publish_discovery()
        # Replay the last known state. Anything reported while we were
        # offline (e.g. the running app at boot, before the broker was
        # reachable) was only cached, and the broker would otherwise keep
        # serving the previous session's retained values.
        for suffix, payload in dict(self._state).items():
            client.publish(self.topic(suffix), payload, qos=0, retain=True)

    def _on_connect_fail(self, client, userdata):
        # paho calls this from inside its `except` block while (re)connecting,
        # so the exception that made the attempt fail is still current here.
        # Surface it (refused, unknown host, TLS verification failed, ...)
        # instead of leaving the panel on a bare "Disconnected".
        exc = sys.exc_info()[1]
        error = f"Connection failed: {exc}" if exc else "Connection failed"
        if error != self._last_error:
            decky.logger.warning(f"MQTT {error}")
        self._last_error = error

    def _on_disconnect(self, client, userdata, rc):
        self._connected = False
        if rc != 0:
            self._last_error = f"Disconnected (rc={rc})"
            decky.logger.warning(f"MQTT disconnected unexpectedly rc={rc}")

    def _on_message(self, client, userdata, msg):
        if msg.topic == self.topic("power/set") and self._on_power_command:
            action = msg.payload.decode("utf-8", "ignore").strip().lower()
            if msg.retain:
                # The broker only sets the retain flag on delivery when it's
                # replaying a stored message at subscribe time, i.e. a
                # leftover from some earlier publish, not a press happening
                # now. Acting on it would rerun the command on every
                # (re)connect: a retained "reboot" means a boot loop. Ignore
                # it and clear it from the broker so it doesn't come back.
                if action:
                    decky.logger.warning(
                        f"Ignoring retained power command '{action}' and clearing it"
                    )
                    client.publish(self.topic("power/set"), "", qos=1, retain=True)
                return
            if action in ("suspend", "shutdown", "reboot"):
                asyncio.run_coroutine_threadsafe(self._on_power_command(action), self._loop)

    # -- publishing ---------------------------------------------------------
    def _connected_client(self):
        # Take one reference: connect()/disconnect() can swap or clear
        # self._client from another thread between a check and the publish.
        client = self._client
        if client is None or not self._connected:
            return None
        return client

    def _publish_state(self, suffix: str, payload):
        """Publish a retained state value and remember it for _on_connect.

        The value is cached even while disconnected, so nothing reported in
        the meantime is lost.
        """
        self._state[suffix] = payload
        client = self._connected_client()
        if client is not None:
            client.publish(self.topic(suffix), payload, qos=0, retain=True)

    def _publish_event(self, suffix: str, kind: str):
        # Events are momentary, so they're neither retained nor replayed.
        client = self._connected_client()
        if client is not None:
            client.publish(
                self.topic(suffix), json.dumps({"event_type": kind}), qos=0, retain=False
            )

    def publish_offline_now(self):
        """Mark as offline immediately (called right before suspend/shutdown)."""
        client = self._connected_client()
        if client is None:
            return
        info = client.publish(self.topic("availability"), OFFLINE, qos=1, retain=True)
        try:
            info.wait_for_publish(timeout=3)
        except Exception:
            pass

    def publish_online_now(self):
        """Mark as online again, e.g. after a power command didn't take effect."""
        client = self._connected_client()
        if client is not None:
            client.publish(self.topic("availability"), ONLINE, qos=1, retain=True)

    def publish_stats(self, stats: dict):
        self._publish_state("stats", json.dumps(stats))

    def publish_volume(self, level: int, muted: bool):
        self._publish_state("volume/level", str(level))
        self._publish_state("volume/muted", "ON" if muted else "OFF")

    def publish_volume_button(self, kind: str):
        # kind: "volume_up" | "volume_down" | "mute_toggle"
        self._publish_event("volume/button", kind)

    def publish_guide_button(self, kind: str):
        # kind: "press"
        self._publish_event("guide_button", kind)

    def publish_streaming(self, sources: dict, virtual_display: bool = False):
        """sources: {"steam_link": bool, "sunshine": bool}.

        `<base>/streaming` stays the combined "anything streaming" flag so the
        TV sync blueprint keeps working unchanged; per-source state goes to
        `<base>/streaming/attributes` (JSON) and `<base>/streaming/sunshine`.
        virtual_display: Sunshine streams a virtual display, so the real screen
        is dark; otherwise it shows the same picture as the stream.
        """
        steam = bool(sources.get("steam_link"))
        sunshine = bool(sources.get("sunshine"))
        source = "sunshine" if sunshine else "steam_link" if steam else "none"
        self._publish_state("streaming", "ON" if steam or sunshine else "OFF")
        self._publish_state(
            "streaming/attributes",
            json.dumps({
                "source": source,
                "steam_link": steam,
                "sunshine": sunshine,
                "virtual_display": sunshine and bool(virtual_display),
            }),
        )
        self._publish_state("streaming/sunshine", "ON" if sunshine else "OFF")

    def publish_app(self, appid, name: str, art: bytes = None):
        # appid None / name "" means nothing is running.
        # The cover art goes first (also when replayed on reconnect), so it's
        # in place by the time Home Assistant sees the app change. An empty
        # retained payload clears it.
        self._publish_state("app/art", art or b"")
        self._publish_state(
            "app", json.dumps({"appid": appid, "name": name or "", "art": bool(art)})
        )

    def publish_update(self, installed: str, latest: str, url: str = None):
        payload = {
            "installed_version": installed,
            "latest_version": latest,
            "title": "MQTT Status (Decky Plugin)",
        }
        if url:
            payload["release_url"] = url
        self._publish_state("update", json.dumps(payload))

    # -- Home Assistant MQTT discovery --------------------------------------
    def _discovery_topic(self, component: str, object_id: str) -> str:
        prefix = self._settings.get("ha_discovery_prefix", "homeassistant").strip("/")
        return f"{prefix}/{component}/{self.device_id}/{object_id}/config"

    def _device_block(self):
        return {
            "identifiers": [self.device_id],
            "name": self._settings.get("device_name") or "SteamOS Device",
            "manufacturer": "Valve",
            "model": "SteamOS",
        }

    def _publish_entity(self, component: str, object_id: str, config: dict, with_availability: bool = True):
        base = {
            "unique_id": f"{self.device_id}_{object_id}",
            "device": self._device_block(),
        }
        if with_availability:
            base.update({
                "availability_topic": self.topic("availability"),
                "payload_available": ONLINE,
                "payload_not_available": OFFLINE,
            })
        base.update(config)
        self._client.publish(
            self._discovery_topic(component, object_id),
            json.dumps(base),
            qos=0,
            retain=True,
        )

    def _publish_discovery(self):
        stats_topic = self.topic("stats")

        # Power state: driven directly by the availability topic (LWT sets it to
        # offline on crash/suspend/power-off), so no availability block here —
        # otherwise HA would show "unavailable" instead of "off".
        self._publish_entity("binary_sensor", "power", {
            "name": "Power",
            "state_topic": self.topic("availability"),
            "payload_on": ONLINE,
            "payload_off": OFFLINE,
            "device_class": "power",
        }, with_availability=False)

        # No availability block: this button must stay pressable while the machine
        # sleeps. The plugin never handles "wake" itself — a Home Assistant
        # automation listens on power/set and sends the WoL magic packet.
        self._publish_entity("button", "wake", {
            "name": "Wake",
            "command_topic": self.topic("power/set"),
            "payload_press": "wake",
            "icon": "mdi:power",
        }, with_availability=False)

        self._publish_entity("button", "suspend", {
            "name": "Suspend",
            "command_topic": self.topic("power/set"),
            "payload_press": "suspend",
            "icon": "mdi:power-sleep",
        })
        self._publish_entity("button", "shutdown", {
            "name": "Shutdown",
            "command_topic": self.topic("power/set"),
            "payload_press": "shutdown",
            "icon": "mdi:power-off",
        })
        self._publish_entity("button", "reboot", {
            "name": "Restart",
            "command_topic": self.topic("power/set"),
            "payload_press": "reboot",
            "device_class": "restart",
        })

        self._publish_entity("sensor", "cpu", {
            "name": "CPU Load",
            "icon": "mdi:cpu-64-bit",
            "state_topic": stats_topic,
            "value_template": "{{ value_json.cpu_percent }}",
            "unit_of_measurement": "%",
            "state_class": "measurement",
        })
        self._publish_entity("sensor", "memory", {
            "name": "Memory Usage",
            "icon": "mdi:memory",
            "state_topic": stats_topic,
            "value_template": "{{ value_json.mem_percent }}",
            "unit_of_measurement": "%",
            "state_class": "measurement",
        })
        self._publish_entity("sensor", "disk", {
            "name": "Disk Usage",
            "icon": "mdi:harddisk",
            "state_topic": stats_topic,
            "value_template": "{{ value_json.disk_percent }}",
            "unit_of_measurement": "%",
            "state_class": "measurement",
        })
        if self.has_battery:
            self._publish_entity("sensor", "battery", {
                "name": "Battery",
                "state_topic": stats_topic,
                "value_template": "{{ value_json.battery_percent }}",
                "unit_of_measurement": "%",
                "device_class": "battery",
                "state_class": "measurement",
            })
            self._publish_entity("binary_sensor", "charging", {
                "name": "Battery Charging",
                "state_topic": stats_topic,
                "value_template": "{{ 'ON' if value_json.battery_charging else 'OFF' }}",
                "device_class": "battery_charging",
            })
        else:
            self._clear_entity("sensor", "battery")
            self._clear_entity("binary_sensor", "charging")
        self._publish_entity("sensor", "gpu_temp", {
            "name": "GPU Temperature",
            "state_topic": stats_topic,
            "value_template": "{{ value_json.gpu_temp_c }}",
            "unit_of_measurement": "°C",
            "device_class": "temperature",
            "state_class": "measurement",
        })
        self._publish_entity("sensor", "gpu_load", {
            "name": "GPU Load",
            "icon": "mdi:expansion-card",
            "state_topic": stats_topic,
            "value_template": "{{ value_json.gpu_busy_percent }}",
            "unit_of_measurement": "%",
            "state_class": "measurement",
        })
        self._publish_entity("sensor", "net_down", {
            "name": "Network Download",
            "icon": "mdi:download-network",
            "state_topic": stats_topic,
            "value_template": "{{ value_json.net_down_kbps }}",
            "unit_of_measurement": "kB/s",
            "device_class": "data_rate",
            "state_class": "measurement",
        })
        self._publish_entity("sensor", "net_up", {
            "name": "Network Upload",
            "icon": "mdi:upload-network",
            "state_topic": stats_topic,
            "value_template": "{{ value_json.net_up_kbps }}",
            "unit_of_measurement": "kB/s",
            "device_class": "data_rate",
            "state_class": "measurement",
        })
        self._publish_entity("sensor", "ip_address", {
            "name": "IP Address",
            "icon": "mdi:ip-network",
            "state_topic": stats_topic,
            "value_template": "{{ value_json.ip_address }}",
            "entity_category": "diagnostic",
        })
        self._publish_entity("sensor", "cpu_temp", {
            "name": "CPU Temperature",
            "state_topic": stats_topic,
            "value_template": "{{ value_json.cpu_temp_c }}",
            "unit_of_measurement": "°C",
            "device_class": "temperature",
            "state_class": "measurement",
        })
        self._publish_entity("sensor", "uptime", {
            "name": "Uptime",
            "state_topic": stats_topic,
            "value_template": "{{ value_json.uptime_s }}",
            "unit_of_measurement": "s",
            "device_class": "duration",
            "state_class": "measurement",
            "entity_category": "diagnostic",
        })
        self._publish_entity("sensor", "volume", {
            "name": "Volume",
            "icon": "mdi:volume-high",
            "state_topic": self.topic("volume/level"),
            "unit_of_measurement": "%",
            "state_class": "measurement",
        })
        self._publish_entity("binary_sensor", "muted", {
            "name": "Muted",
            "icon": "mdi:volume-mute",
            "state_topic": self.topic("volume/muted"),
        })
        self._publish_entity("event", "volume_buttons", {
            "name": "Volume Buttons",
            "icon": "mdi:remote",
            "state_topic": self.topic("volume/button"),
            "event_types": ["volume_up", "volume_down", "mute_toggle"],
        })
        self._publish_entity("event", "guide_button", {
            "name": "Guide Button",
            "icon": "mdi:steam",
            "state_topic": self.topic("guide_button"),
            "event_types": ["press"],
        })
        self._publish_entity("binary_sensor", "docked", {
            "name": "Docked",
            "icon": "mdi:dock-window",
            "state_topic": stats_topic,
            "value_template": "{{ 'ON' if value_json.docked else 'OFF' }}",
        })
        # unique_id/object_id unchanged, so existing entity_ids and blueprint
        # selections keep working; it now covers Steam Link *or* Sunshine.
        self._publish_entity("binary_sensor", "streaming", {
            "name": "Streaming",
            "icon": "mdi:remote-tv",
            "state_topic": self.topic("streaming"),
            "json_attributes_topic": self.topic("streaming/attributes"),
        })
        self._publish_entity("binary_sensor", "sunshine_streaming", {
            "name": "Sunshine Streaming",
            "icon": "mdi:weather-sunny",
            "state_topic": self.topic("streaming/sunshine"),
        })
        self._publish_entity("sensor", "current_app", {
            "name": "Current App",
            "icon": "mdi:gamepad-variant",
            "state_topic": self.topic("app"),
            "value_template": "{{ value_json.name if value_json.name else 'idle' }}",
            "json_attributes_topic": self.topic("app"),
        })
        # The running game's cover art, as Steam's library shows it (custom
        # grid art first). Its type isn't known up front (Steam's cache is
        # JPEG, custom grids are often PNG); browsers and Pillow go by the
        # bytes, not the declared type.
        self._publish_entity("image", "current_app_art", {
            "name": "Current App Art",
            "icon": "mdi:image-frame",
            "image_topic": self.topic("app/art"),
            "content_type": "image/jpeg",
        })
        self._publish_entity("update", "plugin", {
            "name": "Plugin Update",
            "state_topic": self.topic("update"),
            "entity_category": "diagnostic",
            "icon": "mdi:package-up",
        })
        # Clean up entities from older plugin versions.
        self._clear_entity("switch", "cec_mode")
        self._client.publish(self.topic("cec/mode"), "", qos=0, retain=True)

    def _clear_entity(self, component: str, object_id: str):
        self._client.publish(self._discovery_topic(component, object_id), "", qos=0, retain=True)
