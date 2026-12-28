import asyncio
import subprocess
import time

import decky

import app_art
import audio_volume
import external_volume
import plugin_settings
import system_stats
import update_check
import virtual_display
from audio_volume import AudioVolumeMonitor
from external_volume import ExternalVolumeServer
from games import Games
from guide_button import GuideButtonMonitor
from mqtt_client import MqttManager
from proc_env import user_env
from sunshine_monitor import SunshineMonitor, parse_base_port

_POWER_COMMANDS = {
    "suspend": ["systemctl", "suspend"],
    "shutdown": ["systemctl", "poweroff"],
    "reboot": ["systemctl", "reboot"],
}

# How long to wait for the frontend to confirm it handed a power action to
# Steam before falling back to systemctl.
_POWER_FRONTEND_ACK_SECONDS = 3
# If the machine is still demonstrably awake this long after a power action,
# it didn't happen: mark the device online again instead of leaving Home
# Assistant believing it's asleep/off.
_POWER_VERIFY_SECONDS = {"suspend": 30, "shutdown": 90, "reboot": 90}

# Minimum gap between two identical volume-button events (up/down/mute each
# tracked separately) before we forward another one. Steam's varlink calls
# can otherwise fire faster than downstream consumers (e.g. a TV over HDMI-CEC
# or a Home Assistant automation) can act on, so debounce at the source
# instead of leaving it to every consumer.
_VOLUME_BUTTON_DEBOUNCE_SECONDS = 0.4

# Changed only by their own switches. The panel sends back every setting it loaded when it opened, so taking these from
# there would undo a switch made earlier in the same visit.
_OWN_SETTINGS = ("volume_buttons_enabled", "games_enabled", "harbour_key")


class Plugin:
    # -- lifecycle ----------------------------------------------------------
    async def _main(self):
        self.loop = asyncio.get_event_loop()
        self.settings = plugin_settings.load()

        # Create the MQTT manager before the first await below: the frontend
        # can call set_running_app/set_streaming as soon as _main yields, and
        # those need self.mqtt to exist. Constructing it doesn't connect.
        self.mqtt = MqttManager(self.loop, self._handle_power_command)
        self.games = Games(self.loop, lambda: self.settings)  # also before the first await
        self._running_app = {"appid": None, "name": ""}
        # Streaming state per source; <base>/streaming is ON if any is active.
        self._streaming = {"steam_link": False, "sunshine": False}
        self._on_virtual_display = False
        self.sunshine = SunshineMonitor(
            self.loop,
            lambda active: self._set_stream_source("sunshine", active),
            self.settings.get("sunshine_port", 47989),
        )
        # A Sunshine stream outlives a plugin reload, so look before the first
        # report: an OFF here would make Home Assistant turn the TV on while
        # someone is playing elsewhere.
        if self.settings.get("sunshine_enabled", True):
            self._streaming["sunshine"] = self.sunshine.check_now()
        # Start from a clean slate. No app or Steam Link stream is known yet;
        # the frontend reports the real values (it re-reports the running app
        # on load, then every change). Without this, a game or stream that was
        # active when the machine went down stays "on" in the broker's
        # retained state, and a stale streaming=ON also stops the TV sync
        # blueprint from suspending the machine when the TV goes off.
        # (If only the plugin reloads during a Steam Link stream, that reads
        # OFF until the next Remote Play device change — the lesser evil.)
        self.mqtt.publish_app(None, "")
        self.mqtt.publish_streaming(self._streaming)

        self.ext_volume = ExternalVolumeServer(self._handle_volume_button)
        self._volume_button_last = {}

        # Repair installs hit by an earlier Save & Connect bug: the panel sent
        # back a stale volume_buttons_enabled=False, switching the flag off
        # while the WirePlumber fragment stayed in place. On the next boot the
        # socket never started, so Steam showed +/- buttons wired to nothing
        # (no working volume at all). The fragment is only ever written when
        # the user enables the feature, so treat its presence as their intent.
        if not self.settings.get("volume_buttons_enabled") and external_volume.conf_exists():
            decky.logger.warning(
                "Volume-button config present but setting was off; re-enabling to match"
            )
            plugin_settings.save({"volume_buttons_enabled": True})
            self.settings["volume_buttons_enabled"] = True

        # Do this before anything else in startup: Steam only checks once,
        # at Gamescope session start, whether the HDMI output supports
        # external volume control. If our varlink socket/config aren't up
        # yet at that exact moment, Steam falls back to its normal volume
        # slider and doesn't re-check later — only touching a volume slider
        # manually seemed to make it re-probe. Always restarting WirePlumber
        # here (even if the conf didn't change) after our socket already
        # exists fixes this, confirmed across a real reboot; running it
        # first gives it the earliest possible start against Steam's own
        # startup instead of queuing behind MQTT/monitor setup below.
        if self.settings.get("volume_buttons_enabled"):
            try:
                await self.ext_volume.start()
                ok, changed, msg = external_volume.write_conf()
                decky.logger.info(f"ExternalVolume conf on boot: {msg}")
                if ok:
                    external_volume.restart_wireplumber()
            except Exception:
                decky.logger.exception("Failed to start ExternalVolume server on boot")

        self.mqtt.has_battery = system_stats.has_battery()
        self.volume_monitor = AudioVolumeMonitor(self.loop, self._handle_volume_change)
        self.guide_button = GuideButtonMonitor(self.loop, self._handle_guide_button)

        if self.settings.get("mqtt_host"):
            self.mqtt.connect(self.settings)

        self.volume_monitor.start()
        self.guide_button.start()

        if self._streaming["sunshine"]:
            await self._set_stream_source("sunshine", True)  # adds which screen it uses
        if self.settings.get("sunshine_enabled", True):
            self.sunshine.start()

        self._update_cache = None
        await self.games.start()

        self._stats_task = self.loop.create_task(self._stats_loop())
        self._resume_task = self.loop.create_task(self._resume_watch())
        self._update_task = self.loop.create_task(self._update_loop())
        decky.logger.info("MQTT Status plugin started")

    async def _unload(self):
        if hasattr(self, "_stats_task"):
            self._stats_task.cancel()
        if hasattr(self, "_resume_task"):
            self._resume_task.cancel()
        if hasattr(self, "_update_task"):
            self._update_task.cancel()
        if hasattr(self, "volume_monitor"):
            self.volume_monitor.stop()
        if hasattr(self, "guide_button"):
            self.guide_button.stop()
        if hasattr(self, "sunshine"):
            # Unloading says nothing about the stream, which carries on.
            self.sunshine.stop(report=False)
        if hasattr(self, "ext_volume"):
            await self.ext_volume.stop()
        if hasattr(self, "games"):
            await self.games.stop()
        if hasattr(self, "mqtt"):
            self.mqtt.disconnect()
        decky.logger.info("MQTT Status plugin unloaded")

    async def _uninstall(self):
        external_volume.remove_conf()
        if hasattr(self, "games") and self.games.enabled:
            await self.games.turn(False)  # Sunshine's games would start nothing without us
        await self._unload()

    async def _migration(self):
        decky.logger.info("No migrations necessary")

    # -- background loops ----------------------------------------------------
    async def _stats_loop(self):
        while True:
            try:
                stats = system_stats.collect()
                self.mqtt.publish_stats(stats)
                await decky.emit("stats_update", stats)
            except Exception:
                decky.logger.exception("Failed to collect/publish system stats")
            interval = max(5, int(self.settings.get("publish_interval", 15)))
            await asyncio.sleep(interval)

    async def _resume_watch(self):
        """Detect suspend/resume via wall-clock jumps and refresh stale connections.

        asyncio timers use CLOCK_MONOTONIC, which pauses during suspend — so a big
        wall-clock delta across one sleep tick means the machine just woke up.
        """
        interval = 5
        last_wall = time.time()
        while True:
            await asyncio.sleep(interval)
            now_wall = time.time()
            if now_wall - last_wall > interval + 45:
                decky.logger.info("Resume from suspend detected, refreshing connections")
                try:
                    await self._on_resume()
                except Exception:
                    decky.logger.exception("Resume refresh failed")
            last_wall = time.time()

    async def _update_loop(self):
        # First check shortly after boot (give the network a moment), then
        # re-check twice a day so the HA update entity stays current.
        await asyncio.sleep(30)
        while True:
            try:
                await self.check_update()
            except Exception:
                decky.logger.exception("Update check failed")
            await asyncio.sleep(12 * 3600)

    async def _on_resume(self):
        # Give the network and audio stack a moment to settle.
        await asyncio.sleep(5)
        # WirePlumber's external-volume route and the pactl subscription go stale
        # across suspend — the same fix as the manual "Restart audio service" button.
        if self.settings.get("volume_buttons_enabled"):
            await self.loop.run_in_executor(None, external_volume.restart_wireplumber)
        self.volume_monitor.kick()
        # Force a clean MQTT reconnect; on_connect republishes availability,
        # discovery and the last known state (app, streaming, volume, ...).
        self.mqtt.connect(self.settings)

    async def _handle_volume_change(self, level: int, muted: bool):
        self.mqtt.publish_volume(level, muted)
        await decky.emit("volume_changed", level, muted)

    async def _handle_volume_button(self, kind: str):
        now = time.monotonic()
        last = self._volume_button_last.get(kind, 0.0)
        if now - last < _VOLUME_BUTTON_DEBOUNCE_SECONDS:
            return
        self._volume_button_last[kind] = now
        self.mqtt.publish_volume_button(kind)
        await decky.emit("volume_button", kind)

    async def _handle_guide_button(self, kind: str):
        decky.logger.info(f"Guide button: {kind}")
        self.mqtt.publish_guide_button(kind)
        await decky.emit("guide_button", kind)

    async def _handle_power_command(self, action: str):
        if action not in _POWER_COMMANDS:
            return
        decky.logger.info(f"Power command via MQTT: {action}")
        # Flag offline right away so the HA power sensor flips without LWT delay.
        await self.loop.run_in_executor(None, self.mqtt.publish_offline_now)

        started_wall = time.time()
        dispatched = await self._power_via_steam(action)
        if not dispatched:
            dispatched = await self._power_via_systemctl(action)

        if not dispatched:
            await self._power_failed(action, "could not be started (see log above)")
            return

        # Verify it actually happened. asyncio timers use CLOCK_MONOTONIC, which
        # stops during suspend, so after a real suspend + resume the wall clock
        # will have jumped far past the wait; after shutdown/reboot we never get
        # here at all.
        wait = _POWER_VERIFY_SECONDS[action]
        await asyncio.sleep(wait)
        if time.time() - started_wall < wait + 20:
            await self._power_failed(action, f"machine still awake after {wait}s")

    async def _power_via_steam(self, action: str) -> bool:
        """Ask the frontend to use Steam's own power calls
        (SteamClient.System.SuspendPC/ShutdownPC/RestartPC). These are what
        Steam's power menu uses and need no polkit rule."""
        self._power_ack = asyncio.Event()
        self._power_ack_ok = False
        await decky.emit("power_command", action)
        try:
            await asyncio.wait_for(self._power_ack.wait(), _POWER_FRONTEND_ACK_SECONDS)
        except asyncio.TimeoutError:
            decky.logger.warning(f"No frontend response for {action}, falling back to systemctl")
            return False
        if not self._power_ack_ok:
            decky.logger.warning(f"Steam rejected {action}, falling back to systemctl")
        return self._power_ack_ok

    async def power_ack(self, action: str, ok: bool, error: str = ""):
        """Called by the frontend after it tried a Steam power call."""
        if ok:
            decky.logger.info(f"Power command {action} handed to Steam")
        else:
            decky.logger.error(f"Steam power call for {action} failed: {error}")
        if getattr(self, "_power_ack", None) is not None:
            self._power_ack_ok = bool(ok)
            self._power_ack.set()

    async def _power_via_systemctl(self, action: str) -> bool:
        def run():
            return subprocess.run(
                _POWER_COMMANDS[action], capture_output=True, text=True, timeout=15, env=user_env()
            )

        try:
            result = await self.loop.run_in_executor(None, run)
        except Exception:
            decky.logger.exception(f"Power command {action} failed")
            return False
        if result.returncode != 0:
            output = (result.stderr or result.stdout or "").strip()
            hint = ""
            if "authentication" in output.lower():
                hint = " (polkit rule missing, see README: Power buttons & Wake-on-LAN)"
            decky.logger.error(f"Power command {action} failed: {output}{hint}")
            return False
        return True

    async def _power_failed(self, action: str, reason: str):
        decky.logger.error(f"Power command {action} didn't take effect: {reason}; marking online again")
        await self.loop.run_in_executor(None, self.mqtt.publish_online_now)
        await decky.emit("power_failed", action, reason)

    # -- MQTT / general settings, callable from the frontend ----------------
    async def get_settings(self) -> dict:
        return {k: v for k, v in self.settings.items() if k != "harbour_key"}

    async def save_settings(self, settings: dict) -> dict:
        settings = {k: v for k, v in (settings or {}).items() if k not in _OWN_SETTINGS}
        plugin_settings.save(settings)
        self.settings = plugin_settings.load()
        self.mqtt.connect(self.settings)
        self._apply_sunshine_settings()
        return await self.get_settings()

    def _apply_sunshine_settings(self):
        self.sunshine.set_base_port(self.settings.get("sunshine_port", 47989))
        if self.settings.get("sunshine_enabled", True):
            self.sunshine.start()
        else:
            self.sunshine.stop()  # its shutdown path reports Sunshine as OFF

    async def get_connection_status(self) -> dict:
        return {
            "connected": self.mqtt.is_connected,
            "error": self.mqtt.last_error,
        }

    async def get_current_volume(self) -> dict:
        level, muted = audio_volume.get_current()
        return {"level": level, "muted": muted}

    async def get_current_stats(self) -> dict:
        return system_stats.collect()

    async def set_running_app(self, appid=None, name=None):
        """Called by the frontend on app start/stop (SteamClient lifetime events)."""
        self._running_app = {"appid": appid, "name": name or ""}
        art = None
        if appid is not None:
            try:
                path = await self.loop.run_in_executor(
                    None, app_art.find_art, appid, decky.DECKY_USER_HOME
                )
                art = await self.loop.run_in_executor(None, app_art.read_art, path)
                decky.logger.info(f"Cover art for {appid}: {path or 'none found'}")
            except Exception:
                decky.logger.exception(f"Failed to read cover art for {appid}")
            if self._running_app.get("appid") != appid:
                return  # another app started or this one stopped meanwhile
        self.mqtt.publish_app(appid, name or "", art)

    async def set_streaming(self, active: bool):
        """Called by the frontend when a Steam Link / Remote Play device's status
        changes to/from "Streaming" (SteamClient.RemotePlay.RegisterForDevicesChanges)."""
        await self._set_stream_source("steam_link", active)

    async def _set_stream_source(self, source: str, active: bool):
        self._streaming[source] = bool(active)
        # Sunshine only starts streaming once the virtual display is up, so the
        # service's answer is already the right one here.
        if source == "sunshine":
            state = await virtual_display.ask() if active else {}
            if self._streaming["sunshine"] != active:
                return  # it stopped or started again while we asked
            self._on_virtual_display = state.get("phase") == "active"
        self.mqtt.publish_streaming(self._streaming, self._on_virtual_display)
        await decky.emit("streaming_changed", dict(self._streaming))

    async def sunshine_configure(self, enabled: bool, port=47989) -> dict:
        """Save + apply Sunshine settings without reconnecting MQTT."""
        plugin_settings.save({"sunshine_enabled": bool(enabled), "sunshine_port": parse_base_port(port)})
        self.settings = plugin_settings.load()
        self._apply_sunshine_settings()
        return await self.get_streaming_state()

    async def get_streaming_state(self) -> dict:
        return {
            **self._streaming,
            "sunshine_enabled": bool(self.settings.get("sunshine_enabled", True)),
            "sunshine_video_port": self.sunshine.video_port,
        }

    # -- virtual display service, callable from the frontend ----------------
    async def virtual_display_status(self) -> dict:
        return await virtual_display.ask()

    async def virtual_display_release(self) -> dict:
        """End the stream on the virtual display and give the real screen back."""
        return await virtual_display.ask("release")

    async def virtual_display_standby(self, enabled: bool) -> dict:
        return await virtual_display.ask(f"standby {'on' if enabled else 'off'}")

    # -- games (games.py), callable from the frontend -----------------------
    async def games_state(self) -> dict:
        return self.games.state()

    async def games_set(self, enabled: bool) -> dict:
        await self.games.turn(enabled)
        return self.games.state()

    async def games_library(self, games: list) -> None:
        await self.games.set_library(games)

    async def games_pending(self) -> list:
        return self.games.pending()

    async def game_over(self, game_id: str, why: str = "") -> None:
        await self.games.game_over(game_id, why)

    async def games_answer(self, token: str, value=None) -> None:
        await self.games.answer(token, value)

    async def check_update(self) -> dict:
        now = time.monotonic()
        if self._update_cache and now - self._update_cache[0] < 3600:
            return self._update_cache[1]
        current = update_check.current_version()
        latest = await self.loop.run_in_executor(None, update_check.fetch_latest)
        info = {
            "current": current,
            "latest": latest["version"] if latest else None,
            "update_available": bool(
                latest and update_check.is_newer(latest["version"], current)
            ),
            "url": latest["url"] if latest else None,
        }
        if latest:
            # Only cache successful checks so a flaky network retries sooner.
            self._update_cache = (now, info)
            self.mqtt.publish_update(current, latest["version"], latest["url"])
        return info

    # -- relative volume buttons (+/-), callable from the frontend -----------
    async def volume_buttons_get_state(self) -> dict:
        return {
            "enabled": bool(self.settings.get("volume_buttons_enabled")),
            "running": self.ext_volume.running,
            "conf_exists": external_volume.conf_exists(),
        }

    async def volume_buttons_set(self, enabled: bool) -> dict:
        if enabled:
            ok, _, msg = await self.loop.run_in_executor(None, external_volume.write_conf)
            if not ok:
                return {"ok": False, "output": msg, "enabled": False}
            await self.ext_volume.start()
            wp_ok, wp_out = await self.loop.run_in_executor(
                None, external_volume.restart_wireplumber
            )
            plugin_settings.save({"volume_buttons_enabled": True})
            self.settings["volume_buttons_enabled"] = True
            output = msg if wp_ok else f"{msg} WirePlumber restart failed: {wp_out}"
            output += " If +/- buttons don't appear, restart Steam or reboot."
            return {"ok": wp_ok, "output": output, "enabled": True}

        await self.ext_volume.stop()
        await self.loop.run_in_executor(None, external_volume.remove_conf)
        wp_ok, wp_out = await self.loop.run_in_executor(
            None, external_volume.restart_wireplumber
        )
        plugin_settings.save({"volume_buttons_enabled": False})
        self.settings["volume_buttons_enabled"] = False
        output = "Disabled, the normal volume slider is active again."
        if not wp_ok:
            output += f" WirePlumber restart failed: {wp_out}"
        return {"ok": wp_ok, "output": output, "enabled": False}

    async def wireplumber_restart(self) -> dict:
        ok, out = await self.loop.run_in_executor(None, external_volume.restart_wireplumber)
        return {"ok": ok, "output": out or "WirePlumber restarted."}
