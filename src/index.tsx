import {
  ButtonItem,
  Field,
  Navigation,
  PanelSection,
  PanelSectionRow,
  Router,
  SliderField,
  TextField,
  ToggleField,
  staticClasses,
} from "@decky/ui";
import {
  addEventListener,
  removeEventListener,
  callable,
  definePlugin,
  toaster,
} from "@decky/api";
import { useEffect, useState } from "react";
import { FaVolumeUp } from "react-icons/fa";
import { GamesState, gamesSet, gamesState, startGames } from "./games";

interface Settings {
  mqtt_host: string;
  mqtt_port: number;
  mqtt_username: string;
  mqtt_password: string;
  mqtt_use_tls: boolean;
  mqtt_ca_cert: string;
  mqtt_base_topic: string;
  publish_interval: number;
  ha_discovery: boolean;
  ha_discovery_prefix: string;
  device_name: string;
  volume_buttons_enabled: boolean;
  sunshine_enabled: boolean;
  sunshine_port: number;
}

interface StreamingState {
  steam_link: boolean;
  sunshine: boolean;
  sunshine_enabled?: boolean;
  sunshine_video_port?: number;
}

interface VirtualDisplay {
  installed: boolean;
  available: boolean;
  phase?: "idle" | "active" | "returning";
  width?: number;
  height?: number;
  refresh?: number;
  hdr?: boolean;
  standby?: boolean;
}

interface ConnectionStatus {
  connected: boolean;
  error: string | null;
}

interface Stats {
  cpu_percent: number;
  mem_percent: number;
  disk_percent: number;
  battery_percent: number | null;
  battery_charging: boolean | null;
  cpu_temp_c: number | null;
  gpu_temp_c: number | null;
  gpu_busy_percent: number | null;
  net_down_kbps: number | null;
  net_up_kbps: number | null;
  uptime_s: number;
  docked: boolean;
}

interface ActionResult {
  ok: boolean;
  output: string;
  enabled: boolean;
}

interface UpdateInfo {
  current: string;
  latest: string | null;
  update_available: boolean;
  url: string | null;
}

// Steam UI globals available to Decky plugins at runtime.
declare const SteamClient: any;
declare const appStore: any;

const getSettings = callable<[], Settings>("get_settings");
const saveSettings = callable<[settings: Partial<Settings>], Settings>("save_settings");
const getConnectionStatus = callable<[], ConnectionStatus>("get_connection_status");
const getCurrentVolume = callable<[], { level: number | null; muted: boolean | null }>(
  "get_current_volume"
);
const getCurrentStats = callable<[], Stats>("get_current_stats");
const volumeButtonsGetState = callable<[], { enabled: boolean; running: boolean }>(
  "volume_buttons_get_state"
);
const volumeButtonsSet = callable<[enabled: boolean], ActionResult>("volume_buttons_set");
const wireplumberRestart = callable<[], { ok: boolean; output: string }>("wireplumber_restart");
const reportRunningApp = callable<[appid: number | null, name: string | null], void>(
  "set_running_app"
);
const checkUpdate = callable<[], UpdateInfo>("check_update");
const reportStreaming = callable<[active: boolean], void>("set_streaming");
const getStreamingState = callable<[], StreamingState>("get_streaming_state");
const sunshineConfigure = callable<[enabled: boolean, port: number], StreamingState>(
  "sunshine_configure"
);
const virtualDisplayStatus = callable<[], VirtualDisplay>("virtual_display_status");
const virtualDisplayRelease = callable<[], VirtualDisplay>("virtual_display_release");
const virtualDisplayStandby = callable<[enabled: boolean], VirtualDisplay>(
  "virtual_display_standby"
);
const powerAck = callable<[action: string, ok: boolean, error: string], void>("power_ack");

// Steam's own power calls, the same ones its power menu uses. Unlike
// `systemctl suspend` from the plugin backend, these need no polkit rule.
const STEAM_POWER_CALLS: Record<string, string> = {
  suspend: "SuspendPC",
  shutdown: "ShutdownPC",
  reboot: "RestartPC",
};

function virtualDisplayText(d: VirtualDisplay): string {
  if (!d.available) return "Not running";
  const mode = `${d.width}×${d.height} at ${d.refresh} Hz${d.hdr ? ", HDR" : ""}`;
  if (d.phase === "active") return `On: ${mode}`;
  if (d.phase === "returning") return "Waiting for the TV";
  return "Ready";
}

function gamesText(g: GamesState): string {
  if (g.trouble) return g.trouble;
  if (!g.library) return "Reading Steam's library…";
  return `${g.listed} ready to play, ${g.library} in your library`;
}

function Content() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [status, setStatus] = useState<ConnectionStatus>({ connected: false, error: null });
  const [volume, setVolume] = useState<number | null>(null);
  const [muted, setMuted] = useState<boolean | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [buttonsEnabled, setButtonsEnabled] = useState(false);
  const [buttonsMsg, setButtonsMsg] = useState<string>("");
  const [lastButton, setLastButton] = useState<string>("");
  const [lastGuideButton, setLastGuideButton] = useState<string>("");
  const [saving, setSaving] = useState(false);
  const [runningAppName, setRunningAppName] = useState<string>("");
  const [update, setUpdate] = useState<UpdateInfo | null>(null);
  const [display, setDisplay] = useState<VirtualDisplay | null>(null);
  const [games, setGames] = useState<GamesState | null>(null);
  const [streaming, setStreaming] = useState<StreamingState>({
    steam_link: false,
    sunshine: false,
  });

  useEffect(() => {
    getSettings().then(setSettings);
    getConnectionStatus().then(setStatus);
    getCurrentVolume().then((v) => {
      setVolume(v.level);
      setMuted(v.muted);
    });
    getCurrentStats().then(setStats);
    volumeButtonsGetState().then((s) => {
      setButtonsEnabled(s.enabled);
    });

    const volumeListener = addEventListener<[level: number, muted: boolean]>(
      "volume_changed",
      (level, isMuted) => {
        setVolume(level);
        setMuted(isMuted);
      }
    );
    const statsListener = addEventListener<[stats: Stats]>("stats_update", (newStats) => {
      setStats(newStats);
    });
    const buttonListener = addEventListener<[kind: string]>("volume_button", (kind) => {
      setLastButton(kind);
    });
    const guideListener = addEventListener<[kind: string]>("guide_button", (kind) => {
      setLastGuideButton(kind);
    });
    getStreamingState().then(setStreaming).catch(() => {});
    const streamingListener = addEventListener<[state: StreamingState]>(
      "streaming_changed",
      (state) => {
        setStreaming((prev) => ({ ...prev, ...state }));
      }
    );

    gamesState().then(setGames).catch(() => {});
    const gamesListener = addEventListener<[state: GamesState]>("games_changed", setGames);

    virtualDisplayStatus().then(setDisplay).catch(() => {});
    setRunningAppName((Router.MainRunningApp as any)?.display_name ?? "");
    checkUpdate().then(setUpdate).catch(() => {});

    const poll = setInterval(() => {
      getConnectionStatus().then(setStatus);
      getStreamingState().then(setStreaming).catch(() => {});
      virtualDisplayStatus().then(setDisplay).catch(() => {});
      setRunningAppName((Router.MainRunningApp as any)?.display_name ?? "");
    }, 10000);

    return () => {
      removeEventListener("volume_changed", volumeListener);
      removeEventListener("stats_update", statsListener);
      removeEventListener("volume_button", buttonListener);
      removeEventListener("guide_button", guideListener);
      removeEventListener("streaming_changed", streamingListener);
      removeEventListener("games_changed", gamesListener);
      clearInterval(poll);
    };
  }, []);

  const updateSetting = <K extends keyof Settings>(key: K, value: Settings[K]) => {
    setSettings((prev) => (prev ? { ...prev, [key]: value } : prev));
  };

  const handleSave = async () => {
    if (!settings) return;
    setSaving(true);
    try {
      const updated = await saveSettings(settings);
      setSettings(updated);
      const newStatus = await getConnectionStatus();
      setStatus(newStatus);
      toaster.toast({ title: "MQTT", body: "Settings saved." });
    } finally {
      setSaving(false);
    }
  };

  const handleButtonsToggle = async (enabled: boolean) => {
    setButtonsEnabled(enabled);
    const result = await volumeButtonsSet(enabled);
    setButtonsEnabled(result.enabled);
    setButtonsMsg(result.output);
    toaster.toast({
      title: "Volume Buttons",
      body: result.ok
        ? enabled
          ? "+/- buttons enabled."
          : "Normal slider restored."
        : "Failed, see status.",
    });
  };

  const applySunshine = async (enabled: boolean, port: number) => {
    updateSetting("sunshine_enabled", enabled);
    const state = await sunshineConfigure(enabled, port);
    setStreaming(state);
    toaster.toast({
      title: "Sunshine",
      body: enabled ? "Sunshine detection enabled." : "Sunshine detection disabled.",
    });
  };

  const changeDisplay = async (change: Promise<VirtualDisplay>, done: string) => {
    const state = await change;
    setDisplay(state);
    toaster.toast({
      title: "Virtual display",
      body: state.available ? done : "The service didn't answer. Nothing was changed.",
    });
  };

  const handleWireplumberRestart = async () => {
    const result = await wireplumberRestart();
    setButtonsMsg(result.output);
  };

  if (!settings) {
    return (
      <PanelSection>
        <PanelSectionRow>Loading settings…</PanelSectionRow>
      </PanelSection>
    );
  }

  return (
    <>
      <PanelSection title="Connection">
        <PanelSectionRow>
          <Field label="Status">
            {status.connected ? "Connected" : status.error ? `Error: ${status.error}` : "Disconnected"}
          </Field>
        </PanelSectionRow>
        <PanelSectionRow>
          <TextField
            label="Broker host"
            description="IP or hostname of your MQTT broker (e.g. your Home Assistant server)"
            value={settings.mqtt_host}
            onChange={(e) => updateSetting("mqtt_host", e.target.value)}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <TextField
            label="Port"
            value={String(settings.mqtt_port)}
            onChange={(e) =>
              updateSetting(
                "mqtt_port",
                Number(e.target.value) || (settings.mqtt_use_tls ? 8883 : 1883)
              )
            }
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <TextField
            label="Username"
            value={settings.mqtt_username}
            onChange={(e) => updateSetting("mqtt_username", e.target.value)}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <TextField
            label="Password"
            description="Stored in plain text in the plugin settings on this device"
            value={settings.mqtt_password}
            onChange={(e) => updateSetting("mqtt_password", e.target.value)}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label="Use TLS"
            checked={settings.mqtt_use_tls}
            onChange={(value) => {
              updateSetting("mqtt_use_tls", value);
              // Follow the standard plain/TLS ports, but leave custom ports alone.
              if (value && settings.mqtt_port === 1883) updateSetting("mqtt_port", 8883);
              if (!value && settings.mqtt_port === 8883) updateSetting("mqtt_port", 1883);
            }}
          />
        </PanelSectionRow>
        {settings.mqtt_use_tls && (
          <PanelSectionRow>
            <TextField
              label="CA certificate (optional)"
              description="Path to a PEM file, e.g. for a broker with a self-signed certificate. Leave empty to use the system certificates."
              value={settings.mqtt_ca_cert ?? ""}
              onChange={(e) => updateSetting("mqtt_ca_cert", e.target.value)}
            />
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={handleSave} disabled={saving}>
            {saving ? "Saving…" : "Save & Connect"}
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title="Publishing">
        <PanelSectionRow>
          <TextField
            label="Base topic"
            description="All topics start with this prefix — remember it for automations"
            value={settings.mqtt_base_topic}
            onChange={(e) => updateSetting("mqtt_base_topic", e.target.value)}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <TextField
            label="Device name (Home Assistant)"
            value={settings.device_name}
            onChange={(e) => updateSetting("device_name", e.target.value)}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <SliderField
            label="Interval (seconds)"
            value={settings.publish_interval}
            min={5}
            max={120}
            step={5}
            showValue
            onChange={(value) => updateSetting("publish_interval", value)}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label="Home Assistant discovery"
            description="Automatically creates sensors and buttons in Home Assistant"
            checked={settings.ha_discovery}
            onChange={(value) => updateSetting("ha_discovery", value)}
          />
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title="Live Status">
        <PanelSectionRow>
          <Field label="Volume">
            {volume === null ? "n/a" : `${volume}%${muted ? " (muted)" : ""}`}
          </Field>
        </PanelSectionRow>
        {stats && (
          <>
            <PanelSectionRow>
              <Field label="CPU">{`${stats.cpu_percent}%`}</Field>
            </PanelSectionRow>
            <PanelSectionRow>
              <Field label="RAM">{`${stats.mem_percent}%`}</Field>
            </PanelSectionRow>
            {stats.gpu_busy_percent !== null && (
              <PanelSectionRow>
                <Field label="GPU">{`${stats.gpu_busy_percent}%`}</Field>
              </PanelSectionRow>
            )}
            {stats.battery_percent !== null && (
              <PanelSectionRow>
                <Field label="Battery">
                  {`${stats.battery_percent}%${stats.battery_charging ? " (charging)" : ""}`}
                </Field>
              </PanelSectionRow>
            )}
            <PanelSectionRow>
              <Field label="Docked">{stats.docked ? "Yes" : "No"}</Field>
            </PanelSectionRow>
          </>
        )}
        <PanelSectionRow>
          <Field label="Running app">{runningAppName || "—"}</Field>
        </PanelSectionRow>
        <PanelSectionRow>
          <Field label="Steam Link streaming">{streaming.steam_link ? "Yes" : "No"}</Field>
        </PanelSectionRow>
        <PanelSectionRow>
          <Field label="Sunshine streaming">
            {settings.sunshine_enabled ? (streaming.sunshine ? "Yes" : "No") : "Off"}
          </Field>
        </PanelSectionRow>
        {lastGuideButton && (
          <PanelSectionRow>
            <Field label="Last Guide press">{lastGuideButton}</Field>
          </PanelSectionRow>
        )}
      </PanelSection>

      <PanelSection title="Sunshine / Moonlight">
        <PanelSectionRow>
          <ToggleField
            label="Detect Sunshine streams"
            description="Reports a Moonlight session via the Streaming sensor. Works with native, Flatpak and Decky Sunshine installs, no setup needed"
            checked={settings.sunshine_enabled}
            onChange={(value) => applySunshine(value, settings.sunshine_port)}
          />
        </PanelSectionRow>
        {settings.sunshine_enabled && (
          <>
            <PanelSectionRow>
              <TextField
                label="Sunshine port"
                description="Only change this if you changed Sunshine's port setting (default 47989)"
                value={String(settings.sunshine_port)}
                onChange={(e) =>
                  updateSetting("sunshine_port", Number(e.target.value) || 47989)
                }
              />
            </PanelSectionRow>
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                onClick={() => applySunshine(true, settings.sunshine_port)}
              >
                Apply port
              </ButtonItem>
            </PanelSectionRow>
          </>
        )}
      </PanelSection>

      {games && (
        <PanelSection title="Games">
          <PanelSectionRow>
            <ToggleField
              label="Steam games in Moonlight"
              description="Puts your installed games, non-Steam ones too, in Sunshine's list with their covers, and shows Harbour your whole library. Hidden games stay hidden"
              checked={games.enabled}
              onChange={(value) => {
                setGames({ ...games, enabled: value });
                gamesSet(value).then(setGames).catch(() => {});
              }}
            />
          </PanelSectionRow>
          {games.enabled && (
            <PanelSectionRow>
              <Field label="Status">{gamesText(games)}</Field>
            </PanelSectionRow>
          )}
          {games.enabled && !games.signed_in && (
            <PanelSectionRow>
              <Field label="Pairing">
                Sign in once in the Decky Sunshine panel to let new TVs in with one press
              </Field>
            </PanelSectionRow>
          )}
        </PanelSection>
      )}

      {display?.installed && (
        <PanelSection title="Virtual display">
          <PanelSectionRow>
            <Field label="Status">{virtualDisplayText(display)}</Field>
          </PanelSectionRow>
          {display.available && (
            <>
              <PanelSectionRow>
                <ToggleField
                  label="Stream with the TV off"
                  description="Keeps a virtual screen ready while no real one is found, so Moonlight can still connect and use HDR"
                  checked={!!display.standby}
                  onChange={(value) =>
                    changeDisplay(
                      virtualDisplayStandby(value),
                      value ? "Ready to stream with the TV off." : "Streaming needs the TV on."
                    )
                  }
                />
              </PanelSectionRow>
              {display.phase === "active" && (
                <PanelSectionRow>
                  <ButtonItem
                    layout="below"
                    onClick={() => changeDisplay(virtualDisplayRelease(), "The picture is going back to the TV.")}
                  >
                    End stream, use the TV
                  </ButtonItem>
                </PanelSectionRow>
              )}
            </>
          )}
        </PanelSection>
      )}

      <PanelSection title="Volume Buttons (+/-)">
        <PanelSectionRow>
          <ToggleField
            label="+/- buttons & MQTT events"
            description="Replaces the Game Mode volume slider with +/- buttons and publishes every press via MQTT (even at max volume or while muted)"
            checked={buttonsEnabled}
            onChange={handleButtonsToggle}
          />
        </PanelSectionRow>
        {buttonsEnabled && (
          <PanelSectionRow>
            <Field label="Last press">{lastButton || "—"}</Field>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={handleWireplumberRestart}>
            Restart audio service
          </ButtonItem>
        </PanelSectionRow>
        {buttonsMsg && (
          <PanelSectionRow>
            <Field label="Status">{buttonsMsg}</Field>
          </PanelSectionRow>
        )}
      </PanelSection>

      <PanelSection title="Plugin">
        <PanelSectionRow>
          <Field label="Version">
            {update
              ? update.update_available
                ? `${update.current} → ${update.latest} available`
                : `${update.current} (up to date)`
              : "checking…"}
          </Field>
        </PanelSectionRow>
        {update?.update_available && update.url && (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              onClick={() => {
                Navigation.NavigateToExternalWeb(update.url!);
              }}
            >
              Open release page
            </ButtonItem>
          </PanelSectionRow>
        )}
      </PanelSection>
    </>
  );
}

export default definePlugin(() => {
  // Report the app that's already running when the plugin loads (if any).
  try {
    const app = Router.MainRunningApp as any;
    reportRunningApp(app ? Number(app.appid) : null, app?.display_name ?? null);
  } catch {
    // Steam UI globals not ready yet — the lifetime hook below will catch up.
  }

  // Push every app start/stop to the backend, which publishes it over MQTT.
  let lifetimeHook: { unregister?: () => void } | undefined;
  try {
    lifetimeHook = SteamClient?.GameSessions?.RegisterForAppLifetimeNotifications?.(
      (data: { unAppID: number; bRunning: boolean }) => {
        try {
          if (data.bRunning) {
            const name =
              appStore?.GetAppOverviewByAppID?.(data.unAppID)?.display_name ??
              String(data.unAppID);
            reportRunningApp(data.unAppID, name);
          } else {
            reportRunningApp(null, null);
          }
        } catch (e) {
          console.error("mqtt-status: app lifetime handler failed", e);
        }
      }
    );
  } catch (e) {
    console.error("mqtt-status: failed to register app lifetime hook", e);
  }

  // Steam Link / Remote Play: report streaming state over MQTT so Home
  // Assistant can react (e.g. turn the TV off while streaming elsewhere).
  // Uses SteamClient.RemotePlay.RegisterForDevicesChanges, an undocumented,
  // community-reverse-engineered API (no official one exists) — reverify
  // after major Steam client updates. A device's status is "Streaming" only
  // while this device is actively streaming its output to it; "Connected"/
  // "Paired" just describe pairing state and don't mean a stream is active.
  let devicesHook: { unregister?: () => void } | undefined;
  try {
    devicesHook = (SteamClient as any)?.RemotePlay?.RegisterForDevicesChanges?.(
      (devices: any[]) => {
        try {
          const anyStreaming =
            Array.isArray(devices) && devices.some((d) => d?.status === "Streaming");
          reportStreaming(anyStreaming).catch((e: unknown) =>
            console.error("mqtt-status: reportStreaming failed", e)
          );
        } catch (e) {
          console.error("mqtt-status: devices-changed handler failed", e);
        }
      }
    );
  } catch (e) {
    console.error("mqtt-status: failed to register DevicesChanges hook", e);
  }

  // Power commands from Home Assistant: the backend asks us first and falls
  // back to systemctl if we don't answer or Steam's call isn't available.
  const powerListener = addEventListener<[action: string]>("power_command", (action) => {
    const fn = (SteamClient as any)?.System?.[STEAM_POWER_CALLS[action]];
    if (typeof fn !== "function") {
      powerAck(action, false, "SteamClient.System call not available").catch(() => {});
      return;
    }
    // Acknowledge before calling: on success the machine may be asleep before
    // a reply would get through.
    powerAck(action, true, "")
      .catch(() => {})
      .finally(() => {
        try {
          fn.call((SteamClient as any).System);
        } catch (e) {
          console.error("mqtt-status: Steam power call failed", e);
        }
      });
  });
  const powerFailedListener = addEventListener<[action: string, reason: string]>(
    "power_failed",
    (action, reason) => {
      toaster.toast({ title: "MQTT Status", body: `${action} from Home Assistant failed: ${reason}` });
    }
  );

  const stopGames = startGames();

  // One-time toast per Steam session if a plugin update is available.
  const updateToastTimer = setTimeout(() => {
    checkUpdate()
      .then((u) => {
        if (u.update_available) {
          toaster.toast({
            title: "MQTT Status",
            body: `Update v${u.latest} available — see the plugin panel.`,
          });
        }
      })
      .catch(() => {});
  }, 15000);

  return {
    name: "MQTT Status",
    titleView: <div className={staticClasses.Title}>MQTT Status</div>,
    content: <Content />,
    icon: <FaVolumeUp />,
    onDismount() {
      clearTimeout(updateToastTimer);
      stopGames();
      lifetimeHook?.unregister?.();
      devicesHook?.unregister?.();
      removeEventListener("power_command", powerListener);
      removeEventListener("power_failed", powerFailedListener);
    },
  };
});
