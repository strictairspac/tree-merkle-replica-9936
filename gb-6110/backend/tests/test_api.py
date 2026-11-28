from time import time

import jwt
from fastapi.testclient import TestClient

from src.config.settings import JWT_SECRET
from src.main import app
from src.services.execution import service_one

from helpers import XH_PAYLOAD, force_due


def auth(role):
    claims = {"sub": role, "role": role, "exp": int(time()) + 600}
    return {"Authorization": f"Bearer {jwt.encode(claims, JWT_SECRET, algorithm='HS256')}"}


def test_quota_flow_over_api():
    with TestClient(app) as client:
        policy = client.put("/quota/policies/西河片区", headers=auth("operator"),
                            json={"daily_allowance": 1, "urgent_reserve": 0})
        assert policy.status_code == 200
        assert policy.json()["daily_allowance"] == 1
        case = client.post("/cases", headers=auth("operator"), json={
            "title": "西河雨后加急点验", "district": "西河片区", "description": "", "payload": XH_PAYLOAD})
        assert case.status_code == 201, case.text
        assert case.json()["district"] == "西河片区"
        run = client.post(f"/cases/{case.json()['id']}/runs", headers=auth("operator"),
                          json={"parameter": 16, "urgent": False})
        assert run.status_code == 202
        run_id = run.json()["id"]
        assert run.json()["urgent"] is False

        service_one()  # 总额度 1 份，展开成本 3 份，普通批次等次日
        detail = client.get(f"/runs/{run_id}", headers=auth("viewer")).json()
        assert detail["status"] == "waiting"
        assert "额度不足" in detail["wait_reason"]
        assert detail["quota_cost"] is None

        client.put("/quota/policies/西河片区", headers=auth("operator"),
                   json={"daily_allowance": 8, "urgent_reserve": 3})
        force_due(run_id)
        service_one()
        detail = client.get(f"/runs/{run_id}", headers=auth("viewer")).json()
        assert detail["status"] == "done"
        assert detail["quota_cost"] == 3
        assert detail["wait_reason"] is None
        assert detail["result"]["quota"]["district"] == "西河片区"
        assert detail["result"]["quota"]["charged"] is True

        usage = client.get("/quota/usage", headers=auth("viewer")).json()
        entry = next(row for row in usage if row["district"] == "西河片区")
        assert entry["used"] == 3
        assert entry["normal_available"] == 2
        assert entry["urgent_available"] == 5

        denied = client.put("/quota/policies/西河片区", headers=auth("viewer"),
                            json={"daily_allowance": 9, "urgent_reserve": 1})
        assert denied.status_code == 403
        invalid = client.put("/quota/policies/西河片区", headers=auth("operator"),
                             json={"daily_allowance": 2, "urgent_reserve": 5})
        assert invalid.status_code == 422
