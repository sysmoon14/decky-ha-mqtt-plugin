#!/bin/bash
# Back to the original gamescope (from the next Gaming Mode start) and the original Rubylight.
rm -f ~/.config/systemd/user/gamescope-session.service.d/stream-screen.conf
B=~/.local/lib/rubylight/app/lib/rubylight
was=$(systemctl --user is-active rubylight); systemctl --user stop rubylight
[ -e $B/butterpollo.orig ] && mv -f $B/butterpollo.orig $B/butterpollo
systemctl --user daemon-reload; [ "$was" = active ] && systemctl --user start rubylight
echo "done; switch to Desktop Mode and back (or restart) for the original gamescope"
