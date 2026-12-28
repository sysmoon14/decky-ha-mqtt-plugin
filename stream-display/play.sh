#!/bin/bash
# A game's command: play.sh <game id>. The Decky plugin starts the game in Steam and holds the line until it is over.
# Quitting the stream stops this script, which asks for the game to be closed. A line that just drops closes nothing:
# whoever is playing keeps their game when Sunshine or Decky restarts. File "stop" (the client is gone without quitting)
# leaves the game running too, for the TV or for the next stream.
cd "$(dirname "$0")" || exit 1
id=$1; at=${PLUGIN_AT:-http://127.0.0.1:47995}; tries=0; line=
ask=(curl -sf -X POST -H 'X-Harbour: 1' -o /dev/null)
hang_up() { [ -n "$line" ] && kill "$line" 2>/dev/null; }
trap '"${ask[@]}" -m 3 "$at/close/$id"; hang_up; exit 0' TERM INT
while :; do
  "${ask[@]}" -N "$at/play/$id" & line=$!
  while kill -0 $line 2>/dev/null; do
    if [ -e stop ]; then hang_up; exit 0; fi
    sleep 0.5
  done
  wait $line; r=$?; line=
  case $r in
    0) exit 0;;                                             # the game is over
    22) echo "the plugin could not start game $id" >&2; exit 1;;
  esac
  # nobody there yet (the PC has only just woken), or the plugin is restarting: the game itself carries on
  tries=$((tries + 1)); [ $tries -lt 60 ] || { echo "the plugin is not answering" >&2; exit 1; }
  sleep 0.5
done
