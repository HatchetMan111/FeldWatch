#!/usr/bin/env bash
#
# fieldwatch.sh - Proxmox VE Installer fuer FieldWatch
#
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/HatchetMan111/FeldWatch/main/install/fieldwatch.sh)"
#
set -Eeuo pipefail

APP="FieldWatch"
APP_ID="fieldwatch"
APP_PORT=8080
PORT_SET=0
RAW_URL="https://raw.githubusercontent.com/HatchetMan111/FeldWatch/main/install/fieldwatch.sh"
REPO_URL="https://github.com/HatchetMan111/FeldWatch"
REPO_REF="main"

CTID=""
CT_HOSTNAME="fieldwatch"
CORES=2
RAM_MB=2048
SWAP_MB=2048
DISK_GB=16
STORAGE=""
TEMPLATE_STORAGE="local"
BRIDGE="vmbr0"
STATE_CODE="ask"
BASEMAP="ask"
ACTION="install"
FORCE=0
ASSUME_YES=0
DEBUG=0
PASSWORD=""
UPDATE_ONLY=0
EXISTING_HOST=""

PVE_ETC_DIR="${PVE_ETC_DIR:-/etc/pve}"
TEST_MODE="${FIELDWATCH_TEST_MODE:-0}"
LOG_FILE="${FIELDWATCH_LOG_FILE:-/var/log/fieldwatch-install.log}"
INNER_TMP=""

msg_info()  { echo -e "\e[34m[INFO]\e[0m  $*"; }
msg_ok()    { echo -e "\e[32m[OK]\e[0m    $*"; }
msg_warn()  { echo -e "\e[33m[WARN]\e[0m  $*"; }
msg_error() { echo -e "\e[31m[ERROR]\e[0m $*" >&2; }
die()       { msg_error "$*"; exit 1; }

on_error() {
  local code=$1 line=$2 cmd=$3
  trap - ERR
  {
    echo
    msg_error "Abbruch (Exit ${code}) in Zeile ${line}: ${cmd}"
    if [[ -n "${CTID:-}" ]] && command -v pct >/dev/null && pct config "$CTID" >/dev/null 2>&1; then
      echo "--- Container-Status ---"
      pct status "$CTID" 2>&1 || true
      echo "--- Container-Install-Log (letzte 60 Zeilen) ---"
      pct exec "$CTID" -- tail -n 60 /var/log/fieldwatch-install.log 2>&1 || true
      echo "--- journalctl -u ${APP_ID} ---"
      pct exec "$CTID" -- journalctl -u "$APP_ID" -n 60 --no-pager 2>&1 || true
      echo "--- Ports im Container ---"
      pct exec "$CTID" -- ss -tlnp 2>&1 | head -20 || true
    fi
    echo "--- Host-Log: ${LOG_FILE} ---"
    tail -n 60 "$LOG_FILE" 2>/dev/null || true
    echo
    echo "Naechster Schritt:"
    echo "  pct enter ${CTID:-<ID>}"
    echo "  bash /root/fieldwatch-inner.sh --debug --port ${APP_PORT}"
    echo "oder Installer erneut mit --debug starten."
  } >&2
  exit "$code"
}
trap 'on_error $? $LINENO "$BASH_COMMAND"' ERR

usage() {
  cat <<EOF
${APP} - Proxmox VE Installer

Usage: bash fieldwatch.sh [OPTIONEN]

  --ctid ID, --id ID   CT-ID (Default: naechste freie)
  --hostname NAME      Container-Hostname (Default: ${CT_HOSTNAME})
  --cores N            vCPUs (Default: ${CORES})
  --ram MB             RAM in MiB (Default: ${RAM_MB})
  --disk GB            Disk in GiB (Default: ${DISK_GB})
  --storage NAME       Storage fuer die Disk (Default: automatisch, Thin-Pool bevorzugt)
  --template-storage N Storage fuer das Template (Default: ${TEMPLATE_STORAGE})
  --bridge NAME        Linux-Bridge (Default: ${BRIDGE})
  --port N             Web-Port (Default: ${APP_PORT})
  --bundesland CODE    BW,BY,BE,BB,HB,HH,HE,MV,NI,NW,RP,SL,SN,ST,SH,TH oder none
  --basemap local|osm  Kartenhintergrund (Default: ${BASEMAP})
  --repo URL           Git-Repo (Default: ${REPO_URL})
  --ref REF            Branch/Tag (Default: ${REPO_REF})
  --password PW        root-Passwort im Container (Default: zufaellig, nur einmal angezeigt)
  --update             bestehende Installation aktualisieren (Daten bleiben erhalten)
  --status             Status, Dienst und Healthcheck der Installation anzeigen
  --uninstall          CT und Daten entfernen (non-interaktiv nur mit --yes)
  --force              bestehende Installation ueberschreiben
  --yes, --non-interactive  nicht-interaktiv, Defaults verwenden
  --debug              bash -x + erweiterte Diagnose
  --version            Installer-URL ausgeben
  -h, --help           Hilfe
EOF
}

# Manche Nutzer rufen den One-Liner ohne trennendes -- auf:
#   bash -c "$(curl ...)" --id 150   -> $0=--id, $1=150
# Danach steht das erste Argument wieder normal in $@.
if [[ "${0:-}" == --* ]]; then
  set -- "$0" "$@"
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --) shift;;
    --ctid|--id) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; CTID="$2"; shift 2;;
    --hostname) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; CT_HOSTNAME="$2"; shift 2;;
    --cores) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; CORES="$2"; shift 2;;
    --ram) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; RAM_MB="$2"; shift 2;;
    --disk) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; DISK_GB="$2"; shift 2;;
    --storage) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; STORAGE="$2"; shift 2;;
    --template-storage) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; TEMPLATE_STORAGE="$2"; shift 2;;
    --bridge) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; BRIDGE="$2"; shift 2;;
    --port) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; APP_PORT="$2"; PORT_SET=1; shift 2;;
    --bundesland) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; STATE_CODE="$2"; shift 2;;
    --basemap) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; BASEMAP="$2"; shift 2;;
    --repo) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; REPO_URL="$2"; shift 2;;
    --ref) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; REPO_REF="$2"; shift 2;;
    --password) [[ $# -ge 2 ]] || die "Option $1 braucht einen Wert"; PASSWORD="$2"; shift 2;;
    --update) ACTION="update"; shift;;
    --status) ACTION="status"; shift;;
    --uninstall) ACTION="uninstall"; shift;;
    --force) FORCE=1; shift;;
    --yes|--non-interactive) ASSUME_YES=1; shift;;
    --debug) DEBUG=1; shift;;
    --version) echo "${APP} Installer: ${RAW_URL}"; exit 0;;
    -h|--help) usage; exit 0;;
    *) die "Unbekannte Option: $1";;
  esac
done

check_int() {
  local name="$1" value="$2" min="$3" max="$4"
  [[ "$value" =~ ^[0-9]+$ ]] || die "${name} muss eine positive Zahl sein: ${value}"
  (( value >= min && value <= max )) || die "${name} liegt ausserhalb von ${min}..${max}: ${value}"
}

if [[ -n "$CTID" ]]; then check_int "--ctid" "$CTID" 100 999999; fi
check_int "--cores" "$CORES" 1 64
check_int "--ram" "$RAM_MB" 256 65536
check_int "--disk" "$DISK_GB" 2 512
check_int "--port" "$APP_PORT" 1 65535
case "$BASEMAP" in ask|local|osm) ;; *) die "--basemap muss local oder osm sein: ${BASEMAP}";; esac
case "$STATE_CODE" in
  ask|none|BW|BY|BE|BB|HB|HH|HE|MV|NI|NW|RP|SL|SN|ST|SH|TH) ;;
  *) die "Unbekanntes Bundesland: ${STATE_CODE}";;
esac

if [[ "$TEST_MODE" != "1" ]]; then
  [[ "$(id -u)" == "0" ]] || die "Bitte als root auf dem Proxmox-Host ausfuehren."
fi
command -v pct >/dev/null || die "pct nicht gefunden - kein Proxmox-VE-Host?"
if [[ "$ACTION" == "install" ]]; then
  command -v pveam >/dev/null || die "pveam nicht gefunden"
  command -v pvesh >/dev/null || die "pvesh nicht gefunden"
fi
[[ -d "$PVE_ETC_DIR" ]] || die "${PVE_ETC_DIR} fehlt - kein Proxmox-VE-Host?"

# fd 3 bleibt die urspruengliche Ausgabe (Terminal/SSH). Darueber wird das
# einmalige root-Passwort ausgegeben, ohne dass es im Install-Log landet.
exec 3>&1
if [[ "$DEBUG" == "1" ]]; then
  export PS4='+ $(date +%H:%M:%S) ${BASH_SOURCE##*/}:${LINENO}: '
  exec > >(tee -a "$LOG_FILE") 2>&1
  set -x
else
  exec > >(tee -a "$LOG_FILE") 2>&1
fi

msg_info "${APP} Installer"

find_ct_by_hostname() {
  local id host
  while read -r id _; do
    [[ "$id" =~ ^[0-9]+$ ]] || continue
    host="$(pct config "$id" 2>/dev/null | awk -F': ' '/^hostname:/{print $2; exit}')"
    if [[ "$host" == "$CT_HOSTNAME" ]]; then
      echo "$id"
      return 0
    fi
  done < <(pct list 2>/dev/null || true)
  return 1
}

if [[ "$ACTION" == "update" || "$ACTION" == "status" || "$ACTION" == "uninstall" ]] && [[ -z "$CTID" ]]; then
  CTID="$(find_ct_by_hostname || true)"
  [[ -n "$CTID" ]] || die "Kein ${APP}-Container (${CT_HOSTNAME}) gefunden. Mit --ctid ID angeben."
fi

if [[ -z "$CTID" ]]; then
  CTID="$(pvesh get /cluster/nextid 2>/dev/null | tr -d '"' | tr -d '[:space:]')"
  [[ "$CTID" =~ ^[0-9]+$ ]] || die "Konnte keine freie CT-ID ermitteln"
  id_free=0
  for _ in $(seq 1 200); do
    if ! pct config "$CTID" >/dev/null 2>&1 \
      && ! { command -v qm >/dev/null && qm config "$CTID" >/dev/null 2>&1; }; then
      id_free=1
      break
    fi
    CTID=$((CTID + 1))
  done
  [[ "$id_free" == "1" ]] || die "Keine freie CT-ID gefunden"
fi
msg_ok "CT-ID: ${CTID}"

if [[ "$ACTION" == "install" ]] && command -v qm >/dev/null && qm config "$CTID" >/dev/null 2>&1; then
  die "ID ${CTID} ist bereits von einer VM belegt. Andere --ctid waehlen."
fi

if pct config "$CTID" >/dev/null 2>&1; then
  EXISTING_HOST="$(pct config "$CTID" | awk -F': ' '/^hostname:/{print $2; exit}')"
  if [[ "$EXISTING_HOST" == "$CT_HOSTNAME" ]]; then
    UPDATE_ONLY=1
    if [[ "$ACTION" == "install" ]]; then
      msg_warn "CT ${CTID} (${CT_HOSTNAME}) existiert - Update-Modus"
    fi
  elif [[ "$ACTION" == "install" && "$FORCE" == "1" ]]; then
    msg_warn "CT ${CTID} (${EXISTING_HOST}) wird auf Wunsch (--force) entfernt und neu erstellt"
    pct stop "$CTID" 2>/dev/null || true
    pct destroy "$CTID" --purge
    UPDATE_ONLY=0
    EXISTING_HOST=""
  else
    die "CT ${CTID} existiert bereits mit Hostname '${EXISTING_HOST}'. Andere ID waehlen oder --force."
  fi
fi

if [[ "$ACTION" == "update" && "$UPDATE_ONLY" != "1" ]]; then
  die "CT ${CTID} ist keine ${APP}-Installation (Hostname: ${EXISTING_HOST:-unbekannt})."
fi
if [[ "$ACTION" == "status" || "$ACTION" == "uninstall" ]]; then
  [[ "$UPDATE_ONLY" == "1" ]] || die "CT ${CTID} ist keine ${APP}-Installation (Hostname: ${EXISTING_HOST:-unbekannt})."
fi

if [[ "$UPDATE_ONLY" == "1" && "$PORT_SET" != "1" ]]; then
  EXISTING_PORT="$(pct exec "$CTID" -- sed -n 's/^FIELDWATCH_PORT=//p' /etc/fieldwatch/config.env 2>/dev/null || true)"
  EXISTING_PORT="${EXISTING_PORT//[[:space:]]/}"
  if [[ "$EXISTING_PORT" =~ ^[0-9]+$ ]] && (( EXISTING_PORT >= 1 && EXISTING_PORT <= 65535 )); then
    APP_PORT="$EXISTING_PORT"
  fi
fi

if [[ "$ACTION" == "status" ]]; then
  state="$(pct status "$CTID" 2>/dev/null | awk '{print $2}' || true)"
  cfg="$(pct config "$CTID" 2>/dev/null || true)"
  svc="$(pct exec "$CTID" -- systemctl is-active "$APP_ID" 2>/dev/null || true)"
  ip="$(pct exec "$CTID" -- hostname -I 2>/dev/null | awk '{print $1}' || true)"
  health="$(pct exec "$CTID" -- curl -fsS "http://127.0.0.1:${APP_PORT}/healthz" 2>/dev/null || true)"
  echo
  echo "  ${APP}-Status"
  echo "  CT-ID:       ${CTID}"
  printf '%s\n' "$cfg" | awk -F': ' '/^(hostname|onboot|unprivileged|rootfs|features|net0):/{printf "  %-12s %s\n", $1":", $2}'
  echo "  Status:      ${state:-unbekannt}"
  echo "  Dienst:      ${svc:-nicht erreichbar}"
  echo "  IP:          ${ip:-unbekannt}"
  echo "  Health:      ${health:-keine Antwort}"
  echo
  if [[ "$state" == "running" && "$svc" == "active" && "$health" == *'"status":"ok"'* ]]; then
    exit 0
  fi
  msg_error "Installation ist nicht vollstaendig gesund (Status/Dienst/Health pruefen)."
  exit 1
fi

if [[ "$ACTION" == "uninstall" ]]; then
  if [[ "$ASSUME_YES" != "1" ]]; then
    [[ -t 0 ]] || die "Uninstall non-interaktiv braucht --yes."
    read -r -p "CT ${CTID} (${CT_HOSTNAME}) inklusive aller FieldWatch-Daten wirklich loeschen? [j/N] " answer
    [[ "$answer" =~ ^[jJ]$ ]] || die "Abgebrochen."
  fi
  pct stop "$CTID" >/dev/null 2>&1 || true
  pct destroy "$CTID" --purge
  msg_ok "CT ${CTID} (${CT_HOSTNAME}) und FieldWatch-Daten entfernt."
  exit 0
fi

if [[ "$UPDATE_ONLY" != "1" ]]; then
  msg_info "Internet pruefen"
  curl -fsS --max-time 10 -o /dev/null "https://earth-search.aws.element84.com/v1" \
    || msg_warn "Earth Search nicht erreichbar - Analyse wird spaeter scheitern"
  curl -fsS --max-time 10 -o /dev/null "https://api.open-meteo.com/v1/forecast?latitude=51&longitude=7&daily=et0_fao_evapotranspiration&forecast_days=1" \
    || msg_warn "Open-Meteo nicht erreichbar"
  msg_ok "Netzwerkpruefung abgeschlossen"
fi

ask_state() {
  local options=(
    "none" "Kein Bundesland / nur eigene Polygone"
    "BW"   "Baden-Wuerttemberg"
    "BY"   "Bayern"
    "BE"   "Berlin"
    "BB"   "Brandenburg"
    "HB"   "Bremen"
    "HH"   "Hamburg"
    "HE"   "Hessen"
    "MV"   "Mecklenburg-Vorpommern"
    "NI"   "Niedersachsen"
    "NW"   "Nordrhein-Westfalen"
    "RP"   "Rheinland-Pfalz"
    "SL"   "Saarland"
    "SN"   "Sachsen"
    "ST"   "Sachsen-Anhalt"
    "SH"   "Schleswig-Holstein"
    "TH"   "Thueringen"
  )
  whiptail --title "Bundesland" --menu "Region fuer Feldblock-Aufloesung:" 26 78 18 "${options[@]}" 3>&1 1>&2 2>&3
}

if [[ "$UPDATE_ONLY" == "1" ]]; then
  if [[ "$STATE_CODE" == "ask" ]]; then
    EXISTING_STATE="$(pct exec "$CTID" -- sed -n 's/^FIELDWATCH_STATE=//p' /etc/fieldwatch/config.env 2>/dev/null || true)"
    EXISTING_STATE="${EXISTING_STATE//[[:space:]]/}"
    [[ -n "$EXISTING_STATE" ]] && STATE_CODE="$EXISTING_STATE"
  fi
  if [[ "$BASEMAP" == "ask" ]]; then
    EXISTING_BASEMAP="$(pct exec "$CTID" -- sed -n 's/^FIELDWATCH_BASEMAP=//p' /etc/fieldwatch/config.env 2>/dev/null || true)"
    EXISTING_BASEMAP="${EXISTING_BASEMAP//[[:space:]]/}"
    [[ -n "$EXISTING_BASEMAP" ]] && BASEMAP="$EXISTING_BASEMAP"
  fi
fi

if [[ "$ASSUME_YES" != "1" && -t 0 ]]; then
  if [[ "$STATE_CODE" == "ask" ]]; then
    STATE_CODE="$(ask_state)" || die "Bundesland-Auswahl abgebrochen"
  fi
  if [[ "$UPDATE_ONLY" != "1" ]] && ! whiptail --title "Ressourcen" --yesno "CT ${CTID}: ${CORES} vCPU, ${RAM_MB} MB RAM, ${DISK_GB} GB Disk, Port ${APP_PORT}.\n\nFortfahren?" 12 70; then
    die "Vom Benutzer abgebrochen"
  fi
fi
if [[ "$STATE_CODE" == "ask" ]]; then STATE_CODE="none"; fi
if [[ "$BASEMAP" == "ask" ]]; then BASEMAP="local"; fi
case "$STATE_CODE" in
  none|BW|BY|BE|BB|HB|HH|HE|MV|NI|NW|RP|SL|SN|ST|SH|TH) ;;
  *) die "Ungueltiges Bundesland: ${STATE_CODE}";;
esac
[[ "$BASEMAP" == "local" || "$BASEMAP" == "osm" ]] || die "Ungueltige Basemap: ${BASEMAP}"
msg_ok "Bundesland: ${STATE_CODE}"
msg_ok "Basemap: ${BASEMAP}"

wait_running() {
  local id="$1" state
  for _ in $(seq 1 45); do
    state="$(pct status "$id" 2>/dev/null | awk '{print $2}' || true)"
    [[ "$state" == "running" ]] && return 0
    sleep 1
  done
  return 1
}

choose_storage() {
  local rows parsed name need_kib
  need_kib=$(( DISK_GB * 1024 * 1024 ))
  rows="$(pvesm status --content rootdir 2>/dev/null || true)"
  [[ -n "$rows" ]] || die "Kein Storage mit content rootdir gefunden"
  # Header-basiertes Parsing (PVE 9: "Available (KiB)" etc., Einheit im Header).
  parsed="$(printf '%s\n' "$rows" | awk -v need="$need_kib" '
    function to_kib(v, unit) {
      if (unit ~ /MiB/) return v * 1024
      if (unit ~ /GiB/) return v * 1024 * 1024
      if (unit ~ /TiB/) return v * 1024 * 1024 * 1024
      if (unit ~ /[Bb]ytes/) return v / 1024
      return v
    }
    NR == 1 {
      unit = "(KiB)"
      n = 0
      for (i = 1; i <= NF; i++) {
        if ($i ~ /^\(/) { unit = $i; continue }
        if ($i == "%") continue
        n++
        idx[$i] = n
      }
      next
    }
    {
      name = $idx["Name"]; type = $idx["Type"]; status = $idx["Status"]
      if (status != "active") next
      avail = to_kib($idx["Available"] + 0, unit)
      total = to_kib($idx["Total"] + 0, unit)
      thin = (type == "lvmthin" || type == "zfspool" || type == "btrfs")
      rest = avail - need
      if (thin) {
        if (rest >= 5 * 1024 * 1024 && rest >= total * 0.25)
          printf "THIN\t%s\t%.0f\t%.0f\n", name, avail, total
      } else if (rest >= 5 * 1024 * 1024) {
        printf "DIR\t%s\t%.0f\t%.0f\n", name, avail, total
      }
    }
  ')"
  name="$(printf '%s\n' "$parsed" | awk -F'\t' '$1=="THIN"' | LC_ALL=C sort -t$'\t' -k3,3nr | awk -F'\t' 'NR==1{print $2}')"
  if [[ -z "$name" ]]; then
    name="$(printf '%s\n' "$parsed" | awk -F'\t' '$1=="DIR"' | LC_ALL=C sort -t$'\t' -k3,3nr | awk -F'\t' 'NR==1{print $2}')"
  fi
  [[ -n "$name" ]] || die "Kein rootdir-Storage mit genug Platz fuer ${DISK_GB} GB inkl. Reserve (mind. 5 GB, Thin-Pool 25 %). Kleineres --disk waehlen oder --storage angeben."
  STORAGE="$name"
}

if [[ "$UPDATE_ONLY" == "1" ]]; then
  if [[ "$(pct status "$CTID" | awk '{print $2}')" != "running" ]]; then
    msg_info "Container starten"
    pct start "$CTID"
    wait_running "$CTID" || die "Container ${CTID} startet nicht"
  fi
  pct set "$CTID" --onboot 1 >/dev/null 2>&1 || true
else
  msg_info "Template suchen"
  pveam update >/dev/null 2>&1 || true
  ARCH="$(dpkg --print-architecture 2>/dev/null || echo amd64)"
  TEMPLATE="$(pveam available --section system 2>/dev/null | awk -v a="$ARCH" '$2 ~ /^debian-12-standard/ && $2 ~ ("_" a "[.]") {print $2; exit}')"
  [[ -n "$TEMPLATE" ]] || die "Kein debian-12-standard Template fuer ${ARCH} verfuegbar"
  TEMPLATE_LIST="$(pveam list "$TEMPLATE_STORAGE" 2>/dev/null || true)"
  if [[ "$TEMPLATE_LIST" != *"$TEMPLATE"* ]]; then
    msg_info "Template herunterladen: ${TEMPLATE}"
    pveam download "$TEMPLATE_STORAGE" "$TEMPLATE"
    TEMPLATE_LIST="$(pveam list "$TEMPLATE_STORAGE" 2>/dev/null || true)"
  fi
  TEMPLATE_PATH="$(printf '%s\n' "$TEMPLATE_LIST" | awk -v t="$TEMPLATE" 'index($0,t){print $1; exit}')"
  if [[ -z "$TEMPLATE_PATH" ]]; then
    TEMPLATE_PATH="${TEMPLATE_STORAGE}:vztmpl/${TEMPLATE}"
  fi
  msg_ok "Template: ${TEMPLATE_PATH}"

  if [[ -z "$STORAGE" ]]; then
    choose_storage
  fi
  [[ -n "$STORAGE" ]] || die "Kein Storage mit content rootdir gefunden"
  msg_ok "Storage: ${STORAGE}"

  [[ -n "$PASSWORD" ]] || PASSWORD="$(openssl rand -base64 18 | tr -d '/+=')"

  msg_info "Container ${CTID} erstellen"
  pct create "$CTID" "$TEMPLATE_PATH" \
    --hostname "$CT_HOSTNAME" \
    --cores "$CORES" \
    --memory "$RAM_MB" \
    --swap "$SWAP_MB" \
    --rootfs "${STORAGE}:${DISK_GB}" \
    --net0 "name=eth0,bridge=${BRIDGE},ip=dhcp" \
    --unprivileged 1 \
    --features nesting=1,keyctl=1 \
    --onboot 1 \
    --ostype debian \
    --description "FieldWatch - lokale Feld- und Bewaesserungsanalyse"
  pct start "$CTID"
  wait_running "$CTID" || die "Container ${CTID} startet nicht"
  # Root-Passwort ueber stdin setzen statt als Argument in pct create (ps-Schutz).
  if [[ "$DEBUG" == "1" ]]; then set +x; fi
  printf 'root:%s\n' "$PASSWORD" | pct exec "$CTID" -- chpasswd
  if [[ "$DEBUG" == "1" ]]; then set -x; fi
  pct set "$CTID" --onboot 1 >/dev/null
  msg_ok "Container erstellt und gestartet"
fi

ONBOOT="$(pct config "$CTID" | awk -F': ' '/^onboot:/{print $2; exit}')"
[[ "$ONBOOT" == "1" ]] || die "onboot ist nicht 1 (ist: ${ONBOOT:-leer})"

msg_info "Auf Netzwerk im Container warten"
ready=0
for _ in $(seq 1 120); do
  if pct exec "$CTID" -- getent hosts deb.debian.org >/dev/null 2>&1; then ready=1; break; fi
  sleep 1
done
[[ "$ready" == "1" ]] || die "Container hat nach 120s kein DNS/Netz"

msg_info "Inner-Installer uebertragen"
LOCAL_INNER="$(dirname -- "${BASH_SOURCE[0]:-}")/fieldwatch-inner.sh"
if [[ -f "$LOCAL_INNER" ]]; then
  INNER_TMP="$LOCAL_INNER"
else
  INNER_TMP="$(mktemp)"
  RAW_BASE="${REPO_URL/github.com/raw.githubusercontent.com}"
  curl -fsSL "${RAW_BASE}/${REPO_REF}/install/fieldwatch-inner.sh" -o "$INNER_TMP" \
    || die "Inner-Installer konnte nicht geladen werden"
fi
pct push "$CTID" "$INNER_TMP" /root/fieldwatch-inner.sh --perms 700
if [[ "$INNER_TMP" != "$LOCAL_INNER" ]]; then rm -f "$INNER_TMP"; fi

msg_info "Installation im Container (kann einige Minuten dauern)"
EXTRA=()
if [[ "$DEBUG" == "1" ]]; then EXTRA+=(--debug); fi
pct exec "$CTID" -- bash /root/fieldwatch-inner.sh \
  --port "$APP_PORT" --state "$STATE_CODE" --basemap "$BASEMAP" \
  --repo "$REPO_URL" --ref "$REPO_REF" ${EXTRA[@]+"${EXTRA[@]}"}

msg_info "Verifikation vom Host"
ok=0
for _ in $(seq 1 45); do
  if pct exec "$CTID" -- curl -fsS "http://127.0.0.1:${APP_PORT}/healthz" >/dev/null 2>&1; then ok=1; break; fi
  sleep 2
done
[[ "$ok" == "1" ]] || die "Healthcheck im Container fehlgeschlagen"
pct exec "$CTID" -- systemctl is-active --quiet "$APP_ID" || die "Dienst nicht aktiv"
pct exec "$CTID" -- curl -fsS -o /dev/null "http://127.0.0.1:${APP_PORT}/" \
  || die "Web-UI / antwortet nicht"
msg_ok "Dienst aktiv, /healthz und / antworten"

CT_IP="$(pct exec "$CTID" -- hostname -I 2>/dev/null | awk '{print $1}' || true)"
[[ -n "$CT_IP" ]] || CT_IP="<IP ermitteln mit: pct exec ${CTID} -- hostname -I>"

cat <<EOF

  ${APP} ist installiert.

  Web-UI:      http://${CT_IP}:${APP_PORT}
  CT-ID:       ${CTID}
  Hostname:    ${CT_HOSTNAME}
  Bundesland:  ${STATE_CODE}
  Storage:     ${STORAGE:-bestehend}
  Update:      bash -c "\$(curl -fsSL ${RAW_URL})" -- --update
  Status:      bash -c "\$(curl -fsSL ${RAW_URL})" -- --status
  Uninstall:   bash -c "\$(curl -fsSL ${RAW_URL})" -- --uninstall --yes
  Shell:       pct enter ${CTID}
  Logs:        pct exec ${CTID} -- journalctl -u ${APP_ID} -f

EOF

if [[ "$UPDATE_ONLY" == "0" && -n "$PASSWORD" ]]; then
  if [[ "$DEBUG" == "1" ]]; then set +x; fi
  printf '  root-PW:     %s\n  (nur einmal hier angezeigt, nicht im Install-Log gespeichert)\n\n' "$PASSWORD" >&3
  if [[ "$DEBUG" == "1" ]]; then set -x; fi
fi
