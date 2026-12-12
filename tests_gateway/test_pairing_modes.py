"""
Regression tests for LocalOnly vs PrivateLan startup modes, pairing URL resolution,
real HTTP reachability, unified hash routes, and dual-role same-browser laptop testing.
"""

from __future__ import annotations

import io
import json
import secrets
import socket
import sys
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx
import pytest
import uvicorn
import zxingcpp
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from api.main import app as core_app  # noqa: E402
from demo_gateway.app import create_gateway_app  # noqa: E402
from demo_gateway.config import load_gateway_settings  # noqa: E402
from scripts.init_banks import initialize_banking_databases  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _decode_qr_svg(svg_text: str) -> str:
    """Decode SVG QR via local zxing-cpp by rasterizing the SVG path grid."""
    import re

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

    barcodes = zxingcpp.read_barcodes(img)
    assert len(barcodes) == 1, f"Expected 1 decoded QR barcode, got {len(barcodes)}"
    return barcodes[0].text


class _RunningServer:
    def __init__(self, app, host: str, port: int) -> None:
        config = uvicorn.Config(app, host=host, port=port, log_level="warning")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        deadline = time.time() + 10.0
        while not self.server.started and time.time() < deadline:
            time.sleep(0.05)
        if not self.server.started:
            raise RuntimeError("Server failed to start within 10s.")
        return self

    def __exit__(self, *_args):
        self.server.should_exit = True
        self.thread.join(timeout=5.0)


@pytest.fixture
def isolated_backend(monkeypatch, tmp_path):
    token_keys = {"v1": secrets.token_hex(32)}
    bank_keys = {b: {"k1": secrets.token_hex(32)} for b in ("HDFC", "ICIC", "PYTM", "SBIN")}
    analyst_secret = secrets.token_hex(32)
    analyst_keys = {"analyst_mode": {"role": "ANALYST", "secret": analyst_secret}}
    operator_secret = secrets.token_hex(24)

    data_dir = tmp_path / "banking"
    replay_dir = tmp_path / "replay"

    monkeypatch.setenv("MULETRACE_TOKEN_KEYS", json.dumps(token_keys))
    monkeypatch.setenv("MULETRACE_BANK_AUTH_KEYS", json.dumps(bank_keys))
    monkeypatch.setenv("MULETRACE_ANALYST_KEYS", json.dumps(analyst_keys))
    monkeypatch.setenv("MULETRACE_DATA_DIR", str(data_dir))
    monkeypatch.setenv("MULETRACE_REPLAY_DIR", str(replay_dir))
    monkeypatch.setenv("MULETRACE_DEMO_OPERATOR_TOKEN", operator_secret)

    initialize_banking_databases(data_dir=data_dir, use_fixture_only=True)

    prev_data_dir = getattr(core_app.state, "data_dir", None)
    prev_replay_dir = getattr(core_app.state, "replay_dir", None)
    core_app.state.data_dir = data_dir
    core_app.state.replay_dir = replay_dir

    core_port = _free_port()
    try:
        with _RunningServer(core_app, "127.0.0.1", core_port):
            yield {
                "core_port": core_port,
                "operator_secret": operator_secret,
            }
    finally:
        core_app.state.data_dir = prev_data_dir
        core_app.state.replay_dir = prev_replay_dir


def _op_headers() -> dict[str, str]:
    return {"X-Requested-With": "MuleTraceDemo", "X-Demo-Actor": "operator"}


def _cust_headers() -> dict[str, str]:
    return {"X-Requested-With": "MuleTraceDemo", "X-Demo-Actor": "customer"}


def test_local_only_mode_uses_reachable_loopback_simulator_and_completes_workflow(monkeypatch, isolated_backend):
    gw_port = _free_port()
    monkeypatch.setenv("MULETRACE_CORE_API_URL", f"http://127.0.0.1:{isolated_backend['core_port']}")
    monkeypatch.setenv("MULETRACE_GATEWAY_HOST", "127.0.0.1")
    monkeypatch.setenv("MULETRACE_GATEWAY_PORT", str(gw_port))
    monkeypatch.setenv("MULETRACE_PAIRING_MODE", "local_only")
    monkeypatch.delenv("MULETRACE_LAN_ORIGIN", raising=False)
    monkeypatch.delenv("MULETRACE_DEMO_LAN_URL", raising=False)

    settings = load_gateway_settings()
    assert settings.host == "127.0.0.1"
    assert settings.pairing_mode == "local_only"
    assert settings.pair_entry_path == "/"

    gw_app = create_gateway_app(settings=settings, serve_dist=True)

    with _RunningServer(gw_app, settings.host, settings.port):
        # Single client simulates BOTH operator bank dashboard and laptop mobile simulator in the same browser
        with httpx.Client(base_url=f"http://127.0.0.1:{gw_port}", timeout=15.0) as browser:
            # 1. Operator authentication
            login = browser.post(
                "/demo/v1/operator/login",
                json={"operator_token": isolated_backend["operator_secret"]},
                headers=_op_headers(),
            )
            assert login.status_code == 200
            assert login.json()["authenticated"] is True

            # 2. Operator session check advertises local_only mode
            op_sess = browser.get("/demo/v1/session", headers=_op_headers()).json()
            assert op_sess["role"] == "operator"
            assert op_sess["gateway_mode"] == "local_only"
            assert op_sess["physical_phone_supported"] is False

            # 3. Create customer session -> returns 127.0.0.1 pairing URL (never LAN IP in LocalOnly!)
            created = browser.post(
                "/demo/v1/sessions",
                json={"persona_id": "payer_hdfc_01"},
                headers=_op_headers(),
            )
            assert created.status_code == 200
            sess_body = created.json()
            session_id = sess_body["session_id"]
            assert sess_body["gateway_mode"] == "local_only"
            assert sess_body["physical_phone_supported"] is False
            assert sess_body["lan_origin"] is None
            assert sess_body["lan_pairing_url"] is None
            assert sess_body["pairing_qr_svg"] is None
            assert sess_body["pairing_url"].startswith(f"http://127.0.0.1:{gw_port}/#/pair?code=")
            assert sess_body["local_pairing_url"] == sess_body["pairing_url"]
            assert "PrivateLan" in sess_body["private_network_warning"]

            # 4. Open laptop simulator URL over real TCP -> HTTP 200 HTML (no ERR_CONNECTION_REFUSED)
            sim_page = browser.get(sess_body["local_pairing_url"])
            assert sim_page.status_code == 200
            assert '<div id="root">' in sim_page.text

            # 5. Redeem pairing code as customer in the same browser
            paired = browser.post(
                "/demo/v1/pair",
                json={"code": sess_body["pairing_code"]},
                headers=_cust_headers(),
            )
            assert paired.status_code == 200
            assert paired.json()["session_id"] == session_id

            # Verify customer view gets customer role & operator view still gets operator role
            assert browser.get("/demo/v1/session", headers=_cust_headers()).json()["role"] == "customer"
            assert browser.get("/demo/v1/session", headers=_op_headers()).json()["role"] == "operator"

            # 6. Submit synthetic payment -> Money Passport -> Sync with bank dashboard
            pay = browser.post(
                "/demo/v1/payments",
                json={
                    "recipient_id": "rcpt_pytm_merchant",
                    "amount_paise": 250_000,
                    "operation_id": str(uuid.uuid4()),
                },
                headers=_cust_headers(),
            )
            assert pay.status_code == 200
            payment_id = pay.json()["payment_id"]

            passport = browser.get(f"/demo/v1/payments/{payment_id}", headers=_cust_headers())
            assert passport.status_code == 200
            passport_body = passport.json()
            assert passport_body["payment_id"] == payment_id
            assert passport_body["amount_paise"] == 250_000
            assert len(passport_body["events"]) >= 1

            bank_feed = browser.get(f"/demo/v1/payments?session_id={session_id}", headers=_op_headers())
            assert bank_feed.status_code == 200
            assert bank_feed.json()["payments"][0]["payment_id"] == payment_id


def test_private_lan_mode_binds_0000_generates_lan_qr_and_keeps_operator_loopback(monkeypatch, isolated_backend):
    gw_port = _free_port()
    monkeypatch.setenv("MULETRACE_CORE_API_URL", f"http://127.0.0.1:{isolated_backend['core_port']}")
    monkeypatch.setenv("MULETRACE_GATEWAY_HOST", "0.0.0.0")
    monkeypatch.setenv("MULETRACE_GATEWAY_PORT", str(gw_port))
    monkeypatch.setenv("MULETRACE_PAIRING_MODE", "private_lan")
    monkeypatch.setenv("MULETRACE_LAN_ORIGIN", f"http://192.168.1.42:{gw_port}")

    settings = load_gateway_settings()
    assert settings.host == "0.0.0.0"
    assert settings.pairing_mode == "private_lan"

    gw_app = create_gateway_app(settings=settings, serve_dist=True)

    with _RunningServer(gw_app, settings.host, settings.port):
        with httpx.Client(base_url=f"http://127.0.0.1:{gw_port}", timeout=15.0) as op:
            assert op.post(
                "/demo/v1/operator/login",
                json={"operator_token": isolated_backend["operator_secret"]},
                headers=_op_headers(),
            ).status_code == 200

            created = op.post(
                "/demo/v1/sessions",
                json={"persona_id": "payer_hdfc_01"},
                headers=_op_headers(),
            )
            assert created.status_code == 200
            body = created.json()
            assert body["gateway_mode"] == "private_lan"
            assert body["physical_phone_supported"] is True
            assert body["lan_origin"] == f"http://192.168.1.42:{gw_port}"
            assert body["lan_pairing_url"].startswith(f"http://192.168.1.42:{gw_port}/#/pair?code=")
            assert body["pairing_url"] == body["lan_pairing_url"]
            assert body["local_pairing_url"].startswith(f"http://127.0.0.1:{gw_port}/#/pair?code=")
            assert _decode_qr_svg(body["pairing_qr_svg"]) == body["lan_pairing_url"]

            # Loopback simulator URL is also reachable directly
            assert op.get(body["local_pairing_url"]).status_code == 200

            # Non-loopback LAN phone client can access / and customer APIs, NEVER operator routes
            lan_phone = TestClient(gw_app, client=("192.168.1.88", 54321))
            assert lan_phone.get("/").status_code == 200
            assert lan_phone.post(
                "/demo/v1/operator/login",
                json={"operator_token": isolated_backend["operator_secret"]},
                headers=_op_headers(),
            ).status_code == 403
            assert lan_phone.get("/demo/v1/bank-summary").status_code == 403
            assert lan_phone.get("/demo/v1/scenarios/SCN-06").status_code == 403
            assert lan_phone.get("/demo/v1/audit").status_code == 403

            paired = lan_phone.post(
                "/demo/v1/pair",
                json={"code": body["pairing_code"]},
                headers=_cust_headers(),
            )
            assert paired.status_code == 200
            assert paired.json()["session_id"] == body["session_id"]
