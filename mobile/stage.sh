#!/usr/bin/env bash
# Assemble a flat project folder for pyside6-android-deploy:  main.py + the library modules + ops.py
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/android_stage}"
rm -rf "$OUT"; mkdir -p "$OUT"
for f in "$ROOT"/*.py; do
  case "$(basename "$f")" in selftest*|bulk_pck2swf.py|avmdis.py|fontpreview.py|textcheck.py|pckaudit.py) continue;; esac
  cp "$f" "$OUT/"
done
cp "$ROOT/gui/ops.py" "$OUT/"
cp "$ROOT/mobile/main.py" "$ROOT/mobile/androidio.py" "$OUT/"
[ -d "$ROOT/assets" ] && cp -r "$ROOT/assets" "$OUT/assets"
echo "staged in $OUT:"; ls "$OUT"
