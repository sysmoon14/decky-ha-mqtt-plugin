"""Stand-ins for Decky and the MQTT client, so the backend can be tested on any machine."""
import logging
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "py_modules")]

HOME = Path(tempfile.mkdtemp())
emitted = []


async def _emit(event, *args):
    emitted.append((event, *args))


decky = types.ModuleType("decky")
decky.logger = logging.getLogger("decky")
decky.logger.addHandler(logging.NullHandler())
decky.logger.propagate = False
decky.emit = _emit
decky.DECKY_USER_HOME = str(HOME)
decky.DECKY_PLUGIN_DIR = str(ROOT)
decky.DECKY_PLUGIN_SETTINGS_DIR = str(HOME)
decky.DECKY_PLUGIN_VERSION = "0"
sys.modules["decky"] = decky


class Client:
    """Records what is published instead of talking to a broker."""

    def __init__(self, *args, **kwargs):
        self.published = []
        self.subscribed = []

    def publish(self, topic, payload=None, qos=0, retain=False):
        self.published.append((topic, payload, retain))
        return types.SimpleNamespace(wait_for_publish=lambda timeout=None: None)

    def subscribe(self, topic, qos=0):
        self.subscribed.append(topic)

    def __getattr__(self, name):
        return lambda *args, **kwargs: None
