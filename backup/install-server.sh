#!/bin/sh
# Run on the server, as your usual user: sh backup/install-server.sh
# Safe to run again.
set -eu
stop() { echo "Stopped: $*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || stop "this one is for the server. On the Mac, use backup/install-mac.sh"
[ "$(id -u)" != 0 ] || stop "run it without sudo. It asks when it needs it"
repo="$HOME/sales_tracker"
[ -f "$repo/backup/backup.py" ] || stop "expected the repo in $repo"
database="$repo/data/sales_tracker.db"
[ -f "$database" ] || stop "there's no database at $database"

echo "1/3 Making a backup now"
/usr/bin/python3 -I "$repo/backup/backup.py" backup "$database" "$HOME/sales_tracker_backups"

echo "2/3 Letting it run without anyone logged in (may ask for your password)"
user=$(id -un)
sudo loginctl enable-linger "$user"

echo "3/3 Scheduling it for 3:00 every night"
units="$HOME/.config/systemd/user"
mkdir -p "$units"
cp "$repo/backup/sales-backup.service" "$repo/backup/sales-backup.timer" "$units/"
systemctl --user daemon-reload
systemctl --user enable --now sales-backup.timer
systemctl --user --no-pager list-timers sales-backup.timer

echo
echo "Server done. For the Mac's installer:"
echo "  login name:  $user"
echo "  server name: $(tailscale ip -4 2>/dev/null || hostname)"
