"""What this plugin needs of Rubylight, the program on this PC that Moonlight and Harbour stream from.

- Its certificate, and which devices are paired with it, so that whoever may play may also ask us (listener.py).
- Its web page, on this machine only, to let a new device in, and to say which non-Steam games belong in its list. That takes
  the sign-in: a key of Rubylight's that may change one setting may change them all, so it would be no safer. It is read from
  the file Rubylight's setup left it in (or the owner put it in) when it is needed, used for that, and never kept, logged or
  shown.
"""

import base64
import json
import os
import re
import ssl
import threading
import urllib.error
import urllib.request

import decky

_LIST_APPS = 0x01000000  # the permission to see what there is to play
_WEB_PORT_OFFSET = 1  # the web page is one above the base port
_USUAL_PORT = 47989


class Trouble(Exception):
    """Something to tell the user."""


def _marks(*paths) -> tuple:
    """Changes when any of these files does."""
    marks = []
    for path in paths:
        try:
            st = os.stat(path)
            marks.append((st.st_mtime_ns, st.st_size, st.st_ino))
        except OSError:
            marks.append(None)
    return tuple(marks)


def _on(value) -> bool:
    return value if isinstance(value, bool) else str(value).strip().lower() in ("1", "true")


def _may_play(device: dict) -> bool:
    try:
        allowed = int(device.get("perm", 0))
    except (TypeError, ValueError):
        return False
    return _on(device.get("enabled", True)) and bool(allowed & _LIST_APPS) and "invited_guest" not in device


class Host:
    def __init__(self, folder: str = None):
        self._dir = folder or os.path.join(decky.DECKY_USER_HOME, ".config", "rubylight")
        self._state = os.path.join(self._dir, "sunshine_state.json")
        self._cert, self._key = (os.path.join(self._dir, "credentials", f) for f in ("cacert.pem", "cakey.pem"))
        self._sign_in_file = os.path.join(self._dir, "console-login")
        self._context = None
        self._own = None  # the marks of the certificate in the context
        self._read = None  # the marks of the paired devices in _paired
        self._paired = frozenset()
        self._trusted = set()  # every one the context was ever given: it can't forget any
        self._lock = threading.Lock()

    # -- who may come in -----------------------------------------------------
    def context(self) -> ssl.SSLContext:
        """Rubylight's own certificate, for our port. A device may come without one of its own, but not with a strange one."""
        self._context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._context.minimum_version = ssl.TLSVersion.TLSv1_2
        self._context.verify_mode = ssl.CERT_OPTIONAL
        self._context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN  # each certificate stands for itself
        self._context.num_tickets = 0
        self._context.sni_callback = self._greet
        self._trusted = set()
        self._own = _marks(self._cert, self._key)
        self._context.load_cert_chain(self._cert, self._key)
        self._look()
        return self._context

    def _greet(self, *_):
        """At the start of every connection: somebody may have been paired since the last."""
        try:
            self._look()
            own = _marks(self._cert, self._key)
            if own != self._own and None not in own:
                self._context.load_cert_chain(self._cert, self._key)
                self._own = own
        except (OSError, ssl.SSLError):
            decky.logger.exception("Games: Rubylight's certificates could not be read again")

    def _look(self):
        with self._lock:
            read = _marks(self._state)
            if read != self._read:
                try:
                    with open(self._state) as f:
                        devices = json.load(f)["root"].get("named_devices") or []
                    self._paired = frozenset(der for d in devices if _may_play(d) for der in _der(d.get("cert")))
                except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                    self._paired = frozenset()
                    if not isinstance(exc, FileNotFoundError):
                        decky.logger.warning(f"Games: Rubylight's list of devices can't be read ({type(exc).__name__})")
                self._read = read
            if self._context is not None:
                for der in self._paired - self._trusted:
                    try:
                        self._context.load_verify_locations(cadata=der)
                    except ssl.SSLError:
                        pass  # not a certificate after all: it can't get in
                    self._trusted.add(der)

    def knows(self, der) -> bool:
        """Whether this certificate belongs to a device that is paired, and still is."""
        self._look()
        return bool(der) and der in self._paired

    # -- letting a device in -------------------------------------------------
    def signed_in(self) -> bool:
        """Whether there is a sign-in to let devices in with."""
        return os.access(self._sign_in_file, os.R_OK)

    def base_port(self) -> int:
        try:
            with open(os.path.join(self._dir, "sunshine.conf")) as f:
                found = re.search(r"^\s*port\s*=\s*(\d+)\s*$", f.read(), re.M)
            return int(found.group(1)) if found else _USUAL_PORT
        except OSError:
            return _USUAL_PORT

    def _call(self, method: str, path: str, data=None):
        try:
            with open(self._sign_in_file, "rb") as f:
                sign_in = base64.b64encode(f.read().strip()).decode()
        except OSError:
            raise Trouble("There is no sign-in for Rubylight's page on this PC") from None
        try:
            context = ssl.create_default_context(cafile=os.path.join(self._dir, "credentials", "console-root.pem"))
        except (OSError, ssl.SSLError):
            raise Trouble("Rubylight's page has no certificate yet") from None
        context.verify_flags &= ~ssl.VERIFY_X509_STRICT  # it is made by Rubylight, not by a shop
        request = urllib.request.Request(
            f"https://localhost:{self.base_port() + _WEB_PORT_OFFSET}{path}",
            method=method,
            data=None if data is None else json.dumps(data).encode(),
            headers={"Authorization": f"Basic {sign_in}", "Content-Type": "application/json"},
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context), _Stay)
        try:
            with opener.open(request, timeout=15) as reply:
                answer = json.loads(reply.read(1 << 20) or b"{}")
                return answer if isinstance(answer, dict) else {}
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise Trouble("Rubylight didn't accept the sign-in on this PC") from None
            raise Trouble(f"Rubylight said no ({exc.code})") from None
        except ValueError:
            raise Trouble("Rubylight gave an odd answer") from None
        except OSError as exc:
            decky.logger.warning(f"Games: Rubylight's page: {getattr(exc, 'reason', exc)}")
            raise Trouble("Rubylight isn't answering") from None

    def let_in(self, pin: str, name: str, address: str) -> None:
        """Lets the device at `address` in, which is waiting with `pin`. Raises Trouble if that didn't work."""
        waiting = self._call("GET", "/api/clients/pending").get("requests") or []
        ours = [r for r in waiting if str(r.get("address", "")).removeprefix("::ffff:") == address and not r.get("internet") and not r.get("webrtc")]
        if len(ours) != 1:
            raise Trouble("Try again: " + ("it is asking more than once" if ours else "it isn't waiting any more"))
        answer = self._call("POST", "/api/pin", {
            "pin": pin, "name": name, "uniqueid": ours[0].get("uniqueid"), "request_id": ours[0].get("request_id"), "access": "play",
        })
        if answer.get("status") not in (True, "true"):
            raise Trouble("Rubylight didn't let it in: try again")

    # -- its list of games ---------------------------------------------------
    def shortcuts(self) -> tuple:
        """Whether Rubylight lists non-Steam games (None: nobody has said), and what it leaves out of its list."""
        settings = self._call("GET", "/api/config")
        if settings.get("status") is not True:
            raise Trouble("Rubylight's settings can't be read")
        out = settings.get("steam_exclude_games")
        if not isinstance(out, list):  # somebody may have typed "570, 730"
            out = [e.strip() for e in str("" if out is None else out).split(",") if e.strip()]
        return settings.get("steam_include_shortcuts"), out

    def set_shortcuts(self, on, out: list) -> None:
        """Both at once, or it could list every one of them in between. It takes them up within a minute, or after a stream."""
        answer = self._call("PATCH", "/api/config", {"steam_include_shortcuts": on, "steam_exclude_games": out or None})
        if answer.get("status") is not True:
            raise Trouble("Rubylight didn't take the change to its list")


class _Stay(urllib.request.HTTPRedirectHandler):
    """The sign-in goes nowhere but to the page it is for."""

    def redirect_request(self, *args, **kwargs):
        return None


def _der(cert) -> list:
    try:
        return [ssl.PEM_cert_to_DER_cert(cert.strip())]
    except (AttributeError, ValueError):
        return []
