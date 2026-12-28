import json
import os

import decky

SETTINGS_FILE = os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "settings.json")

DEFAULTS = {
    "mqtt_host": "",
    "mqtt_port": 1883,
    "mqtt_username": "",
    "mqtt_password": "",
    "mqtt_use_tls": False,
    "mqtt_ca_cert": "",
    "mqtt_base_topic": "decky/steamdeck",
    "publish_interval": 15,
    "ha_discovery": True,
    "ha_discovery_prefix": "homeassistant",
    "device_name": "SteamOS Device",
    "volume_buttons_enabled": False,
    # Sunshine/Moonlight streaming detection (watches Sunshine's stream socket).
    "sunshine_enabled": True,
    # Sunshine's "port" setting (base port); only change if you changed it in Sunshine.
    "sunshine_port": 47989,
    # The whole Steam library, for Harbour on a TV (games.py).
    "games_enabled": False,
    # Letting a new TV in with one press, with the sign-in for Rubylight's page (rubylight.py).
    "games_pairing": False,
    # Keeping the non-Steam games that are installed in Rubylight's list, with that same sign-in.
    "games_shortcuts": False,
}


def load() -> dict:
    data = dict(DEFAULTS)
    try:
        if os.path.isfile(SETTINGS_FILE):
            with open(SETTINGS_FILE, "r") as f:
                stored = json.load(f)
            if isinstance(stored, dict):
                data.update(stored)
    except Exception:
        decky.logger.exception("Failed to load settings, falling back to defaults")
    return data


def save(data: dict) -> None:
    os.makedirs(decky.DECKY_PLUGIN_SETTINGS_DIR, exist_ok=True)
    merged = load()
    merged.update(data or {})
    with open(SETTINGS_FILE, "w") as f:
        json.dump(merged, f, indent=2)
