from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.datastructures import State

from medical_desert.api import main
from medical_desert.config.settings import Settings
from medical_desert.domain.models import IdentityMode


@pytest.mark.contract
def test_public_demo_serves_frozen_evidence_and_keeps_workspace_private(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    settings = Settings(
        _env_file=None,
        identity_mode=IdentityMode.PUBLIC_DEMO,
        database_path=tmp_path / "public.db",
    )
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(main.app, "state", State())

    with TestClient(main.app) as client:
        headers = {"X-Forwarded-Email": "admin@example.test", "Idempotency-Key": "demo-check"}
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["identity_mode"] == "public_demo"
        assert health.json()["components"]["databricks_sql"]["status"] == "disabled"
        assert client.get("/api/identity", headers=headers).json()["roles"] == ["planner"]

        result = client.post(
            "/api/documentary-evidence/query",
            json={
                "capability_id": "maternal_emergency_documentation",
                "geography_id": "district:br:darbhanga",
                "radius_km": 25,
            },
        )
        assert result.status_code == 200
        assert result.json()["distinct_observed_facilities"] == 15
        assert result.json()["qualifying_facilities"] == 0
        assert result.json()["evidence_snapshot_id"] == "darbhanga-demo-core-v1"
        assert "Planning support only" in result.headers["x-planning-boundary"]

        queue = client.get("/api/verification/queue").json()
        item = queue[0]
        item_id = item["item_id"]
        facility_id = item["facility_id"]
        cached = client.post(f"/api/verification/items/{item_id}/external-evidence")
        assert cached.status_code == 200
        assert cached.json()["mode"] == "cached"

        for method, url in [
            ("POST", f"/api/facilities/{facility_id}/override"),
            ("POST", "/api/verification/items"),
            ("POST", f"/api/verification/items/{item_id}/decision"),
            ("GET", "/api/scenarios"),
            ("POST", "/api/scenarios"),
            ("PUT", "/api/scenarios/private-scenario"),
            ("GET", "/api/scenarios/private-scenario/exports/json"),
        ]:
            response = client.request(method, url, headers=headers, json={})
            assert response.status_code == 403
            assert "public demo" in response.json()["message"]
        assert client.get("/api/verification/queue").json() == queue


@pytest.mark.contract
def test_public_profile_refuses_live_verification() -> None:
    with pytest.raises(ValidationError, match="requires frozen analytics and cached verification"):
        Settings(_env_file=None, identity_mode=IdentityMode.PUBLIC_DEMO, tavily_mode="live")
