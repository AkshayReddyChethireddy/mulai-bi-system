"""End-to-end smoke test for the /api/v1/ingest endpoint.

Run with:  pytest tests/ -v
Requires the API to be running at http://localhost:8000 and a valid API_KEY
set in the environment (or .env file).
"""

from __future__ import annotations

import io
import os

import pytest
from fastapi.testclient import TestClient

from app.main import app

API_KEY = os.getenv("API_KEY", "change-me-in-production")
HEADERS = {"X-API-Key": API_KEY}

MOCK_SALES_REPORT = """
Daily Sales Report — Springfield General Store
Date: 2024-05-15

| Item              | Qty | Unit Price | Total   |
|-------------------|-----|------------|---------|
| Organic Milk 1L   |  24 |      $3.50 |  $84.00 |
| Sourdough Bread   |  15 |      $6.00 |  $90.00 |
| Free-Range Eggs   |  30 |      $5.00 | $150.00 |
| Cheddar Cheese    |  10 |      $8.50 |  $85.00 |
| Sparkling Water   |  48 |      $1.25 |  $60.00 |

Grand Total: $469.00
"""


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ingest_text_file(client: TestClient) -> None:
    import time
    file_bytes = MOCK_SALES_REPORT.encode("utf-8")
    response = client.post(
        "/api/v1/ingest",
        headers=HEADERS,
        files={"file": ("sales_2024-05-15.txt", io.BytesIO(file_bytes), "text/plain")},
    )

    assert response.status_code == 200, response.text
    body = response.json()

    assert body["report_id"], "report_id should be non-empty"
    assert body["status"] == "accepted"

    report_id = body["report_id"]

    # Poll history endpoint for run completion (up to 15 seconds)
    status = "pending"
    detail = {}
    for _ in range(15):
        hist_res = client.get(f"/api/v1/history/{report_id}", headers=HEADERS)
        if hist_res.status_code == 200:
            detail = hist_res.json()
            status = detail["status"]
            if status in ("success", "failed"):
                break
        time.sleep(1.0)

    assert status == "success", f"Pipeline failed or timed out. Detail: {detail}"
    assert len(detail["sales_records"]) >= 1, "At least one line item expected"
    assert detail["analyst_summary"] is not None


def test_ingest_missing_api_key(client: TestClient) -> None:
    file_bytes = b"some content"
    response = client.post(
        "/api/v1/ingest",
        files={"file": ("test.txt", io.BytesIO(file_bytes), "text/plain")},
    )
    assert response.status_code == 401


def test_ingest_invalid_api_key(client: TestClient) -> None:
    file_bytes = b"some content"
    response = client.post(
        "/api/v1/ingest",
        headers={"X-API-Key": "wrong-key"},
        files={"file": ("test.txt", io.BytesIO(file_bytes), "text/plain")},
    )
    assert response.status_code == 401


def test_ingest_unsupported_file_type(client: TestClient) -> None:
    response = client.post(
        "/api/v1/ingest",
        headers=HEADERS,
        files={"file": ("data.csv", io.BytesIO(b"a,b\n1,2"), "text/csv")},
    )
    assert response.status_code == 400


def test_login_and_cookie_session(client: TestClient) -> None:
    # 1. Login with correct passcode
    res = client.post("/api/v1/auth/login", json={"api_key": API_KEY})
    assert res.status_code == 200

    # 2. Query stats using cookie auth (no header)
    stats_res = client.get("/api/v1/stats")
    assert stats_res.status_code == 200
    body = stats_res.json()
    assert "total_revenue" in body
    assert "total_reports" in body

    # 3. Query history list
    hist_res = client.get("/api/v1/history")
    assert hist_res.status_code == 200
    assert isinstance(hist_res.json(), list)

    # 4. Logout
    logout_res = client.post("/api/v1/auth/logout")
    assert logout_res.status_code == 200

    # 5. Verify access is now unauthorized
    after_res = client.get("/api/v1/stats")
    assert after_res.status_code == 401
