#!/bin/sh
# Run on the Mac: sh backup/check-restore.sh
# Opens the app on a throwaway copy of the newest backup. The backup itself isn't touched.
set -eu
stop() { echo "Stopped: $*" >&2; exit 1; }

repo=$(cd "$(dirname "$0")/.." && pwd)
flask="$repo/sales_env/bin/flask"
[ -x "$flask" ] || stop "sales_env is missing. See Setting up in NEXT_STEPS.md"
newest=
for file in "$HOME"/SalesTrackerBackups/sales_tracker-*.db; do
    [ ! -f "$file" ] || newest=$file # They're listed oldest first
done
[ -n "$newest" ] || stop "there are no backups in $HOME/SalesTrackerBackups"

folder=$(mktemp -d "${TMPDIR:-/tmp}/sales-restore.XXXXXX")
trap 'rm -rf "$folder"' EXIT
trap 'exit 0' INT TERM
cp "$newest" "$folder/restored.db"

echo "Restored $(basename "$newest") into a separate folder."
echo "Open http://127.0.0.1:5008 in a private window. Check the shifts and their maps."
echo "Press Ctrl-C here when you've finished."
cd "$repo"
# Not 5007, where an old development tab could send its saved taps
DATABASE_URL="sqlite:///$folder/restored.db" LOCAL_DEV=1 APP_PASSWORD='' \
    "$flask" --app app run --host 127.0.0.1 --port 5008
