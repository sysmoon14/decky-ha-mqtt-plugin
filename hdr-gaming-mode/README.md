# HDR streaming from SteamOS Gaming Mode

[Rubylight](https://github.com/RamazanKara/Rubylight) 8.1.6 streams Gaming Mode in SDR, at the display's own size. With these
changes a stream from Gaming Mode is HDR10 when the client asks for it, on a virtual screen of the client's own size and refresh
rate. Nothing pretends to be plugged in, and the TV is off while somebody streams.

Made for one PC: SteamOS with gamescope 3.17.2-1, an AMD Radeon RX 7900 series card, and Rubylight 8.1.6 installed in the home
folder (`packaging/linux/rubylight-home.sh`). Neither project has reviewed or adopted any of it.

## What is here

| Path | What it does |
| --- | --- |
| `patches/gamescope-3.17.2-gaming-mode-screen.patch` | Gaming Mode's gamescope gets the command `stream_screen <width>x<height>@<hz>[:hdr]`, `release` and `off`. It turns the real outputs off and goes on at that size on a virtual screen, and hands its picture out over PipeWire in 10-bit BT.2020 PQ. The real display comes back 20 s after the last viewer. |
| `patches/rubylight-8.1.6-gaming-mode-screen.patch` | Rubylight sends that command when a stream of Gaming Mode starts, waits up to 3 s for the new size, asks PipeWire for 10 bits, and releases the screen at the end. |
| `patches/gamescope-3.17.2-private-screen.patch` | The same 10-bit picture from gamescope's headless backend, for apps that Rubylight runs on a private screen of their own (`"gamescope": true` in its `apps.json`). |
| `files/gaming-mode-gamescope/` | The launcher that starts the patched gamescope for Gaming Mode, or the system's own one if the versions don't match or the patched one failed; and `undo.sh`. |
| `files/rubylight-hdr/` | The launcher for private screens. |
| `files/systemd-user/` | Drop-ins that put the launchers first in the path. `always-on.conf` only makes Rubylight come back after any exit. |
| `build.sh` | Builds all three in a container. |
| `licences/` | gamescope's licence (BSD 2-Clause) and Rubylight's (GPL-3.0-only). Each patch is under the licence of the project it changes. |

The patches apply to these commits:

| Patch | Repository | Tag | Commit |
| --- | --- | --- | --- |
| both gamescope patches (one each, not on top of each other) | https://github.com/ValveSoftware/gamescope | 3.17.2 | `6fc797004c4524041cc2dcb996eb9c8cdf956f20` |
| Rubylight | https://github.com/RamazanKara/Rubylight | v8.1.6 | `16f67e120b7915c6653bb2445a043888a3f6f76c` |

## Build

`./build.sh`, with podman and git. The commands and options are the ones the installed programs were built with, but the script
itself was put together afterwards and has not been run from start to finish.

## Install

Stop any stream and game first. The last step ends the Gaming Mode session.

```sh
W=$PWD/work; L=~/.local/lib; U=~/.config/systemd/user; A=$L/rubylight/app/lib/rubylight

# Gaming Mode's gamescope
mkdir -p $L/gaming-mode-gamescope/real $U
cp -r files/gaming-mode-gamescope/. $L/gaming-mode-gamescope/
install -m755 $W/gamescope-session/build/src/gamescope $L/gaming-mode-gamescope/real/gamescope
strip $L/gaming-mode-gamescope/real/gamescope
sudo setcap cap_sys_nice=eip $L/gaming-mode-gamescope/real/gamescope   # as the system's own one has

# private screens
cp -r files/rubylight-hdr $L/
install -m755 $W/gamescope-private/build/src/gamescope $L/rubylight-hdr/gamescope-hdr

# Rubylight, keeping the original
systemctl --user stop rubylight
[ -e $A/butterpollo.orig ] || cp $A/butterpollo $A/butterpollo.orig
install -m755 $W/rl-target/release/butterpollo $A/butterpollo

cp -r files/systemd-user/. $U/
systemctl --user daemon-reload
systemctl --user start rubylight
```

Then switch to Desktop Mode and back, or restart. The patched file has to be called `gamescope`: its PipeWire node takes the name
of the program, and Rubylight looks for that name.

To try it by hand in Gaming Mode: `gamescopectl stream_screen 1920x1080@60:hdr`, and `gamescopectl stream_screen off`.

## After an update

- **SteamOS brings another gamescope.** The launcher sees that the version is not 3.17.2-1 and starts the system's own one, so
  Gaming Mode works, but streams are SDR at the display's size again. Move the patch to the new version's tag, build, install, and
  change `GS_WANT` in `bin/gamescope`.
- **Rubylight updates.** The update replaces `butterpollo`. Move the patch to the new tag, build and install it again. Remove the
  old `butterpollo.orig` first, or undoing would bring back the old version.
- **The patched gamescope lived for less than 30 s.** The launcher uses the system's one from then on. Once the cause is gone,
  delete `~/.local/state/gaming-mode-gamescope/failed`.

## Undo

```sh
~/.local/lib/gaming-mode-gamescope/undo.sh
rm ~/.config/systemd/user/rubylight.service.d/hdr-screen.conf
systemctl --user daemon-reload && systemctl --user restart rubylight
```

Then switch to Desktop Mode and back. To use the system's gamescope without undoing anything, create the file
`~/.local/lib/gaming-mode-gamescope/off`.

## Known limits

- Tested with one client, an iPhone at 2622x1206 and 120 Hz. Not tested: a stream that starts while the TV is off or the PC has
  just woken, a second client joining, other sizes, other graphics cards.
- The screen is described to games as 1000 nits, whatever the client's screen can do.
- Games keep the resolution that is set for them in Steam.
- Desktop Mode is still SDR.
