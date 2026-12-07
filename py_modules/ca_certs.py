"""Locate the system CA bundle for TLS verification.

Decky Loader runs plugins under its own PyInstaller-bundled Python, which
doesn't know where SteamOS keeps its CA bundle. Python's default certificate
lookup then finds nothing, and every TLS certificate check fails. Anything
that verifies certificates (the MQTT client, the update check) should load
this bundle explicitly.
"""

import os

CA_PATHS = (
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/ssl/cert.pem",
)


def system_ca_bundle():
    """Return the path of the first CA bundle that exists, or None."""
    for path in CA_PATHS:
        if os.path.isfile(path):
            return path
    return None
