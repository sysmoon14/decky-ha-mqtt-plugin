#!/bin/sh
# The entry's command: runs until the session is quit, or the service says the client is gone (file "stop").
cd "$(dirname "$0")" || exit 1
trap 'exit 0' TERM INT
while [ ! -e stop ]; do sleep 1; done
exit 0
