#!/usr/bin/env python3
"""apps.py add|remove <apps.json> <comm folder>: the "Virtual Display" entry in Sunshine's list, every other entry kept."""
import json, os, sys

NAME = "Virtual Display"


def change(doc, what, comm):
    apps = [a for a in doc.get("apps", []) if a.get("name") != NAME]
    if what == "add":
        apps.append({"name": NAME, "image-path": "desktop.png", "cmd": f"sh {comm}/hold.sh",
                     "prep-cmd": [{"do": f"sh {comm}/connect.sh", "undo": f"sh {comm}/release.sh"}],
                     "auto-detach": "false", "wait-all": "true", "exit-timeout": "5"})
    return {**doc, "apps": apps}


def main(what, path, comm):
    doc = {"env": {"PATH": "$(PATH):$(HOME)/.local/bin"}, "apps": [{"name": "Desktop", "image-path": "desktop.png"}]}
    if os.path.exists(path):
        with open(path) as f:
            doc = json.load(f)           # unreadable: stop here, the file stays as it is
    tmp = path + ".streamdisplay"
    with open(tmp, "w") as f:
        json.dump(change(doc, what, comm), f, indent=4)
    os.chmod(tmp, os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o600)
    os.replace(tmp, path)


if __name__ == "__main__":
    main(*sys.argv[1:4])
