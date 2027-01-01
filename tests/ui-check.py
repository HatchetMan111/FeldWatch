#!/usr/bin/env python3
"""Playwright-UI-/PWA-Check fuer FieldWatch.

Prueft Mobile (320-430 px), Tablet/Desktop (768-1920 px), PWA-Bausteine,
Service Worker/Offline (nur auf localhost/HTTPS) und optionale Previews.

Beispiel:
  python3 tests/ui-check.py --base-url http://localhost:8090
  python3 tests/ui-check.py --base-url http://localhost:8090 --preview-dir docs
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

MOBILE_WIDTHS = [320, 360, 375, 390, 414, 430]
DESKTOP_WIDTHS = [768, 1024, 1280, 1440, 1920]
PASS = 0
FAIL = 0
FAILURES: list[str] = []


def check(condition: bool, label: str) -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
    else:
        FAIL += 1
        FAILURES.append(label)
        print(f"FAIL {label}")


def is_secure_local(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" or parsed.hostname in {"localhost", "127.0.0.1", "::1"}


OVERFLOW_JS = """
() => {
  const vw = window.innerWidth;
  const bad = [];
  for (const el of document.querySelectorAll('body *')) {
    if (['SCRIPT','STYLE','LINK','META','OPTION'].includes(el.tagName)) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) continue;
    if (r.right > vw + 0.5 || r.left < -0.5) {
      bad.push(`${el.tagName}.${String(el.className || '').slice(0,40)} left=${Math.round(r.left)} right=${Math.round(r.right)}`);
    }
  }
  return bad.slice(0, 8);
}
"""

INPUTS_JS = """
() => {
  const out = [];
  for (const el of document.querySelectorAll('input, select, textarea')) {
    if (el.type === 'range' || el.type === 'hidden') continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    if (el.offsetParent === null) continue;
    const fs = parseFloat(cs.fontSize);
    if (fs < 16) out.push(`${el.tagName}[${el.type || ''}] font=${fs}px`);
  }
  return out;
}
"""

LABELS_JS = """
() => {
  const out = [];
  for (const el of document.querySelectorAll('input, select, textarea')) {
    if (el.type === 'hidden') continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || el.offsetParent === null) continue;
    const labelled = (el.labels && el.labels.length > 0) || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.closest('label');
    if (!labelled) out.push(`${el.tagName}[${el.type || ''}]`);
  }
  return out;
}
"""

TOUCH_JS = """
() => {
  const out = [];
  for (const el of document.querySelectorAll('button, select, input[type=date]')) {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    if (el.offsetParent === null) continue;
    const r = el.getBoundingClientRect();
    if (r.height < 39.5 || r.width < 39.5) {
      out.push(`${el.tagName}.${String(el.className || '').slice(0,30)} ${Math.round(r.width)}x${Math.round(r.height)}`);
    }
  }
  return out.slice(0, 12);
}
"""


def open_map_page(context: BrowserContext, base: str) -> tuple[Page, list[str]]:
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
    page.goto(base, wait_until="networkidle")
    page.wait_for_timeout(400)
    return page, errors


def click_first_field(page: Page) -> bool:
    loc = page.locator(".field-main").first
    if loc.count() == 0:
        return False
    loc.click()
    page.wait_for_timeout(500)
    return True


def click_grass_field(page: Page) -> bool:
    count = page.locator(".field-main").count()
    for i in range(min(count, 5)):
        page.locator(".field-main").nth(i).click()
        page.wait_for_timeout(500)
        if page.locator(".grass-card").count():
            page.wait_for_timeout(300)
            return True
    return False


def check_common(page: Page, label: str) -> None:
    dims = page.evaluate(
        "() => ({sw: document.documentElement.scrollWidth, bw: document.body.scrollWidth, iw: window.innerWidth, ox: getComputedStyle(document.documentElement).overflowX, osx: getComputedStyle(document.documentElement).overscrollBehaviorX})"
    )
    check(dims["sw"] <= dims["iw"], f"{label}: kein horizontales Ueberlaufen (html {dims['sw']} <= {dims['iw']})")
    check(dims["bw"] <= dims["iw"], f"{label}: kein horizontales Ueberlaufen (body {dims['bw']} <= {dims['iw']})")
    check(dims["ox"] == "clip", f"{label}: overflow-x clip aktiv")
    check(dims["osx"] == "none", f"{label}: overscroll-behavior-x none aktiv")
    page.evaluate("() => window.scrollTo(200, 0)")
    check(page.evaluate("() => window.scrollX") == 0, f"{label}: horizontaler Scroll bleibt 0")
    bad = page.evaluate(OVERFLOW_JS)
    check(not bad, f"{label}: keine Elemente ausserhalb des Viewports ({bad})")


def check_pwa_http(page: Page, base: str) -> None:
    info = page.evaluate(
        """async () => {
          const link = document.querySelector('link[rel="manifest"]');
          const meta = (name) => document.querySelector(`meta[name="${name}"]`)?.content || null;
          const viewport = meta('viewport') || '';
          const out = {
            manifestHref: link?.getAttribute('href') || null,
            viewport,
            theme: meta('theme-color'),
            appleCapable: meta('apple-mobile-web-app-capable'),
            appleTitle: meta('apple-mobile-web-app-title'),
            appleIcon: document.querySelector('link[rel="apple-touch-icon"]')?.getAttribute('href') || null,
          };
          if (link) {
            const res = await fetch(link.href);
            out.status = res.status;
            out.manifest = await res.json();
          }
          out.badIcons = [];
          for (const src of ['/icons/icon-192.png','/icons/icon-512.png','/icons/icon-maskable-512.png','/icons/apple-touch-icon-180.png']) {
            const img = new Image();
            await new Promise((resolve) => { img.onload = resolve; img.onerror = resolve; img.src = src; });
            if (!img.naturalWidth) out.badIcons.push(src);
          }
          return out;
        }"""
    )
    check(info["manifestHref"] == "/manifest.webmanifest", "PWA: Manifest verlinkt")
    check(info.get("status") == 200, "PWA: Manifest HTTP 200")
    manifest = info.get("manifest") or {}
    check(bool(manifest.get("name") and manifest.get("short_name")), "PWA: Manifest name/short_name")
    check(manifest.get("display") == "standalone", "PWA: display standalone")
    check(manifest.get("start_url") == "/" and manifest.get("scope") == "/", "PWA: start_url/scope")
    check(bool(manifest.get("theme_color") and manifest.get("background_color")), "PWA: theme/background")
    icons = {(i.get("sizes"), i.get("purpose")) for i in manifest.get("icons", [])}
    check(("192x192", "any") in icons and ("512x512", "any") in icons and ("512x512", "maskable") in icons, "PWA: Icons 192/512/maskable deklariert")
    check("viewport-fit=cover" in info["viewport"], "PWA: viewport-fit=cover")
    check(info["theme"] == "#0c110e", "PWA: theme-color Meta")
    check(info["appleCapable"] == "yes", "PWA: apple-mobile-web-app-capable")
    check(info["appleTitle"] == "FieldWatch", "PWA: apple-mobile-web-app-title")
    check(info["appleIcon"] == "/icons/apple-touch-icon-180.png", "PWA: apple-touch-icon verlinkt")
    check(not info["badIcons"], f"PWA: alle Icons laden ({info['badIcons']})")
    try:
        base_url = base.rstrip("/")
        for path, expected in [
            ("/manifest.webmanifest", "application/manifest+json"),
            ("/sw.js", "text/javascript"),
            ("/icons/icon-192.png", "image/png"),
            ("/favicon.svg", "image/svg+xml"),
        ]:
            res = page.request.get(base_url + path)
            check(res.status == 200, f"PWA: {path} HTTP 200")
            check(expected in res.headers.get("content-type", ""), f"PWA: {path} Content-Type {expected}")
    except Exception as exc:  # noqa: BLE001 - Fehler als Check ausgeben
        check(False, f"PWA: HTTP-Checks ({exc})")


def check_offline(browser: Browser, base: str) -> None:
    if not is_secure_local(base):
        print("info: Service-Worker/Offline nur auf localhost/HTTPS testbar - uebersprungen")
        return
    context = browser.new_context(viewport={"width": 390, "height": 844})
    page, errors = open_map_page(context, base)
    try:
        sw = page.evaluate(
            "async () => { const r = await Promise.race([navigator.serviceWorker.ready, new Promise((_, rej) => setTimeout(() => rej(new Error('timeout')), 12000))]); return r.active?.scriptURL || null; }"
        )
    except Exception as exc:  # noqa: BLE001
        check(False, f"PWA: Service Worker ready ({exc})")
        context.close()
        return
    check(bool(sw and sw.endswith("/sw.js")), "PWA: Service Worker aktiv")
    keys = page.evaluate("async () => await caches.keys()")
    check(bool(keys), f"PWA: Cache angelegt ({keys})")
    context.set_offline(True)
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(900)
    body = page.locator("body").inner_text()
    check("FieldWatch" in body and "Luftbild" in body, "Offline: App-Shell sichtbar")
    check("Offline:" in body, "Offline: klare Offline-Meldung sichtbar")
    check(page.locator(".offline-banner").count() == 1, "Offline: Banner vorhanden")
    check(not errors, f"Offline: keine JS-Pageerrors ({errors})")
    # Deep-Link offline: SW-Navigation faellt auf gecachte App-Shell zurueck.
    page.goto(base.rstrip("/") + "/deep/link", wait_until="domcontentloaded")
    page.wait_for_timeout(500)
    check("FieldWatch" in page.locator("body").inner_text(), "Offline: Deep-Link liefert App-Shell")
    context.set_offline(False)
    context.close()


def take_preview(context: BrowserContext, base: str, width: int, height: int, path: Path) -> None:
    page, _ = open_map_page(context, base)
    if not click_grass_field(page):
        click_first_field(page)
    page.wait_for_timeout(600)
    page.screenshot(path=str(path), full_page=False)
    page.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8090")
    parser.add_argument("--preview-dir", default="")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # Desktop + PWA
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page, errors = open_map_page(context, base)
        check_pwa_http(page, base)
        check_common(page, "Desktop 1440")
        selected = click_grass_field(page)
        check(selected, "Desktop: Gruenland-Feld auswaehlbar")
        if selected:
            for tab in ("Schnitte", "Erntetagebuch", "Aufwuchs"):
                loc = page.locator(".grass-tab", has_text=tab)
                if loc.count():
                    loc.first.click()
                    page.wait_for_timeout(200)
            check(page.locator(".grass-card").count() == 1, "Desktop: Gruenland-Karte sichtbar")
            diary = page.locator(".grass-tab", has_text="Erntetagebuch")
            if diary.count():
                diary.first.click()
                page.wait_for_timeout(200)
                check(page.evaluate(LABELS_JS) == [], f"Desktop: Inputs beschriftet ({page.evaluate(LABELS_JS)})")
            overview_btn = page.get_by_role("button", name="Übersicht", exact=False)
            if overview_btn.count():
                overview_btn.first.click()
                page.wait_for_timeout(300)
                check(page.locator(".overview").count() == 1, "Desktop: Uebersicht oeffnet")
                page.locator(".view-nav button", has_text="Karte").first.click()
                page.wait_for_timeout(200)
        # Tastatur-Fokus sichtbar
        page.keyboard.press("Tab")
        focus = page.evaluate("() => ({tag: document.activeElement?.tagName, visible: !!document.querySelector(':focus-visible')})")
        check(focus["tag"] not in (None, "BODY"), "Desktop: Tab-Fokus erreichbar")
        check(not errors, f"Desktop: keine JS-Fehler ({errors[:3]})")
        if args.preview_dir:
            out = Path(args.preview_dir)
            out.mkdir(parents=True, exist_ok=True)
            take_preview(context, base, 1440, 900, out / "preview.png")
        context.close()

        # Weitere Desktop-/Tablet-Breiten
        for width in DESKTOP_WIDTHS:
            context = browser.new_context(viewport={"width": width, "height": 900})
            page, errors = open_map_page(context, base)
            check_common(page, f"Desktop {width}")
            check(not errors, f"Desktop {width}: keine JS-Fehler")
            context.close()

        # Mobile Breiten inkl. Inputs/Touch
        for width in MOBILE_WIDTHS:
            context = browser.new_context(
                viewport={"width": width, "height": 844},
                is_mobile=True,
                has_touch=True,
                device_scale_factor=3,
            )
            page, errors = open_map_page(context, base)
            check_common(page, f"Mobil {width}")
            if click_grass_field(page):
                diary = page.locator(".grass-tab", has_text="Erntetagebuch")
                if diary.count():
                    diary.first.click()
                    page.wait_for_timeout(200)
                bad_inputs = page.evaluate(INPUTS_JS)
                check(not bad_inputs, f"Mobil {width}: Inputs >= 16px ({bad_inputs})")
                small = page.evaluate(TOUCH_JS)
                check(not small, f"Mobil {width}: Touch-Ziele >= 40px ({small})")
            check(not errors, f"Mobil {width}: keine JS-Fehler ({errors[:3]})")
            if args.preview_dir and width == 390:
                out = Path(args.preview_dir)
                out.mkdir(parents=True, exist_ok=True)
                take_preview(context, base, 390, 844, out / "preview-mobile.png")
            context.close()

        # Service Worker / Offline
        check_offline(browser, base)
        browser.close()

    print(f"\nui-check: {PASS} bestanden, {FAIL} fehlgeschlagen")
    if FAIL:
        print("Fehlgeschlagen:")
        for item in FAILURES:
            print(f"  - {item}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
