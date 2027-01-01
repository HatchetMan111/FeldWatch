import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fieldwatch.api import WEB_DIST, create_app
from fieldwatch.config import Settings
from fieldwatch.db import connect, init_db


@pytest.fixture()
def client(tmp_path: Path):
    settings = Settings(data_dir=tmp_path)
    conn = connect(tmp_path / "app.sqlite")
    init_db(conn)
    app = create_app(settings, conn=conn, deps={})
    with TestClient(app) as c:
        yield c
    conn.close()


def test_index_has_pwa_meta_and_manifest(client):
    r = client.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["cache-control"] == "no-cache"
    html = r.text
    assert 'rel="manifest" href="/manifest.webmanifest"' in html
    assert 'viewport-fit=cover' in html
    assert 'name="theme-color"' in html
    assert 'rel="apple-touch-icon" href="/icons/apple-touch-icon-180.png"' in html
    assert 'name="apple-mobile-web-app-capable"' in html


def test_manifest_and_service_worker_headers(client):
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    assert manifest.headers["cache-control"] == "no-cache"
    data = json.loads(manifest.text)
    assert data["name"] == "FieldWatch – Feldmonitoring"
    assert data["short_name"] == "FieldWatch"
    assert data["start_url"] == "/"
    assert data["display"] == "standalone"
    assert data["theme_color"] == "#0c110e"
    sizes = {(i["sizes"], i["purpose"]) for i in data["icons"]}
    assert ("192x192", "any") in sizes
    assert ("512x512", "any") in sizes
    assert ("512x512", "maskable") in sizes

    sw = client.get("/sw.js")
    assert sw.status_code == 200
    assert sw.headers["content-type"].startswith("text/javascript")
    assert "no-cache" in sw.headers["cache-control"]
    assert sw.headers["service-worker-allowed"] == "/"
    assert "fieldwatch-v0.5.0" in sw.text
    assert "/api/" in sw.text  # API darf nie gecacht werden


@pytest.mark.parametrize(
    "path,expected_size",
    [
        ("/icons/icon-192.png", 192),
        ("/icons/icon-512.png", 512),
        ("/icons/icon-maskable-512.png", 512),
        ("/icons/apple-touch-icon-180.png", 180),
    ],
)
def test_pwa_icons_exist_with_declared_size(client, path, expected_size):
    r = client.get(path)
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    # PNG-IHDR: Breite/Hoehe stehen als Big-Endian-Werte ab Byte 16.
    width = int.from_bytes(r.content[16:20], "big")
    height = int.from_bytes(r.content[20:24], "big")
    assert (width, height) == (expected_size, expected_size)


def test_favicon_assets_exist(client):
    assert client.get("/favicon.svg").status_code == 200
    assert client.get("/favicon.ico").status_code == 200


def test_web_dist_contains_pwa_files():
    for name in (
        "index.html",
        "manifest.webmanifest",
        "sw.js",
        "favicon.svg",
        "favicon.ico",
        "icons/icon-192.png",
        "icons/icon-512.png",
        "icons/icon-maskable-512.png",
        "icons/apple-touch-icon-180.png",
    ):
        assert (WEB_DIST / name).is_file(), f"{name} fehlt im Web-Build"
