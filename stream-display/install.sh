#!/bin/bash
# sudo ./install.sh [install|uninstall] [--old-sunshine] [--dry-run]
#   install: /opt/streamdisplay (owned by root, kept over SteamOS updates), a service, a "Virtual Display" entry in Sunshine;
#   Sunshine's own version is left alone. --old-sunshine puts it on 2026.516 and keeps it there: for a virtual display that streams black.
#   uninstall: all of it away again, Sunshine back to the newest version if it is still on the one --old-sunshine put there.
set -euo pipefail
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); what=install; old=0; dry=0
for a in "$@"; do case $a in install|uninstall) what=$a;; --old-sunshine) old=1;; --keep-sunshine) old=0;; --dry-run) dry=1;; *) echo "unknown: $a" >&2; exit 2;; esac; done
APP=dev.lizardbyte.app.Sunshine; OLD=62e90ef28d2c760d77e85233e1c5754c29f56e430b726947cdd79867915901e2
CFG=/root/.var/app/$APP/config; COMM=$CFG/streamdisplay; APPS=$CFG/sunshine/apps.json; TO=/opt/streamdisplay; UNIT=/etc/systemd/system/streamdisplay.service
run() { if [ $dry = 1 ]; then echo "would run: $*"; else "$@"; fi; }
[ $dry = 1 ] || [ "$(id -u)" = 0 ] || { echo "run it with sudo" >&2; exit 1; }
# a test build is a second copy beside the "stable" one, so name the one that is meant
version() { flatpak info --system --show-commit $APP//stable 2>/dev/null || true; }
if [ $what = install ]; then
  [ $dry = 1 ] || [ -d $CFG/sunshine ] || { echo "Decky Sunshine's settings are not in $CFG: start Sunshine from Decky once first" >&2; exit 1; }
  echo "1/5 backing up Sunshine's settings"
  [ $dry = 1 ] || (umask 077; tar -C "$CFG" -czf "/root/sunshine-backup-$(date +%m%d-%H%M%S).tgz" sunshine)
  echo "2/5 the service's files"
  run install -d -m 755 $TO
  run install -m 644 "$here/streamdisplay.py" "$here/edid.py" "$here/apps.py" "$here/LICENSE" $TO/
  run install -d -m 700 $COMM
  run install -d -m 700 $COMM/bin
  run install -m 755 "$here/connect.sh" "$here/release.sh" "$here/hold.sh" "$here/play.sh" $COMM/
  run install -m 755 "$here/flatpak-spawn" $COMM/bin/
  run install -m 644 "$here/streamdisplay.service" $UNIT
  echo "3/5 starting the service"
  run systemctl daemon-reload; run systemctl enable streamdisplay; run systemctl restart streamdisplay
  echo "4/5 Sunshine's version"
  if [ $old = 1 ] && [ "$(version)" != $OLD ]; then
    run flatpak update --system -y --commit=$OLD $APP//stable; run flatpak make-current --system $APP stable
    flatpak mask --system 2>/dev/null | grep -q $APP || run flatpak mask --system $APP
    run touch $TO/pinned
  fi
  echo "5/5 the \"Virtual Display\" entry; Decky restarts, so Sunshine reads it"
  run python3 "$here/apps.py" add $APPS $COMM
  run systemctl stop plugin_loader; run flatpak kill $APP || true; sleep 2; run systemctl start plugin_loader   # a Decky restart alone leaves Sunshine running
  [ $dry = 1 ] || { sleep 2; systemctl is-active streamdisplay; grep -H '^output_name' $CFG/sunshine/sunshine.conf 2>/dev/null && echo "NOTE: Sunshine is set to one screen (output_name): clear that in its web page"; true; }
  echo "Done. Test it here first: sudo python3 $TO/streamdisplay.py test"
else
  run systemctl disable --now streamdisplay || true
  if [ -e $APPS ]; then run python3 "$here/apps.py" remove $APPS $COMM; fi
  if [ -e $TO/pinned ] && [ "$(version)" = $OLD ]; then run flatpak mask --system --remove $APP || true; run flatpak update --system -y $APP//stable || true; fi
  run rm -f $UNIT; run systemctl daemon-reload
  run rm -rf $TO $COMM
  run systemctl stop plugin_loader; run flatpak kill $APP || true; sleep 2; run systemctl start plugin_loader   # a Decky restart alone leaves Sunshine running
  echo "Removed. Sunshine's other settings and pairings are as they were."
fi
