"""Talk to the virtual display service (see stream-display/).

The service switches the screens and needs root, so it runs on its own: a Decky
restart or a plugin update can't take the picture away mid-game. The plugin only
asks what it is doing and passes on the panel's buttons, over a Unix socket the
deck user may use: one line in, one line of JSON back.
"""

import asyncio
import json
import os

import decky

SOCKET = "/run/streamdisplay/control"
INSTALLED = "/opt/streamdisplay/streamdisplay.py"
_TIMEOUT = 3


_GAMES_TIMEOUT = 60  # a first list of hundreds of covers is a lot to copy


async def _ask(command: str) -> dict:
    reader, writer = await asyncio.open_unix_connection(SOCKET, limit=4 << 20)
    try:
        writer.write(command.encode() + b"\n")
        await writer.drain()
        return json.loads(await reader.readline())
    finally:
        writer.close()


async def ask(command: str = "status") -> dict:
    """The service's state after `command` ("status", "release", "standby on|off").

    Always has "installed" and "available"; the rest only when it answered.
    """
    result = {"installed": os.path.exists(INSTALLED), "available": False}
    try:
        reply = await asyncio.wait_for(_ask(command), _TIMEOUT)
    except (OSError, ValueError, asyncio.TimeoutError) as exc:
        if command != "status":
            decky.logger.warning(f"Virtual display: no answer to {command!r}: {exc!r}")
        return result
    if not isinstance(reply, dict) or "phase" not in reply:
        decky.logger.warning(f"Virtual display: unexpected answer to {command!r}: {reply!r}")
        return result
    return {**result, **reply, "installed": True, "available": True}


async def give_games(folder) -> dict:
    """Hand over the games for Sunshine's list (games.json and covers in `folder`), or None for no games.

    {"games": how many, "changed": bool, "names": {id: name in the list}}, or {"error": why}.
    """
    try:
        reply = await asyncio.wait_for(_ask(f"games {folder or 'off'}"), _GAMES_TIMEOUT)
    except (OSError, asyncio.TimeoutError) as exc:
        return {"error": f"The virtual display service isn't answering ({type(exc).__name__})"}
    except ValueError:
        return {"error": "The virtual display service gave an odd answer"}
    if reply.get("error") == "not understood":
        return {"error": "The virtual display service is too old: run its install.sh again"}
    return reply
