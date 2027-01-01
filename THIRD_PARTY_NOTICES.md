# Drittkomponenten und Lizenzen

FieldWatch steht unter der MIT-Lizenz (siehe [LICENSE](LICENSE)).
Datenquellen und fachliche Grundlagen stehen in [NOTICE](NOTICE).

## Laufzeit (Backend, Python)

| Komponente | Version | Lizenz | Quelle |
|---|---|---|---|
| FastAPI | 0.115.6 | MIT | https://github.com/fastapi/fastapi |
| Uvicorn | 0.34.0 | BSD-3-Clause | https://github.com/encode/uvicorn |
| HTTPX | 0.28.1 | BSD-3-Clause | https://github.com/encode/httpx |
| NumPy | 2.2.1 | BSD-3-Clause | https://github.com/numpy/numpy |
| rasterio | 1.4.3 | BSD-3-Clause | https://github.com/rasterio/rasterio |
| pyproj | 3.7.0 | MIT | https://github.com/pyproj4/pyproj |
| Shapely | 2.0.6 | BSD-3-Clause | https://github.com/shapely/shapely |
| Fiona | 1.10.1 | BSD-3-Clause | https://github.com/Toblerity/Fiona |
| affine | 2.4.0 | BSD-3-Clause | https://github.com/rasterio/affine |
| APScheduler | 3.11.0 | MIT | https://github.com/agronholm/apscheduler |
| Pydantic | 2.10.4 | MIT | https://github.com/pydantic/pydantic |

## Weboberflaeche (JavaScript, lokal gebuendelt)

| Komponente | Version | Lizenz | Quelle |
|---|---|---|---|
| React / React DOM | 18.3.1 | MIT | https://github.com/facebook/react |
| MapLibre GL JS | 4.7.1 | BSD-3-Clause | https://github.com/maplibre/maplibre-gl-js |
| lucide-react (Icons) | 1.98.0 | ISC | https://github.com/lucide-icons/lucide |

Entwicklungs-Werkzeuge (Vite, TypeScript, Vitest, React-Typen, Vite-React-Plugin)
werden nicht ausgeliefert; Lizenzen stehen in den jeweiligen Paketen.

## Installer und Laufzeitumgebung

- Proxmox VE Installer orientiert sich am Aufbau der Proxmox Community Scripts
  (https://github.com/community-scripts/ProxmoxVE, MIT).
- Debian-Pakete (u. a. GDAL, SQLite, Python, curl, git, ufw) werden beim
  Installieren aus den offiziellen Debian-Quellen bezogen und unterliegen
  deren Lizenzen.

## Externe Dienste (zur Laufzeit abgefragt)

- Sentinel-2 L2A ueber AWS Earth Search (Element 84), Copernicus-Daten
- Open-Meteo (CC BY 4.0)
- Esri World Imagery / OpenStreetMap als Kartenhintergrund
- Photon (Komoot) fuer die Ortssuche

Details und Namensnennungen: [NOTICE](NOTICE).
