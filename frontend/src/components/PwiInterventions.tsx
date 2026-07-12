import { useState } from "react";
import { pwiRecommend } from "../lib/data";

/* AI intervention planner (brief steps 14–17). Lazy: fetches only when the user
 * clicks Generate (it's an LLM call). Renders a phased roadmap + prioritized
 * intervention cards with duration, cost, PWI gain and basin-grounded rationale. */

const priColor: Record<string, string> = { High: "#d73027", Medium: "#fd8d3c", Low: "#66bd63" };

export default function PwiInterventions({ results, scope }: { results: any[]; scope: "site" | "portfolio" }) {
  const [data, setData] = useState<any | null | undefined>(undefined); // undefined=not run, null=failed
  const [busy, setBusy] = useState(false);

  const run = async () => {
    setBusy(true);
    setData(await pwiRecommend(results));
    setBusy(false);
  };

  if (data === undefined)
    return (
      <div className="pwi-card">
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
          <div>
            <div className="pwi-card-title" style={{ margin: 0 }}>AI intervention plan</div>
            <div style={{ fontSize: 11, color: "var(--muted)", marginTop: 4 }}>
              Interventions tailored to this {scope}'s gaps & live basin conditions — with duration, cost, impact and a roadmap.
            </div>
          </div>
          <button className="primary" onClick={run} disabled={busy} style={{ fontSize: 12 }}>
            {busy ? "Generating…" : "✨ Generate plan"}
          </button>
        </div>
      </div>
    );

  if (data === null)
    return <div className="pwi-card"><div style={{ fontSize: 12, color: "var(--faint)" }}>
      Planner unavailable — is the backend running? <button onClick={run} style={{ fontSize: 11, marginLeft: 8 }}>Retry</button>
    </div></div>;

  const recs = [...(data.recommendations ?? [])].sort((a, b) => (a.phase ?? 9) - (b.phase ?? 9));
  return (
    <div className="pwi-card">
      <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8, flexWrap: "wrap" }}>
        <span className="pwi-card-title" style={{ margin: 0 }}>AI intervention plan</span>
        <span className="pill" style={data.engine === "groq"
          ? { border: "1px solid var(--chip-computed)", color: "var(--chip-computed)", fontSize: 10 }
          : { border: "1px solid var(--chip-proxy)", color: "var(--chip-proxy)", fontSize: 10 }}>
          {data.engine === "groq" ? "✨ AI (Groq, grounded)" : "deterministic fallback"}
        </span>
        <button onClick={run} disabled={busy} style={{ marginLeft: "auto", fontSize: 11 }}>{busy ? "…" : "↻ Regenerate"}</button>
      </div>

      {data.narrative && <div style={{ fontSize: 12, color: "var(--text)", lineHeight: 1.6, marginBottom: 12 }}>{data.narrative}</div>}

      {/* roadmap phases */}
      {data.roadmap?.length > 0 && (
        <div className="pwi-roadmap">
          {data.roadmap.map((p: any) => (
            <div key={p.phase} className="pwi-phase">
              <div style={{ fontSize: 11, fontWeight: 700, color: "var(--accent)" }}>Phase {p.phase}</div>
              <div style={{ fontSize: 11, color: "var(--muted)", marginBottom: 4 }}>{p.focus}</div>
              <div style={{ fontSize: 10, color: "var(--faint)" }}>{(p.items ?? []).length} intervention(s)</div>
            </div>
          ))}
        </div>
      )}

      {/* recommendation cards */}
      <div style={{ marginTop: 12 }}>
        {recs.map((r: any, i: number) => (
          <div key={i} className="pwi-rec">
            <div style={{ display: "flex", alignItems: "baseline", gap: 8, flexWrap: "wrap" }}>
              <span className="pill" style={{ background: priColor[r.priority] ?? "var(--faint)", color: "#fff", fontSize: 10 }}>{r.priority}</span>
              <b style={{ fontSize: 13 }}>{r.intervention}</b>
              <span style={{ fontSize: 10, color: "var(--faint)" }}>{r.pillar} · {r.dimension}{scope === "portfolio" && r.site ? ` · ${r.site}` : ""}</span>
            </div>
            <div style={{ fontSize: 11, color: "var(--muted)", margin: "4px 0" }}>↳ {r.rationale}</div>
            <div className="pwi-rec-meta">
              <span>⏱ <b>{r.duration}</b></span>
              <span>💰 {r.cost_band}</span>
              <span style={{ color: "#5bd08a" }}>▲ +{r.est_pwi_gain_pct ?? "?"}% PWI</span>
              <span style={{ color: "var(--faint)" }}>phase {r.phase} · confidence {r.confidence}%</span>
            </div>
          </div>
        ))}
      </div>

      <div style={{ fontSize: 10, color: "var(--faint)", marginTop: 10 }}>{data.disclaimer}</div>
    </div>
  );
}
