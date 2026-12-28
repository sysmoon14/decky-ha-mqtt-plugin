import io
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "py_modules"))
sys.modules.setdefault("decky", types.SimpleNamespace(logger=mock.Mock()))

import sunshine_monitor  # noqa: E402


class StreamActive(unittest.TestCase):
    def active(self, reply, ports=(48132,)):
        opener = mock.Mock()
        if isinstance(reply, Exception):
            opener.open.side_effect = reply
        else:
            opener.open.return_value = io.BytesIO(reply)
        with mock.patch.object(sunshine_monitor, "bound_udp_ports", lambda: set(ports)), \
                mock.patch.object(sunshine_monitor.urllib.request, "build_opener", return_value=opener):
            return sunshine_monitor.stream_active(48123)

    def test_rubylight_idle_with_its_port_open(self):
        self.assertFalse(self.active(b"<RustHostSessionCount>0</RustHostSessionCount>"))

    def test_rubylight_streaming(self):
        self.assertTrue(self.active(b"<RustHostSessionCount>1</RustHostSessionCount>"))

    def test_sunshine_has_no_count_so_the_port_decides(self):
        self.assertTrue(self.active(b"<root></root>"))
        self.assertFalse(self.active(b"<root></root>", ports=()))

    def test_no_answer_so_the_port_decides(self):
        self.assertTrue(self.active(OSError("refused")))


if __name__ == "__main__":
    unittest.main()
