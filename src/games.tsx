// The part of the games that only Steam's own interface can do: read the library, start and close a game, say what a
// game is about, and ask before a TV is let in. The rest is in py_modules/games.py.
import { ConfirmModal, Navigation, Router, showModal } from "@decky/ui";
import { addEventListener, callable, removeEventListener, toaster } from "@decky/api";

declare const SteamClient: any;
declare const appStore: any;
declare const appDetailsStore: any;
declare const collectionStore: any;

export interface GamesState {
  enabled: boolean;
  library: number;
  installed: number;
  listed: number;
  trouble: string;
  signed_in: boolean;
}

export const gamesState = callable<[], GamesState>("games_state");
export const gamesSet = callable<[enabled: boolean], GamesState>("games_set");
const sendLibrary = callable<[games: Game[]], void>("games_library");
const pending = callable<[], [id: string, app: number][]>("games_pending");
const gameOver = callable<[id: string, why: string], void>("game_over");
const answer = callable<[token: string, value: unknown], void>("games_answer");

const SHORTCUT = 1073741824; // a non-Steam game
const KINDS = [1, 8, 65536, SHORTCUT]; // games, demos, betas
const COUCH = [24, 37, 39]; // store categories: shared/split screen, split screen versus and co-op
const PLAYED_FROM_LIBRARY = 100;

interface Game {
  id: string; // what Steam starts it by
  app: number; // what its pictures are named after
  name: string;
  sort?: string;
  installed: boolean;
  steam: boolean;
  played?: number;
  minutes?: number;
  released?: number;
  score?: number;
  couch?: boolean;
  cover?: string;
}

// Some of Steam's fields throw until they are filled in.
function get<T>(f: () => T): T | undefined {
  try {
    return f() || undefined;
  } catch {
    return undefined;
  }
}

function readLibrary(): Game[] {
  const games: Game[] = [];
  for (const a of get<any[]>(() => [...appStore.allApps]) ?? []) {
    const name = get<string>(() => a.display_name);
    const id = get<string>(() => String(a.gameid));
    if (!name || !id || !KINDS.includes(a.app_type) || get(() => collectionStore.BIsHidden(a.appid))) continue;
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

const running = (app: number): boolean =>
  ((Router as any).RunningApps ?? []).some((a: any) => Number(a?.appid) === app);

function Ask({ name, pin, done, closeModal }: { name: string; pin: string; done: (yes: boolean) => void; closeModal?: () => void }) {
  return (
    <ConfirmModal
      strTitle={`Let ${name} play games from this PC?`}
      strDescription={`${name} shows the number ${pin}. Only say yes if you are setting it up now: it will see this PC's games and screen, and can control it.`}
      strOKButtonText="Let it in"
      strCancelButtonText="Not now"
      onOK={() => done(true)}
      onCancel={() => done(false)}
      closeModal={closeModal}
    />
  );
}

export function startGames(): () => void {
  let stopped = false;
  let enabled = false;
  const timers = new Set<ReturnType<typeof setTimeout>>();
  const later = (ms: number, f: () => void) => {
    const t = setTimeout(() => {
      timers.delete(t);
      if (!stopped) f();
    }, ms);
    timers.add(t);
    return t;
  };
  const quiet = (what: Promise<unknown>) => void what.catch((e) => console.error("mqtt-status: games", e));

  // -- the library --
  const report = () => {
    if (enabled) quiet(sendLibrary(readLibrary()));
  };
  let soon: ReturnType<typeof setTimeout> | undefined;
  const reportSoon = (ms = 10000) => {
    if (soon) clearTimeout(soon);
    soon = later(ms, report);
  };
  const again = setInterval(report, 15 * 60 * 1000);

  // -- playing --
  const watched = new Map<string, ReturnType<typeof setInterval>>(); // game id -> its watcher
  const starting = new Map<number, string>(); // Steam's number for a launch in progress -> game id
  const unwatch = (id: string) => {
    clearInterval(watched.get(id));
    watched.delete(id);
  };

  /** Tells the backend when the game is over: gone for a moment after it ran, or it never came. */
  const watch = (id: string, app: number) => {
    unwatch(id);
    let seen = false;
    let since = Date.now(); // it was last there, or something was still happening
    watched.set(
      id,
      setInterval(() => {
        if (running(app)) {
          seen = true;
          since = Date.now();
        } else if ([...starting.values()].includes(id)) {
          since = Date.now(); // updating, or making shaders ready
        }
        if (Date.now() - since < (seen ? 4000 : 60000)) return;
        unwatch(id);
        quiet(gameOver(id, seen ? "" : "it never started"));
        reportSoon();
      }, 1000)
    );
  };

  const play = (id: string, app: number) => {
    watch(id, app);
    if (running(app)) {
      get(() => SteamClient.Apps.RaiseWindowForGame(id));
      return;
    }
    try {
      SteamClient.Apps.RunGame(id, "", -1, PLAYED_FROM_LIBRARY);
    } catch (e) {
      unwatch(id);
      quiet(gameOver(id, String(e)));
    }
  };

  const close = (id: string, app: number) => {
    unwatch(id);
    // Still starting? Then it goes as soon as it is there.
    const until = Date.now() + 60000;
    const end = () => {
      if (watched.has(id)) return; // it was asked for again
      if (running(app)) SteamClient.Apps.TerminateApp(id, false);
      else if ([...starting.values()].includes(id)) {
        get(() => SteamClient.Apps.CancelLaunch(id));
        if (Date.now() < until) later(1000, end);
      }
    };
    end();
    reportSoon();
  };

  // -- what a game is about --
  const about = (token: string, app: number, tries = 0) => {
    // The first look has Steam fetch it.
    const text = get<any>(() => appDetailsStore.GetDescriptions(app))?.strSnippet;
    const made = get<any>(() => appDetailsStore.GetAssociations(app));
    if ((!text || !made) && tries < 16) {
      later(500, () => about(token, app, tries + 1));
      return;
    }
    const tags = get<string[]>(() => {
      const overview = appStore.GetAppOverviewByAppID(app);
      return overview.store_tag.slice(0, 4).map((t: number) => appStore.GetLocalizationForStoreTag(t));
    });
    const plain = text && new DOMParser().parseFromString(text, "text/html").body.textContent;
    const by = (made?.rgDevelopers ?? []).slice(0, 2).map((d: any) => d.strName).join(", ");
    quiet(answer(token, plain ? { text: plain, by, tags: (tags ?? []).filter((t) => typeof t === "string" && t) } : null));
  };

  // -- letting a TV in --
  let question: { Close?: () => void } | undefined;
  const ask = (token: string, name: string, pin: string) => {
    let answered = false;
    const show = () => {
      if (answered) return;
      question?.Close?.();
      question = showModal(
        <Ask
          name={name}
          pin={pin}
          done={(yes) => {
            answered = true;
            quiet(answer(token, yes));
          }}
        />
      ) as any;
    };
    if (!Router.MainRunningApp) return show();
    toaster.toast({
      title: `${name} wants to play from this PC`,
      body: "Press here to answer",
      duration: 60000,
      onClick: () => {
        Navigation.Navigate("/library/home");
        later(500, show);
      },
    });
  };

  const listeners: [string, any][] = [
    ["games_read", addEventListener("games_read", () => { enabled = true; report(); })],
    ["games_changed", addEventListener<[s: GamesState]>("games_changed", (s) => { enabled = s.enabled; })],
    ["game_play", addEventListener<[id: string, app: number]>("game_play", play)],
    ["game_close", addEventListener<[id: string, app: number]>("game_close", close)],
    ["game_about", addEventListener<[token: string, app: number]>("game_about", (t, app) => about(t, app))],
    ["pair_ask", addEventListener<[token: string, name: string, pin: string]>("pair_ask", ask)],
    ["pair_over", addEventListener("pair_over", () => question?.Close?.())],
    ["pair_failed", addEventListener<[why: string]>("pair_failed", (why) => {
      toaster.toast({ title: "That didn't work", body: why });
    })],
  ];

  const hooks: ({ unregister?: () => void } | undefined)[] = [
    get(() => SteamClient.Apps.RegisterForGameActionStart((action: number, id: string, what: string) => {
      if (what === "LaunchApp") starting.set(action, String(id));
    })),
    get(() => SteamClient.Apps.RegisterForGameActionEnd((action: number) => void starting.delete(action))),
    // something was installed, removed or played
    get(() => SteamClient.Apps.RegisterForAppOverviewChanges(() => reportSoon())),
  ];

  // Steam fills its library in over the first few seconds.
  const begin = (tries = 0) => {
    if (!readLibrary().length && tries < 60) {
      later(2000, () => begin(tries + 1));
      return;
    }
    quiet(
      gamesState().then(async (s) => {
        enabled = s.enabled;
        if (!enabled) return;
        report();
        reportSoon(30000);
        // Steam's interface was restarted while somebody was playing, or a stream was quicker than us.
        for (const [id, app] of await pending()) if (!watched.has(id)) play(id, app);
      })
    );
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
