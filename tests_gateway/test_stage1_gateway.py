"""Focused Stage 1 tests for MuleTrace 2.0 demo_gateway."""

from __future__ import annotations

import re
import secrets
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import zxingcpp
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from demo_gateway.app import create_gateway_app  # noqa: E402
from demo_gateway.config import GatewaySettings  # noqa: E402
from demo_gateway.qr_util import build_qr_matrix, generate_qr_svg  # noqa: E402
from demo_gateway.session_store import DemoSessionStore  # noqa: E402


class FakeClock:
    def __init__(self, initial: float = 1765400000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def gateway_ctx(monkeypatch):
    monkeypatch.setenv("MULETRACE_LAN_ORIGIN", "http://192.168.1.42:8001")
    operator_secret = secrets.token_hex(24)
    settings = GatewaySettings(
        core_api_url="http://127.0.0.1:8000",
        host="0.0.0.0",
        port=8001,
        operator_token=operator_secret,
        operator_token_ephemeral=False,
        session_ttl_sec=1800,
        pair_code_ttl_sec=120,
        max_body_bytes=4096,
        rate_limit_rpm=100,
        pair_entry_path="/stage1-test",
        allowed_dev_origins=frozenset({"http://127.0.0.1:8001", "http://localhost:5173"}),
    )
    clock = FakeClock()
    store = DemoSessionStore(
        default_session_ttl_sec=settings.session_ttl_sec,
        default_pair_ttl_sec=settings.pair_code_ttl_sec,
        clock=clock,
    )
    app = create_gateway_app(settings=settings, store=store, serve_dist=False)

    op_client = TestClient(app, client=("127.0.0.1", 51001))
    phone_client = TestClient(app, client=("192.168.1.99", 52002))
    other_phone = TestClient(app, client=("192.168.1.105", 52003))
    return app, settings, store, clock, operator_secret, op_client, phone_client, other_phone


def _auth_operator(op_client: TestClient, operator_secret: str) -> None:
    res = op_client.post(
        "/demo/v1/operator/login",
        json={"operator_token": operator_secret},
        headers={"X-Requested-With": "MuleTraceDemo"},
    )
    assert res.status_code == 200
    assert res.json() == {"authenticated": True, "role": "operator"}


def test_session_creation_uses_lan_origin_and_qr(gateway_ctx):
    _, _, _, _, op_secret, op_client, _, _ = gateway_ctx
    _auth_operator(op_client, op_secret)

    res = op_client.post(
        "/demo/v1/sessions",
        json={"persona_id": "payer_hdfc_01"},
        headers={"X-Requested-With": "MuleTraceDemo"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["session_id"].startswith("sess_")
    assert body["lan_origin"] == "http://192.168.1.42:8001"
    assert body["pairing_url"].startswith("http://192.168.1.42:8001/stage1-test/#/pair?code=")
    assert "localhost" not in body["pairing_url"]
    assert "127.0.0.1" not in body["pairing_url"]
    assert body["pairing_qr_svg"].startswith("<svg ")
    assert op_secret not in res.text
    assert body["private_network_warning"]


def test_loopback_lan_origin_config_rejected(monkeypatch, gateway_ctx):
    _, _, _, _, op_secret, op_client, _, _ = gateway_ctx
    _auth_operator(op_client, op_secret)
    monkeypatch.setenv("MULETRACE_LAN_ORIGIN", "http://127.0.0.1:8001")

    res = op_client.post(
        "/demo/v1/sessions",
        json={"persona_id": "payer_hdfc_01"},
        headers={"X-Requested-With": "MuleTraceDemo"},
    )
    assert res.status_code == 500
    assert res.json()["code"] == "ERR_GATEWAY_CONFIG"


def test_successful_pairing_and_session_and_empty_payments(gateway_ctx):
    _, _, _, _, op_secret, op_client, phone_client, _ = gateway_ctx
    _auth_operator(op_client, op_secret)

    created = op_client.post(
        "/demo/v1/sessions",
        json={"persona_id": "payer_hdfc_01"},
        headers={"X-Requested-With": "MuleTraceDemo"},
    ).json()

    pair_res = phone_client.post(
        "/demo/v1/pair",
        json={"code": created["pairing_code"]},
        headers={"Origin": "http://192.168.1.42:8001", "Host": "192.168.1.42:8001"},
    )
    assert pair_res.status_code == 200
    pair_body = pair_res.json()
    assert pair_body["paired"] is True
    assert pair_body["role"] == "customer"
    assert pair_body["session_id"] == created["session_id"]
    assert "set-cookie" in pair_res.headers
    assert "httponly" in pair_res.headers["set-cookie"].lower()

    sess_res = phone_client.get("/demo/v1/session")
    assert sess_res.status_code == 200
    sess = sess_res.json()
    assert sess["role"] == "customer"
    assert sess["session_id"] == created["session_id"]
    assert sess["active_persona"]["id"] == "payer_hdfc_01"
    assert "account_id" not in sess_res.text
    assert "HDFC0000001" not in sess_res.text

    pay_res = phone_client.get("/demo/v1/payments")
    assert pay_res.status_code == 200
    assert pay_res.json() == {
        "session_id": created["session_id"],
        "payments": [],
        "count": 0,
        "context": "PRIMARY_SYNTHETIC",
    }


def test_reused_pairing_code_rejected(gateway_ctx):
    _, _, _, _, op_secret, op_client, phone_client, other_phone = gateway_ctx
    _auth_operator(op_client, op_secret)

    created = op_client.post(
        "/demo/v1/sessions",
        json={"persona_id": "payer_hdfc_01"},
        headers={"X-Requested-With": "MuleTraceDemo"},
    ).json()

    first = phone_client.post("/demo/v1/pair", json={"code": created["pairing_code"]})
    assert first.status_code == 200

    reuse = other_phone.post("/demo/v1/pair", json={"code": created["pairing_code"]})
    assert reuse.status_code == 409
    err = reuse.json()
    assert set(err.keys()) == {"code", "message", "retryable"}
    assert err["code"] == "ERR_PAIR_CODE_USED"


def test_expired_pairing_code_rejected(gateway_ctx):
    _, _, _, clock, op_secret, op_client, phone_client, _ = gateway_ctx
    _auth_operator(op_client, op_secret)

    created = op_client.post(
        "/demo/v1/sessions",
        json={"persona_id": "payer_hdfc_01", "pair_ttl_seconds": 30},
        headers={"X-Requested-With": "MuleTraceDemo"},
    ).json()

    clock.advance(31)
    expired = phone_client.post("/demo/v1/pair", json={"code": created["pairing_code"]})
    assert expired.status_code == 410
    err = expired.json()
    assert set(err.keys()) == {"code", "message", "retryable"}
    assert err["code"] == "ERR_PAIR_CODE_EXPIRED"


def test_unauthorized_customer_and_reset_rejection(gateway_ctx):
    _, _, _, _, op_secret, op_client, phone_client, _ = gateway_ctx

    for path in ("/demo/v1/session", "/demo/v1/events", "/demo/v1/payments"):
        res = phone_client.get(path)
        assert res.status_code == 401
        assert res.json()["code"] == "ERR_UNAUTHENTICATED"

    _auth_operator(op_client, op_secret)
    created = op_client.post(
        "/demo/v1/sessions",
        json={"persona_id": "payer_hdfc_01"},
        headers={"X-Requested-With": "MuleTraceDemo"},
    ).json()
    assert phone_client.post("/demo/v1/pair", json={"code": created["pairing_code"]}).status_code == 200
    assert phone_client.get("/demo/v1/session").status_code == 200

    # Explicit reset revokes customer access immediately
    reset = op_client.post(
        "/demo/v1/sessions/reset",
        json={"session_id": created["session_id"]},
        headers={"X-Requested-With": "MuleTraceDemo"},
    )
    assert reset.status_code == 200
    after_reset = phone_client.get("/demo/v1/session")
    assert after_reset.status_code == 401
    assert after_reset.json()["code"] == "ERR_SESSION_EXPIRED"


def test_cross_session_access_rejected(gateway_ctx):
    _, _, _, _, op_secret, op_client, phone_client, _ = gateway_ctx
    _auth_operator(op_client, op_secret)

    s1 = op_client.post(
        "/demo/v1/sessions",
        json={"persona_id": "payer_hdfc_01"},
        headers={"X-Requested-With": "MuleTraceDemo"},
    ).json()
    assert phone_client.post("/demo/v1/pair", json={"code": s1["pairing_code"]}).status_code == 200

    s2 = op_client.post(
        "/demo/v1/sessions",
        json={"persona_id": "payer_pytm_01"},
        headers={"X-Requested-With": "MuleTraceDemo"},
    ).json()

    for path in (
        f"/demo/v1/session?session_id={s2['session_id']}",
        f"/demo/v1/events?session_id={s2['session_id']}",
        f"/demo/v1/payments?session_id={s2['session_id']}",
    ):
        res = phone_client.get(path)
        assert res.status_code == 403
        assert res.json()["code"] == "ERR_CROSS_SESSION_FORBIDDEN"


def test_operator_routes_reject_non_loopback_and_spoofed_headers(gateway_ctx):
    _, _, _, _, op_secret, op_client, phone_client, _ = gateway_ctx

    # Non-loopback client cannot access operator endpoints even with valid operator token
    for headers in (
        {"Authorization": f"Bearer {op_secret}"},
        {"Authorization": f"Bearer {op_secret}", "X-Forwarded-For": "127.0.0.1"},
        {"Authorization": f"Bearer {op_secret}", "X-Real-IP": "127.0.0.1"},
        {"Authorization": f"Bearer {op_secret}", "Forwarded": "for=127.0.0.1"},
    ):
        r1 = phone_client.post("/demo/v1/sessions", json={"persona_id": "payer_hdfc_01"}, headers=headers)
        assert r1.status_code == 403
        assert r1.json()["code"] == "ERR_LOOPBACK_REQUIRED"

        r2 = phone_client.post("/demo/v1/operator/login", json={"operator_token": op_secret}, headers=headers)
        assert r2.status_code == 403
        assert r2.json()["code"] == "ERR_LOOPBACK_REQUIRED"

    # Loopback client with forwarded non-loopback header is also rejected
    spoofed_loopback = op_client.post(
        "/demo/v1/sessions",
        json={"persona_id": "payer_hdfc_01"},
        headers={
            "Authorization": f"Bearer {op_secret}",
            "X-Forwarded-For": "192.168.1.50",
        },
    )
    assert spoofed_loopback.status_code == 403
    assert spoofed_loopback.json()["code"] == "ERR_LOOPBACK_REQUIRED"

    # Loopback client without credentials rejected
    unauth = op_client.post("/demo/v1/sessions", json={"persona_id": "payer_hdfc_01"})
    assert unauth.status_code == 401
    assert unauth.json()["code"] == "ERR_OPERATOR_UNAUTHORIZED"

    # Core /api proxy routes are never exposed
    assert phone_client.get("/api/health").status_code == 403
    assert phone_client.get("/api/health").json()["code"] == "ERR_ROUTE_NOT_EXPOSED"


def test_ordered_event_retrieval_and_schema(gateway_ctx):
    _, _, store, _, op_secret, op_client, phone_client, _ = gateway_ctx
    _auth_operator(op_client, op_secret)

    created = op_client.post(
        "/demo/v1/sessions",
        json={"persona_id": "payer_hdfc_01"},
        headers={"X-Requested-With": "MuleTraceDemo"},
    ).json()
    sid = created["session_id"]
    assert phone_client.post("/demo/v1/pair", json={"code": created["pairing_code"]}).status_code == 200

    # Empty initially
    initial = phone_client.get("/demo/v1/events?after=0")
    assert initial.status_code == 200
    assert initial.json()["events"] == []
    assert initial.json()["cursor"] == 0

    store.append_event(
        sid,
        event_type="PAYMENT_REQUESTED",
        evidence_source="GATEWAY_REPORT",
        status="REQUESTED",
        payment_id="pay_1",
        amount_paise=50000,
        src_bank="HDFC",
        dst_bank="PYTM",
        message="Payment initiated",
    )
    store.append_event(
        sid,
        event_type="PAYMENT_ACCEPTED",
        evidence_source="CORE_RESPONSE",
        status="VALIDATED_PENDING_PROCESSING",
        payment_id="pay_1",
        txn_id="TXN_TEST_1",
        amount_paise=50000,
        src_bank="HDFC",
        dst_bank="PYTM",
        message="Payment received for processing",
    )

    all_ev = phone_client.get("/demo/v1/events?after=0").json()
    assert [e["seq"] for e in all_ev["events"]] == [1, 2]
    assert all_ev["cursor"] == 2
    assert set(all_ev["events"][0].keys()) == {
        "schema_version",
        "session_id",
        "seq",
        "event_id",
        "occurred_at",
        "event_type",
        "payment_id",
        "txn_id",
        "context",
        "scenario_id",
        "generation",
        "evidence_source",
        "status",
        "amount_paise",
        "src_bank",
        "dst_bank",
        "message",
    }

    delta = phone_client.get("/demo/v1/events?after=1").json()
    assert [e["seq"] for e in delta["events"]] == [2]
    assert delta["cursor"] == 2


def test_sanitized_errors_csrf_and_size_bounds(gateway_ctx):
    _, _, _, _, op_secret, op_client, phone_client, _ = gateway_ctx

    # Cross-site origin blocked
    cross = phone_client.post(
        "/demo/v1/pair",
        json={"code": "abcd1234"},
        headers={"Origin": "https://evil.example", "Host": "192.168.1.42:8001"},
    )
    assert cross.status_code == 403
    assert cross.json() == {
        "code": "ERR_ORIGIN_FORBIDDEN",
        "message": "Request origin is not permitted for gateway mutations.",
        "retryable": False,
    }

    # Cookie-based mutation without Origin or CSRF header rejected
    _auth_operator(op_client, op_secret)
    no_csrf = op_client.post("/demo/v1/sessions", json={"persona_id": "payer_hdfc_01"})
    assert no_csrf.status_code == 403
    assert no_csrf.json()["code"] == "ERR_CSRF_REQUIRED"

    # Oversized body rejected
    oversized = op_client.post(
        "/demo/v1/sessions",
        content="{" + ('"x":"' + "a" * 5000 + '"') + "}",
        headers={"Content-Type": "application/json", "X-Requested-With": "MuleTraceDemo"},
    )
    assert oversized.status_code == 413
    assert oversized.json()["code"] == "ERR_PAYLOAD_TOO_LARGE"

    # QR matrix generation sanity check
    matrix = build_qr_matrix("http://192.168.1.42:8001/stage1-test/#/pair?code=abc123")
    assert len(matrix) >= 21 and len(matrix) == len(matrix[0])


def _decode_qr_svg(svg_text: str) -> str:
    """Parse SVG path squares from generated SVG, rasterize via Pillow, and decode with zxing-cpp."""
    root = ET.fromstring(svg_text)
    view_box = root.attrib["viewBox"].split()
    vb_w, vb_h = float(view_box[2]), float(view_box[3])

    path_el = next(
        (el for el in root.iter() if el.tag.endswith("path") and el.attrib.get("d")),
        None,
    )
    assert path_el is not None, "Generated QR SVG missing <path d=...>"
    d = path_el.attrib["d"]

    scale = 8
    img = Image.new("L", (int(round(vb_w * scale)), int(round(vb_h * scale))), 255)
    draw = ImageDraw.Draw(img)

    rects = re.findall(r"M([\d.]+),([\d.]+)H([\d.]+)V([\d.]+)H([\d.]+)z", d)
    assert rects, f"Unexpected SVG path commands: {d[:80]}"
    for x1_s, y1_s, x2_s, y2_s, _ in rects:
        x1, y1 = int(round(float(x1_s) * scale)), int(round(float(y1_s) * scale))
        x2, y2 = int(round(float(x2_s) * scale)), int(round(float(y2_s) * scale))
        draw.rectangle([x1, y1, x2 - 1, y2 - 1], fill=0)

    results = zxingcpp.read_barcodes(img)
    assert len(results) == 1, f"Expected 1 decoded QR barcode, got {len(results)}"
    return results[0].text


def test_generated_qr_svg_decodes_to_exact_pairing_url(gateway_ctx):
    _, _, _, _, op_secret, op_client, _, _ = gateway_ctx
    _auth_operator(op_client, op_secret)

    res = op_client.post(
        "/demo/v1/sessions",
        json={"persona_id": "payer_hdfc_01"},
        headers={"X-Requested-With": "MuleTraceDemo"},
    )
    assert res.status_code == 200
    body = res.json()
    svg = body["pairing_qr_svg"]
    assert 'shape-rendering="crispEdges"' in svg
    assert 'fill="white"' in svg

    decoded = _decode_qr_svg(svg)
    assert decoded == body["pairing_url"]

    # Also test a longer LAN URL directly
    long_url = "http://192.168.137.1:8001/stage1-test/#/pair?code=AbCdEf123456_XyZ789"
    assert _decode_qr_svg(generate_qr_svg(long_url)) == long_url
