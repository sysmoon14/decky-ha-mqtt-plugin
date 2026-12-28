const manifest = {"name":"MQTT Status"};
const API_VERSION = 2;
const internalAPIConnection = window.__DECKY_SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED_deckyLoaderAPIInit;
if (!internalAPIConnection) {
    throw new Error('[@decky/api]: Failed to connect to the loader as as the loader API was not initialized. This is likely a bug in Decky Loader.');
}
let api;
try {
    api = internalAPIConnection.connect(API_VERSION, manifest.name);
}
catch {
    api = internalAPIConnection.connect(1, manifest.name);
    console.warn(`[@decky/api] Requested API version ${API_VERSION} but the running loader only supports version 1. Some features may not work.`);
}
if (api._version != API_VERSION) {
    console.warn(`[@decky/api] Requested API version ${API_VERSION} but the running loader only supports version ${api._version}. Some features may not work.`);
}
const callable = api.callable;
const addEventListener = api.addEventListener;
const removeEventListener = api.removeEventListener;
const toaster = api.toaster;
const definePlugin = (fn) => {
    return (...args) => {
        return fn(...args);
    };
};

var DefaultContext = {
  color: undefined,
  size: undefined,
  className: undefined,
  style: undefined,
  attr: undefined
};
var IconContext = SP_REACT.createContext && /*#__PURE__*/SP_REACT.createContext(DefaultContext);

var _excluded = ["attr", "size", "title"];
function _objectWithoutProperties(e, t) { if (null == e) return {}; var o, r, i = _objectWithoutPropertiesLoose(e, t); if (Object.getOwnPropertySymbols) { var n = Object.getOwnPropertySymbols(e); for (r = 0; r < n.length; r++) o = n[r], -1 === t.indexOf(o) && {}.propertyIsEnumerable.call(e, o) && (i[o] = e[o]); } return i; }
function _objectWithoutPropertiesLoose(r, e) { if (null == r) return {}; var t = {}; for (var n in r) if ({}.hasOwnProperty.call(r, n)) { if (-1 !== e.indexOf(n)) continue; t[n] = r[n]; } return t; }
function _extends() { return _extends = Object.assign ? Object.assign.bind() : function (n) { for (var e = 1; e < arguments.length; e++) { var t = arguments[e]; for (var r in t) ({}).hasOwnProperty.call(t, r) && (n[r] = t[r]); } return n; }, _extends.apply(null, arguments); }
function ownKeys(e, r) { var t = Object.keys(e); if (Object.getOwnPropertySymbols) { var o = Object.getOwnPropertySymbols(e); r && (o = o.filter(function (r) { return Object.getOwnPropertyDescriptor(e, r).enumerable; })), t.push.apply(t, o); } return t; }
function _objectSpread(e) { for (var r = 1; r < arguments.length; r++) { var t = null != arguments[r] ? arguments[r] : {}; r % 2 ? ownKeys(Object(t), true).forEach(function (r) { _defineProperty(e, r, t[r]); }) : Object.getOwnPropertyDescriptors ? Object.defineProperties(e, Object.getOwnPropertyDescriptors(t)) : ownKeys(Object(t)).forEach(function (r) { Object.defineProperty(e, r, Object.getOwnPropertyDescriptor(t, r)); }); } return e; }
function _defineProperty(e, r, t) { return (r = _toPropertyKey(r)) in e ? Object.defineProperty(e, r, { value: t, enumerable: true, configurable: true, writable: true }) : e[r] = t, e; }
function _toPropertyKey(t) { var i = _toPrimitive(t, "string"); return "symbol" == typeof i ? i : i + ""; }
function _toPrimitive(t, r) { if ("object" != typeof t || !t) return t; var e = t[Symbol.toPrimitive]; if (void 0 !== e) { var i = e.call(t, r); if ("object" != typeof i) return i; throw new TypeError("@@toPrimitive must return a primitive value."); } return ("string" === r ? String : Number)(t); }
function Tree2Element(tree) {
  return tree && tree.map((node, i) => /*#__PURE__*/SP_REACT.createElement(node.tag, _objectSpread({
    key: i
  }, node.attr), Tree2Element(node.child)));
}
function GenIcon(data) {
  return props => /*#__PURE__*/SP_REACT.createElement(IconBase, _extends({
    attr: _objectSpread({}, data.attr)
  }, props), Tree2Element(data.child));
}
function IconBase(props) {
  var elem = conf => {
    var attr = props.attr,
      size = props.size,
      title = props.title,
      svgProps = _objectWithoutProperties(props, _excluded);
    var computedSize = size || conf.size || "1em";
    var className;
    if (conf.className) className = conf.className;
    if (props.className) className = (className ? className + " " : "") + props.className;
    return /*#__PURE__*/SP_REACT.createElement("svg", _extends({
      stroke: "currentColor",
      fill: "currentColor",
      strokeWidth: "0"
    }, conf.attr, attr, svgProps, {
      className: className,
      style: _objectSpread(_objectSpread({
        color: props.color || conf.color
      }, conf.style), props.style),
      height: computedSize,
      width: computedSize,
      xmlns: "http://www.w3.org/2000/svg"
    }), title && /*#__PURE__*/SP_REACT.createElement("title", null, title), props.children);
  };
  return IconContext !== undefined ? /*#__PURE__*/SP_REACT.createElement(IconContext.Consumer, null, conf => elem(conf)) : elem(DefaultContext);
}

// THIS FILE IS AUTO GENERATED
function FaVolumeUp (props) {
  return GenIcon({"attr":{"viewBox":"0 0 576 512"},"child":[{"tag":"path","attr":{"d":"M215.03 71.05L126.06 160H24c-13.26 0-24 10.74-24 24v144c0 13.25 10.74 24 24 24h102.06l88.97 88.95c15.03 15.03 40.97 4.47 40.97-16.97V88.02c0-21.46-25.96-31.98-40.97-16.97zm233.32-51.08c-11.17-7.33-26.18-4.24-33.51 6.95-7.34 11.17-4.22 26.18 6.95 33.51 66.27 43.49 105.82 116.6 105.82 195.58 0 78.98-39.55 152.09-105.82 195.58-11.17 7.32-14.29 22.34-6.95 33.5 7.04 10.71 21.93 14.56 33.51 6.95C528.27 439.58 576 351.33 576 256S528.27 72.43 448.35 19.97zM480 256c0-63.53-32.06-121.94-85.77-156.24-11.19-7.14-26.03-3.82-33.12 7.46s-3.78 26.21 7.41 33.36C408.27 165.97 432 209.11 432 256s-23.73 90.03-63.48 115.42c-11.19 7.14-14.5 22.07-7.41 33.36 6.51 10.36 21.12 15.14 33.12 7.46C447.94 377.94 480 319.54 480 256zm-141.77-76.87c-11.58-6.33-26.19-2.16-32.61 9.45-6.39 11.61-2.16 26.2 9.45 32.61C327.98 228.28 336 241.63 336 256c0 14.38-8.02 27.72-20.92 34.81-11.61 6.41-15.84 21-9.45 32.61 6.43 11.66 21.05 15.8 32.61 9.45 28.23-15.55 45.77-45 45.77-76.88s-17.54-61.32-45.78-76.86z"},"child":[]}]})(props);
}

const gamesState = callable("games_state");
const gamesSet = callable("games_set");
const sendLibrary = callable("games_library");
const pending = callable("games_pending");
const gameOver = callable("game_over");
const answer = callable("games_answer");
const SHORTCUT = 1073741824; // a non-Steam game
const KINDS = [1, 8, 65536, SHORTCUT]; // games, demos, betas
const COUCH = [24, 37, 39]; // store categories: shared/split screen, split screen versus and co-op
const PLAYED_FROM_LIBRARY = 100;
// Some of Steam's fields throw until they are filled in.
function get(f) {
    try {
        return f() || undefined;
    }
    catch {
        return undefined;
    }
}
function readLibrary() {
    const games = [];
    for (const a of get(() => [...appStore.allApps]) ?? []) {
        const name = get(() => a.display_name);
        const id = get(() => String(a.gameid));
        if (!name || !id || !KINDS.includes(a.app_type) || get(() => collectionStore.BIsHidden(a.appid)))
            continue;
        const steam = a.app_type !== SHORTCUT;
        games.push({
            id,
            app: a.appid,
            name,
            sort: get(() => (a.sort_as !== name ? a.sort_as : undefined)),
            installed: !!get(() => a.installed),
            steam,
            played: get(() => a.rt_last_time_played),
            minutes: get(() => a.minutes_playtime_forever),
            released: steam ? get(() => a.GetCanonicalReleaseDate?.() || a.rt_steam_release_date) : undefined,
            score: steam ? get(() => a.review_percentage) : undefined,
            couch: get(() => COUCH.some((c) => a.store_category.includes(c))),
            cover: steam ? get(() => a.library_capsule_filename) : undefined,
        });
    }
    // always in the same order, so that the backend can tell when something changed
    return games.sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
}
const running = (app) => (DFL.Router.RunningApps ?? []).some((a) => Number(a?.appid) === app);
function Ask({ name, pin, done, closeModal }) {
    return (SP_JSX.jsx(DFL.ConfirmModal, { strTitle: `Let ${name} play games from this PC?`, strDescription: `${name} shows the number ${pin}. Only say yes if you are setting it up now: it will see this PC's games and screen, and can control it.`, strOKButtonText: "Let it in", strCancelButtonText: "Not now", onOK: () => done(true), onCancel: () => done(false), closeModal: closeModal }));
}
function startGames() {
    let stopped = false;
    let enabled = false;
    const timers = new Set();
    const later = (ms, f) => {
        const t = setTimeout(() => {
            timers.delete(t);
            if (!stopped)
                f();
        }, ms);
        timers.add(t);
        return t;
    };
    const quiet = (what) => void what.catch((e) => console.error("mqtt-status: games", e));
    // -- the library --
    const report = () => {
        if (enabled)
            quiet(sendLibrary(readLibrary()));
    };
    let soon;
    const reportSoon = (ms = 10000) => {
        if (soon)
            clearTimeout(soon);
        soon = later(ms, report);
    };
    const again = setInterval(report, 15 * 60 * 1000);
    // -- playing --
    const watched = new Map(); // game id -> its watcher
    const starting = new Map(); // Steam's number for a launch in progress -> game id
    const unwatch = (id) => {
        clearInterval(watched.get(id));
        watched.delete(id);
    };
    /** Tells the backend when the game is over: gone for a moment after it ran, or it never came. */
    const watch = (id, app) => {
        unwatch(id);
        let seen = false;
        let since = Date.now(); // it was last there, or something was still happening
        watched.set(id, setInterval(() => {
            if (running(app)) {
                seen = true;
                since = Date.now();
            }
            else if ([...starting.values()].includes(id)) {
                since = Date.now(); // updating, or making shaders ready
            }
            if (Date.now() - since < (seen ? 4000 : 60000))
                return;
            unwatch(id);
            quiet(gameOver(id, seen ? "" : "it never started"));
            reportSoon();
        }, 1000));
    };
    const play = (id, app) => {
        watch(id, app);
        if (running(app)) {
            get(() => SteamClient.Apps.RaiseWindowForGame(id));
            return;
        }
        try {
            SteamClient.Apps.RunGame(id, "", -1, PLAYED_FROM_LIBRARY);
        }
        catch (e) {
            unwatch(id);
            quiet(gameOver(id, String(e)));
        }
    };
    const close = (id, app) => {
        unwatch(id);
        // Still starting? Then it goes as soon as it is there.
        const until = Date.now() + 60000;
        const end = () => {
            if (watched.has(id))
                return; // it was asked for again
            if (running(app))
                SteamClient.Apps.TerminateApp(id, false);
            else if ([...starting.values()].includes(id)) {
                get(() => SteamClient.Apps.CancelLaunch(id));
                if (Date.now() < until)
                    later(1000, end);
            }
        };
        end();
        reportSoon();
    };
    // -- what a game is about --
    const about = (token, app, tries = 0) => {
        // The first look has Steam fetch it.
        const text = get(() => appDetailsStore.GetDescriptions(app))?.strSnippet;
        const made = get(() => appDetailsStore.GetAssociations(app));
        if ((!text || !made) && tries < 16) {
            later(500, () => about(token, app, tries + 1));
            return;
        }
        const tags = get(() => {
            const overview = appStore.GetAppOverviewByAppID(app);
            return overview.store_tag.slice(0, 4).map((t) => appStore.GetLocalizationForStoreTag(t));
        });
        const plain = text && new DOMParser().parseFromString(text, "text/html").body.textContent;
        const by = (made?.rgDevelopers ?? []).slice(0, 2).map((d) => d.strName).join(", ");
        quiet(answer(token, plain ? { text: plain, by, tags: (tags ?? []).filter((t) => typeof t === "string" && t) } : null));
    };
    // -- letting a TV in --
    let question;
    const ask = (token, name, pin) => {
        let answered = false;
        const show = () => {
            if (answered)
                return;
            question?.Close?.();
            question = DFL.showModal(SP_JSX.jsx(Ask, { name: name, pin: pin, done: (yes) => {
                    answered = true;
                    quiet(answer(token, yes));
                } }));
        };
        if (!DFL.Router.MainRunningApp)
            return show();
        toaster.toast({
            title: `${name} wants to play from this PC`,
            body: "Press here to answer",
            duration: 60000,
            onClick: () => {
                DFL.Navigation.Navigate("/library/home");
                later(500, show);
            },
        });
    };
    const listeners = [
        ["games_read", addEventListener("games_read", () => { enabled = true; report(); })],
        ["games_changed", addEventListener("games_changed", (s) => { enabled = s.enabled; })],
        ["game_play", addEventListener("game_play", play)],
        ["game_close", addEventListener("game_close", close)],
        ["game_about", addEventListener("game_about", (t, app) => about(t, app))],
        ["pair_ask", addEventListener("pair_ask", ask)],
        ["pair_over", addEventListener("pair_over", () => question?.Close?.())],
        ["pair_failed", addEventListener("pair_failed", (why) => {
                toaster.toast({ title: "That didn't work", body: why });
            })],
    ];
    const hooks = [
        get(() => SteamClient.Apps.RegisterForGameActionStart((action, id, what) => {
            if (what === "LaunchApp")
                starting.set(action, String(id));
        })),
        get(() => SteamClient.Apps.RegisterForGameActionEnd((action) => void starting.delete(action))),
        // something was installed, removed or played
        get(() => SteamClient.Apps.RegisterForAppOverviewChanges(() => reportSoon())),
    ];
    // Steam fills its library in over the first few seconds.
    const begin = (tries = 0) => {
        if (!readLibrary().length && tries < 60) {
            later(2000, () => begin(tries + 1));
            return;
        }
        quiet(gamesState().then(async (s) => {
            enabled = s.enabled;
            if (!enabled)
                return;
            report();
            reportSoon(30000);
            // Steam's interface was restarted while somebody was playing, or a stream was quicker than us.
            for (const [id, app] of await pending())
                if (!watched.has(id))
                    play(id, app);
        }));
    };
    begin();
    return () => {
        stopped = true;
        clearInterval(again);
        timers.forEach(clearTimeout);
        [...watched.keys()].forEach(unwatch);
        listeners.forEach(([name, listener]) => removeEventListener(name, listener));
        hooks.forEach((h) => h?.unregister?.());
        question?.Close?.();
    };
}

const getSettings = callable("get_settings");
const saveSettings = callable("save_settings");
const getConnectionStatus = callable("get_connection_status");
const getCurrentVolume = callable("get_current_volume");
const getCurrentStats = callable("get_current_stats");
const volumeButtonsGetState = callable("volume_buttons_get_state");
const volumeButtonsSet = callable("volume_buttons_set");
const wireplumberRestart = callable("wireplumber_restart");
const reportRunningApp = callable("set_running_app");
const checkUpdate = callable("check_update");
const reportStreaming = callable("set_streaming");
const getStreamingState = callable("get_streaming_state");
const sunshineConfigure = callable("sunshine_configure");
const virtualDisplayStatus = callable("virtual_display_status");
const virtualDisplayRelease = callable("virtual_display_release");
const virtualDisplayStandby = callable("virtual_display_standby");
const powerAck = callable("power_ack");
// Steam's own power calls, the same ones its power menu uses. Unlike
// `systemctl suspend` from the plugin backend, these need no polkit rule.
const STEAM_POWER_CALLS = {
    suspend: "SuspendPC",
    shutdown: "ShutdownPC",
    reboot: "RestartPC",
};
function virtualDisplayText(d) {
    if (!d.available)
        return "Not running";
    const mode = `${d.width}×${d.height} at ${d.refresh} Hz${d.hdr ? ", HDR" : ""}`;
    if (d.phase === "active")
        return `On: ${mode}`;
    if (d.phase === "returning")
        return "Waiting for the TV";
    return "Ready";
}
function gamesText(g) {
    if (g.trouble)
        return g.trouble;
    if (!g.library)
        return "Reading Steam's library…";
    return `${g.listed} ready to play, ${g.library} in your library`;
}
function Content() {
    const [settings, setSettings] = SP_REACT.useState(null);
    const [status, setStatus] = SP_REACT.useState({ connected: false, error: null });
    const [volume, setVolume] = SP_REACT.useState(null);
    const [muted, setMuted] = SP_REACT.useState(null);
    const [stats, setStats] = SP_REACT.useState(null);
    const [buttonsEnabled, setButtonsEnabled] = SP_REACT.useState(false);
    const [buttonsMsg, setButtonsMsg] = SP_REACT.useState("");
    const [lastButton, setLastButton] = SP_REACT.useState("");
    const [lastGuideButton, setLastGuideButton] = SP_REACT.useState("");
    const [saving, setSaving] = SP_REACT.useState(false);
    const [runningAppName, setRunningAppName] = SP_REACT.useState("");
    const [update, setUpdate] = SP_REACT.useState(null);
    const [display, setDisplay] = SP_REACT.useState(null);
    const [games, setGames] = SP_REACT.useState(null);
    const [streaming, setStreaming] = SP_REACT.useState({
        steam_link: false,
        sunshine: false,
    });
    SP_REACT.useEffect(() => {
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
        const volumeListener = addEventListener("volume_changed", (level, isMuted) => {
            setVolume(level);
            setMuted(isMuted);
        });
        const statsListener = addEventListener("stats_update", (newStats) => {
            setStats(newStats);
        });
        const buttonListener = addEventListener("volume_button", (kind) => {
            setLastButton(kind);
        });
        const guideListener = addEventListener("guide_button", (kind) => {
            setLastGuideButton(kind);
        });
        getStreamingState().then(setStreaming).catch(() => { });
        const streamingListener = addEventListener("streaming_changed", (state) => {
            setStreaming((prev) => ({ ...prev, ...state }));
        });
        gamesState().then(setGames).catch(() => { });
        const gamesListener = addEventListener("games_changed", setGames);
        virtualDisplayStatus().then(setDisplay).catch(() => { });
        setRunningAppName(DFL.Router.MainRunningApp?.display_name ?? "");
        checkUpdate().then(setUpdate).catch(() => { });
        const poll = setInterval(() => {
            getConnectionStatus().then(setStatus);
            getStreamingState().then(setStreaming).catch(() => { });
            virtualDisplayStatus().then(setDisplay).catch(() => { });
            setRunningAppName(DFL.Router.MainRunningApp?.display_name ?? "");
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
    const updateSetting = (key, value) => {
        setSettings((prev) => (prev ? { ...prev, [key]: value } : prev));
    };
    const handleSave = async () => {
        if (!settings)
            return;
        setSaving(true);
        try {
            const updated = await saveSettings(settings);
            setSettings(updated);
            const newStatus = await getConnectionStatus();
            setStatus(newStatus);
            toaster.toast({ title: "MQTT", body: "Settings saved." });
        }
        finally {
            setSaving(false);
        }
    };
    const handleButtonsToggle = async (enabled) => {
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
    const applySunshine = async (enabled, port) => {
        updateSetting("sunshine_enabled", enabled);
        const state = await sunshineConfigure(enabled, port);
        setStreaming(state);
        toaster.toast({
            title: "Sunshine",
            body: enabled ? "Sunshine detection enabled." : "Sunshine detection disabled.",
        });
    };
    const changeDisplay = async (change, done) => {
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
        return (SP_JSX.jsx(DFL.PanelSection, { children: SP_JSX.jsx(DFL.PanelSectionRow, { children: "Loading settings\u2026" }) }));
    }
    return (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsxs(DFL.PanelSection, { title: "Connection", children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Status", children: status.connected ? "Connected" : status.error ? `Error: ${status.error}` : "Disconnected" }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.TextField, { label: "Broker host", description: "IP or hostname of your MQTT broker (e.g. your Home Assistant server)", value: settings.mqtt_host, onChange: (e) => updateSetting("mqtt_host", e.target.value) }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.TextField, { label: "Port", value: String(settings.mqtt_port), onChange: (e) => updateSetting("mqtt_port", Number(e.target.value) || (settings.mqtt_use_tls ? 8883 : 1883)) }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.TextField, { label: "Username", value: settings.mqtt_username, onChange: (e) => updateSetting("mqtt_username", e.target.value) }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.TextField, { label: "Password", description: "Stored in plain text in the plugin settings on this device", value: settings.mqtt_password, onChange: (e) => updateSetting("mqtt_password", e.target.value) }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: "Use TLS", checked: settings.mqtt_use_tls, onChange: (value) => {
                                updateSetting("mqtt_use_tls", value);
                                // Follow the standard plain/TLS ports, but leave custom ports alone.
                                if (value && settings.mqtt_port === 1883)
                                    updateSetting("mqtt_port", 8883);
                                if (!value && settings.mqtt_port === 8883)
                                    updateSetting("mqtt_port", 1883);
                            } }) }), settings.mqtt_use_tls && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.TextField, { label: "CA certificate (optional)", description: "Path to a PEM file, e.g. for a broker with a self-signed certificate. Leave empty to use the system certificates.", value: settings.mqtt_ca_cert ?? "", onChange: (e) => updateSetting("mqtt_ca_cert", e.target.value) }) })), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ButtonItem, { layout: "below", onClick: handleSave, disabled: saving, children: saving ? "Saving…" : "Save & Connect" }) })] }), SP_JSX.jsxs(DFL.PanelSection, { title: "Publishing", children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.TextField, { label: "Base topic", description: "All topics start with this prefix \u2014 remember it for automations", value: settings.mqtt_base_topic, onChange: (e) => updateSetting("mqtt_base_topic", e.target.value) }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.TextField, { label: "Device name (Home Assistant)", value: settings.device_name, onChange: (e) => updateSetting("device_name", e.target.value) }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.SliderField, { label: "Interval (seconds)", value: settings.publish_interval, min: 5, max: 120, step: 5, showValue: true, onChange: (value) => updateSetting("publish_interval", value) }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: "Home Assistant discovery", description: "Automatically creates sensors and buttons in Home Assistant", checked: settings.ha_discovery, onChange: (value) => updateSetting("ha_discovery", value) }) })] }), SP_JSX.jsxs(DFL.PanelSection, { title: "Live Status", children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Volume", children: volume === null ? "n/a" : `${volume}%${muted ? " (muted)" : ""}` }) }), stats && (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "CPU", children: `${stats.cpu_percent}%` }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "RAM", children: `${stats.mem_percent}%` }) }), stats.gpu_busy_percent !== null && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "GPU", children: `${stats.gpu_busy_percent}%` }) })), stats.battery_percent !== null && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Battery", children: `${stats.battery_percent}%${stats.battery_charging ? " (charging)" : ""}` }) })), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Docked", children: stats.docked ? "Yes" : "No" }) })] })), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Running app", children: runningAppName || "—" }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Steam Link streaming", children: streaming.steam_link ? "Yes" : "No" }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Sunshine streaming", children: settings.sunshine_enabled ? (streaming.sunshine ? "Yes" : "No") : "Off" }) }), lastGuideButton && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Last Guide press", children: lastGuideButton }) }))] }), SP_JSX.jsxs(DFL.PanelSection, { title: "Sunshine / Moonlight", children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: "Detect Sunshine streams", description: "Reports a Moonlight session via the Streaming sensor. Works with native, Flatpak and Decky Sunshine installs, no setup needed", checked: settings.sunshine_enabled, onChange: (value) => applySunshine(value, settings.sunshine_port) }) }), settings.sunshine_enabled && (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.TextField, { label: "Sunshine port", description: "Only change this if you changed Sunshine's port setting (default 47989)", value: String(settings.sunshine_port), onChange: (e) => updateSetting("sunshine_port", Number(e.target.value) || 47989) }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ButtonItem, { layout: "below", onClick: () => applySunshine(true, settings.sunshine_port), children: "Apply port" }) })] }))] }), games && (SP_JSX.jsxs(DFL.PanelSection, { title: "Games", children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: "Steam games in Moonlight", description: "Puts your installed games, non-Steam ones too, in Sunshine's list with their covers, and shows Harbour your whole library. Hidden games stay hidden", checked: games.enabled, onChange: (value) => {
                                setGames({ ...games, enabled: value });
                                gamesSet(value).then(setGames).catch(() => { });
                            } }) }), games.enabled && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Status", children: gamesText(games) }) })), games.enabled && !games.signed_in && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Pairing", children: "Sign in once in the Decky Sunshine panel to let new TVs in with one press" }) }))] })), display?.installed && (SP_JSX.jsxs(DFL.PanelSection, { title: "Virtual display", children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Status", children: virtualDisplayText(display) }) }), display.available && (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: "Stream with the TV off", description: "Keeps a virtual screen ready while no real one is found, so Moonlight can still connect and use HDR", checked: !!display.standby, onChange: (value) => changeDisplay(virtualDisplayStandby(value), value ? "Ready to stream with the TV off." : "Streaming needs the TV on.") }) }), display.phase === "active" && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ButtonItem, { layout: "below", onClick: () => changeDisplay(virtualDisplayRelease(), "The picture is going back to the TV."), children: "End stream, use the TV" }) }))] }))] })), SP_JSX.jsxs(DFL.PanelSection, { title: "Volume Buttons (+/-)", children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: "+/- buttons & MQTT events", description: "Replaces the Game Mode volume slider with +/- buttons and publishes every press via MQTT (even at max volume or while muted)", checked: buttonsEnabled, onChange: handleButtonsToggle }) }), buttonsEnabled && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Last press", children: lastButton || "—" }) })), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ButtonItem, { layout: "below", onClick: handleWireplumberRestart, children: "Restart audio service" }) }), buttonsMsg && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Status", children: buttonsMsg }) }))] }), SP_JSX.jsxs(DFL.PanelSection, { title: "Plugin", children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.Field, { label: "Version", children: update
                                ? update.update_available
                                    ? `${update.current} → ${update.latest} available`
                                    : `${update.current} (up to date)`
                                : "checking…" }) }), update?.update_available && update.url && (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ButtonItem, { layout: "below", onClick: () => {
                                DFL.Navigation.NavigateToExternalWeb(update.url);
                            }, children: "Open release page" }) }))] })] }));
}
var index = definePlugin(() => {
    // Report the app that's already running when the plugin loads (if any).
    try {
        const app = DFL.Router.MainRunningApp;
        reportRunningApp(app ? Number(app.appid) : null, app?.display_name ?? null);
    }
    catch {
        // Steam UI globals not ready yet — the lifetime hook below will catch up.
    }
    // Push every app start/stop to the backend, which publishes it over MQTT.
    let lifetimeHook;
    try {
        lifetimeHook = SteamClient?.GameSessions?.RegisterForAppLifetimeNotifications?.((data) => {
            try {
                if (data.bRunning) {
                    const name = appStore?.GetAppOverviewByAppID?.(data.unAppID)?.display_name ??
                        String(data.unAppID);
                    reportRunningApp(data.unAppID, name);
                }
                else {
                    reportRunningApp(null, null);
                }
            }
            catch (e) {
                console.error("mqtt-status: app lifetime handler failed", e);
            }
        });
    }
    catch (e) {
        console.error("mqtt-status: failed to register app lifetime hook", e);
    }
    // Steam Link / Remote Play: report streaming state over MQTT so Home
    // Assistant can react (e.g. turn the TV off while streaming elsewhere).
    // Uses SteamClient.RemotePlay.RegisterForDevicesChanges, an undocumented,
    // community-reverse-engineered API (no official one exists) — reverify
    // after major Steam client updates. A device's status is "Streaming" only
    // while this device is actively streaming its output to it; "Connected"/
    // "Paired" just describe pairing state and don't mean a stream is active.
    let devicesHook;
    try {
        devicesHook = SteamClient?.RemotePlay?.RegisterForDevicesChanges?.((devices) => {
            try {
                const anyStreaming = Array.isArray(devices) && devices.some((d) => d?.status === "Streaming");
                reportStreaming(anyStreaming).catch((e) => console.error("mqtt-status: reportStreaming failed", e));
            }
            catch (e) {
                console.error("mqtt-status: devices-changed handler failed", e);
            }
        });
    }
    catch (e) {
        console.error("mqtt-status: failed to register DevicesChanges hook", e);
    }
    // Power commands from Home Assistant: the backend asks us first and falls
    // back to systemctl if we don't answer or Steam's call isn't available.
    const powerListener = addEventListener("power_command", (action) => {
        const fn = SteamClient?.System?.[STEAM_POWER_CALLS[action]];
        if (typeof fn !== "function") {
            powerAck(action, false, "SteamClient.System call not available").catch(() => { });
            return;
        }
        // Acknowledge before calling: on success the machine may be asleep before
        // a reply would get through.
        powerAck(action, true, "")
            .catch(() => { })
            .finally(() => {
            try {
                fn.call(SteamClient.System);
            }
            catch (e) {
                console.error("mqtt-status: Steam power call failed", e);
            }
        });
    });
    const powerFailedListener = addEventListener("power_failed", (action, reason) => {
        toaster.toast({ title: "MQTT Status", body: `${action} from Home Assistant failed: ${reason}` });
    });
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
            .catch(() => { });
    }, 15000);
    return {
        name: "MQTT Status",
        titleView: SP_JSX.jsx("div", { className: DFL.staticClasses.Title, children: "MQTT Status" }),
        content: SP_JSX.jsx(Content, {}),
        icon: SP_JSX.jsx(FaVolumeUp, {}),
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

export { index as default };
//# sourceMappingURL=index.js.map
