#!/bin/sh
# Sunshine's "do" command (inside its sandbox): asks the service for a display the size of the client's.
cd "$(dirname "$0")" || exit 1
id="$$-$(date +%s)"
echo "connect $id ${SUNSHINE_CLIENT_WIDTH:-1920} ${SUNSHINE_CLIENT_HEIGHT:-1080} ${SUNSHINE_CLIENT_FPS:-60} ${SUNSHINE_CLIENT_HDR:-false}" > request.tmp && mv request.tmp request || exit 1
i=0; rid=; [ -e reply ] || : > reply
while [ $i -lt 100 ]; do
  # not picked up within 5 s: the service is down
  [ $i -eq 25 ] && [ -e request ] && { rm -f request; echo "stream display service is not running" >&2; exit 1; }
  read -r rid res why 2>/dev/null < reply && [ "$rid" = "$id" ] && { [ "$res" = ok ] && exit 0; echo "$why" >&2; exit 1; }
  sleep 0.2; i=$((i + 1))
done
echo "release $id" > request.tmp && mv request.tmp request
exit 1
