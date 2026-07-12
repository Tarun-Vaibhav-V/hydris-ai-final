"""Supabase cache layer — all state lives in Supabase (user decision).
Frontend reads these tables directly via supabase-js; this module is the
service-role write path used by the FastAPI compute worker.
"""
import os
from functools import lru_cache

from supabase import create_client


@lru_cache(maxsize=1)
def client():
    return create_client(os.environ["SUPABASE_URL"],
                         os.environ["SUPABASE_SERVICE_ROLE_KEY"])


# ---- risk_cache (keyed by basin) ----

def get_risk_cache(pfaf_id):
    res = client().table("risk_cache").select("*").eq("pfaf_id", pfaf_id).execute()
    return res.data[0] if res.data else None


def upsert_risk_cache(pfaf_id, profile=None, future=None, pwi=None):
    row = get_risk_cache(pfaf_id) or {"pfaf_id": pfaf_id}
    if profile is not None:
        row["profile"] = profile
    if future is not None:
        merged = row.get("future") or {}
        merged.update(future)
        row["future"] = merged
    if pwi is not None:
        row["pwi"] = pwi
    row.pop("updated_at", None)
    client().table("risk_cache").upsert(row).execute()
    return row


# ---- driver_cache (keyed by site + risk) ----

def get_driver_cache(site_id, risk):
    res = (client().table("driver_cache").select("drivers")
           .eq("site_id", site_id).eq("risk", risk).execute())
    return res.data[0]["drivers"] if res.data else None


def upsert_driver_cache(site_id, risk, drivers):
    client().table("driver_cache").upsert(
        {"site_id": site_id, "risk": risk, "drivers": drivers}).execute()


# ---- sites / basins ----

def list_sites():
    return client().table("sites").select("*").execute().data


def upsert_site(site):
    client().table("sites").upsert(site).execute()


def upsert_basin(pfaf_id, geom_geojson, props):
    client().table("basins").upsert(
        {"pfaf_id": pfaf_id, "geom_geojson": geom_geojson, "props": props}).execute()
