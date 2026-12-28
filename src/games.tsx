// The part of the games that only Steam's own interface can do: read the library, say what a game is about, and ask before
// a TV is let in. The rest is in py_modules/games.py.
import { ConfirmModal, Navigation, Router, showModal } from "@decky/ui";
import { addEventListener, callable, removeEventListener, toaster } from "@decky/api";

declare const App: any;
declare const SteamClient: any;
declare const appStore: any;
declare const appDetailsStore: any;
declare const collectionStore: any;
declare const friendStore: any;

export interface GamesState {
  enabled: boolean;
  library: number;
  installed: number;
  trouble: string;
  can_pair: boolean;
  pairing: boolean;
  shortcuts: boolean; // whether the non-Steam games here are kept in Rubylight's list
  listing: string; // how that is going
}

export const gamesState = callable<[], GamesState>("games_state");
export const gamesSet = callable<[enabled: boolean], GamesState>("games_set");
export const gamesPairing = callable<[enabled: boolean], GamesState>("games_pairing");
export const gamesShortcuts = callable<[enabled: boolean], GamesState>("games_shortcuts");
const sendLibrary = callable<[games: Game[], hidden: number[], collections: Collection[]], void>("games_library");
const answer = callable<[token: string, value: unknown], void>("games_answer");

const SHORTCUT = 1073741824; // a non-Steam game
const KINDS = [1, 8, 65536, SHORTCUT]; // games, demos, betas
const COUCH = [24, 37, 39]; // store categories: shared/split screen, split screen versus and co-op

interface Game {
  id: string; // what Steam starts it by
  app: number; // what its pictures are named after, and what Rubylight knows it by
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

interface Collection {
  name: string;
  games: string[]; // by id
}

// Some of Steam's fields throw until they are filled in.
function get<T>(f: () => T): T | undefined {
  try {
    return f() || undefined;
  } catch {
    return undefined;
  }
}

const everything = () => get<any[]>(() => [...appStore.allApps]) ?? [];

function readLibrary(): { games: Game[]; hidden: number[] } {
  const games: Game[] = [];
  const hidden: number[] = [];
  for (const a of everything()) {
    const name = get<string>(() => a.display_name);
    const id = get<string>(() => String(a.gameid));
    if (!name || !id || !KINDS.includes(a.app_type)) continue;
    if (get(() => collectionStore.BIsHidden(a.appid))) {
      // Rubylight can have these in its list all the same. It never has a Steam game that isn't installed.
      if (a.app_type === SHORTCUT || get(() => a.installed)) hidden.push(a.appid);
      continue;
    }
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
  return { games: games.sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0)), hidden };
}

// The collections the owner made, as the Library's own tab has them, and their favourites. Steam makes others itself, of what is
// installed or of everything that isn't in one. The backend leaves out what isn't in the library.
function readCollections(): Collection[] {
  const all = get<any[]>(() => [...collectionStore.userCollections]) ?? [];
  return all
    .filter((c) => get(() => c.bIsDeletable) || get(() => c.id) === "favorite")
    .map((c) => ({
      name: get<string>(() => c.displayName) ?? "",
      games: (get<any[]>(() => [...c.allApps]) ?? []).map((a) => get<string>(() => String(a.gameid)) ?? "").sort(),
    }))
    .filter((c) => c.name && c.games.length);
}

// The part of a SteamID that says whose it is: 0 is nobody's.
const account = (id: unknown): number => get(() => Number(BigInt.asUintN(32, BigInt(String(id))))) ?? 0;

// A game's details as the Steam client has them now. What Steam's own interface has loaded can be old.
const freshDetails = (app: number): Promise<any> =>
  new Promise((done) => {
    let hook: { unregister?: () => void } | undefined;
    let over = false;
    const end = (details?: unknown) => {
      if (over) return;
      over = true;
      clearTimeout(limit);
      setTimeout(() => get(() => hook?.unregister?.())); // it may answer before there is a hook
      done(details);
    };
    const limit = setTimeout(end, 2500);
    hook = get(() => SteamClient.Apps.RegisterForAppDetails(app, end));
    if (!hook) end();
  });

// The games here that can't be played just now, because others in the Steam Family are playing every copy there is, and who
// has the last one if Steam knows their name.
async function readTaken(): Promise<Record<string, string>> {
  const taken: Record<string, string> = {};
  if (get(() => !App.BIsInFamilyGroup())) return taken;
  const me = account(get(() => App.m_CurrentUser.strSteamID));
  const here = everything().filter((a) => a.app_type !== SHORTCUT && KINDS.includes(a.app_type) && get(() => a.installed));
  await Promise.all(
    here.map(async (a) => {
      const who = account((await freshDetails(a.appid))?.strLockedBySteamID);
      if (!who || who === me) return;
      const friend = get<any>(() => friendStore.GetFriendState(who));
      taken[String(a.gameid)] = (get(() => friend.persona.m_bInitialized) && get<string>(() => friend.display_name)) || "";
    })
  );
  return taken;
}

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
    if (!enabled) return;
    const { games, hidden } = readLibrary();
    const collections = readCollections();
    sorted = JSON.stringify(collections);
    quiet(sendLibrary(games, hidden, collections));
  };
  // Steam says nothing when a game is put in a collection, so that's looked at now and then.
  let sorted = "";
  const resort = setInterval(() => {
    if (enabled && JSON.stringify(readCollections()) !== sorted) reportSoon(1000);
  }, 60 * 1000);
  // Who is playing what changes by the minute, so that's looked at when a TV asks.
  const look = (token: string) => quiet(readTaken().then((taken) => answer(token, taken)));
  let soon: ReturnType<typeof setTimeout> | undefined;
  const reportSoon = (ms = 10000) => {
    if (soon) clearTimeout(soon);
    soon = later(ms, report);
  };
  const again = setInterval(report, 15 * 60 * 1000);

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
    ["game_about", addEventListener<[token: string, app: number]>("game_about", (t, app) => about(t, app))],
    ["games_taken", addEventListener<[token: string]>("games_taken", look)],
    ["pair_ask", addEventListener<[token: string, name: string, pin: string]>("pair_ask", ask)],
    ["pair_over", addEventListener("pair_over", () => question?.Close?.())],
    ["pair_failed", addEventListener<[why: string]>("pair_failed", (why) => {
      toaster.toast({ title: "That didn't work", body: why });
    })],
  ];

  // something was installed, removed or played
  const hook = get<any>(() => SteamClient.Apps.RegisterForAppOverviewChanges(() => reportSoon()));

  // Steam fills its library in over the first few seconds.
  const begin = (tries = 0) => {
    if (!readLibrary().games.length && tries < 60) {
      later(2000, () => begin(tries + 1));
      return;
    }
    quiet(
      gamesState().then((s) => {
        enabled = s.enabled;
        report();
        reportSoon(30000);
      })
    );
  };
  begin();

  return () => {
    stopped = true;
    clearInterval(again);
    clearInterval(resort);
    timers.forEach(clearTimeout);
    listeners.forEach(([name, listener]) => removeEventListener(name, listener));
    hook?.unregister?.();
    question?.Close?.();
  };
}
