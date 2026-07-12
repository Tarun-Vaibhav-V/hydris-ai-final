"""Gate 2 contract tests. Offline parts always run; live parts need .env creds
and are skipped otherwise (pytest -m live to force).

Run:  cd backend && pytest -q
"""
import json
import os
import sys
import pathlib

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from explain import validate_narrative, template_fallback, _numbers_in

DRIVER_FIXTURE = {
    "hazard_0_5": 3.4,
    "attribution_pct": {"rainfall_SPI": 42.0, "soil_moisture": 31.5, "vegetation_NDVI": 26.5},
    "drivers": {
        "rainfall_SPI": {"severity": 0.81, "confidence": "computed"},
        "soil_moisture": {"severity": 0.6, "confidence": "computed"},
        "vegetation_NDVI": {"severity": 0.5, "confidence": "regional"},
    },
}


class TestNoHallucination:
    def test_valid_narrative_passes(self):
        txt = ("The modelled drought hazard is 3.4 out of 5. Rainfall SPI contributes an "
               "estimated 42% to the modelled score. Vegetation NDVI (26.5%) is a regional signal.")
        assert validate_narrative(txt, DRIVER_FIXTURE)

    def test_invented_number_fails(self):
        txt = "The hazard is 3.4 driven by a 57% rainfall deficit."
        assert not validate_narrative(txt, DRIVER_FIXTURE)

    def test_template_fallback_is_always_grounded(self):
        txt = template_fallback("drought", DRIVER_FIXTURE)
        assert validate_narrative(txt, DRIVER_FIXTURE)
        assert "estimated contribution" in txt

    def test_template_handles_empty(self):
        txt = template_fallback("flood", {"attribution_pct": {}, "hazard_0_5": None})
        assert "Aqueduct" in txt


class TestEngineOffline:
    def test_classify_boundaries(self):
        from engine import classify
        assert classify(None) is None
        assert classify(0.5) == "Low"
        assert classify(4.0) == "Extremely High"
        assert classify(5.0) == "Extremely High"

    def test_pwi_never_coerces_none_to_zero(self):
        from engine import derive_pwi_scores, ALL_IND
        prof = {i: {"score": None} for i in ALL_IND}
        prof["bws"] = {"score": 4.0}
        pwi = derive_pwi_scores(prof)
        # gtd is None -> groundwater must be None, not 0
        assert pwi["Availability"]["groundwater"] is None
        # scarcity renormalizes over bws alone -> 4.0
        assert pwi["Availability"]["physical_scarcity"] == 4.0
        assert "-9999" not in json.dumps(pwi)

    def test_wavg_renormalizes(self):
        from engine import _wavg
        assert _wavg([(4.0, .36), (None, .36), (None, .18), (None, .10)]) == 4.0
        assert _wavg([(None, 1)]) is None


LIVE = os.environ.get("SUPABASE_URL") and os.environ.get("GEE_PROJECT")


@pytest.mark.skipif(not LIVE, reason="needs .env with GEE + Supabase creds")
class TestLiveContract:
    @pytest.fixture(scope="class")
    def client(self):
        from fastapi.testclient import TestClient
        from main import app
        with TestClient(app) as c:
            yield c

    def test_health(self, client):
        assert client.get("/health").json()["ok"]

    def test_site_chennai(self, client):
        r = client.get("/site", params={"lat": 13.0827, "lng": 80.2707})
        assert r.status_code == 200
        body = r.json()
        assert body["profile"]["_meta"]["pfaf_id"]
        assert "-9999" not in json.dumps(body)
        assert set(body["pwi"]["dims"]) == {"Availability", "Quality", "Accessibility"}

    def test_future_cached_fast(self, client):
        import time
        pfaf = client.get("/site", params={"lat": 13.0827, "lng": 80.2707}).json()["profile"]["_meta"]["pfaf_id"]
        client.get("/future", params={"pfaf_id": pfaf})          # warm
        t0 = time.time()
        r = client.get("/future", params={"pfaf_id": pfaf})
        assert r.status_code == 200
        assert time.time() - t0 < 0.5, "second call must be served from Supabase cache"

    def test_explain_grounded(self, client):
        r = client.post("/explain", json={"risk": "drought", "drivers": DRIVER_FIXTURE})
        body = r.json()
        assert body["grounded"] is True
        assert not (_numbers_in(body["narrative"]) -
                    _numbers_in(json.dumps(DRIVER_FIXTURE)) - {"0", "1", "3", "5", "100"})
