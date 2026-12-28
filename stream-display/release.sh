#!/bin/sh
# Sunshine's "undo" command: the session was quit.
cd "$(dirname "$0")" || exit 1
echo "release $$" > request.tmp && mv request.tmp request
exit 0
