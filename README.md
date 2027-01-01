# FieldWatch auf Proxmox VE

FieldWatch beobachtet Felder per Sentinel-2: NDVI-Wachstumsanimation der
letzten 24 Monate, 7-Tage-Wasserbedarf mit Regenbilanz, Wetter- und
Spritzfenster-Karte sowie Grünland-Monitoring mit Aufwuchs, Schnitten und
Erntetagebuch. Ein Einzeiler installiert die App als Debian-12-LXC mit
reboot-festem `systemd`-Dienst; die Web-UI ist für das LAN gedacht.

![Vorschaubild der Web-UI von FieldWatch](docs/preview.png)

<details>
<summary>Mobile Ansicht (390 px)</summary>

![Mobile Ansicht von FieldWatch](docs/preview-mobile.png)

</details>

Die Vorschaubilder zeigen einen lokalen Produktions-Build mit fiktiven
Demo-Feldern („Wiesenstück Nord“, „Acker am Bach“); es sind keine echten
Betriebs- oder Personendaten enthalten.

## Schnellstart

Auf dem **Proxmox-Host** als root:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/HatchetMan111/FeldWatch/main/install/fieldwatch.sh)"
```

Das Script prüft den Host, wählt die nächste freie CT-ID und einen passenden
`rootdir`-Storage (Thin-Pool nur mit Reserve, sonst `dir`-Storage), lädt das
Debian-12-Template passend zur Architektur, legt den unprivilegierten LXC an,
installiert FieldWatch samt Python-Umgebung und `systemd`-Dienst, setzt die
LAN-Firewall und verifiziert `/healthz` sowie die Startseite. Dauer: 5–10
Minuten.

Nicht-interaktiv, z. B. für wiederholbare Installationen:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/HatchetMan111/FeldWatch/main/install/fieldwatch.sh)" \
  -- --id 150 --bundesland NW --non-interactive
```

Am Ende erscheinen Web-UI-URL, CT-ID, Update-/Status-/Uninstall-Befehle und bei
einer Neuinstallation das einmalig generierte root-Passwort des Containers
(nicht im Installations-Log). Optionen hinter dem schließenden
Anführungszeichen mit `--` übergeben; `--id`/`--ctid` und ein fehlendes `--`
werden ebenfalls erkannt.

## Was FieldWatch kann

Pro Feld zeigt die App eine Wachstumsanimation aus echten Sentinel-2-Aufnahmen
der letzten 24 Monate und den Wasserbedarf der nächsten 7 Tage (NDVI → Cover →
Kcb × FAO-56 ETo). Der NDVI-Verlauf wird mit früheren Jahreszeiten verglichen
und meldet automatisch Auffälligkeiten (Einbrüche, Schwächung gegenüber
Vorjahren).

Für **Grünland** (Wiese/Weide) kommt ein Grünland-Monitoring nach dem Vorbild
von [SatGrass](https://satgrass.at) dazu: Aufwuchs mit Trockenmasse-Ertrag und
Rohprotein im Jahresverlauf, Schnittauswertung mit Vorjahresvergleich,
automatische Mahd-Erkennung, editierbares Erntetagebuch und eine
Schnittfenster-Einschätzung.

Zur Wasserbilanz (Regen minus Bedarf) liefert die Karte „Wetter & Feldarbeit“
eine 7-Tage-Übersicht mit Tmin/Tmax (inkl. Frostwarnung), maximalem Wind,
Regenrisiko, Bodentemperatur (0–7 cm, Aussaat-Hinweis) und einer
Spritzfenster-Einschätzung (Wind < 20 km/h, Regenrisiko ≤ 30 %). Alle Werte
stammen aus derselben Open-Meteo-Abfrage wie ETo.

Im Kopf schaltet man zwischen **Karte** und **Übersicht** um. Die
Felder-Übersicht zeigt alle Felder als Karten mit letzter Aufnahme (inkl.
NDVI), Bewachsung, Wasserbedarf, Bilanz und Veraltet-Hinweis sowie pro Feld
„Analyse erneut“ und „Auf Karte öffnen“. Was NDVI bedeutet, erklärt die
NDVI-Verlauf-Karte aufklappbar.

## Was wird installiert?

| Komponente | Detail |
|---|---|
| Container | Debian 12, LXC, unprivileged, `onboot=1`, `nesting=1,keyctl=1` |
| Ressourcen | 2 vCPU, 2048 MB RAM, 2048 MB Swap, 16 GB Disk |
| Dienst | `fieldwatch.service`, `Restart=always`, `After=network-online.target` |
| Stack | Python 3.11, FastAPI, rasterio, SQLite, React-Build (statisch) |
| Daten | `/var/lib/fieldwatch` (SQLite, COG-Cache, Feldblöcke) |
| Web-UI | `http://<CT-IP>:8080`, PWA-Manifest/Icons/Service Worker |
| Konfiguration | `/etc/fieldwatch/config.env` (600, `root:root`) |

## Voraussetzungen

- Proxmox VE 8.x/9.x, root-SSH auf dem Host
- Internetzugang des Containers (Sentinel-2, Open-Meteo, Paketquellen)
- Mindestens die angeforderte Disk-Größe plus Reserve (5 GB; bei Thin-Pools
  zusätzlich 25 % des Storage-Volumens) auf einem aktiven `rootdir`-Storage

## Optionen

```text
--ctid ID, --id ID   CT-ID (Default: nächste freie; prüft pct und qm)
--hostname NAME      Container-Hostname (Default: fieldwatch)
--cores N            vCPUs (Default: 2)
--ram MB             RAM in MiB (Default: 2048)
--disk GB            Disk in GiB (Default: 16)
--storage NAME       Storage für die Disk (Default: automatisch, Thin-Pool bevorzugt)
--template-storage N Storage für das Template (Default: local)
--bridge NAME        Linux-Bridge (Default: vmbr0)
--port N             Web-Port (Default: 8080)
--bundesland CODE    BW,BY,BE,BB,HB,HH,HE,MV,NI,NW,RP,SL,SN,ST,SH,TH,none
--basemap local|osm  Kartenhintergrund (Default: local)
--repo URL           Git-Repo (Default: https://github.com/HatchetMan111/FeldWatch)
--ref REF            Branch/Tag (Default: main)
--password PW        root-Passwort im Container (Default: zufällig, nur einmal)
--update             bestehende Installation aktualisieren (Daten bleiben erhalten)
--status             Status, Dienst und Healthcheck anzeigen
--uninstall          CT und Daten entfernen (non-interaktiv nur mit --yes)
--force              bestehende Installation überschreiben
--yes, --non-interactive  nicht-interaktiv, Defaults verwenden
--debug              bash -x + erweiterte Diagnose
--version            Installer-URL ausgeben
```

Beispiel:

```bash
bash install/fieldwatch.sh --bundesland NW --ram 4096 --disk 32 --port 8080 --yes
```

## Nach der Installation

1. `http://<CT-IP>:8080` öffnen.
2. Auf die Karte tippen (Feldblock, falls importiert) oder ein Polygon zeichnen.
3. Feld speichern, Analyse starten, Zeitachse abspielen.

Die Karte startet im Luftbild-Modus (Esri World Imagery); oben rechts lässt
sich zwischen Luftbild, Karte (OSM) und Nacht umschalten. Beim Auswählen eines
Felds zoomt die Karte automatisch auf die Fläche. Felder lassen sich in der
Seitenleiste über die Stift- und Papierkorb-Schaltflächen umbenennen oder
löschen.

### Auffälligkeiten

Die UI prüft jede neue Aufnahme gegen zwei Regeln und markiert sie im
NDVI-Verlauf rot bzw. in der Karte „Auffälligkeiten“:

- **Einbruch:** NDVI fällt um ≥ 0,15 gegenüber der vorherigen Aufnahme
  (max. 14 Tage Abstand), z. B. Hagel, Mahd oder Überflutung.
- **Schwächer als Vorjahre:** NDVI liegt ≥ 0,15 unter dem Mittelwert des
  gleichen Zeitraums (± 21 Tage) aus früheren Jahren (mind. 2 Vergleiche).

Meldungen sind eine Orientierung, bitte vor Ort prüfen.

### Grünland-Monitoring

Beim Speichern eines Feldes (oder oben in der Feldkarte) lässt sich die
Nutzung auf **Grünland** umstellen. FieldWatch berechnet dann zusätzlich:

- **Kennzahlen:** aktueller Trockenmasse-Ertrag (t/ha), TM-Jahresertrag,
  Rohproteingehalt (%) und Schnitthäufigkeit.
- **Aufwuchs:** Tagesverlauf von TM-Ertrag und Rohprotein seit Saisonbeginn
  bzw. letztem Schnitt, inklusive 7-Tage-Fortschreibung, Saisonbeginn und
  Schnittmarkierungen.
- **Schnitte:** je Schnitt geschätzter TM-Ertrag und Rohprotein, Ø-Werte,
  geerntete Menge, Jahresertrag und Vergleich zum Vorjahr.
- **Erntetagebuch:** automatisch erkannte Schnitte (NDVI-Abfall) prüfen,
  Datum bestätigen oder korrigieren, Schnitte manuell ergänzen oder löschen.
  Änderungen werden sofort neu berechnet.
- **Schnittfenster:** Einordnung als „Noch jung“, „Schnittfenster offen“,
  „Überständig“ oder „Wintersaison“ aus dem geschätzten Rohprotein
  (Band 16–20 %).

Methode (transparente Heuristik, ausdrücklich **kein** trainiertes
Ertragsmodell wie bei SatGrass):

```text
TM  = 6,5 * clip((NDVI - 0,15) / 0,65, 0, 1,25)^1,15   [t/ha]
GDD = Summe max(0, Tagesmitteltemperatur - 5 °C) seit Schnitt/Saisonbeginn
RP  = clip(26 - 0,015 * GDD, 10, 24)                     [%]
Schnitt = NDVI-Abfall >= 0,12 (Abstand <= 14 Tage) bzw. 0,16 (<= 21 Tage)
```

Die Wetterhistorie (Tages-Tmin/Tmax) kommt aus dem Open-Meteo-Archiv, die
Prognose aus dem Forecast derselben Quelle. Für Grünland werden bis zu 84
Szenen der letzten 24 Monate geladen (dichtere Zeitreihe für die
Mahd-Erkennung). Düngung, Bestandszusammensetzung, Weide und
Teilflächen-Mahd verschieben die Werte; bitte als Orientierung behandeln.
SatGrass dient nur als Ideengeber für Kennzahlen und Aufbau; es werden keine
Inhalte, Daten oder Code übernommen.

### Feldblöcke

Für Länder mit `status: pending` in `data/states.json` gibt es noch keinen
Import. Bis dahin gilt der Zeichnen-Modus. Ein Feldblock-Datensatz kann
manuell importiert werden:

```bash
pct exec <CTID> -- /opt/fieldwatch/venv/bin/python -c \
  "from pathlib import Path; from fieldwatch.parcels import import_file; \
   print(import_file(Path('/root/felder.gpkg'), 'NW', Path('/var/lib/fieldwatch/parcels')))"
```

Danach den Dienst neu starten:
`pct exec <CTID> -- systemctl restart fieldwatch`.

### Update, Status, Deinstallation

```bash
# Update über denselben veröffentlichten One-Liner (Daten bleiben erhalten)
bash -c "$(curl -fsSL https://raw.githubusercontent.com/HatchetMan111/FeldWatch/main/install/fieldwatch.sh)" -- --update

# Status inkl. Dienst und /healthz
bash -c "$(curl -fsSL https://raw.githubusercontent.com/HatchetMan111/FeldWatch/main/install/fieldwatch.sh)" -- --status

# Entfernen (non-interaktiv nur mit --yes; löscht Container und Daten)
bash -c "$(curl -fsSL https://raw.githubusercontent.com/HatchetMan111/FeldWatch/main/install/fieldwatch.sh)" -- --uninstall --yes
```

`--update` findet den bestehenden Container über den Hostnamen `fieldwatch`
oder `--id <CTID>`, behält Bundesland, Basemap, Port und zusätzliche Variablen
in `/etc/fieldwatch/config.env` und lässt `/var/lib/fieldwatch` unangetastet.
Ein Installationsaufruf mit `--id <bestehende CT-ID>` schaltet automatisch in
den Update-Modus.

## Produktiv nutzen – Schritt für Schritt

1. **Vorbereiten & sichern:** Vor der Installation Snapshot oder `vzdump` der
   bestehenden CTs/VMs anlegen, freien Platz prüfen (`pvesm status`), CT-ID und
   Port (Default 8080) festlegen.
2. **Installieren:** One-Liner auf dem Proxmox-Host als root ausführen;
   Bundesland, Ressourcen und ggf. `--password` wählen. URL, CT-ID und das
   einmalig angezeigte root-Passwort notieren.
3. **Erster Zugang:** Web-UI öffnen; FieldWatch hat keinen Login und gehört nur
   ins LAN/VPN. Ein Testfeld anlegen, Analyse starten und Ergebnis prüfen.
4. **Netzwerk & Absicherung:** Port 8080 nur im LAN erreichbar lassen (der
   Installer setzt ufw-Regeln für RFC1918). Keine Portfreigabe ins Internet.
   Für HTTPS/PWA-Installation einen Reverse-Proxy mit gültigem Zertifikat oder
   ein VPN vor den Container setzen.
5. **App konfigurieren:** Bundesland (Feldblöcke), Basemap (`local`/`osm`) und
   Port stehen in `/etc/fieldwatch/config.env`; nach Änderungen
   `systemctl restart fieldwatch` im Container. Zeitzone wird bei der
   Installation auf `Europe/Berlin` gesetzt.
6. **Backup einrichten & testen:** Regelmäßig `vzdump <CTID> --storage <ziel>`
   sichern; Daten liegen in `/var/lib/fieldwatch` (SQLite, Cache, Feldblöcke),
   Konfiguration in `/etc/fieldwatch/config.env`. Einmal eine Wiederherstellung
   in einem Test-CT proben. Backups getrennt aufbewahren (3-2-1-Regel).
7. **Updates:** Vor jedem Update Backup anlegen, dann `--update` ausführen;
   danach `--status` und die Web-UI prüfen. Der Service wird neu gestartet,
   Nutzdaten bleiben erhalten.
8. **Betrieb & Monitoring:** `--status` prüfen, Logs mit
   `pct exec <CTID> -- journalctl -u fieldwatch -f` verfolgen,
   `pct status <CTID>` und Disk-Auslastung beobachten. Nach Host-Updates einmal
   `pct reboot <CTID>` testen (`onboot=1` ist gesetzt).
9. **Sicherheit:** Starke Passwörter verwenden, root-Zugang zum Host und
   Container schützen, regelmäßig Updates einspielen, keine unnötigen Dienste
   im Container installieren, Backups zugriffsgeschützt lagern.
10. **Deinstallation & Datenlöschung:** `--uninstall --yes` entfernt Container
    und Daten unwiderruflich; eigene Backups und Exporte separat löschen.
11. **Rechtliches & Grenzen:** Abschnitt [Rechtliches](#rechtliches) und
    [Grenzen](#grenzen) lesen. Öffentliche oder gewerbliche Bereitstellung
    liegt in der Verantwortung des Betreibers (Impressum,
    Datenschutzerklärung, ggf. AVV).

## PWA, Offline und HTTPS

Die Web-UI bringt Manifest, Icons (192, 512, maskable 512, Apple-Touch 180,
Favicon) und einen Service Worker mit. Der Service Worker cacht die App-Shell
und die gebauten JS/CSS-Bundles, nie `/api/*`-Antworten oder nicht-GET-Requests.
Ein Neustart mit neuer Version räumt alte Caches auf.

FieldWatch ist eine **Online-only-App**: Sentinel-2, Open-Meteo, Photon und
Kartenkacheln kommen aus dem Internet, und die Analyse läuft auf dem Server.
Offline wird die App-Shell mit einem klaren Offline-Banner angezeigt; Analyse,
Speichern und Aktualisieren sind deaktiviert, bis wieder eine Verbindung
besteht. Es werden keine erfundenen Werte angezeigt.

- **LAN-HTTP (`http://<CT-IP>:8080`):** Manifest, Icons und
  „Zum Home-Bildschirm hinzufügen“ auf iOS funktionieren, aber Browser erlauben
  Service Worker und Install-Prompt nur in einem Secure Context. Offline-Cache
  und echte PWA-Installation sind über reines HTTP nicht verfügbar.
- **HTTPS oder `localhost`:** Volle PWA-Installierbarkeit und Offline-Shell.
  Test über SSH-Tunnel:
  `ssh -N -L 8080:<CT-IP>:8080 root@10.120.1.11` und dann
  `http://localhost:8080` öffnen. Für den Handy-Zugriff einen
  HTTPS-Reverse-Proxy (z. B. Caddy/nginx mit interner CA oder gültigem
  Zertifikat) oder Tailscale vorschalten.

## Rechtliches

- **Lizenz:** MIT, siehe [LICENSE](LICENSE). Der Installer orientiert sich am
  Aufbau der Proxmox Community Scripts (MIT).
- **Drittkomponenten:** Backend- und Frontend-Bibliotheken inklusive Lizenzen
  stehen in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md); Datenquellen und
  fachliche Grundlagen in [NOTICE](NOTICE).
- **Datenschutz:** FieldWatch speichert Feldgeometrien, Beobachtungen,
  Wetterdaten, Schnitte und Einstellungen lokal in `/var/lib/fieldwatch`.
  Es gibt keine Telemetrie, kein Analytics und keine externen CDNs/Schriften;
  alle UI-Assets werden lokal ausgeliefert. Für Ortssuche, Kartenkacheln,
  Sentinel-2 und Wetter werden Anfragen an Photon, Esri/OpenStreetMap, AWS
  Earth Search und Open-Meteo gesendet. Es werden keine Benutzerkonten oder
  personenbezogenen Profile angelegt. Löschung über `--uninstall` bzw.
  manuelles Entfernen eigener Backups.
- **Externe Dienste:** Copernicus Sentinel-2 über AWS Earth Search, Open-Meteo
  (CC BY 4.0), Esri World Imagery, OpenStreetMap und Photon; Nutzung nach deren
  Bedingungen.
- **Betrieb & Haftung:** Nur im eigenen Netz/VPN betreiben. Öffentliche oder
  gewerbliche Bereitstellung (Impressum, Datenschutzerklärung, AVV, TOM) liegt
  in der Verantwortung des Betreibers. Die Software wird ohne Gewähr
  bereitgestellt; landwirtschaftliche Entscheidungen bleiben beim Betreiber.
  Keine Rechtsberatung.

## Test und Diagnose

```bash
# ohne Proxmox
bash tests/static-checks.sh        # Syntax, PWA-Dateien, Pflichtdateien
bash tests/installer-harness.sh    # Mock-PVE: Argumente, Storage, Update/Status/Uninstall
python3 tests/ui-check.py --base-url http://localhost:8090  # Mobile/Desktop/PWA/Offline
cd app && PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest
cd app/web && npm test && npm run build

# auf dem Proxmox-Host nach der Installation
bash tests/reboot-test.sh <CTID> <CT-IP> 8080
```

Vollständiges Installer-Trace:

```bash
bash install/fieldwatch.sh --debug --ctid <CTID>
```

Bei Fehlern zeigt der Installer Exit-Code, Zeile, Befehl, Host-Log,
Container-Log, `pct status` und `journalctl`.

### Testprotokoll

- **v0.5.0 (01.01.2027, lokal/Mock):** `pytest` 153/153 grün, `npm test` 8/8,
  `static-checks.sh` OK, Installer-Harness 68/68, UI-Check 129/129 auf dem
  Produktions-Build mit Demo-Daten (Mobile 320/360/375/390/414/430 px, Tablet
  768 px, Desktop 1024/1280/1440/1920 px, keine Überläufe, Touch-Ziele ≥ 40 px,
  Inputs ≥ 16 px, keine JS-Fehler, PWA-Manifest/Icons/Content-Types,
  Service Worker aktiv auf `localhost`, Offline-Reload und Offline-Deep-Link
  mit App-Shell und Banner). Vorschaubilder `docs/preview.png` und
  `docs/preview-mobile.png` aus diesem Build erzeugt.
- **Live-Test v0.5.0 ausstehend:** Der Proxmox-Host war am 01.01.2027 per SSH
  nicht erreichbar (`/root/.ssh/authorized_keys` auf dem Host muss an der
  Konsole wiederhergestellt werden). Die bestehende Live-Instanz CT 120 bleibt
  per HTTP erreichbar; nach Wiederherstellung des Host-Zugangs den
  Update-Befehl ausführen und verifizieren.
- **Live-Test v0.4.2 (31.12.2026, ProxSmartHome/Proxmox VE 9, Debian 12):**
  Frischer Install über den veröffentlichten One-Liner → CT 120 `fieldwatch`
  @ `http://10.120.1.70:8080`, unprivileged, `onboot=1`, Storage `local`;
  `/healthz` meldete `0.4.2`, `db_ok: true`, `disk_ok: true`, 16 Bundesländer.
  Update über denselben One-Liner (`--ctid 120`) und `pct reboot 120`
  verifiziert (Dienst aktiv, IP unverändert, `/healthz` grün).
- **Frühere Tests:** kompletter Browser-Nutzerweg (v0.4.1) mit Ortssuche,
  gezeichnetem Grünland-Feld, 84 Szenen / 24 Monate (ca. 7,5 min ohne Cache),
  Grünland-Charts, Erntetagebuch, Übersicht und Wasserbedarf; v0.4.2
  UI-/Bug-Audit (layerabhängige Attribution, dynamisches Aufnahmealter,
  mobiles Seiten-Scrolling, Chart-Lücken, iOS-Eingaben).

Hinweis: Der erste Analyse-Lauf eines Feldes lädt die Sentinel-2-Ausschnitte
von AWS (24 Monate, bis zu 36 Szenen; bei Grünland bis zu 84 Szenen für eine
dichtere Zeitreihe). Spätere Läufe lesen aus dem lokalen Cache in
`/var/lib/fieldwatch/cache`.

## Grenzen

- **Nur LAN.** Kein TLS, keine Domain, kein Login. Nicht ins Internet stellen.
- **Datenquelle Internet.** Die App läuft lokal, Sentinel-2, Open-Meteo,
  Photon und Kartenkacheln werden aber online abgefragt. Ohne Netz bleibt nur
  die App-Shell mit Offline-Hinweis.
- **Modell.** Kalibriert für grüne Blätter und CC ≤ 0,8. Ergebnis ist Bedarf,
  keine Bewässerungsanweisung.
- **Grünland.** Ertrag und Rohprotein sind eine transparente
  NDVI+Gradtage-Heuristik, kein trainiertes Modell und keine
  Ertragsfeststellung. Die Mahd-Erkennung kann Fehltreffer haben (z. B. Weide,
  Hagel) und lässt sich im Erntetagebuch korrigieren.
- **Feldblöcke.** Nur Länder mit Status `available` lösen per Tap auf.
- **Kein Markenklon.** Name, Design und Texte sind eigenständig.

## Aufbau & Erweiterung

```text
FeldWatch/
├── install/
│   ├── fieldwatch.sh          # Host: Argumente, LXC, Storage/Template, Update/Status/Uninstall
│   └── fieldwatch-inner.sh    # Container: Pakete, App, systemd, ufw, Healthcheck
├── systemd/fieldwatch.service
├── app/
│   ├── src/fieldwatch/        # Pipeline, API, DB, Grünland, Scheduler
│   │   ├── api.py             # FastAPI-Routen inkl. PWA-Dateien
│   │   ├── runtime.py         # Analyse-/Refresh-Orchestrierung
│   │   ├── grassland.py       # Grünland-Heuristik
│   │   └── db.py              # SQLite-Schema + Migrationen in init_db
│   ├── tests/                 # pytest (API, Pipeline, Grünland, PWA)
│   └── web/
│       ├── public/            # manifest.webmanifest, sw.js, Icons, Favicon
│       └── src/               # React + MapLibre + Lucide-Icons
├── data/states.json
├── docs/preview.png, docs/preview-mobile.png
├── tests/
│   ├── static-checks.sh
│   ├── installer-harness.sh   # Mock-PVE-Harness
│   ├── ui-check.py            # Playwright: Mobile/Desktop/PWA/Offline
│   └── reboot-test.sh
├── LICENSE, THIRD_PARTY_NOTICES.md, NOTICE
└── README.md
```

**Erweiterungspunkte:**

- **Neue API-Route:** in `app/src/fieldwatch/api.py` innerhalb von
  `create_app()` definieren; Fehler im einheitlichen Format
  `{"error": {"code", "message", "detail"}}` liefern.
- **Neue Daten:** Spalte/Tabelle in `db.py` (Schema + idempotente Migration in
  `init_db`) ergänzen und API-/DB-Tests schreiben.
- **Neue Auswertung:** eigenes Modul unter `app/src/fieldwatch/` (wie
  `grassland.py`), in `runtime.py` speichern und über eine Route ausliefern.
- **Neue UI-Karte:** React-Komponente in `app/web/src/`, API-Aufruf in
  `api.ts` typisieren, in `App.tsx` einhängen; Styles über die bestehenden
  CSS-Tokens in `styles.css`.
- **Neue Icons:** ausschließlich `lucide-react` verwenden; Emoji-Icons sind
  nicht vorgesehen.
- **PWA-Update:** Bei Änderungen an Bundles/Icons die Cache-Version in
  `app/web/public/sw.js` erhöhen und `docs/preview*.png` neu erzeugen.

**Konventionen:** Python 3.11, `pytest` mit
`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, TypeScript strict, Vitest, `npm run build`
erzeugt `app/web/dist/` (wird mit eingecheckt, damit der LXC kein Node braucht).
Jeder Bugfix bekommt einen Regressionstest; Installer-Änderungen laufen gegen
`tests/installer-harness.sh`, UI-/PWA-Änderungen gegen `tests/ui-check.py`.

## Credits

- Copernicus Sentinel-2 (ESA), AWS Earth Search (Element 84)
- Open-Meteo (CC BY 4.0)
- Trout & Johnson (2007), USDA-ARS
- Grünland-Kennzahlen und Aufbau inspiriert von
  [SatGrass](https://satgrass.at) (HBLFA Raumberg-Gumpenstein, BOKU, TU Wien,
  GeoSphere Austria, EODC); keine Code-/Datenübernahme
- Icons: [Lucide](https://lucide.dev) (ISC)
- Installer-Struktur inspiriert von den Proxmox Community Scripts
