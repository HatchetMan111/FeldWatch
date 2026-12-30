# FieldWatch auf Proxmox VE

Ein Einzeiler-Installer im Stil der Proxmox Community Scripts: Erstellt einen
Debian-12-LXC, installiert FieldWatch und richtet einen reboot-festen
`systemd`-Dienst ein. Die Web-UI ist nur im LAN erreichbar.

FieldWatch zeigt pro Feld eine Wachstumsanimation aus echten
Sentinel-2-Aufnahmen der letzten 24 Monate und den Wasserbedarf der naechsten
7 Tage (NDVI -> Cover -> Kcb x FAO-56 ETo). Der NDVI-Verlauf wird ueber die
Jahre mit frueheren Jahreszeiten verglichen und meldet automatisch
Auffaelligkeiten (Einbrueche, Schwaechung gegenueber Vorjahren).

Fuer **Grünland** (Wiese/Weide) kommt ein Grünland-Monitoring nach dem Vorbild
von [SatGrass](https://satgrass.at) dazu: Aufwuchs mit Trockenmasse-Ertrag und
Rohprotein im Jahresverlauf, Schnittauswertung mit Vorjahresvergleich,
automatische Mahd-Erkennung und ein editierbares Erntetagebuch sowie eine
Schnittfenster-Einschaetzung (siehe Abschnitt Grünland-Monitoring).

Zur Wasserbilanz (Regen minus Bedarf) liefert die Karte „Wetter & Feldarbeit"
eine 7-Tage-Übersicht mit Tmin/Tmax (inkl. Frostwarnung), maximalem Wind,
Regenrisiko, Bodentemperatur (0–7 cm, Aussaat-Hinweis) und einer
Spritzfenster-Einschaetzung (Wind < 20 km/h, Regenrisiko <= 30 %) — alle Werte
aus derselben Open-Meteo-Abfrage wie ETo.

Im Kopf rechts oben schaltet man zwischen **Karte** und **Übersicht** um: Die
Felder-Übersicht zeigt alle gespeicherten Felder als Karten mit letzter
Aufnahme (inkl. NDVI-Wert), Bewachsung, Wasserbedarf, Bilanz und Veraltet-Hinweis
— und direkt pro Feld „Analyse erneut" (Re-Run mit Fortschrittsanzeige) sowie
„Auf Karte öffnen". Was NDVI bedeutet, wird aufklappbar in der NDVI-Verlauf-Karte
erklärt (Farbskala karg → dicht).

## Was wird installiert?

| Komponente | Detail |
|---|---|
| Container | Debian 12, LXC, unprivileged, `onboot=1` |
| Ressourcen | 2 vCPU, 2048 MB RAM, 2048 MB Swap, 16 GB Disk |
| Dienst | `fieldwatch.service`, `Restart=always`, `After=network-online.target` |
| Stack | Python 3.11, FastAPI, rasterio, SQLite, React-Build (statisch) |
| Daten | `/var/lib/fieldwatch` (SQLite, COG-Cache, Feldbloecke) |
| Web-UI | `http://<CT-IP>:8080` |

## Voraussetzungen

- Proxmox VE 8.x/9.x, root-SSH auf dem Host
- Internetzugang des Containers (Sentinel-2, Open-Meteo)
- 20 GB freier Storage (der Installer waehlt automatisch einen aktiven
  `rootdir`-Storage mit mindestens der angeforderten Disk-Groesse)

## Schnellstart

Auf dem **Proxmox-Host** als root:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/HatchetMan111/FeldWatch/main/install/fieldwatch.sh)"
```

Das Script fragt Bundesland und Ressourcen ab, waehlt die naechste freie
CT-ID, erstellt den Container und installiert die App. Dauer: 5-10 Minuten.

Am Ende wird die URL ausgegeben:

```text
Web-UI: http://192.168.1.50:8080
```

## Optionen

```text
--ctid ID            CT-ID (Default: naechste freie)
--hostname NAME      Default: fieldwatch
--cores N            Default: 2
--ram MB             Default: 2048
--disk GB            Default: 16
--storage NAME       Default: automatisch (aktiver rootdir-Storage mit genug Platz)
--bridge NAME        Default: vmbr0
--port N             Default: 8080
--bundesland CODE    BW,BY,BE,BB,HB,HH,HE,MV,NI,NW,RP,SL,SN,ST,SH,TH,none
--basemap local|osm  Default: local
--repo URL           Default: https://github.com/HatchetMan111/FeldWatch
--ref REF            Default: main
--password PW        root-Passwort im Container
--force              bestehende Installation ueberschreiben
--yes                nicht-interaktiv
--debug              bash -x + erweiterte Diagnose
```

Beispiel:

```bash
bash install/fieldwatch.sh --bundesland NW --ram 4096 --disk 32 --port 8080 --yes
```

## Nach der Installation

1. `http://<CT-IP>:8080` oeffnen.
2. Auf die Karte tippen (Feldblock, falls importiert) oder ein Polygon zeichnen.
3. Feld speichern, Analyse starten, Zeitachse abspielen.

Die Karte startet im Luftbild-Modus (Esri World Imagery); oben rechts lässt
sich jederzeit zwischen Luftbild, Karte (OSM) und Nacht umschalten. Beim
Auswählen eines Felds zoomt die Karte automatisch auf die Fläche. Felder können
in der Seitenleiste umbenannt (✎) oder gelöscht (✕) werden.

### Auffälligkeiten

Die UI prüft jede neue Aufnahme gegen zwei Regeln und markiert sie im
NDVI-Verlauf rot bzw. in der Karte „Auffälligkeiten":

- **Einbruch:** NDVI fällt um ≥ 0,15 gegenüber der vorherigen Aufnahme
  (max. 14 Tage Abstand) – z. B. Hagel, Mahd oder Überflutung.
- **Schwächer als Vorjahre:** NDVI liegt ≥ 0,15 unter dem Mittelwert des
  gleichen Zeitraums (± 21 Tage) aus früheren Jahren (mind. 2 Vergleiche).

Meldungen sind eine Orientierung – bitte vor Ort prüfen.

### Grünland-Monitoring

Beim Speichern eines Feldes (oder oben in der Feldkarte) laesst sich die
Nutzung auf **Grünland** umstellen. FieldWatch berechnet dann zusaetzlich:

- **Kennzahlen:** Aktueller Trockenmasse-Ertrag (t/ha), TM-Jahresertrag,
  Rohproteingehalt (%) und Schnitthaeufigkeit.
- **Aufwuchs:** Tagesverlauf von TM-Ertrag und Rohprotein seit Saisonbeginn
  bzw. letztem Schnitt, inkl. 7-Tage-Fortschreibung, Saisonbeginn und
  Schnittmarkierungen.
- **Schnitte:** je Schnitt geschaetzter TM-Ertrag und Rohprotein, Ø-Werte,
  geerntete Menge, Jahresertrag und Vergleich zum Vorjahr.
- **Erntetagebuch:** automatisch erkannte Schnitte (NDVI-Abfall) pruefen,
  Datum bestaetigen oder korrigieren, Schnitte manuell ergaenzen oder
  loeschen. Aenderungen werden sofort neu berechnet.
- **Schnittfenster:** Einordnung als „Noch jung“, „Schnittfenster offen“,
  „Ueberstaendig“ oder „Wintersaison“ aus dem geschaetzten Rohprotein
  (Band 16–20 %).

Methode (transparente Heuristik, ausdruecklich **kein** trainiertes
Ertragsmodell wie bei SatGrass):

```text
TM  = 6,5 * clip((NDVI - 0,15) / 0,65, 0, 1,25)^1,15   [t/ha]
GDD = Summe max(0, Tagesmitteltemperatur - 5 °C) seit Schnitt/Saisonbeginn
RP  = clip(26 - 0,015 * GDD, 10, 24)                     [%]
Schnitt = NDVI-Abfall >= 0,12 (Abstand <= 14 Tage) bzw. 0,16 (<= 21 Tage)
```

Die Wetterhistorie (Tages-Tmin/Tmax) kommt aus dem Open-Meteo-Archiv, die
Prognose aus dem Forecast derselben Quelle. Fuer Gruenland werden bis zu 84
Szenen der letzten 24 Monate geladen (dichtere Zeitreihe fuer die
Mahd-Erkennung). Duengung, Bestandszusammensetzung, Weide und
Teilflaechen-Mahd verschieben die Werte — bitte als Orientierung behandeln.
SatGrass dient nur als Ideengeber fuer Kennzahlen und Aufbau; es werden keine
Inhalte, Daten oder Code uebernommen.

### Feldbloecke

Fuer Laender mit `status: pending` in `data/states.json` gibt es noch keinen
Import. Bis dahin gilt der Zeichnen-Modus. Ein Feldblock-Datensatz kann
manuell importiert werden:

```bash
pct exec <CTID> -- /opt/fieldwatch/venv/bin/python -c \
  "from pathlib import Path; from fieldwatch.parcels import import_file; \
   print(import_file(Path('/root/felder.gpkg'), 'NW', Path('/var/lib/fieldwatch/parcels')))"
```

Danach den Dienst neu starten: `pct exec <CTID> -- systemctl restart fieldwatch`.

### Update

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/HatchetMan111/FeldWatch/main/install/fieldwatch.sh)" -- --ctid <CTID>
```

Daten in `/var/lib/fieldwatch` bleiben erhalten.

### Deinstallation

```bash
pct stop <CTID> && pct destroy <CTID> --purge
```

## Test und Diagnose

```bash
# ohne Proxmox
bash tests/static-checks.sh

# auf dem Proxmox-Host nach der Installation
bash tests/reboot-test.sh <CTID> <CT-IP> 8080

# Logs
pct exec <CTID> -- journalctl -u fieldwatch -f
pct exec <CTID> -- tail -n 200 /var/log/fieldwatch-install.log
```

Bei Fehlern zeigt der Installer Exit-Code, Zeile, Befehl, Host-Log,
Container-Log, `pct status` und `journalctl`. Fuer ein vollstaendiges Trace:

```bash
bash install/fieldwatch.sh --debug --ctid <CTID>
```

### Testprotokoll

- `pytest`: 145 Tests, alle grün (inkl. Grünland-Modell, Mahd-Erkennung, Erntetagebuch-API, DB-Migration, Robustheits-/Race-Fixes)
- `npm test`: 8 Tests, alle grün
- `static-checks.sh`: OK
- CLI-Smoke (51.2/7.0, 300 m, 12 Monate): 16 Beobachtungen, Demand 4,6 mm / 418 m³ (status `ok`), Dauer ca. 6 min beim ersten Lauf ohne Cache
- UI: PLZ-/Ortssuche (Photon), Luftbild-Basemap mit Umschalter, Analyse als Hintergrund-Job mit Fortschrittsbalken (Szenen n/m), NDVI-Verlauf mit Anomalie-Markierung, Bedarfs- und Regenkarten, Felder umbenennen/löschen
- Grünland-Smoke im Browser (Demo-Daten, lokaler Server): Feldnutzung umstellen, Aufwuchs-Chart mit Hover, Schnitte-Tab, Erntetagebuch (Schnitt hinzufügen, bestätigen, löschen, Persistenz nach Reload), Übersicht-Chips, Basemap-Wechsel ohne Karten-Reset und mobiler 390-px-Check ohne horizontales Überlaufen
- LXC-Installation (Proxmox VE 9.1, Debian 12, One-Liner): verifiziert; Storage-Auto-Wahl waehlt einen aktiven Storage mit genug freiem Platz, Dienst aktiv, `/healthz` ok, `/api/states` liefert alle 16 Bundesländer
- Update-Modus (`--ctid <CTID>`): erfolgreich, bestehende Felder/Daten bleiben erhalten
- Reboot-Test (`tests/reboot-test.sh`): `onboot=1`, Dienst, `/healthz` und Web-UI nach Reboot erreichbar
- Kompletter Nutzerweg im LXC-Browser (v0.4.1): Ortssuche → Feld auf der Karte zeichnen → als Grünland speichern → Analyse über 84 Szenen / 24 Monate (ca. 7,5 min ohne Cache, 34 klare Beobachtungen) → Grünland-Karte, Aufwuchs/Schnitte/Erntetagebuch (Schnitt hinzufügen und löschen), Übersicht-Chips; keine Konsolenfehler; Wasserbedarf `ok`, Wetterhistorie und Saisonbeginn-Erkennung funktionieren
- UI-/Bug-Audit (v0.4.2): Karten-Attribution passt zur aktiven Ebene (Luftbild: Esri/Maxar, Karte: OpenStreetMap); Aufnahmealter und „veraltet“-Hinweis werden dynamisch aus `canopy_date` berechnet (Frontend, Übersicht und stündlicher Wetter-Refresh); Übersicht lädt beim Start und zeigt keinen falschen „Noch keine Felder“-Zustand; Grünland-Dauerhinweis (5–10 min, bis 84 Szenen); mobiles Layout scrollt die ganze Seite (Karte → Zeitachse → vollständige Detailspalte) statt eines 176-px-Rollfensters, 390/360 px ohne horizontales Überlaufen; Diagramm bricht bei fehlenden Werten statt auf 0 zu fallen; 16-px-Formularfelder gegen iOS-Zoom

Hinweis: Der erste Analyse-Lauf eines Feldes lädt die Sentinel-2-Ausschnitte
von AWS (24 Monate, bis zu 36 Szenen; bei Grünland bis zu 84 Szenen fuer eine
dichtere Zeitreihe). Spaetere Laeufe lesen aus dem lokalen Cache in
`/var/lib/fieldwatch/cache`.

## Grenzen

- **Nur LAN.** Kein TLS, keine Domain, kein Login. Nicht ins Internet stellen.
- **Datenquelle Internet.** Die App laeuft lokal, Sentinel-2 und Open-Meteo
  werden aber online abgefragt.
- **Modell.** Kalibriert fuer gruene Blaetter und CC <= 0,8. Ergebnis ist
  Bedarf, keine Bewaesserungsanweisung.
- **Grünland.** Ertrag und Rohprotein sind eine transparente NDVI+Gradtage-
  Heuristik, kein trainiertes Modell und keine Ertragsfeststellung. Die
  Mahd-Erkennung kann Fehltreffer haben (z. B. Weide, Hagel) und laesst sich
  im Erntetagebuch korrigieren.
- **Feldbloecke.** Nur Laender mit Status `available` loesen per Tap auf.
- **Kein Markenklon.** Name, Design und Texte sind eigenstaendig.

## Projektstruktur

```text
FeldWatch/
├── install/
│   ├── fieldwatch.sh          # Host: LXC, Whiptail, Verifikation
│   └── fieldwatch-inner.sh    # Container: Pakete, App, systemd, ufw
├── systemd/fieldwatch.service
├── app/
│   ├── src/fieldwatch/        # Pipeline + API
│   ├── tests/                 # pytest
│   └── web/                   # React + MapLibre, dist eingecheckt
├── data/states.json
├── tests/
│   ├── static-checks.sh
│   └── reboot-test.sh
├── NOTICE
└── README.md
```

## Credits

- Copernicus Sentinel-2 (ESA), AWS Earth Search (Element 84)
- Open-Meteo (CC BY 4.0)
- Trout & Johnson (2007), USDA-ARS
- Grünland-Kennzahlen und Aufbau inspiriert von [SatGrass](https://satgrass.at) (HBLFA Raumberg-Gumpenstein, BOKU, TU Wien, GeoSphere Austria, EODC); keine Code-/Datenübernahme
- Installer-Struktur inspiriert von den Proxmox Community Scripts
