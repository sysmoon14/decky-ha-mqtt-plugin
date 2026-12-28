#!/usr/bin/env python3
"""Sunshine's list of entries (apps.json): "Virtual Display" and one per game. Every other entry is kept as it is.

apps.py add|remove <apps.json> <comm folder>    the "Virtual Display" entry; remove takes the games away too
"""
import json, os, re, stat, struct, sys, zlib
from pathlib import Path

NAME = "Virtual Display"
PNG = b"\x89PNG\r\n\x1a\n"
MOST, BIGGEST = 5000, 8 << 20            # games in the list; bytes in a cover


def entry(name, image, cmd, comm):
    return {"name": name, "image-path": image, "cmd": cmd,
            "prep-cmd": [{"do": f"sh {comm}/connect.sh", "undo": f"sh {comm}/release.sh"}],
            "auto-detach": "false", "wait-all": "true", "exit-timeout": "5"}


def game_of(app, comm):
    """The game an entry of ours starts, or None: another entry."""
    m = re.fullmatch(re.escape(f"bash {comm}/play.sh ") + r"(\d+)", str(app.get("cmd", "")))
    return m and m[1]


def path_first(doc, comm, wanted):
    """Our bin folder first in the entries' PATH, for its flatpak-spawn (see there)."""
    ours, env = f"{comm}/bin", dict(doc.get("env") or {})
    now = str(env.get("PATH", "$(PATH)")).split(":")
    if (ours in now) == wanted:
        return doc
    env["PATH"] = ":".join([ours] * wanted + [p for p in now if p != ours])
    if env["PATH"] == "$(PATH)":
        del env["PATH"]                  # as good as nothing, and what was there before us
    return {**doc, "env": env}


def change(doc, what, comm):
    apps = [a for a in doc.get("apps", []) if a.get("name") != NAME]
    if what == "add":
        apps.append(entry(NAME, "desktop.png", f"sh {comm}/hold.sh", comm))
    else:
        apps = [a for a in apps if not game_of(a, comm)]
    return path_first({**doc, "apps": apps}, comm, what == "add")


def with_games(doc, games, comm):
    """games: [{"id", "name", "image"}]. Two games of one name are told apart by a number, the same one every time."""
    kept = [a for a in doc.get("apps", []) if not game_of(a, comm)]
    taken, ours = {str(a.get("name", "")).casefold() for a in kept}, []
    for g in sorted(games, key=lambda g: int(g["id"])):
        name, n = g["name"], 1
        while name.casefold() in taken:
            n += 1
            name = f'{g["name"]} ({n})'
        taken.add(name.casefold())
        ours.append(entry(name, g["image"], f'bash {comm}/play.sh {g["id"]}', comm))
    ours.sort(key=lambda a: a["name"].casefold())
    return path_first({**doc, "apps": kept + ours}, comm, True)


# --- what the plugin hands over: checked here, as this side is root and that one is not ---------------------------
def is_png(data):
    """A whole PNG picture, as far as its own checksums tell (Sunshine shows its default for anything else)."""
    if not data.startswith(PNG):
        return False
    at, kinds = len(PNG), []
    while at + 12 <= len(data):
        n, kind = struct.unpack(">I4s", data[at:at + 8])
        if at + 12 + n > len(data) or zlib.crc32(data[at + 4:at + 8 + n]) != struct.unpack(">I", data[at + 8 + n:at + 12 + n])[0]:
            return False
        kinds.append(kind)
        at += 12 + n
    return at == len(data) and kinds[:1] == [b"IHDR"] and kinds[-1:] == [b"IEND"] and b"IDAT" in kinds


def take(folder, name, most):
    """A plain file's bytes: no links, pipes or devices."""
    fd = os.open(os.path.join(folder, name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > most:
            raise ValueError(f"{name}: not a plain file of at most {most} bytes")
        return f.read(most + 1)


def wanted(folder):
    """[(id, name)] of <folder>/games.json."""
    out, seen = [], set()
    for g in json.loads(take(folder, "games.json", 4 << 20))["games"][:MOST]:
        i, name = str(g["id"]), re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]|\$(?=\()", " ", str(g["name"]))).strip()[:120]
        if re.fullmatch(r"[1-9]\d{0,19}", i) and name and i not in seen:
            seen.add(i)
            out.append((i, name))
    return out


def save(path, doc):
    tmp = path + ".streamdisplay"
    with open(tmp, "w") as f:
        json.dump(doc, f, indent=4)
    os.chmod(tmp, os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o600)
    os.replace(tmp, path)


def same(a, b):
    """The same lists, in whatever order (Sunshine's own web page sorts them when it saves)."""
    def flat(doc):
        return {**doc, "apps": sorted(json.dumps(x, sort_keys=True) for x in doc.get("apps", []))}
    return flat(a) == flat(b)


def sync(path, comm, folder):
    """Makes the games in Sunshine's list those of folder (None: none). Returns ({id: its name there}, whether anything changed)."""
    with open(path) as f:
        doc = json.load(f)               # unreadable: stop here, the file stays as it is
    covers, games, new = os.path.join(comm, "covers"), [], False
    if folder is not None:
        os.makedirs(covers, exist_ok=True)
        for i, name in wanted(folder):
            image, to = "steam.png", os.path.join(covers, i + ".png")
            try:
                data = take(folder, i + ".png", BIGGEST)
                if is_png(data):
                    if not os.path.exists(to) or Path(to).read_bytes() != data:
                        with open(to + ".tmp", "wb") as f:
                            f.write(data)
                        os.replace(to + ".tmp", to)
                        new = True
                    image = to
            except (OSError, ValueError):
                pass                     # no cover: Sunshine's own Steam picture
            games.append({"id": i, "name": name, "image": image})
    after = with_games(doc, games, comm)
    changed = new or not same(after, doc)
    if changed:
        save(path, after)                # also when only a picture changed: Sunshine looks again when this file does
    used = {os.path.basename(g["image"]) for g in games}
    for f in os.listdir(covers) if os.path.isdir(covers) else []:
        if f not in used:
            os.unlink(os.path.join(covers, f))
    return {game_of(a, comm): a["name"] for a in after["apps"] if game_of(a, comm)}, changed


def main(what, path, comm):
    doc = {"env": {"PATH": "$(PATH):$(HOME)/.local/bin"}, "apps": [{"name": "Desktop", "image-path": "desktop.png"}]}
    if os.path.exists(path):
        with open(path) as f:
            doc = json.load(f)           # unreadable: stop here, the file stays as it is
    save(path, change(doc, what, comm))


if __name__ == "__main__":
    main(*sys.argv[1:4])
