"""Hydris GEE-compute service (Phase 2).

Thin FastAPI worker: Supabase holds all state; this service computes on cache
miss (GEE) and upserts results back. If GEE is down, cached demo sites keep
working — the frontend reads Supabase directly and only calls here on misses.
"""
import os

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import engine
import supa
from drivers import ENGINES
from explain import explain as groq_explain

import sys
try:
    from app.core.copilot import Copilot
    copilot_instance = Copilot()
    _copilot_ok = True
except Exception as e:
    print(f"Copilot init failed: {e}")
    _copilot_ok = False

app = FastAPI(title="Hydris GEE compute", version="0.1")
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])

_gee_ok = False


@app.on_event("startup")
def startup():
    global _gee_ok
    try:
        engine.init_ee()
        _gee_ok = True
    except Exception as e:  # degrade to Supabase-cache-only mode
        print(f"GEE init failed ({e}) - serving from Supabase cache only")


@app.get("/health")
def health():
    return {"ok": True, "gee": _gee_ok}


@app.get("/site")
def site(lat: float, lng: float, site_id: str | None = None):
    if not _gee_ok:
        raise HTTPException(503, "GEE unavailable - use cached sites from Supabase")
    prof = engine.get_site_profile(lat, lng)
    if prof is None:
        raise HTTPException(404, "no Aqueduct basin at this location")
    pwi = engine.derive_pwi_scores(prof)
    out = {"profile": prof, "pwi": pwi,
           "level": engine.classify_risk_level(prof["overall_gee"])}
    supa.upsert_risk_cache(prof["_meta"]["pfaf_id"], profile=prof, pwi=pwi)
    return out


class ReweightBody(BaseModel):
    lat: float
    lng: float
    ind_weights: dict | None = None
    group_weights: dict | None = None


@app.post("/reweight")
def reweight(body: ReweightBody):
    if not _gee_ok:
        raise HTTPException(503, "GEE unavailable")
    prof = engine.get_site_profile(body.lat, body.lng)
    if prof is None:
        raise HTTPException(404, "no basin")
    return engine.reweight(prof, body.ind_weights, body.group_weights)


@app.get("/future")
def future(pfaf_id: int, year: int = Query(50, enum=[30, 50, 80]),
           scenario: str = Query("bau", enum=["optimistic", "bau", "pessimistic"])):
    cached = supa.get_risk_cache(pfaf_id)
    key = f"{scenario}{year}"
    if cached and cached.get("future") and key in cached["future"]:
        return cached["future"][key]
    if not _gee_ok:
        raise HTTPException(503, "GEE unavailable and no cached projection")
    f = engine.get_future(pfaf_id, year, scenario)
    if f is None:
        raise HTTPException(404, "basin not in future table")
    supa.upsert_risk_cache(pfaf_id, future={key: f})
    return f


class PortfolioBody(BaseModel):
    sites: list[dict]


@app.post("/portfolio")
def portfolio(body: PortfolioBody):
    if not _gee_ok:
        raise HTTPException(503, "GEE unavailable")
    return engine.analyze_portfolio(body.sites)


@app.get("/search")
def search(q: str):
    if not _gee_ok:
        raise HTTPException(503, "GEE unavailable")
    r = engine.search_location(q)
    if r is None:
        raise HTTPException(404, "location not found")
    return r


@app.get("/drivers")
def drivers(risk: str = Query(..., enum=["drought", "groundwater", "flood"]),
            lat: float = 0, lng: float = 0, site_id: str | None = None):
    if site_id:
        cached = supa.get_driver_cache(site_id, risk)
        if cached:
            return cached
    if not _gee_ok:
        raise HTTPException(503, "GEE unavailable and no cached drivers for this site")
    res = ENGINES[risk](lat, lng)
    if res is None:
        raise HTTPException(404, "no basin")
    if site_id:
        supa.upsert_driver_cache(site_id, risk, res)
    return res


class ExplainBody(BaseModel):
    risk: str
    drivers: dict  # the driver-engine JSON for this site+risk


@app.post("/explain")
def explain(body: ExplainBody):
    return groq_explain(body.risk, body.drivers)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatBody(BaseModel):
    message: str
    history: list[ChatMessage] | None = None


@app.post("/chat")
def chat(body: ChatBody):
    if not _copilot_ok:
        raise HTTPException(503, "Copilot unavailable")
    
    history_dicts = []
    if body.history:
        history_dicts = [{"role": msg.role, "content": msg.content} for msg in body.history]
        
    try:
        res = copilot_instance.ask(body.message, history=history_dicts)
        return res
    except Exception as e:
        raise HTTPException(500, str(e))
# ---------- factory input: add a site end-to-end ----------

class SiteBody(BaseModel):
    name: str
    id: str | None = None
    lat: float
    lng: float


@app.post("/sites")
def add_site(body: SiteBody):
    """Factory input (name, id, lat/lng) -> basin resolve -> profile+PWI+futures
    cached -> basin polygon stored -> site persisted. The pin is fully live on return.
    Driver explainability computes lazily on first 'Why <risk>?' click (minutes)."""
    import time as _t

    import ee

    from seed import normalize_geometry

    if not _gee_ok:
        raise HTTPException(503, "GEE unavailable - cannot assess new sites right now")
    prof = engine.get_site_profile(body.lat, body.lng)
    if prof is None:
        raise HTTPException(404, "no Aqueduct basin at this location (ocean?)")
    pfaf = prof["_meta"]["pfaf_id"]
    site_id = body.id or f"U{int(_t.time()) % 100000}"

    pwi = engine.derive_pwi_scores(prof)
    fut = {f"bau{y}": engine.get_future(pfaf, y, "bau") for y in (30, 50)}
    supa.upsert_risk_cache(pfaf, profile=prof, future=fut, pwi=pwi)

    geom = (engine.AQ().filterBounds(ee.Geometry.Point([body.lng, body.lat]))
            .first().geometry().simplify(maxError=1000).getInfo())
    props = {f"{c}_score": prof[c]["score"] for c in engine.ALL_IND}
    props.update({"pfaf_id": pfaf, "w_awr_def_tot_score": prof["overall_gee"],
                  "w_awr_def_tot_cat": prof.get("overall_cat"),
                  "site_id": site_id, "name": body.name, "lat": body.lat, "lng": body.lng})
    supa.upsert_basin(pfaf, normalize_geometry(geom), props)

    site = {"id": site_id, "name": body.name, "lat": body.lat, "lng": body.lng, "pfaf_id": pfaf}
    supa.upsert_site(site)
    return {"site": site, "overall": prof["overall_gee"],
            "level": engine.classify_risk_level(prof["overall_gee"]), "pwi": pwi["dims"]}


# ---------- local news signals ----------

RISK_TO_NEWS = {"bws": "scarcity", "drr": "drought", "gtd": "groundwater",
                "rfr": "flood", "cfr": "flood", "ucw": "quality"}


@app.get("/news")
def news(lat: float, lng: float, pfaf_id: int | None = None):
    """Local clippings for the site's HIGHEST-scoring risk, sentiment+gov-action
    tagged. Place = reverse-geocoded locality (falls back to basin province)."""
    from news import local_news

    top_risk, place = "scarcity", None
    cached = supa.get_risk_cache(pfaf_id) if pfaf_id else None
    if cached and cached.get("profile"):
        p = cached["profile"]
        scores = {c: (p.get(c) or {}).get("score") for c in RISK_TO_NEWS}
        scores = {c: s for c, s in scores.items() if s is not None}
        if scores:
            top_risk = RISK_TO_NEWS[max(scores, key=lambda c: scores[c])]
        meta = p.get("_meta") or {}
        place = meta.get("province") or meta.get("country")
    try:
        from geopy.geocoders import Nominatim
        loc = Nominatim(user_agent="hydris-news").reverse((lat, lng), zoom=10, language="en")
        addr = (loc.raw or {}).get("address", {}) if loc else {}
        place = addr.get("city") or addr.get("county") or addr.get("state") or place
    except Exception:
        pass
    if not place:
        raise HTTPException(400, "could not resolve a locality for news search")
    return local_news(place, top_risk)


# ---------- finer sub-basins around a site ----------

_subs_cache: dict = {}


@app.get("/subbasins")
def subbasins(lat: float, lng: float, level: int = 9, radius_km: float = 75):
    """HydroSHEDS level-N sub-basins around the site, each colored by the overall
    score of the Aqueduct basin containing its centroid. Finer POLYGONS, honest
    SCORES: risk is defined at Aqueduct's basin resolution, so neighbouring
    sub-basins inside one Aqueduct basin legitimately share a score."""
    import ee

    if not _gee_ok:
        raise HTTPException(503, "GEE unavailable")
    key = (round(lat, 2), round(lng, 2), level, int(radius_km))
    if key in _subs_cache:
        return _subs_cache[key]

    buf = ee.Geometry.Point([lng, lat]).buffer(radius_km * 1000)
    try:
        subs = ee.FeatureCollection(f"WWF/HydroSHEDS/v1/Basins/hybas_{level}").filterBounds(buf)
        aq = engine.AQ().filterBounds(buf)
        withc = subs.map(lambda f: f.set({"c": f.geometry().centroid(100)}))
        joined = ee.Join.saveFirst("aq").apply(
            withc, aq, ee.Filter.intersects(leftField="c", rightField=".geo", maxError=100))

        def shape(f):
            f = ee.Feature(f)
            aqf = ee.Feature(f.get("aq"))
            return ee.Feature(f.geometry().simplify(300), {
                "hybas_id": f.get("HYBAS_ID"),
                "overall": aqf.get("w_awr_def_tot_score"),
                "pfaf_id": aqf.get("pfaf_id"),
            })

        fc = joined.map(shape).getInfo()
    except Exception as e:
        raise HTTPException(502, f"sub-basin fetch failed: {str(e)[:200]}")

    for f in fc.get("features", []):
        v = f["properties"].get("overall")
        if v in (-9999, -9999.0):
            f["properties"]["overall"] = None
    _subs_cache[key] = fc
    return fc
