#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

fail=0
ok()   { echo "ok   $*"; }
bad()  { echo "FAIL $*"; fail=1; }

check_file() {
  [[ -f "$1" ]] && ok "$1" || bad "$1 fehlt"
}

for f in install/fieldwatch.sh install/fieldwatch-inner.sh systemd/fieldwatch.service \
         tests/installer-harness.sh tests/ui-check.py \
         README.md LICENSE THIRD_PARTY_NOTICES.md NOTICE \
         docs/preview.png docs/preview-mobile.png \
         app/requirements.txt app/pyproject.toml data/states.json \
         app/web/public/manifest.webmanifest app/web/public/sw.js \
         app/web/public/favicon.svg app/web/public/favicon.ico \
         app/web/public/icons/icon-192.png app/web/public/icons/icon-512.png \
         app/web/public/icons/icon-maskable-512.png \
         app/web/public/icons/apple-touch-icon-180.png \
         app/web/dist/index.html app/web/dist/manifest.webmanifest app/web/dist/sw.js \
         app/web/dist/icons/icon-192.png app/web/dist/icons/icon-512.png \
         app/web/dist/icons/icon-maskable-512.png \
         app/web/dist/icons/apple-touch-icon-180.png; do
  check_file "$f"
done

for f in install/fieldwatch.sh install/fieldwatch-inner.sh; do
  [[ -f "$f" ]] || continue
  bash -n "$f" && ok "bash -n $f" || bad "bash -n $f"
  grep -qE '^set -[Ee]*euo pipefail' "$f" && ok "strict mode $f" || bad "set -Eeuo pipefail fehlt in $f"
  grep -q 'trap .*ERR' "$f" && ok "ERR-Trap $f" || bad "ERR-Trap fehlt in $f"
done

grep -q '^User=fieldwatch' systemd/fieldwatch.service && ok "unit User" || bad "unit User"
grep -q '@APP_DIR@' systemd/fieldwatch.service && ok "unit Platzhalter APP_DIR" || bad "unit Platzhalter APP_DIR"
grep -q 'Restart=always' systemd/fieldwatch.service && ok "unit Restart" || bad "unit Restart"

grep -q 'raw.githubusercontent.com/HatchetMan111/FeldWatch/main/install/fieldwatch.sh' README.md \
  && ok "README Einzeiler" || bad "README Einzeiler passt nicht"

if command -v python3 >/dev/null; then
  python3 -m compileall -q app/src >/dev/null && ok "python compileall" || bad "python compileall"
fi

if [[ -f data/states.json ]]; then
  count=$(python3 -c "import json;print(len(json.load(open('data/states.json'))['states']))")
  [[ "$count" == "16" ]] && ok "16 Bundeslaender" || bad "Bundeslaender: $count statt 16"
fi

if command -v python3 >/dev/null; then
  python3 - <<'PY' && ok "PWA-Manifest, Icons und Pflichtbausteine" || bad "PWA-Manifest/Icons/Pflichtbausteine"
import json
from pathlib import Path
root = Path("app/web/public")
manifest = json.loads((root / "manifest.webmanifest").read_text())
assert manifest["display"] == "standalone"
assert manifest["start_url"] == "/" and manifest["scope"] == "/"
assert manifest["name"] and manifest["short_name"]
assert manifest["theme_color"] and manifest["background_color"]
icons = {(i["sizes"], i["purpose"]) for i in manifest["icons"]}
assert ("192x192", "any") in icons
assert ("512x512", "any") in icons
assert ("512x512", "maskable") in icons
def size(path):
    data = Path(path).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path} ist kein PNG"
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
assert size(root / "icons/icon-192.png") == (192, 192)
assert size(root / "icons/icon-512.png") == (512, 512)
assert size(root / "icons/icon-maskable-512.png") == (512, 512)
assert size(root / "icons/apple-touch-icon-180.png") == (180, 180)
index = Path("app/web/index.html").read_text()
for needle in ("manifest.webmanifest", "viewport-fit=cover", "apple-touch-icon", "apple-mobile-web-app-capable", "theme-color"):
    assert needle in index, f"{needle} fehlt in index.html"
assert "http://" not in index and "https://" not in index, "index.html enthaelt externe URLs"
sw = (root / "sw.js").read_text()
assert "/api/" in sw and 'request.method !== "GET"' in sw
assert "cache.put" in sw and "skipWaiting" in sw
assert (root / "favicon.svg").is_file() and (root / "favicon.ico").is_file()
assert Path("LICENSE").is_file() and Path("THIRD_PARTY_NOTICES.md").is_file()
assert Path("docs/preview.png").is_file() and Path("docs/preview-mobile.png").is_file()
PY
fi

if grep -q 'export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"' install/fieldwatch-inner.sh \
  && grep -q 'DPkg::Lock::Timeout=60' install/fieldwatch-inner.sh \
  && grep -q 'dpkg -s' install/fieldwatch-inner.sh \
  && grep -q 'upsert_conf' install/fieldwatch-inner.sh; then
  ok "Inner-Script PATH/apt-Retry/Paket-Checks/Config-Merge"
else
  bad "Inner-Script Haertung fehlt"
fi

if command -v shellcheck >/dev/null; then
  shellcheck -S warning install/*.sh tests/*.sh && ok "shellcheck" || bad "shellcheck"
fi

if [[ "$fail" == "1" ]]; then
  echo "static-checks: FEHLGESCHLAGEN"
  exit 1
fi
echo "static-checks: OK"
