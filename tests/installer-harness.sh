#!/usr/bin/env bash
#
# Mock-Harness fuer install/fieldwatch.sh (kein echter Proxmox-Host noetig).
# Faked pct/pvesm/pveam/pvesh/qm/curl/dpkg in einem Temp-PATH und prueft
# Argumente, Storage-/Template-Wahl, Update/Status/Uninstall und Fehlerkette.
#
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$(mktemp -d)"
MOCK_BIN="${WORK}/bin"
MOCK_STATE="${WORK}/state"
export MOCK_STATE
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$MOCK_BIN" "$WORK/pve"

PASS=0
FAIL=0
ok()  { PASS=$((PASS + 1)); echo "ok   $*"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL $*"; }
check_contains() {
  local label="$1" needle="$2" haystack="$3"
  if [[ "$haystack" == *"$needle"* ]]; then ok "$label"; else bad "$label (fehlt: $needle)"; fi
}
check_not_contains() {
  local label="$1" needle="$2" haystack="$3"
  if [[ "$haystack" != *"$needle"* ]]; then ok "$label"; else bad "$label (darf nicht vorkommen: $needle)"; fi
}
check_eq() {
  local label="$1" expected="$2" actual="$3"
  if [[ "$expected" == "$actual" ]]; then ok "$label"; else bad "$label (erwartet '$expected', ist '$actual')"; fi
}

# ---------- Mocks ----------
cat > "${MOCK_BIN}/pct" <<'MOCK'
#!/usr/bin/env bash
set -u
STATE="${MOCK_STATE:?}"
cmd="${1:-}"; shift || true
case "$cmd" in
  list)
    echo "VMID       Status     Lock         Name"
    for f in "$STATE"/cts/*.conf; do
      [[ -e "$f" ]] || continue
      id="$(basename "$f" .conf)"
      name="$(awk -F': ' '/^hostname:/{print $2; exit}' "$f")"
      status="$(awk -F': ' '/^status:/{print $2; exit}' "$f")"
      echo "$id $status $name"
    done
    ;;
  config)
    f="$STATE/cts/$1.conf"
    [[ -f "$f" ]] || exit 2
    cat "$f"
    ;;
  status)
    f="$STATE/cts/$1.conf"
    [[ -f "$f" ]] || exit 2
    echo "status: $(awk -F': ' '/^status:/{print $2; exit}' "$f")"
    ;;
  create)
    id="$1"; shift
    echo "$*" > "$STATE/create.args"
    echo "$*" >> "$STATE/create.log"
    if [[ "${MOCK_FAIL_CREATE:-0}" == "1" ]]; then
      echo "mock pct create failure" >&2
      exit 1
    fi
    hostname=""; onboot="1"; features=""; rootfs=""
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --hostname) hostname="$2"; shift 2;;
        --onboot) onboot="$2"; shift 2;;
        --features) features="$2"; shift 2;;
        --rootfs) rootfs="$2"; shift 2;;
        --password) touch "$STATE/password-in-args"; shift 2;;
        *) shift;;
      esac
    done
    cat > "$STATE/cts/$id.conf" <<EOF
hostname: $hostname
onboot: $onboot
unprivileged: 1
rootfs: $rootfs
features: $features
status: stopped
EOF
    ;;
  start)
    f="$STATE/cts/$1.conf"
    [[ -f "$f" ]] || exit 2
    sed -i 's/^status: .*/status: running/' "$f"
    ;;
  stop)
    f="$STATE/cts/$1.conf"
    [[ -f "$f" ]] || exit 0
    sed -i 's/^status: .*/status: stopped/' "$f"
    ;;
  destroy)
    id="$1"; shift
    echo "$id $*" >> "$STATE/destroy.log"
    rm -f "$STATE/cts/$id.conf" "$STATE/cts/$id.env"
    ;;
  set)
    id="$1"; shift
    f="$STATE/cts/$id.conf"
    [[ -f "$f" ]] || exit 2
    if [[ "${1:-}" == "--onboot" ]]; then
      sed -i "s/^onboot: .*/onboot: $2/" "$f"
    fi
    ;;
  push) exit 0 ;;
  exec)
    id="$1"; shift
    [[ "${1:-}" == "--" ]] && shift
    envf="$STATE/cts/$id.env"
    case "${1:-}" in
      chpasswd) cat >/dev/null; echo x >> "$STATE/chpasswd.log" ;;
      sed)
        for key in STATE PORT BASEMAP; do
          if [[ "$*" == *"FIELDWATCH_${key}="* ]]; then
            if [[ -f "$envf" ]]; then
              awk -F= -v k="FIELDWATCH_${key}" '$1==k{sub(/^[^=]*=/,""); print; exit}' "$envf"
            fi
            exit 0
          fi
        done
        exit 0
        ;;
      getent) exit 0 ;;
      curl)
        if [[ "$*" == *healthz* ]]; then
          echo '{"status":"ok","version":"0.5.0"}'
        fi
        exit 0
        ;;
      systemctl)
        if [[ "$*" == *is-active* ]]; then
          if [[ "$*" == *--quiet* ]]; then exit 0; else echo active; fi
        fi
        exit 0
        ;;
      hostname) echo "10.0.0.${id} " ;;
      bash)
        echo "$*" >> "$STATE/inner.log"
        sleep=0; port=8080; state=none; basemap=local; custom=""
        if [[ -f "$envf" ]]; then
          custom="$(awk -F= '$1=="FIELDWATCH_CUSTOM"{print $0}' "$envf")"
        fi
        shift
        while [[ $# -gt 0 ]]; do
          case "$1" in
            --port) port="$2"; shift 2;;
            --state) state="$2"; shift 2;;
            --basemap) basemap="$2"; shift 2;;
            --debug) shift;;
            --repo|--ref) shift 2;;
            *) shift;;
          esac
        done
        {
          printf 'FIELDWATCH_STATE=%s\nFIELDWATCH_PORT=%s\nFIELDWATCH_BASEMAP=%s\n' "$state" "$port" "$basemap"
          if [[ -n "$custom" ]]; then printf '%s\n' "$custom"; fi
        } > "$envf"
        ;;
      *) exit 0 ;;
    esac
    ;;
  *) exit 0 ;;
esac
MOCK

cat > "${MOCK_BIN}/qm" <<'MOCK'
#!/usr/bin/env bash
set -u
STATE="${MOCK_STATE:?}"
case "${1:-}" in
  config)
    f="$STATE/vms/${2:-}.conf"
    [[ -f "$f" ]] || exit 2
    cat "$f"
    ;;
  *) exit 0 ;;
esac
MOCK

cat > "${MOCK_BIN}/pvesm" <<'MOCK'
#!/usr/bin/env bash
set -u
STATE="${MOCK_STATE:?}"
if [[ "${1:-}" == "status" ]]; then
  cat "$STATE/pvesm.txt"
  exit 0
fi
exit 0
MOCK

cat > "${MOCK_BIN}/pveam" <<'MOCK'
#!/usr/bin/env bash
set -u
STATE="${MOCK_STATE:?}"
case "${1:-}" in
  available) cat "$STATE/pveam-available.txt" ;;
  list)
    if [[ -f "$STATE/template-downloaded" ]]; then
      echo "local:vztmpl/debian-12-standard_12.12-1_amd64.tar.zst"
    fi
    ;;
  update) exit 0 ;;
  download)
    touch "$STATE/template-downloaded"
    echo "$*" >> "$STATE/pveam.log"
    ;;
  *) exit 0 ;;
esac
MOCK

cat > "${MOCK_BIN}/pvesh" <<'MOCK'
#!/usr/bin/env bash
set -u
STATE="${MOCK_STATE:?}"
if [[ "${1:-}" == "get" ]]; then
  cat "$STATE/nextid"
  exit 0
fi
exit 0
MOCK

cat > "${MOCK_BIN}/dpkg" <<'MOCK'
#!/usr/bin/env bash
if [[ "${1:-}" == "--print-architecture" ]]; then
  echo amd64
  exit 0
fi
exec /usr/bin/dpkg "$@"
MOCK

cat > "${MOCK_BIN}/curl" <<'MOCK'
#!/usr/bin/env bash
exit 0
MOCK

chmod +x "${MOCK_BIN}"/*

reset_state() {
  rm -rf "$MOCK_STATE"
  mkdir -p "$MOCK_STATE/cts" "$MOCK_STATE/vms"
  echo "100" > "$MOCK_STATE/nextid"
  cat > "$MOCK_STATE/pvesm.txt" <<'TXT'
Name Type Status Total (KiB) Used (KiB) Available (KiB) %
local-lvm lvmthin active 104857600 52428800 52428800 50.00%
local dir active 73400320 36700160 36700160 50.00%
TXT
  cat > "$MOCK_STATE/pveam-available.txt" <<'TXT'
system debian-12-standard_12.12-1_arm64.tar.zst
system debian-12-standard_12.12-1_amd64.tar.zst
TXT
}

add_ct() {
  local id="$1" hostname="$2" status="${3:-running}" onboot="${4:-1}"
  cat > "$MOCK_STATE/cts/${id}.conf" <<EOF
hostname: $hostname
onboot: $onboot
unprivileged: 1
rootfs: local:16
features: nesting=1,keyctl=1
status: $status
EOF
}

add_ct_env() {
  local id="$1" state="$2" port="$3" basemap="$4"
  cat > "$MOCK_STATE/cts/${id}.env" <<EOF
FIELDWATCH_STATE=${state}
FIELDWATCH_PORT=${port}
FIELDWATCH_BASEMAP=${basemap}
FIELDWATCH_SCHEDULER=1
FIELDWATCH_CUSTOM=keep
EOF
}

run_fw() {
  : > "$WORK/out.txt"; : > "$WORK/log.txt"
  set +e
  env FIELDWATCH_TEST_MODE=1 PVE_ETC_DIR="$WORK/pve" \
    FIELDWATCH_LOG_FILE="$WORK/log.txt" MOCK_STATE="$MOCK_STATE" \
    PATH="${MOCK_BIN}:${PATH}" \
    bash "$ROOT/install/fieldwatch.sh" "$@" > "$WORK/out.txt" 2>&1 < /dev/null
  RC=$?
  set -e
  OUT="$(cat "$WORK/out.txt")"
  LOG="$(cat "$WORK/log.txt" 2>/dev/null || true)"
  if [[ "${HARNESS_DEBUG:-0}" == "1" ]]; then
    echo "--- OUT ---"; printf '%s\n' "$OUT"
    echo "--- LOG ---"; printf '%s\n' "$LOG"
  fi
}

# ---------- Tests ----------
reset_state
run_fw --help
check_eq "--help Exit 0" "0" "$RC"
check_contains "--help zeigt --update" "--update" "$OUT"
check_contains "--help zeigt --status" "--status" "$OUT"
check_contains "--help zeigt --uninstall" "--uninstall" "$OUT"
check_contains "--help zeigt --id" "--id" "$OUT"

run_fw --version
check_eq "--version Exit 0" "0" "$RC"
check_contains "--version nennt RAW_URL" "raw.githubusercontent.com/HatchetMan111/FeldWatch/main/install/fieldwatch.sh" "$OUT"

# Frischer Install: Thin-Pool mit Reserve wird bevorzugt, Template-Archfilter, Passwort-Hygiene.
reset_state
run_fw --ctid 150 --bundesland NW --non-interactive --password "TestRootPass123!"
check_eq "Fresh-Install Exit 0" "0" "$RC"
check_contains "Fresh-Install Web-UI" "Web-UI:      http://10.0.0.150:8080" "$OUT"
check_contains "Fresh-Install Summary Update-URL" "Update:      bash -c" "$OUT"
check_contains "Fresh-Install Summary nutzt RAW_URL" "raw.githubusercontent.com/HatchetMan111/FeldWatch/main/install/fieldwatch.sh" "$OUT"
check_contains "Fresh-Install root-PW wird angezeigt" "TestRootPass123!" "$OUT"
check_not_contains "root-PW landet nicht im Install-Log" "TestRootPass123!" "$LOG"
check_not_contains "pct create ohne --password" "--password" "$(cat "$MOCK_STATE/create.args" 2>/dev/null || true)"
check_eq "chpasswd wurde aufgerufen" "x" "$(cat "$MOCK_STATE/chpasswd.log" 2>/dev/null || true)"
check_contains "Storage: Thin-Pool bevorzugt" "rootfs: local-lvm:16" "$(cat "$MOCK_STATE/cts/150.conf")"
check_contains "Features nesting/keyctl" "features: nesting=1,keyctl=1" "$(cat "$MOCK_STATE/cts/150.conf")"
check_contains "onboot 1 nach Verify" "onboot: 1" "$(cat "$MOCK_STATE/cts/150.conf")"
check_contains "Hostname gesetzt" "hostname: fieldwatch" "$(cat "$MOCK_STATE/cts/150.conf")"
check_contains "Template amd64 gewaehlt" "amd64" "$LOG"
check_not_contains "kein arm64-Template" "arm64" "$(cat "$MOCK_STATE/pveam.log" 2>/dev/null || true)"
check_eq "kein --password in create.args" "0" "$(grep -c -- '--password' "$MOCK_STATE/create.args" 2>/dev/null || true)"

# Thin-Pool ohne 25-%-Reserve -> dir-Fallback.
reset_state
cat > "$MOCK_STATE/pvesm.txt" <<'TXT'
Name Type Status Total (KiB) Used (KiB) Available (KiB) %
local-lvm lvmthin active 104857600 83886080 20971520 80.00%
local dir active 73400320 36700160 36700160 50.00%
TXT
run_fw --ctid 151 --bundesland none --yes
check_eq "Disk-Fallback Exit 0" "0" "$RC"
check_contains "Thin-Pool ohne Reserve -> dir-Storage" "rootfs: local:16" "$(cat "$MOCK_STATE/cts/151.conf")"

# Zu wenig Platz -> Abbruch vor pct create.
reset_state
cat > "$MOCK_STATE/pvesm.txt" <<'TXT'
Name Type Status Total (KiB) Used (KiB) Available (KiB) %
local-lvm lvmthin active 104857600 94371840 12582912 90.00%
local dir active 73400320 62914560 10485760 85.00%
TXT
run_fw --ctid 152 --bundesland none --yes
if [[ "$RC" != "0" ]]; then ok "Zu wenig Storage bricht ab"; else bad "Zu wenig Storage bricht ab"; fi
check_contains "Storage-Abbruch nennt Reserve" "Reserve" "$OUT"
if [[ ! -f "$MOCK_STATE/cts/152.conf" ]]; then ok "kein CT beiStorage-Abbruch"; else bad "kein CT bei Storage-Abbruch"; fi

# VM-Kollision mit --ctid.
reset_state
touch "$MOCK_STATE/vms/200.conf"
run_fw --ctid 200 --yes --bundesland none
if [[ "$RC" != "0" ]]; then ok "VM-ID-Kollision bricht ab"; else bad "VM-ID-Kollision bricht ab"; fi
check_contains "VM-Kollision nennt VM" "VM" "$OUT"
if [[ ! -f "$MOCK_STATE/cts/200.conf" ]]; then ok "kein CT bei VM-Kollision"; else bad "kein CT bei VM-Kollision"; fi

# Fremder CT braucht --force.
reset_state
add_ct 101 other
run_fw --ctid 101 --yes --bundesland none
if [[ "$RC" != "0" ]]; then ok "Fremd-CT bricht ab"; else bad "Fremd-CT bricht ab"; fi
check_contains "Fremd-CT nennt Hostname" "other" "$OUT"

# $0-Fallback und fuehrendes --.
reset_state
: > "$WORK/out.txt"; : > "$WORK/log.txt"
set +e
env FIELDWATCH_TEST_MODE=1 PVE_ETC_DIR="$WORK/pve" FIELDWATCH_LOG_FILE="$WORK/log.txt" \
  MOCK_STATE="$MOCK_STATE" PATH="${MOCK_BIN}:${PATH}" \
  bash -c "$(cat "$ROOT/install/fieldwatch.sh")" --ctid 160 --non-interactive --bundesland BY \
  > "$WORK/out.txt" 2>&1 < /dev/null
RC=$?
set -e
OUT="$(cat "$WORK/out.txt")"
check_eq "\$0-Fallback (--ctid ohne --) Exit 0" "0" "$RC"
check_eq "\$0-Fallback legt CT 160 an" "hostname: fieldwatch" "$(awk '/^hostname:/{print}' "$MOCK_STATE/cts/160.conf" 2>/dev/null || true)"

reset_state
: > "$WORK/out.txt"; : > "$WORK/log.txt"
set +e
env FIELDWATCH_TEST_MODE=1 PVE_ETC_DIR="$WORK/pve" FIELDWATCH_LOG_FILE="$WORK/log.txt" \
  MOCK_STATE="$MOCK_STATE" PATH="${MOCK_BIN}:${PATH}" \
  bash -c "$(cat "$ROOT/install/fieldwatch.sh")" -- --ctid 161 --yes --bundesland none \
  > "$WORK/out.txt" 2>&1 < /dev/null
RC=$?
set -e
OUT="$(cat "$WORK/out.txt")"
check_eq "Fuehrendes -- Exit 0" "0" "$RC"
check_eq "Fuehrendes -- legt CT 161 an" "1" "$(grep -c '^hostname: fieldwatch' "$MOCK_STATE/cts/161.conf" 2>/dev/null || true)"

# Update: findet CT per Hostname, erhaelt Port/State/Basemap, kein pct create.
reset_state
add_ct 120 fieldwatch running 0
add_ct_env 120 BY 8099 osm
run_fw --update --non-interactive
check_eq "Update Exit 0" "0" "$RC"
check_contains "Update findet CT 120" "CT-ID: 120" "$OUT"
check_not_contains "Update ruft kein pct create" "Container erstellt" "$OUT"
check_contains "Update erhaelt Port 8099" "--port 8099" "$(cat "$MOCK_STATE/inner.log" 2>/dev/null || true)"
check_contains "Update erhaelt State BY" "--state BY" "$(cat "$MOCK_STATE/inner.log" 2>/dev/null || true)"
check_contains "Update erhaelt Basemap osm" "--basemap osm" "$(cat "$MOCK_STATE/inner.log" 2>/dev/null || true)"
check_contains "Update setzt onboot 1" "onboot: 1" "$(cat "$MOCK_STATE/cts/120.conf")"
check_contains "Update Summary nutzt --update" "-- --update" "$OUT"

# Update-Modus auch ueber explizites --ctid bei bestehendem CT.
run_fw --ctid 120 --non-interactive
check_eq "Install auf bestehendem CT = Update Exit 0" "0" "$RC"
check_contains "Update-Modus erkannt" "Update-Modus" "$OUT"

# Status gesund / ungesund.
run_fw --status
check_eq "Status gesund Exit 0" "0" "$RC"
check_contains "Status zeigt running" "Status:      running" "$OUT"
check_contains "Status zeigt Dienst active" "Dienst:      active" "$OUT"
check_contains "Status zeigt Health ok" '"status":"ok"' "$OUT"
check_contains "Status zeigt Update-Hinweis nicht noetig" "CT-ID:       120" "$OUT"

sed -i 's/^status: .*/status: stopped/' "$MOCK_STATE/cts/120.conf"
run_fw --status
if [[ "$RC" != "0" ]]; then ok "Status ungesund Exit != 0"; else bad "Status ungesund Exit != 0"; fi
check_contains "Status meldet ungesund" "nicht vollstaendig gesund" "$OUT"
sed -i 's/^status: .*/status: running/' "$MOCK_STATE/cts/120.conf"

# Uninstall: non-interaktiv nur mit --yes.
run_fw --uninstall
if [[ "$RC" != "0" ]]; then ok "Uninstall ohne --yes bricht ab"; else bad "Uninstall ohne --yes bricht ab"; fi
check_contains "Uninstall verlangt --yes" "braucht --yes" "$OUT"
if [[ -f "$MOCK_STATE/cts/120.conf" ]]; then ok "CT bleibt ohne --yes erhalten"; else bad "CT bleibt ohne --yes erhalten"; fi
run_fw --uninstall --yes
check_eq "Uninstall mit --yes Exit 0" "0" "$RC"
if [[ ! -f "$MOCK_STATE/cts/120.conf" ]]; then ok "CT nach Uninstall entfernt"; else bad "CT nach Uninstall entfernt"; fi
check_contains "Uninstall ruft pct destroy --purge" "120 --purge" "$(cat "$MOCK_STATE/destroy.log" 2>/dev/null || true)"

# Fehlerkette/ERR-Trap.
reset_state
: > "$WORK/out.txt"; : > "$WORK/log.txt"
set +e
env FIELDWATCH_TEST_MODE=1 PVE_ETC_DIR="$WORK/pve" FIELDWATCH_LOG_FILE="$WORK/log.txt" \
  MOCK_STATE="$MOCK_STATE" PATH="${MOCK_BIN}:${PATH}" MOCK_FAIL_CREATE=1 \
  bash "$ROOT/install/fieldwatch.sh" --ctid 170 --yes --bundesland none \
  > "$WORK/out.txt" 2>&1 < /dev/null
RC=$?
set -e
OUT="$(cat "$WORK/out.txt")"
if [[ "$RC" != "0" ]]; then ok "ERR-Trap Exit != 0"; else bad "ERR-Trap Exit != 0"; fi
check_contains "ERR-Trap nennt Abbruch" "Abbruch (Exit" "$OUT"
check_contains "ERR-Trap zeigt Host-Log" "Host-Log" "$OUT"

# Unbekannte Option / fehlender Wert.
run_fw --gibtsnicht
if [[ "$RC" != "0" ]]; then ok "Unbekannte Option Exit != 0"; else bad "Unbekannte Option Exit != 0"; fi
run_fw --ctid
if [[ "$RC" != "0" ]]; then ok "Fehlender Optionswert Exit != 0"; else bad "Fehlender Optionswert Exit != 0"; fi
check_contains "Fehlender Optionswert nennt Option" "braucht einen Wert" "$OUT"

# Inner-Script: Syntax und Argumentvalidierung (ohne Systemaenderungen).
if bash -n "$ROOT/install/fieldwatch-inner.sh"; then ok "Inner-Script bash -n"; else bad "Inner-Script bash -n"; fi
: > "$WORK/inner-out.txt"
set +e
env FIELDWATCH_LOG_FILE="$WORK/inner.log" PATH="${MOCK_BIN}:${PATH}" \
  bash "$ROOT/install/fieldwatch-inner.sh" --gibtsnicht > "$WORK/inner-out.txt" 2>&1 < /dev/null
INNER_RC=$?
set -e
if [[ "$INNER_RC" != "0" ]]; then ok "Inner-Script unbekannte Option Exit != 0"; else bad "Inner-Script unbekannte Option Exit != 0"; fi
if [[ "$(cat "$WORK/inner-out.txt")" == *"Unbekannte Option"* ]]; then ok "Inner-Script meldet unbekannte Option"; else bad "Inner-Script meldet unbekannte Option"; fi

echo
echo "installer-harness: ${PASS} bestanden, ${FAIL} fehlgeschlagen"
[[ "$FAIL" == "0" ]]
