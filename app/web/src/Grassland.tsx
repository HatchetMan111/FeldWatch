import { useEffect, useMemo, useRef, useState } from "react";
import { Check, Sprout, X } from "lucide-react";
import { api, errMsg, GrassCut, GrasslandPayload, GrassSeriesPoint } from "./api";
import { daysSince, parseDateOnly, todayIso } from "./dates";

interface Props {
  fieldId: number;
  landUse: string;
  refreshKey?: string;
  onChanged?: () => void;
}

const MONTHS = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];
const TABS: Array<["aufwuchs" | "schnitte" | "tagebuch", string]> = [
  ["aufwuchs", "Aufwuchs"],
  ["schnitte", "Schnitte"],
  ["tagebuch", "Erntetagebuch"],
];

function fmtNum(value: number | null | undefined, digits = 1): string {
  return value == null
    ? "–"
    : value.toLocaleString("de-DE", { maximumFractionDigits: digits, minimumFractionDigits: 0 });
}

function fmtDate(iso: string | null | undefined): string {
  const parsed = parseDateOnly(iso);
  return parsed ? parsed.toLocaleDateString("de-DE") : "–";
}

function shortDate(iso: string): string {
  const parsed = parseDateOnly(iso);
  return parsed
    ? parsed.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" })
    : iso;
}

function cutStatus(cut: GrassCut): { text: string; cls: string } {
  if (cut.source === "manual") return { text: "manuell", cls: "manual" };
  if (cut.confirmed) return { text: "bestätigt", cls: "confirmed" };
  if (cut.estimated) return { text: "geschätzt ±", cls: "estimated" };
  return { text: "erkannt", cls: "auto" };
}

function GrassChart({ payload }: { payload: GrasslandPayload }) {
  const series = payload.series ?? [];
  const [hover, setHover] = useState<number | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  const year = payload.year?.year ?? new Date().getFullYear();
  const cuts = useMemo(
    () => (payload.cuts ?? []).filter((c) => c.year === year),
    [payload.cuts, year]
  );
  if (series.length < 2) return null;

  const w = 320;
  const h = 196;
  const padL = 30;
  const padR = 32;
  const padT = 16;
  const padB = 24;
  const innerW = w - padL - padR;
  const innerH = h - padT - padB;
  const n = series.length;
  const maxYield = Math.max(1, ...series.map((p) => p.yield_tha ?? 0)) * 1.12;
  const x = (i: number) => padL + (i / (n - 1)) * innerW;
  const yYield = (v: number) => padT + innerH - (Math.max(0, v) / maxYield) * innerH;
  const yProtein = (v: number) =>
    padT + innerH - ((Math.min(24, Math.max(10, v)) - 10) / 14) * innerH;

  const firstForecast = series.findIndex((p) => p.forecast);
  const actualEnd = firstForecast === -1 ? series.length : firstForecast;
  const actual = series.slice(0, actualEnd);
  const forecast =
    firstForecast === -1
      ? []
      : [series[Math.max(0, firstForecast - 1)], ...series.slice(firstForecast)];

  const pathOf = (
    pts: GrassSeriesPoint[],
    yfn: (v: number) => number,
    pick: (p: GrassSeriesPoint) => number | null
  ) => {
    let d = "";
    let pen = false;
    pts.forEach((p, i) => {
      const v = pick(p);
      if (v == null) {
        pen = false;
        return;
      }
      const idx = series.indexOf(p);
      const xi = idx >= 0 ? x(idx) : x(i);
      d += `${pen ? "L" : "M"}${xi.toFixed(1)},${yfn(v).toFixed(1)} `;
      pen = true;
    });
    return d.trim();
  };

  const yieldActual = pathOf(actual, yYield, (p) => p.yield_tha);
  const yieldForecast = forecast.length > 1 ? pathOf(forecast, yYield, (p) => p.yield_tha) : "";
  const proteinActual = pathOf(actual, yProtein, (p) => p.protein_pct);
  const proteinForecast =
    forecast.length > 1 ? pathOf(forecast, yProtein, (p) => p.protein_pct) : "";

  const ticks: Array<{ i: number; label: string }> = [];
  let lastMonth = -1;
  series.forEach((p, i) => {
    const d = parseDateOnly(p.date);
    if (!d) return;
    if (d.getMonth() !== lastMonth) {
      lastMonth = d.getMonth();
      if (ticks.length === 0 || i > 4) ticks.push({ i, label: MONTHS[d.getMonth()] });
    }
  });

  const markers: Array<{ i: number; label: string; kind: "cut" | "start" }> = [];
  const startDate = payload.season_start?.date;
  if (startDate) {
    const idx = series.findIndex((p) => p.date >= startDate);
    if (idx >= 0) markers.push({ i: idx, label: "Start", kind: "start" });
  }
  cuts.forEach((c, cutIdx) => {
    const idx = series.findIndex((p) => p.date >= c.date);
    if (idx >= 0) markers.push({ i: idx, label: `S${cutIdx + 1}`, kind: "cut" });
  });

  const onMove = (event: React.PointerEvent<SVGSVGElement>) => {
    const svg = svgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const px = ((event.clientX - rect.left) / rect.width) * w;
    const idx = Math.round(((px - padL) / innerW) * (n - 1));
    setHover(Math.min(n - 1, Math.max(0, idx)));
  };

  const hovered = hover != null ? series[hover] : null;
  const hoverX = hover != null ? x(hover) : 0;

  return (
    <div className="grass-chart-wrap">
      <svg
        ref={svgRef}
        viewBox={`0 0 ${w} ${h}`}
        className="grass-chart-svg"
        role="img"
        aria-label="Aufwuchs: Trockenmasse-Ertrag und Rohprotein im Jahresverlauf"
        onPointerMove={onMove}
        onPointerLeave={() => setHover(null)}
      >
        {[0, 0.5, 1].map((f) => {
          const yy = padT + innerH - f * innerH;
          return (
            <g key={f}>
              <line x1={padL} y1={yy} x2={w - padR} y2={yy} className="chart-grid" />
              <text x={padL - 5} y={yy + 3} className="chart-axis" textAnchor="end">
                {fmtNum(f * maxYield, 1)}
              </text>
            </g>
          );
        })}
        {[10, 17, 24].map((v) => (
          <text
            key={v}
            x={w - padR + 5}
            y={yProtein(v) + 3}
            className="chart-axis protein"
            textAnchor="start"
          >
            {v}
          </text>
        ))}
        {ticks.map((t) => (
          <g key={`${t.i}-${t.label}`}>
            <line
              x1={x(t.i)}
              y1={padT}
              x2={x(t.i)}
              y2={padT + innerH}
              className="chart-tick"
            />
            <text x={x(t.i)} y={h - 8} className="chart-axis" textAnchor="middle">
              {t.label}
            </text>
          </g>
        ))}
        {markers.map((m, i) => (
          <g key={`${m.kind}-${i}`}>
            <line
              x1={x(m.i)}
              y1={padT - 2}
              x2={x(m.i)}
              y2={padT + innerH}
              className={m.kind === "cut" ? "chart-cut" : "chart-season"}
            />
            <text
              x={x(m.i) + 2}
              y={padT - 6}
              className={m.kind === "cut" ? "chart-cut-label" : "chart-season-label"}
            >
              {m.label}
            </text>
          </g>
        ))}
        <path d={proteinActual} className="chart-line protein" fill="none" />
        {proteinForecast && (
          <path d={proteinForecast} className="chart-line protein forecast" fill="none" />
        )}
        <path d={yieldActual} className="chart-line yield" fill="none" />
        {yieldForecast && (
          <path d={yieldForecast} className="chart-line yield forecast" fill="none" />
        )}
        {hovered && (
          <g>
            <line
              x1={hoverX}
              y1={padT}
              x2={hoverX}
              y2={padT + innerH}
              className="chart-hover-line"
            />
            {hovered.yield_tha != null && (
              <circle
                cx={hoverX}
                cy={yYield(hovered.yield_tha)}
                r={3.2}
                className="chart-dot yield"
              />
            )}
            {hovered.protein_pct != null && (
              <circle
                cx={hoverX}
                cy={yProtein(hovered.protein_pct)}
                r={3.2}
                className="chart-dot protein"
              />
            )}
          </g>
        )}
      </svg>
      {hovered && (
        <div
          className="grass-chart-tip"
          style={{ left: `${Math.min(78, Math.max(2, (hoverX / w) * 100))}%` }}
        >
          <strong>
            {fmtDate(hovered.date)}
            {hovered.forecast ? " (Fortschreibung)" : ""}
          </strong>
          <span>TM {fmtNum(hovered.yield_tha, 1)} t/ha</span>
          <span>Rohprotein {fmtNum(hovered.protein_pct, 1)} %</span>
        </div>
      )}
      <div className="grass-legend">
        <span>
          <i className="swatch yield" /> TM-Ertrag (t/ha)
        </span>
        <span>
          <i className="swatch protein" /> Rohprotein (%)
        </span>
        <span>
          <i className="swatch forecast" /> Fortschreibung
        </span>
        <span>
          <i className="swatch cut" /> Schnitt
        </span>
      </div>
    </div>
  );
}

function CutRows({ cuts }: { cuts: GrassCut[] }) {
  const maxYield = Math.max(1, ...cuts.map((c) => c.yield_tha ?? 0));
  return (
    <div className="cut-rows">
      {cuts.map((cut, i) => {
        const status = cutStatus(cut);
        return (
          <div key={cut.id ?? `${cut.date}-${i}`} className="cut-row">
            <div className="cut-row-head">
              <strong>{i + 1}. Schnitt</strong>
              <span className="muted small">{fmtDate(cut.date)}</span>
              <span className={`cut-badge ${status.cls}`}>{status.text}</span>
            </div>
            <div className="cut-bar-line">
              <div className="cut-bar-track">
                <div
                  className="cut-bar"
                  style={{ width: `${((cut.yield_tha ?? 0) / maxYield) * 100}%` }}
                />
              </div>
              <span className="cut-val">{fmtNum(cut.yield_tha, 1)} t/ha</span>
            </div>
            <div className="cut-protein muted small">Rohprotein {fmtNum(cut.protein_pct, 1)} %</div>
          </div>
        );
      })}
    </div>
  );
}

export default function Grassland({ fieldId, landUse, refreshKey, onChanged }: Props) {
  const [payload, setPayload] = useState<GrasslandPayload | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"aufwuchs" | "schnitte" | "tagebuch">("aufwuchs");
  const [newDate, setNewDate] = useState("");
  const [diaryYear, setDiaryYear] = useState<number | null>(null);

  useEffect(() => {
    if (landUse !== "gruenland") {
      setPayload(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError("");
    api
      .grassland(fieldId)
      .then((p) => {
        if (!cancelled) setPayload(p);
      })
      .catch((e) => {
        if (!cancelled) setError(errMsg(e));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [fieldId, landUse, refreshKey]);

  useEffect(() => {
    setTab("aufwuchs");
    setDiaryYear(null);
    setNewDate("");
  }, [fieldId]);

  if (landUse !== "gruenland") return null;

  const run = async (fn: () => Promise<{ grassland: GrasslandPayload }>): Promise<boolean> => {
    setBusy(true);
    setError("");
    try {
      const res = await fn();
      setPayload(res.grassland);
      onChanged?.();
      return true;
    } catch (e) {
      setError(errMsg(e));
      return false;
    } finally {
      setBusy(false);
    }
  };

  const head = (
    <div className="card-head">
      <h3>Grünland-Monitoring</h3>
      <span className="muted small">NDVI + Gradtage · Schätzung</span>
    </div>
  );

  if (loading && !payload) {
    return (
      <section className="card grass-card">
        {head}
        <p className="muted">Lade Grünland-Daten…</p>
      </section>
    );
  }

  if (error && !payload) {
    return (
      <section className="card grass-card">
        {head}
        <p className="flag">{error}</p>
      </section>
    );
  }

  if (!payload || !payload.available) {
    return (
      <section className="card grass-card">
        {head}
        <p className="muted">
          {payload?.reason === "not_analysed"
            ? "Noch keine Satellitenaufnahmen. „Satelliten-Analyse starten“ – danach erscheinen Ertrag, Rohprotein, Schnitte und das Erntetagebuch."
            : "Für dieses Feld liegen noch keine Grünland-Daten vor."}
        </p>
      </section>
    );
  }

  const current = payload.current!;
  const year = payload.year!;
  const prev = payload.previous_year;
  const cuts = payload.cuts ?? [];
  const currentCuts = cuts.filter((c) => c.year === year.year);
  const yearsWithCuts = Array.from(
    new Set([year.year, ...cuts.map((c) => c.year)])
  ).sort((a, b) => b - a);
  const wantedYear = diaryYear ?? year.year;
  const shownYear = yearsWithCuts.includes(wantedYear) ? wantedYear : year.year;
  const shownCuts = cuts.filter((c) => c.year === shownYear);
  const windowState = current.harvest_window.state;
  const flags = payload.flags ?? [];
  const currentAge = daysSince(current.date) ?? current.age_days;
  const staleGrass = flags.includes("stale_grassland") || (currentAge != null && currentAge > 21);

  const summaryLine =
    current.last_cut_date != null
      ? `Seit letztem Schnitt (${shortDate(current.last_cut_date)}): ${current.days_since_cut ?? "–"} Tage · Zuwachs ${fmtNum(current.aufwuchs_tha, 1)} t/ha${current.gdd_since_cut != null ? ` · ${fmtNum(current.gdd_since_cut, 0)} °C-Tage` : ""}`
      : payload.season_start?.date
        ? `Seit Saisonbeginn (${shortDate(payload.season_start.date)}): Zuwachs ${fmtNum(current.aufwuchs_tha, 1)} t/ha`
        : "Noch kein Saisonbeginn erkannt.";

  return (
    <section className="card grass-card">
      {head}

      {flags.includes("weather_missing") && (
        <p className="flag">
          Wetterhistorie fehlt – Rohprotein und Schnittfenster sind ungenauer. Bitte „Analyse
          erneut“ starten.
        </p>
      )}
      {staleGrass && (
        <p className="flag">Letzte klare Aufnahme ist älter als 21 Tage.</p>
      )}
      {error && <p className="flag">{error}</p>}

      <div className="metrics grass-metrics">
        <div className="metric">
          <span className="metric-value">{fmtNum(current.yield_tha, 1)}</span>
          <span className="metric-unit">t/ha</span>
          <span className="metric-label">Akt. TM-Ertrag</span>
        </div>
        <div className="metric">
          <span className="metric-value">{fmtNum(year.yield_total_tha, 1)}</span>
          <span className="metric-unit">t/ha</span>
          <span className="metric-label">TM-Jahresertrag {year.year}</span>
        </div>
        <div className="metric">
          <span className="metric-value">{fmtNum(current.protein_pct, 1)}</span>
          <span className="metric-unit">%</span>
          <span className="metric-label">Rohprotein</span>
        </div>
        <div className="metric">
          <span className="metric-value">{year.cuts_count}</span>
          <span className="metric-unit">{year.cuts_count === 1 ? "Schnitt" : "Schnitte"}</span>
          <span className="metric-label">in {year.year}</span>
        </div>
      </div>

      <div className={`grass-window state-${windowState}`}>
        <div className="grass-window-head">
          <strong>{current.harvest_window.label}</strong>
          <span className="muted small">
            Rohprotein {fmtNum(current.protein_pct, 1)} % · Band {fmtNum(current.harvest_window.low_pct, 0)}–
            {fmtNum(current.harvest_window.high_pct, 0)} %
          </span>
        </div>
        <p className="muted small">{current.harvest_window.text}</p>
        {current.harvest_window.days_to_window != null && (
          <p className="muted small">
            Schnittfenster öffnet in ca. {current.harvest_window.days_to_window} Tagen (Ziel ≈{" "}
            {fmtNum(current.harvest_window.target_pct, 0)} % Rohprotein).
          </p>
        )}
      </div>

      <div className="grass-tabs" role="tablist" aria-label="Grünland-Ansichten">
        {TABS.map(([key, label]) => (
          <button
            key={key}
            role="tab"
            aria-selected={tab === key}
            className={tab === key ? "grass-tab active" : "grass-tab"}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "aufwuchs" && (
        <div className="grass-pane">
          <GrassChart payload={payload} />
          <p className="muted small grass-summary">{summaryLine}</p>
          <p className="muted small">
            Aufwuchs = geschätzter Trockenmasse-Zuwachs seit dem letzten Schnitt bzw.
            Saisonbeginn. Gestrichelter Abschnitt: 7-Tage-Fortschreibung. Stand der letzten
            Aufnahme: {fmtDate(current.date)} ({currentAge} {currentAge === 1 ? "Tag" : "Tage"} alt).
          </p>
        </div>
      )}

      {tab === "schnitte" && (
        <div className="grass-pane">
          <div className="grass-split">
            <div>
              <h4>Schnitte {year.year}</h4>
              {currentCuts.length > 0 ? (
                <CutRows cuts={currentCuts} />
              ) : (
                <p className="muted small">Noch keine Schnitte in {year.year} erkannt.</p>
              )}
            </div>
            <div className="grass-stats">
              <div>
                <span className="muted small">Ø Ertrag</span>
                <strong>{fmtNum(year.avg_yield_tha, 1)} t/ha</strong>
              </div>
              <div>
                <span className="muted small">Ø Rohprotein</span>
                <strong>{fmtNum(year.avg_protein_pct, 1)} %</strong>
              </div>
              <div>
                <span className="muted small">Geerntet</span>
                <strong>{fmtNum(year.harvested_tha, 1)} t/ha</strong>
              </div>
              <div>
                <span className="muted small">Jahresertrag</span>
                <strong>{fmtNum(year.yield_total_tha, 1)} t/ha</strong>
              </div>
            </div>
          </div>
          {prev && (prev.cuts_count > 0 || prev.yield_total_tha != null) ? (
            <div className="grass-prev">
              <strong>Vorjahr {year.year - 1}:</strong> {prev.cuts_count} Schnitte · Ø{" "}
              {fmtNum(prev.avg_yield_tha, 1)} t/ha · Ø {fmtNum(prev.avg_protein_pct, 1)} %
              Rohprotein · {fmtNum(prev.yield_total_tha, 1)} t/ha
            </div>
          ) : (
            <p className="muted small">Keine Vergleichsdaten aus dem Vorjahr.</p>
          )}
          <p className="muted small">
            Schnitt-TM = geschätzte Trockenmasse vor dem Schnitt minus Restbestand danach
            (NDVI). Jahresertrag = geerntete Schnitte + laufender Aufwuchs.
          </p>
        </div>
      )}

      {tab === "tagebuch" && (
        <div className="grass-pane">
          <div className="diary-season">
            <span>
              <Sprout size={15} aria-hidden="true" /> Vegetationsbeginn {year.year}:{" "}
              <strong>
                {payload.season_start?.date ? fmtDate(payload.season_start.date) : "nicht erkannt"}
              </strong>
              {payload.season_start?.source === "ndvi"
                ? " (NDVI)"
                : payload.season_start?.source === "weather"
                  ? " (Temperatur)"
                  : ""}
            </span>
            {yearsWithCuts.length > 1 && (
              <select
                value={shownYear}
                onChange={(e) => setDiaryYear(Number(e.target.value))}
                aria-label="Jahr im Erntetagebuch"
                className="grass-year-select"
              >
                {yearsWithCuts.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </select>
            )}
          </div>

          {shownCuts.length === 0 ? (
            <p className="muted small">Noch keine Schnitte eingetragen.</p>
          ) : (
            <ul className="diary-list">
              {shownCuts.map((cut) => {
                const status = cutStatus(cut);
                return (
                  <li key={cut.id} className="diary-row">
                    <input
                      type="date"
                      value={cut.date}
                      max={todayIso()}
                      disabled={busy}
                      aria-label={`Datum Schnitt ${shortDate(cut.date)}`}
                      onChange={(e) => {
                        const date = e.target.value;
                        if (date && date !== cut.date) {
                          run(() => api.patchCut(fieldId, cut.id, { date }));
                        }
                      }}
                    />
                    <span className="diary-yield muted small">
                      {fmtNum(cut.yield_tha, 1)} t/ha · {fmtNum(cut.protein_pct, 1)} % RP
                    </span>
                    <span className={`cut-badge ${status.cls}`}>{status.text}</span>
                    <span className="diary-actions">
                      {!cut.confirmed && cut.source === "auto" && (
                        <button
                          className="icon-btn"
                          title="Schnitt bestätigen"
                          aria-label="Schnitt bestätigen"
                          disabled={busy}
                          onClick={() =>
                            run(() => api.patchCut(fieldId, cut.id, { confirmed: true }))
                          }
                        >
                          <Check size={16} aria-hidden="true" />
                        </button>
                      )}
                      <button
                        className="icon-btn danger"
                        title="Schnitt löschen"
                        aria-label="Schnitt löschen"
                        disabled={busy}
                        onClick={() => {
                          if (window.confirm(`Schnitt vom ${fmtDate(cut.date)} wirklich löschen?`)) {
                            run(() => api.deleteCut(fieldId, cut.id));
                          }
                        }}
                      >
                        <X size={16} aria-hidden="true" />
                      </button>
                    </span>
                  </li>
                );
              })}
            </ul>
          )}

          <form
            className="diary-add"
            onSubmit={(e) => {
              e.preventDefault();
              if (!newDate || busy) return;
              run(() => api.addCut(fieldId, newDate)).then((ok) => {
                if (ok) setNewDate("");
              });
            }}
          >
            <input
              type="date"
              value={newDate}
              onChange={(e) => setNewDate(e.target.value)}
              max={todayIso()}
              aria-label="Datum für neuen Schnitt"
              disabled={busy}
            />
            <button type="submit" disabled={!newDate || busy}>
              {busy ? "Speichert…" : "Schnitt hinzufügen"}
            </button>
          </form>

          <p className="muted small">
            Automatisch erkannte Schnitte (NDVI-Abfall) sind Schätzungen — Datum prüfen,
            bestätigen oder korrigieren. Änderungen fließen sofort in Ertrag und Rohprotein ein;
            unbestätigte Auto-Schnitte werden bei der nächsten Analyse neu erkannt.
          </p>
        </div>
      )}

      <details className="grass-info">
        <summary>Wie werden Ertrag und Rohprotein geschätzt?</summary>
        <p className="muted small">
          Trockenmasse (TM) aus dem NDVI: 6,5 · clip((NDVI − 0,15) / 0,65, 0, 1,25)
          <sup>1,15</sup> t/ha. Rohprotein sinkt mit der Wärmesumme seit dem letzten Schnitt
          (Gradtage Basis 5 °C): clip(26 − 0,015 · GDD, 10, 24) %. Das Schnittfenster liegt
          orientierend bei 16–20 % Rohprotein. Automatische Schnitte werden über einen
          NDVI-Abfall zwischen zwei Aufnahmen erkannt (Mitte des Zeitfensters).
        </p>
        <p className="muted small">
          Transparente Heuristik aus Sentinel-2-NDVI und Open-Meteo-Temperaturen — kein
          trainiertes Ertragsmodell wie bei SatGrass. Düngung, Bestandszusammensetzung, Weide
          und Teilflächen-Mahd verschieben die Werte. Bitte als Orientierung behandeln und vor
          betrieblichen Entscheidungen prüfen.
        </p>
      </details>
    </section>
  );
}
