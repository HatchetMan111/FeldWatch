import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { WifiOff } from "lucide-react";
import {
  Anomaly,
  api,
  DemandPayload,
  errMsg,
  FieldOverview,
  FieldSummary,
  SeriesPoint,
} from "./api";
import Map from "./Map";
import Timeline from "./Timeline";
import Demand from "./Demand";
import Weather from "./Weather";
import Method from "./Method";
import Series from "./Series";
import FieldList from "./FieldList";
import Overview from "./Overview";
import Anomalies from "./Anomalies";
import Grassland from "./Grassland";
import { Frame } from "./frames";
import { parseDateOnly } from "./dates";

export function formatHa(areaM2: number): string {
  const ha = areaM2 / 10000;
  return `${ha.toLocaleString("de-DE", { maximumFractionDigits: 2 })} ha`;
}

export function formatDate(iso: string): string {
  const parsed = parseDateOnly(iso);
  return (parsed ?? new Date(iso)).toLocaleDateString("de-DE");
}

export default function App() {
  const [config, setConfig] = useState({ basemap: "local", state: "none", attribution: [] as string[] });
  const [fields, setFields] = useState<FieldSummary[]>([]);
  const [selected, setSelected] = useState<FieldSummary | null>(null);
  const [draft, setDraft] = useState<GeoJSON.Polygon | GeoJSON.MultiPolygon | null>(null);
  const [error, setError] = useState("");
  const [hint, setHint] = useState("");
  const [frames, setFrames] = useState<Frame[]>([]);
  const [series, setSeries] = useState<SeriesPoint[]>([]);
  const [anomalies, setAnomalies] = useState<Anomaly[]>([]);
  const [demand, setDemand] = useState<DemandPayload>({ status: "unavailable" });
  const [pos, setPos] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [runningId, setRunningId] = useState<number | null>(null);
  const [progress, setProgress] = useState({ done: 0, total: 0 });
  const [view, setView] = useState<"map" | "fields">("map");
  const [overviewFields, setOverviewFields] = useState<FieldOverview[]>([]);
  const [overviewLoaded, setOverviewLoaded] = useState(false);
  const [online, setOnline] = useState(() =>
    typeof navigator === "undefined" ? true : navigator.onLine
  );
  const [jobError, setJobError] = useState("");
  const [query, setQuery] = useState("");
  const [place, setPlace] = useState("");
  const [focus, setFocus] = useState<{ lon: number; lat: number } | null>(null);
  const [newName, setNewName] = useState("");
  const [newLandUse, setNewLandUse] = useState<"acker" | "gruenland">("acker");
  const [saving, setSaving] = useState(false);
  const selectSeq = useRef(0);

  const index = Math.floor(pos);
  const t = pos - index;

  useEffect(() => {
    api.config().then(setConfig).catch((e) => setError(errMsg(e)));
    api.fields()
      .then((r) => setFields(r.fields))
      .catch((e) => setError(errMsg(e)));
  }, []);

  useEffect(() => {
    const update = () => setOnline(navigator.onLine);
    update();
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);

  const pick = useCallback(async (lon: number, lat: number) => {
    setError("");
    try {
      const hit = await api.resolve(lat, lon);
      if (hit.found && hit.geometry) {
        setDraft(hit.geometry as GeoJSON.Polygon | GeoJSON.MultiPolygon);
        setNewName("");
        setHint("");
      } else {
        setHint('Kein Feldblock gefunden. Nutze „Feld zeichnen" und setze mindestens 3 Punkte.');
      }
    } catch (e) {
      setError(errMsg(e));
    }
  }, []);

  const doSearch = async (event: React.FormEvent) => {
    event.preventDefault();
    if (query.trim().length < 2) return;
    setError("");
    try {
      const hit = await api.geocode(query.trim());
      if (hit.found && hit.lon != null && hit.lat != null) {
        setFocus({ lon: hit.lon, lat: hit.lat });
        setPlace(hit.label ?? "");
      } else {
        setPlace("Nichts gefunden – Ort oder PLZ anders versuchen");
      }
    } catch (e) {
      setError(errMsg(e));
    }
  };

  const loadResults = async (id: number, seq?: number) => {
    const my = seq ?? ++selectSeq.current;
    const [fr, dm, se] = await Promise.all([api.frames(id), api.demand(id), api.series(id)]);
    // Schneller Feldwechsel: veraltete Antwort darf die neue Auswahl nicht überschreiben.
    if (my !== selectSeq.current) return;
    setFrames(fr.frames);
    setDemand(dm);
    setSeries(se.series);
    setAnomalies(se.anomalies);
    // Neueste Aufnahme zeigen (Zeitachse laeuft rueckwaerts zur aeltesten).
    setPos(fr.frames.length > 0 ? fr.frames.length - 1 : 0);
    setPlaying(false);
  };

  const loadOverview = useCallback(async () => {
    try {
      const r = await api.overview();
      setOverviewFields(r.fields);
    } catch {
      /* Übersicht bleibt beim letzten Stand */
    } finally {
      setOverviewLoaded(true);
    }
  }, []);

  // Übersicht schon beim Start laden, damit der Wechsel auf „Übersicht“ nicht
  // kurz „Noch keine Felder“ zeigt.
  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  const analyse = async (id: number) => {
    setJobError("");
    setProgress({ done: 0, total: 0 });
    setRunningId(id);
    try {
      await api.refresh(id);
    } catch (e) {
      setJobError(errMsg(e));
      setRunningId(null);
    }
  };

  useEffect(() => {
    if (runningId == null) return;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const st = await api.status(runningId);
        if (cancelled) return;
        setProgress({ done: st.done, total: st.total });
        if (st.running) return;
        window.clearInterval(timer);
        setRunningId(null);
        if (st.error) {
          setJobError(st.error);
        } else if (selected?.id === runningId) {
          await loadResults(runningId);
        }
        const list = await api.fields();
        setFields(list.fields);
        const updated = list.fields.find((f) => f.id === runningId);
        if (updated) {
          setSelected((s) => (s && s.id === updated.id ? { ...s, ...updated } : s));
        }
        await loadOverview();
      } catch (e) {
        setJobError(errMsg(e));
      }
    }, 2000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runningId, selected, loadOverview]);

  const draftIsNew =
    draft != null &&
    (selected == null || JSON.stringify(draft) !== JSON.stringify(selected.geometry));

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!draft || saving) return;
    const name = newName.trim() || `Feld ${fields.length + 1}`;
    setSaving(true);
    setError("");
    try {
      const { id } = await api.create(name, draft, newLandUse);
      const list = await api.fields();
      setFields(list.fields);
      setDraft(null);
      setNewName("");
      setNewLandUse("acker");
      setHint("");
      const created = list.fields.find((f) => f.id === id) ?? null;
      setSelected(created);
      setFrames([]);
      setSeries([]);
      setAnomalies([]);
      setDemand({ status: "unavailable" });
      if (created) await analyse(id);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setSaving(false);
    }
  };

  const select = async (f: FieldSummary) => {
    const seq = ++selectSeq.current;
    setSelected(f);
    setDraft(f.geometry as GeoJSON.Polygon | GeoJSON.MultiPolygon);
    setJobError("");
    setError("");
    try {
      const st = await api.status(f.id);
      if (seq !== selectSeq.current) return;
      if (st.running) {
        setRunningId(f.id);
        setProgress({ done: st.done, total: st.total });
      } else {
        setRunningId(null);
        await loadResults(f.id, seq);
      }
    } catch (e) {
      if (seq === selectSeq.current) setError(errMsg(e));
    }
  };

  const openFromOverview = async (id: number) => {
    const f = fields.find((x) => x.id === id) ?? overviewFields.find((x) => x.id === id);
    if (f) {
      await select(f);
      setView("map");
    }
  };

  const rename = async (id: number, name: string) => {
    setError("");
    try {
      const updated = await api.rename(id, name);
      setFields((list) => list.map((f) => (f.id === id ? { ...f, ...updated } : f)));
      if (selected?.id === id) setSelected((s) => (s ? { ...s, ...updated } : s));
    } catch (e) {
      setError(errMsg(e));
    }
  };

  const changeLandUse = async (id: number, land_use: string) => {
    setError("");
    try {
      const updated = await api.updateField(id, { land_use });
      setFields((list) => list.map((f) => (f.id === id ? { ...f, ...updated } : f)));
      setSelected((s) => (s && s.id === id ? { ...s, ...updated } : s));
      await loadOverview();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  const remove = async (f: FieldSummary) => {
    if (!window.confirm(`„${f.name}" wirklich löschen? Alle Aufnahmen gehen verloren.`)) return;
    setError("");
    try {
      await api.remove(f.id);
      const list = await api.fields();
      setFields(list.fields);
      if (selected?.id === f.id) {
        setSelected(null);
        setDraft(null);
        setFrames([]);
        setSeries([]);
        setAnomalies([]);
        setDemand({ status: "unavailable" });
        setPlaying(false);
        setRunningId(null);
        setOverviewFields((list) => list.filter((x) => x.id !== f.id));
      }
    } catch (e) {
      setError(errMsg(e));
    }
  };

  useEffect(() => {
    if (!playing || frames.length < 2) return;
    const timer = window.setInterval(() => {
      setPos((p) => {
        const next = p + 0.05;
        return next > frames.length - 1 ? 0 : next;
      });
    }, 120);
    return () => window.clearInterval(timer);
  }, [playing, frames.length]);

  const fieldsSorted = useMemo(
    () => [...fields].sort((a, b) => a.name.localeCompare(b.name, "de")),
    [fields]
  );

  return (
    <div className={view === "map" ? "app map-view" : "app"}>
      <header>
        <div className="brand">
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <rect width="32" height="32" rx="7" fill="var(--accent)" />
            <path
              d="M16 25V13M16 13c0-4 3-6 7-6 0 4-3 6-7 6Zm0 0c0-4-3-6-7-6 0 4 3 6 7 6Z"
              stroke="#07120a"
              strokeWidth="2.4"
              fill="none"
              strokeLinecap="round"
            />
          </svg>
          <strong>FieldWatch</strong>
        </div>
        <form className="search" onSubmit={doSearch}>
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="PLZ, Ort oder Adresse suchen…"
            aria-label="PLZ, Ort oder Adresse"
          />
          <button type="submit" disabled={!online}>Suchen</button>
        </form>
        <nav className="view-nav" aria-label="Ansicht">
          <button
            className={view === "map" ? "active" : ""}
            onClick={() => {
              setPlaying(false);
              setView("map");
            }}
          >
            Karte
          </button>
          <button
            className={view === "fields" ? "active" : ""}
            onClick={() => {
              setPlaying(false);
              setView("fields");
              loadOverview();
              api
                .fields()
                .then((r) => setFields(r.fields))
                .catch(() => {
                  /* Liste bleibt beim letzten Stand */
                });
            }}
          >
            Übersicht{fields.length > 0 ? ` (${fields.length})` : ""}
          </button>
        </nav>
        <span
          className={config.state === "none" ? "chip state-none" : "chip"}
          title={config.state === "none" ? "kein Bundesland" : `Bundesland: ${config.state}`}
        >
          {config.state === "none" ? "kein Bundesland" : config.state}
        </span>
      </header>
      {!online && (
        <p className="flag banner offline-banner" role="status">
          <WifiOff size={16} aria-hidden="true" />
          Offline: Sentinel-2, Open-Meteo und die Ortssuche brauchen Internet. Analyse, Speichern
          und Aktualisieren sind erst nach Verbindung wieder möglich.
        </p>
      )}
      {error && (
        <p className="flag banner global-banner" role="alert">
          {error}
        </p>
      )}
      {view === "fields" ? (
        <main className="overview-main">
          {jobError && <p className="flag banner">Analyse fehlgeschlagen: {jobError}</p>}
          <Overview
            fields={overviewFields}
            selectedId={selected?.id ?? null}
            runningId={runningId}
            progress={progress}
            loading={!overviewLoaded}
            online={online}
            onOpen={openFromOverview}
            onRerun={analyse}
            onDelete={remove}
          />
        </main>
      ) : (
        <main className="map-main">
        <Map
          basemap={config.basemap}
          geometry={
            draft ??
            ((selected?.geometry as GeoJSON.Polygon | GeoJSON.MultiPolygon | undefined) ?? null)
          }
          focus={focus}
          onPoint={pick}
          onPolygon={(g) => {
            setDraft(g);
            setNewName("");
            setHint("");
          }}
        />
        <aside className="side">
          <section className="side-block">
            <h3>Meine Felder</h3>
            {place && <p className="muted">{place}</p>}
            {fields.length === 0 && !draft && (
              <p className="muted">
                Noch kein Feld angelegt. Auf der Karte <strong>„Feld zeichnen"</strong> wählen,
                mindestens 3 Punkte um dein Feld setzen, dann unten speichern.
              </p>
            )}
            {hint && <p className="muted">{hint}</p>}
            <FieldList
              fields={fieldsSorted}
              selectedId={selected?.id ?? null}
              onSelect={select}
              onRename={rename}
              onDelete={remove}
            />
          </section>

          {draft && draftIsNew && (
            <form className="card save-card" onSubmit={save}>
              <h3>Feld speichern</h3>
              <input
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder={`Feld ${fields.length + 1}`}
                aria-label="Feldname"
                maxLength={120}
              />
              <select
                className="land-use-select"
                value={newLandUse}
                onChange={(e) => setNewLandUse(e.target.value as "acker" | "gruenland")}
                aria-label="Nutzung des Felds"
              >
                <option value="acker">Acker / Feldfrucht</option>
                <option value="gruenland">Grünland (Wiese, Weide)</option>
              </select>
              <button
                type="submit"
                disabled={saving || !online}
                title={!online ? "Offline – bitte Internetverbindung herstellen" : undefined}
              >
                {saving ? "Speichert…" : "Speichern & analysieren"}
              </button>
              <button type="button" className="ghost discard" onClick={() => setDraft(null)}>
                Verwerfen
              </button>
            </form>
          )}

          {selected && (
            <section className="card">
              <div className="card-head">
                <h3>{selected.name}</h3>
                <span className="muted">{formatHa(selected.area_m2)}</span>
              </div>
              {selected.last_obs && (
                <p className="muted small">
                  Letzte Aufnahme: {formatDate(selected.last_obs)} · {selected.obs_count}{" "}
                  {selected.obs_count === 1 ? "Szene" : "Szenen"}
                </p>
              )}
              <label className="land-use-row">
                <span className="muted small">Nutzung</span>
                <select
                  value={selected.land_use ?? "acker"}
                  onChange={(e) => changeLandUse(selected.id, e.target.value)}
                  aria-label="Nutzung des Felds"
                >
                  <option value="acker">Acker</option>
                  <option value="gruenland">Grünland</option>
                </select>
              </label>
              <button
                onClick={() => analyse(selected.id)}
                disabled={runningId === selected.id || !online}
                title={!online ? "Offline – bitte Internetverbindung herstellen" : undefined}
              >
                {runningId === selected.id ? "Analyse läuft…" : "Satelliten-Analyse starten"}
              </button>
              {runningId === selected.id && (
                <div className="progress">
                  <div
                    className="progress-bar"
                    style={{
                      width: progress.total > 0 ? `${(progress.done / progress.total) * 100}%` : "12%",
                    }}
                  />
                </div>
              )}
              {runningId === selected.id && (
                <p className="muted small">
                  {progress.total > 0
                    ? `Szenen ${progress.done}/${progress.total} gelesen`
                    : "Sentinel-2 wird gesucht…"}
                  {" · "}
                  {selected.land_use === "gruenland"
                    ? "Grünland: bis 84 Szenen, ca. 5–10 Minuten"
                    : "beim ersten Mal 2–6 Minuten"}
                  {", bitte Fenster offen lassen"}
                </p>
              )}
              {jobError && <p className="flag">Analyse fehlgeschlagen: {jobError}</p>}
              {runningId !== selected.id && frames.length === 0 && !jobError && (
                <p className="muted">Noch keine Aufnahmen: Analyse starten.</p>
              )}
            </section>
          )}

          {anomalies.length > 0 && <Anomalies items={anomalies} />}
          {selected && (
            <Grassland
              fieldId={selected.id}
              landUse={selected.land_use ?? "acker"}
              refreshKey={`${selected.id}:${selected.last_obs ?? ""}:${selected.obs_count}`}
              onChanged={loadOverview}
            />
          )}
          {selected && <Series series={series} />}
          {selected && <Demand payload={demand} />}
          {selected && <Weather payload={demand} />}
          <Method />
        </aside>
        </main>
      )}
      {view === "map" && (
        <Timeline
          frames={frames}
          index={Math.min(index, Math.max(frames.length - 1, 0))}
          t={t}
          onChange={(i, tt) => {
            setPos(i + tt);
            setPlaying(false);
          }}
          playing={playing}
          onToggle={() => setPlaying((p) => !p)}
        />
      )}
      <footer>{config.attribution.join(" · ")}</footer>
    </div>
  );
}
