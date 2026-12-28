# MQTT Status (Decky Plugin)

A [Decky Loader](https://decky.xyz/) plugin for SteamOS (Steam Deck / Steam Machine / DIY
HTPCs) that turns your Steam device + Home Assistant into a **quasi HDMI-CEC setup** — no
CEC adapter, no dependence on your TV's own (often flaky) CEC support: the Steam
controller's volume buttons and guide button control your TV/AVR, and power state follows
between devices, all over MQTT.

- **Full TV/AVR sync, no CEC hardware needed**: a
  [ready-to-import Home Assistant blueprint](#full-tvavr-sync-quasi-hdmi-cec) ties it all
  together — power follows power, HDMI source switching, Wake-on-LAN, volume buttons,
  guide button — you just pick your entities.
- **System stats over MQTT**: CPU load, RAM, disk usage, CPU/GPU temperature, GPU load,
  network up/down rate, IP address, uptime, battery (only on devices that have one) —
  published every few seconds (configurable).
- **Real-time volume**: volume level and mute state are published instantly on every change
  (via `pactl subscribe` + `wpctl`, no polling delay).
- **Relative volume buttons (+/-)**: optionally replaces the Game Mode volume slider with
  the +/- buttons (SteamOS "ExternalVolume" mechanism). Every press — up, down, mute — is
  published as an MQTT event, even at 100% volume or while muted, debounced inside the
  plugin itself.
- **Guide/Steam button events**: every press of the controller's Steam button is published
  as an MQTT event, without blocking Steam's own handling of the button (reads the raw
  HID report non-exclusively).
- **Docked sensor**: a binary sensor reflects whether an external display (dock/TV/monitor,
  not the internal panel) is currently connected.
- **Current app sensor**: shows which game/app is running right now (including non-Steam
  shortcuts), for automations like "dim the lights when a game starts".
- **Current app art**: an image entity with the running game's cover art, the same art
  your Steam library shows: custom grid art (e.g. from SteamGridDB) first, otherwise
  Steam's own. Read from Steam's files on the device, so it works for non-Steam shortcuts
  too and needs no API key. The current app sensor's `art` attribute says whether any
  was found. Handy as a media player's picture or on a dashboard.
- **Streaming sensor (Steam Link / Remote Play and Sunshine/Moonlight)**: reflects whether
  the device is currently streaming to a Steam Link client or to a Moonlight client via
  [Sunshine](#sunshine--moonlight-streaming), so the [TV sync blueprint](#full-tvavr-sync-quasi-hdmi-cec)
  can turn the TV off while you play elsewhere and back on when you're done.
- **Update notifications**: the plugin checks GitHub for new releases — you get a toast in
  Game Mode, an update notice in the plugin panel, and an update entity in Home Assistant.
- **Home Assistant MQTT discovery**: all sensors, a Power (on/off) binary sensor and
  Suspend / Shutdown / Restart / Wake buttons appear automatically on one device.
- **Remote power control**: suspend, shutdown and reboot via MQTT; wake via Wake-on-LAN.
  The plugin also auto-recovers the audio pipeline and MQTT connection after suspend/resume.

> Built with the help of AI (Claude Code). Not affiliated with Valve.

> **This is a fork** of [jjuuzzii/decky-ha-mqtt-plugin](https://github.com/jjuuzzii/decky-ha-mqtt-plugin),
> which wrote versions up to 0.6.1. Added here: Moonlight detection, cover art, power commands
> that check they worked, and [your games on the TV](#your-games-on-the-tv-harbour).
> There is no release of the fork yet, so the installers below still fetch the original:
> to get this version, [build it from source](#building-from-source).

## Requirements

- SteamOS 3.x with [Decky Loader](https://decky.xyz/) installed
- An MQTT broker (e.g. the Mosquitto add-on in Home Assistant)
- Optional: Home Assistant with the MQTT integration for auto-discovery

## Installation

**Quick install (SSH)** — installs/updates the plugin from the latest release, sets up the
polkit rule for suspend/shutdown/reboot, and enables Wake-on-LAN, all in one step. Run this
on the Steam Machine / Steam Deck itself:

```bash
curl -fsSL https://raw.githubusercontent.com/jjuuzzii/decky-ha-mqtt-plugin/main/scripts/install.sh | sudo bash
```

(inspect [`scripts/install.sh`](scripts/install.sh) first if you'd rather not pipe a
script into `sudo bash` blindly — it's idempotent, so re-running it to update later is safe.)

**Manual install** (Game Mode, no SSH needed):

1. Download `decky-mqtt-status.zip` from the
   [latest release](https://github.com/jjuuzzii/decky-ha-mqtt-plugin/releases/latest)
   (or build it yourself, see [Building from source](#building-from-source)).
2. In Game Mode: Decky → gear icon → enable **Developer mode** → **Developer** tab →
   **Install Plugin from ZIP** → select the zip.
3. For suspend/shutdown/reboot and Wake-on-LAN, follow
   [Power buttons & Wake-on-LAN](#power-buttons--wake-on-lan) below — or just run the
   script above once instead (it's idempotent, so it won't break your existing install).

Either way, finish by opening the plugin in the Quick Access menu, entering your broker
host/port/credentials and pressing **Save & Connect**.

## Full TV/AVR sync (quasi HDMI-CEC)

The real payoff of the buttons and power entities above: import
[`blueprints/automation/steamos_tv_sync.yaml`](blueprints/automation/steamos_tv_sync.yaml)
into Home Assistant and just pick your entities — no CEC adapter, no automation to write
by hand:

[![Open your Home Assistant instance and show the blueprint import dialog with this blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fjjuuzzii%2Fdecky-ha-mqtt-plugin%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fsteamos_tv_sync.yaml)

*(or manually: Settings → Automations & Scenes → Blueprints → Import Blueprint
→ paste the raw GitHub URL)*

**What it does:**

- Steam device turns on → TV turns on and switches to the right HDMI input
- TV switched to that HDMI input while the Steam device is off → wakes it via Wake-on-LAN
- Steam device turns off → TV turns off
- TV turns off → Steam device suspends
- Volume buttons on the Steam controller → control the TV's volume; guide/Steam button →
  switches the TV to the HDMI input
- Steam Link / Remote Play streaming starts → TV turns off (only if it's on the right
  HDMI input); streaming stops → TV turns back on

None of the above ever touches the TV while it's on and showing something else (Netflix,
live TV, another input) — including the guide button and volume controls, which do
nothing until the TV is back on the right input.

**Setup:** creating the automation from the blueprint only asks for entities — power
sensor, suspend button, wake button, TV, MAC address, and optionally the volume/guide
button and Steam Link streaming sensor entities. Nothing else needs to be created;
volume-button debouncing runs inside the plugin itself.

**Advanced (optional, collapsed by default):**

- *Delays* — how long a state must hold before it's acted on (default 5 s each)
- *Sync options* — turn any of the five behaviors above on/off independently (volume/guide
  button control isn't gated by a toggle — leave those entities empty to disable them)

Both default to the behavior described above, so you only need to open them if you want
something different. This needs Wake-on-LAN set up — see the next section.

## Power buttons & Wake-on-LAN

The [quick-install script](#installation) sets both of these up automatically. This section
is for a manual install, or if you only want to redo one part.

**Suspend/shutdown/reboot** go through Steam's own power calls (the ones its power menu
uses) via the plugin's frontend, so they normally need no setup. If that isn't available
(e.g. the Steam UI isn't running), the plugin falls back to `systemctl`, which needs a
one-time polkit rule, because the plugin backend runs outside a user session. Either way,
if the machine is still awake shortly afterwards, the plugin marks it online again and
logs why, instead of leaving Home Assistant thinking it's asleep. Create `/etc/polkit-1/rules.d/49-decky-mqtt-power.rules` (as root):

```js
polkit.addRule(function(action, subject) {
    if (subject.user == "deck" &&
        (action.id == "org.freedesktop.login1.suspend" ||
         action.id == "org.freedesktop.login1.suspend-multiple-sessions" ||
         action.id == "org.freedesktop.login1.power-off" ||
         action.id == "org.freedesktop.login1.power-off-multiple-sessions" ||
         action.id == "org.freedesktop.login1.reboot" ||
         action.id == "org.freedesktop.login1.reboot-multiple-sessions")) {
        return polkit.Result.YES;
    }
});
```

Then `sudo systemctl restart polkit`.

**Wake** cannot be done by a sleeping machine, so the Wake button just publishes `wake` to
`<base>/power/set`; something on the Home Assistant side has to turn that into a
Wake-on-LAN packet. The [blueprint above](#full-tvavr-sync-quasi-hdmi-cec) already wires
this up. If you don't want the full TV sync, wire up just the wake part yourself:

```yaml
# configuration.yaml
wake_on_lan:
```

```yaml
# automation — triggers on the Wake button entity itself, no topic to type/match
alias: SteamOS Wake Button
triggers:
  - trigger: state
    entity_id: button.steamos_device_wake
    not_from:
      - unknown
actions:
  - action: wake_on_lan.send_magic_packet
    data:
      mac: "AA:BB:CC:DD:EE:FF"
mode: single
```

Enable WoL on the device (persists via NetworkManager):

```bash
nmcli connection modify "Wired connection 1" 802-3-ethernet.wake-on-lan magic
```

## MQTT topics

With the default base topic `decky/steamdeck` (configurable):

| Topic                            | Payload                          | Notes                                   |
|----------------------------------|----------------------------------|-----------------------------------------|
| `<base>/availability`            | `online` / `offline`             | Retained; last-will marks offline       |
| `<base>/stats`                   | JSON                             | All system stats, retained              |
| `<base>/volume/level`            | `0`–`100`                        | Retained, instant on change             |
| `<base>/volume/muted`            | `ON` / `OFF`                     | Retained                                |
| `<base>/volume/button`           | `{"event_type": "volume_up"}`    | Event per +/- press (also `volume_down`, `mute_toggle`), debounced in the plugin |
| `<base>/guide_button`            | `{"event_type": "press"}`        | Event per controller Steam/guide button press |
| `<base>/app`                     | `{"appid": 123, "name": "…"}`    | Retained; currently running game/app (empty name = idle) |
| `<base>/streaming`               | `ON` / `OFF`                     | Retained; Steam Link / Remote Play **or** Sunshine session active (see note below) |
| `<base>/streaming/attributes`    | JSON                             | Retained; `source` (`sunshine` / `steam_link` / `none`) plus per-source booleans |
| `<base>/streaming/sunshine`      | `ON` / `OFF`                     | Retained; Sunshine/Moonlight session active only                                  |
| `<base>/update`                  | JSON                             | Retained; installed/latest plugin version for the HA update entity |
| `<base>/power/set` (subscribe)   | `suspend` / `shutdown` / `reboot`| Executes the action; `wake` is ignored by the plugin (handled by HA, see above). Publish without retain: retained commands are ignored and cleared, so a stray retained `reboot` can't cause a boot loop |

`stats` also includes `"docked": true/false`.

> **Note on `streaming`**: detected via an undocumented, community-reverse-engineered
> SteamClient API (`SteamClient.RemotePlay.RegisterForDevicesChanges`, watching for a paired
> device's status becoming `"Streaming"`) since Valve doesn't publish an official one — it
> may stop working correctly after a Steam client update.

## Sunshine / Moonlight streaming

If you stream from the device with [Sunshine](https://github.com/LizardByte/Sunshine) or
[Rubylight](https://github.com/RamazanKara/Rubylight) to a Moonlight client, the combined **Streaming** sensor turns on for either Steam Link or
Sunshine, so the TV sync blueprint needs no changes; a separate **Sunshine Streaming**
sensor and the `source` attribute let you tell them apart.

**How it's detected:** Sunshine opens its UDP video socket (base port + 9, so 47998 by
default) only while a streaming session is live, and closes it as soon as the client
disconnects or times out. The plugin checks `/proc/net/udp(6)` for that port every 2 s.
Those files are readable by every user, so this works the same for native, Flatpak and
root-run installs (such as the **Decky Sunshine** plugin) with no extra permissions, log
access or Sunshine credentials.

Rubylight keeps that socket open all the time, so for it the plugin reads the number of live
sessions from `http://127.0.0.1:<port>/serverinfo` instead. The sensor is called **Sunshine
Streaming** either way.

- Enabled by default; toggle it under **Moonlight** in the plugin panel.
- If you changed the `port` setting of Sunshine or Rubylight, enter the same base port there.
- A session counts as active while a Moonlight client is connected. Closing Moonlight
  ends it even if the game keeps running on the host.

## Your games on the TV (Harbour)

[Harbour](https://github.com/sysmoon14/harbour) is a home screen for Android TV that plays this PC's
games, streamed by [Rubylight](https://github.com/RamazanKara/Rubylight). Rubylight tells it which games
are installed; this plugin adds the rest of the Steam library:

- every game, installed or not, non-Steam games too, with when and how long you played. Games you hid in
  Steam stay hidden;
- your Steam collections and favourites, each with the games you put in it;
- which installed games can't be played just now, because somebody else in your Steam Family is playing
  the last copy, and who that is if Steam knows their name;
- covers, wide pictures and logos, your own (e.g. from SteamGridDB) before Steam's, at a size for a TV;
- what a game is about: from Steam, or for a non-Steam game from Steam's store or Wikipedia, looked up
  by its title the first time you open it.

Switch on **Show my games on the TV** under **Harbour** in the plugin panel. The plugin then answers on
port 47995 of the home network, with Rubylight's certificate and only to devices that are paired with
Rubylight. Unpair one there and it is out here too. Nothing asked over that port can start, stop or
change anything on the PC.

**Pair a new TV with one press** is a second switch, off by default: a TV that wants in then asks on
this PC, instead of you typing its number into Rubylight's page. The number goes over your home network
to do that.

**Stream my non-Steam games** is a third, off by default as well. By itself Rubylight lists Steam's games
only. Its own setting for the others (`steam_include_shortcuts`) lists every one Steam has, and with
[Unifideck](https://github.com/mubaraknumann/unifideck) most of those may be games that aren't installed.
With this on, the plugin turns that setting on and has Rubylight leave out Unifideck's games that aren't on
the PC and non-Steam games you hid in Steam. It follows as you install and remove them; Rubylight's list
changes about a minute later, or once nobody is streaming. Harbour and Moonlight both see the same list.
What you left out yourself (`steam_exclude_games`, or a game you deleted on Rubylight's page) stays out.
Switching it off puts both settings back.

The last two need the sign-in for Rubylight's page. The plugin reads it from
`~/.config/rubylight/console-login` (one line, `name:password`): when you press "Let it in", and with the
third switch on also when it starts and when that list has to change. It is never stored elsewhere or
logged. Without that file the two switches aren't shown.

## Building from source

Frontend (any OS with Node.js + pnpm):

```bash
pnpm install
pnpm run build        # produces dist/index.js
```

Python dependencies must be vendored into `py_modules/` **as Linux packages**:

```bash
pip install --target=py_modules --platform manylinux2014_x86_64 --python-version 311 \
    --implementation cp --abi abi3 --only-binary=:all: --no-deps psutil==5.9.8
pip install --target=py_modules --no-deps paho-mqtt==1.6.1
```

Tests need Python, `openssl` and `ffmpeg`:

```bash
python3 -B -m unittest discover -s tests
```

Then zip the folder (`plugin.json`, `package.json`, `main.py`, `dist/`, `py_modules/`)
**with forward-slash paths** — on Windows use Python's `zipfile`, not `Compress-Archive`.

## Troubleshooting

- **Plugin doesn't appear after manual install** — check
  `journalctl -u plugin_loader`. `ModuleNotFoundError`: helper modules must live inside
  `py_modules/`. `SyntaxError: Unexpected token 'export'`: `package.json` with
  `"type": "module"` must be included next to `plugin.json`.
- **Volume/Muted sensors stay unknown** — the Decky sandbox strips `XDG_RUNTIME_DIR`;
  this plugin restores it before calling `wpctl`/`pactl`. If you fork this, keep
  `proc_env.py`.
- **`systemctl` calls fail with `OPENSSL_x.y.z not found`** — Decky (a PyInstaller
  binary) exports `LD_LIBRARY_PATH` to its bundled libs; strip it for subprocesses
  (also handled in `proc_env.py`).
- **Suspend/shutdown buttons do nothing, log says "Interactive authentication
  required"** — Steam's power call wasn't available, and the systemctl fallback needs
  the polkit rule above.
- **+/- buttons don't show up after enabling** — Steam only reads the external-volume
  capability at session start: restart Steam or reboot once. Also check the plugin's
  status line — it should say `Config written (card: alsa_card.pci-...)`. "No HDMI audio
  output found" means the HDMI/DP audio card wasn't detected; make sure audio is
  currently routed through HDMI/DisplayPort.
- **"Volume Buttons" event entity shows "unknown" in HA** — normal until the first
  button press arrives.
- **Wake button does nothing** — check the automation's trace in Home Assistant. If
  you're using the blueprint, confirm the Wake-button entity you selected is the right
  device. If you wired it up by hand instead, make sure the trigger is on the Wake
  button's entity state, not a hand-typed MQTT topic that can drift from your configured
  base topic.
- **Power sensor slow to turn off on suspend** — the broker flags the device offline
  after the MQTT keepalive (~15 s). Suspending via the HA button is instant, because the
  plugin unpublishes availability first.
- **Guide button not detected** — `guide_button.py` currently matches the raw HID report
  signature (report id `0x44`, third byte `0x02`) empirically captured from a "Valve
  Software Steam Controller Puck" device (`HID_ID 0003:000028DE:00001304`, seen on a
  Steam Machine). Other hardware (e.g. handheld Steam Deck, which uses a different
  `hid-steam` driver and `HID_ID 0003:000028DE:00001205`) may use a different report
  layout — this hasn't been verified there yet. If it doesn't fire on your device, capture
  raw reports from the matching `/dev/hidraw*` nodes while pressing the button and adjust
  `STEAM_BUTTON_REPORT_ID`/`STEAM_BUTTON_CODE_BYTE`/`STEAM_BUTTON_CODE` accordingly.

## License

BSD-3-Clause. Do whatever you like with it — if you want to maintain this properly on
GitHub, go for it.
