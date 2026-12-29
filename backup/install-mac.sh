#!/bin/sh
# Run on the Mac, after install-server.sh: sh backup/install-mac.sh
# Safe to run again, and needed again after backup.py changes.
set -eu
stop() { echo "Stopped: $*" >&2; exit 1; }

[ "$(uname -s)" = Darwin ] || stop "this one is for the Mac. On the server, use backup/install-server.sh"
[ "$(id -u)" != 0 ] || stop "run it without sudo"
/usr/bin/python3 -c 'import sqlite3' || stop "Python is missing. Run xcode-select --install, then this again"
here=$(cd "$(dirname "$0")" && pwd)

printf "Server login name: "
read -r login
printf "Server name or Tailscale address: "
read -r name
case "$login" in "" | -* | *[!A-Za-z0-9._-]*) stop "that login name doesn't look right" ;; esac
case "$name" in "" | -* | *[!A-Za-z0-9._-]*) stop "that server name doesn't look right" ;; esac
server="$login@$name"

# A copy, because launchd can't read some folders and the repo can be on any branch
app="$HOME/Library/Application Support/SalesTracker"
copies="$HOME/SalesTrackerBackups"
agents="$HOME/Library/LaunchAgents"
mkdir -p "$app" "$agents" "$HOME/Library/Logs" "$HOME/.ssh"
chmod 700 "$HOME/.ssh"
cp "$here/backup.py" "$app/backup.py"

echo "1/3 Setting up a key that can only read backups"
key="$HOME/.ssh/sales_backup"
[ -f "$key" ] || ssh-keygen -q -t ed25519 -N "" -C sales-tracker-backup -f "$key"
if ! ssh -F /dev/null -i "$key" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=15 \
    "$server" list >/dev/null 2>&1; then
    echo "    Log in to the server as usual, once, to allow it"
    allowed='restrict,command="python3 -I sales_tracker/backup/backup.py serve sales_tracker_backups"'
    printf '\n%s %s\n' "$allowed" "$(cat "$key.pub")" |
        ssh "$server" 'umask 077; mkdir -p .ssh; cat >> .ssh/authorized_keys'
fi

echo "2/3 Fetching the backups now"
/usr/bin/python3 -I "$app/backup.py" pull "$server" "$copies"

echo "3/3 Scheduling it for every hour the Mac is awake"
label=com.sales-tracker.backup
plist="$agents/$label.plist"
sed "s/\"SERVER\"/\"$server\"/" "$here/$label.plist" > "$plist"
domain="gui/$(id -u)"
if launchctl bootout "$domain/$label" 2>/dev/null; then
    sleep 2 # It finishes unloading after it returns
fi
launchctl bootstrap "$domain" "$plist"

echo
echo "Mac done. Copies are in $copies"
echo "Now check one: sh backup/check-restore.sh"
