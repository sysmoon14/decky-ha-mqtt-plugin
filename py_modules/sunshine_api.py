"""Sunshine's own web API, on this machine: letting a device in, and having the list read again.

The sign-in is the one Decky Sunshine keeps for its own panel. It is only ever sent to Sunshine on 127.0.0.1, and never
logged or shown.
"""

import json
import os
import ssl
import urllib.error
import urllib.request

import decky

_WEB_PORT_OFFSET = 1  # the web page is one above the base port
_SIGN_IN = "Decky Sunshine/decky-sunshine.json"


class Trouble(Exception):
    """Something to tell the user."""


def _sign_in() -> str:
    path = os.path.join(decky.DECKY_USER_HOME, "homebrew", "settings", _SIGN_IN)
    try:
        with open(path) as f:
            return str(json.load(f).get("lastAuthHeader") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def signed_in() -> bool:
    return bool(_sign_in())


def _call(base_port: int, method: str, path: str, data=None, timeout: float = 15):
    sign_in = _sign_in()
    if not sign_in:
        raise Trouble("Sign in to Sunshine once in the Decky Sunshine panel first")
    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE  # its certificate is its own, and it's this machine
    request = urllib.request.Request(
        f"https://127.0.0.1:{base_port + _WEB_PORT_OFFSET}{path}",
        method=method,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Authorization": sign_in, "Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))
    try:
        with opener.open(request, timeout=timeout) as reply:
            answer = json.loads(reply.read(4 << 20) or b"{}")
            return answer if isinstance(answer, dict) else {}
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise Trouble("Sunshine didn't accept the sign-in: sign in again in the Decky Sunshine panel") from None
        raise Trouble(f"Sunshine said no ({exc.code})") from None
    except ValueError:
        raise Trouble("Sunshine gave an odd answer") from None
    except OSError:
        raise Trouble("Sunshine isn't running") from None


def _yes(answer) -> bool:
    return answer.get("status") in (True, "true")


def pair(base_port: int, pin: str, name: str, address: str) -> None:
    """Lets the device at `address` in, which is waiting with `pin`. Raises Trouble if that didn't work."""
    try:
        waiting = _call(base_port, "GET", "/api/pin").get("pairings")
    except Trouble:
        waiting = None  # an older Sunshine only has the other half; anything else is said again below
    if waiting is None:
        done = _yes(_call(base_port, "POST", "/api/pin", {"pin": pin, "name": name}))
    else:
        ours = [p for p in waiting if str(p.get("address", "")).removeprefix("::ffff:") == address]
        if len(ours) != 1:
            raise Trouble("Try again: " + ("it isn't waiting any more" if not ours else "it is asking more than once"))
        done = _yes(_call(base_port, "POST", "/api/pin", {"pairing_id": ours[0]["id"], "pin": pin, "name": name}))
    if not done:
        raise Trouble("Sunshine didn't let it in: try again")


def read_list_again(base_port: int) -> bool:
    """Older versions only look at their list again when it is saved through them: save one of our entries as it is."""
    try:
        version = str(_call(base_port, "GET", "/api/config").get("version", ""))
        if _number(version) >= (2026, 1227):
            return False  # looks by itself
        apps = _call(base_port, "GET", "/api/apps").get("apps") or []
        index = next((i for i, a in enumerate(apps) if "/streamdisplay/" in str(a.get("cmd", ""))), None)
        if index is None:
            index = 0 if apps else None
        if index is None:
            return False
        return _yes(_call(base_port, "POST", "/api/apps", {**apps[index], "index": index}))
    except Trouble as exc:
        decky.logger.info(f"Games: Sunshine reads its list when it next starts ({exc})")
        return False


def _number(version: str) -> tuple:
    parts = []
    for part in version.lstrip("v").split("."):
        digits = "".join(c for c in part if c.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) or (0,)
