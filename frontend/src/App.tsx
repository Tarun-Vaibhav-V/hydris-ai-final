import { useEffect, useMemo, useState } from "react";
import MapView from "./components/MapView";
import RiskCard from "./components/RiskCard";
import DriverPanel from "./components/DriverPanel";
import AddSiteModal from "./components/AddSiteModal";
import NewsPanel from "./components/NewsPanel";
import PortfolioView from "./components/PortfolioView";
import PwiView from "./components/PwiView";
import CopilotView from "./components/CopilotView";
import { TopNav, SearchBar, LayerSelector, Legend, BasemapToggle, FuturePanel, WeightsPanel } from "./components/Panels";
import { loadBasins, loadSites, loadFutures, getRiskCache, fetchSubbasins } from "./lib/data";
import type { BasinFeature, Site } from "./lib/data";
import { LAYERS } from "./lib/risk";
import "./styles/tokens.css";
import "./styles/app.css";

export default function App() {
  const [basins, setBasins] = useState<BasinFeature[]>([]);
  const [sites, setSites] = useState<Site[]>([]);
  const [futures, setFutures] = useState<Record<number, any>>({});
  const [view, setView] = useState<"map" | "portfolio" | "pwi" | "copilot">("map");
  const [layerId, setLayerId] = useState("overall");
  const [basemap, setBasemap] = useState<"dark" | "light" | "sat">("dark");
  const [selected, setSelected] = useState<Site | null>(null);
  const [cache, setCache] = useState<any | null>(null);
  const [explainRisk, setExplainRisk] = useState<string | null>(null);
  const [showFuture, setShowFuture] = useState(false);
  const [showWeights, setShowWeights] = useState(false);
  const [flyTo, setFlyTo] = useState<{ lat: number; lng: number } | null>(null);
  // custom-weights override for the selected site (Gate 5: live recolor)
  const [customOverall, setCustomOverall] = useState<number | null>(null);
  // factory input flow
  const [addOpen, setAddOpen] = useState(false);
  const [pickMode, setPickMode] = useState(false);
  const [picked, setPicked] = useState<{ lat: number; lng: number } | null>(null);
  // local news + finer sub-basins
  const [showNews, setShowNews] = useState(false);
  const [subbasins, setSubbasins] = useState<any | null>(null);
  const [subsLoading, setSubsLoading] = useState(false);

  useEffect(() => {
    loadBasins().then(setBasins);
    loadSites().then(setSites);
    loadFutures().then(setFutures);
  }, []);

  const reload = () => {
    loadBasins().then(setBasins);
    loadSites().then(setSites);
    loadFutures().then(setFutures);
  };

  // portfolio row click -> open the site on the map
  const drillTo = (s: Site) => {
    setView("map");
    setSelected(s);
    setFlyTo({ lat: s.lat, lng: s.lng });
  };

  useEffect(() => {
    setCache(null); setExplainRisk(null); setShowFuture(false); setShowWeights(false);
    setCustomOverall(null); setShowNews(false); setSubbasins(null);
    if (selected) {
      getRiskCache(selected.pfaf_id).then(setCache);
      setSubsLoading(true);
      fetchSubbasins(selected.lat, selected.lng)
        .then(setSubbasins)
        .finally(() => setSubsLoading(false));
    }
  }, [selected]);

  const layer = LAYERS.find((l) => l.id === layerId)!;

  const basinByPfaf = useMemo(() => {
    const m: Record<string, Record<string, any>> = {};
    basins.forEach((b) => { if (b.properties.pfaf_id != null) m[String(b.properties.pfaf_id)] = b.properties; });
    return m;
  }, [basins]);

  const siteOverall = useMemo(() => {
    const m: Record<string, number | null> = {};
    sites.forEach((s) => { m[s.id] = s.pfaf_id != null ? basinByPfaf[String(s.pfaf_id)]?.overall ?? null : null; });
    if (selected && customOverall !== null) m[selected.id] = customOverall; // live reweight recolor
    return m;
  }, [sites, basinByPfaf, selected, customOverall]);

  // custom weights recolor the selected basin's Overall layer too
  const basinsForMap = useMemo(() => {
    if (!selected || customOverall === null || selected.pfaf_id == null) return basins;
    return basins.map((b) =>
      String(b.properties.pfaf_id) === String(selected.pfaf_id)
        ? { ...b, properties: { ...b.properties, overall: customOverall } }
        : b
    );
  }, [basins, selected, customOverall]);

  const selectedProps = selected && selected.pfaf_id != null ? basinByPfaf[String(selected.pfaf_id)] ?? {} : {};

  return (
    <div style={{ position: "relative", height: "100%", overflow: "hidden" }}>
      <MapView
        basins={basinsForMap} sites={sites} siteOverall={siteOverall}
        layerProp={layer.prop} basemap={basemap} flyTo={flyTo}
        subbasins={subbasins} pickMode={pickMode}
        onPick={(lat, lng) => setPicked({ lat, lng })}
        onSelect={(s) => setSelected(s)}
      />

      {view === "portfolio" && (
        <PortfolioView
          sites={sites} basinByPfaf={basinByPfaf} futures={futures}
          onDrill={drillTo} onReload={reload}
        />
      )}

      {view === "pwi" && <PwiView selectedSite={selected ? { name: selected.name, lat: selected.lat, lng: selected.lng } : null} />}

      {view === "copilot" && <CopilotView />}

      <TopNav view={view} onView={setView} />

      {view === "map" && <>
      <SearchBar onGo={(p) => setFlyTo({ lat: p.lat, lng: p.lng })} />
      <LayerSelector layerId={layerId} onChange={setLayerId} />
      <BasemapToggle value={basemap} onChange={setBasemap} />
      <Legend layerLabel={layer.label} />

      {selected && (
        <div className="right-stack">
          <RiskCard
            site={selected} cache={cache} basinProps={selectedProps}
            onExplain={(r) => setExplainRisk(r)} onClose={() => setSelected(null)}
          />
          <div style={{ display: "flex", gap: 6 }}>
            <button onClick={() => setShowFuture(!showFuture)} style={{ flex: 1, fontSize: 11 }}>
              {showFuture ? "Hide" : "Show"} 2030/2050
            </button>
            <button onClick={() => setShowWeights(!showWeights)} style={{ flex: 1, fontSize: 11 }}>
              {showWeights ? "Hide" : "Custom"} weights
            </button>
            <button onClick={() => setShowNews(!showNews)} style={{ flex: 1, fontSize: 11 }}>
              📰 Local news
            </button>
          </div>
          {subsLoading && (
            <div style={{ fontSize: 10, color: "var(--faint)", textAlign: "center" }}>
              loading level-9 sub-basins…
            </div>
          )}
          {showFuture && (
            <FuturePanel site={selected}
              baselineScarcity={cache?.profile?.bws?.score ?? selectedProps.bws ?? null}
              onClose={() => setShowFuture(false)} />
          )}
          {showWeights && (
            <WeightsPanel site={selected} onResult={setCustomOverall}
              onClose={() => { setShowWeights(false); setCustomOverall(null); }} />
          )}
        </div>
      )}

      {selected && explainRisk && (
        <DriverPanel site={selected} risk={explainRisk} onClose={() => setExplainRisk(null)} />
      )}
      {selected && showNews && !explainRisk && (
        <NewsPanel site={selected} onClose={() => setShowNews(false)} />
      )}

      {/* factory input */}
      <button className="primary fab" title="Add factory site" onClick={() => setAddOpen(true)}>＋</button>
      {addOpen && (
        <AddSiteModal
          pick={picked}
          onPickMode={(on) => { setPickMode(on); if (!on) setPicked(null); }}
          onDone={reload}
          onClose={() => { setAddOpen(false); setPickMode(false); setPicked(null); }}
        />
      )}

      <div className="attribution">
        WRI Aqueduct 4.0 · Google Earth Engine · CHIRPS · GLDAS · GRACE · SMAP · HydroSHEDS · GHSL — free with attribution
      </div>
      </>}
    </div>
  );
}
