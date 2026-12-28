# Virtual display for Sunshine on SteamOS

A "Virtual Display" entry in Moonlight: Gaming Mode moves to a made-up monitor the size of the client's, and back to the TV
when the session is quit, or 20 s after the client is gone. "Desktop" still streams the TV.

    sudo ./install.sh                                # --dry-run shows what it would do
    sudo python3 /opt/streamdisplay/streamdisplay.py test    # 20 s on this PC, comes back by itself
    journalctl -u streamdisplay -b                   # what it did
    sudo ./install.sh uninstall

The Decky plugin talks to the service through `/run/streamdisplay/control`: `status`, `release` or `standby on|off`, answered
with one line of JSON. "Stream with the TV off" in its panel is `standby`, kept in `/opt/streamdisplay/config.json`; until it is
set there, `SD_STANDBY` in the unit counts (`standby.conf` is a drop-in for that).

Screen stuck: `sudo systemctl stop streamdisplay`, or reboot (nothing it does to the screens outlives a boot).
Tests (simulated card): `python3 -B tests/test_streamdisplay.py`
