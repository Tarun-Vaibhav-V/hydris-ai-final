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
