from fastapi.testclient import TestClient
from tradebot.connectors import PaperExecutor
from tradebot.webhook import MAX_PAYLOAD_BYTES, create_app


def client(executor: PaperExecutor | None = None) -> TestClient:
    return TestClient(create_app(executor or PaperExecutor(fee_bps=0), secret="s3cret"))


def _alert(**overrides):
    payload = {
        "secret": "s3cret",
        "symbol": "BTC/USDT",
        "side": "buy",
        "qty": 0.01,
        "price": 60000,
    }
    payload.update(overrides)
    return payload


def test_health():
    assert client().get("/health").json()["mode"] == "paper"


def test_valid_alert_fills():
    r = client().post("/webhook/tradingview", json=_alert())
    assert r.status_code == 200
    body = r.json()
    assert body["position"] == 0.01
    assert body["order_id"]


def test_bad_secret_rejected():
    r = client().post("/webhook/tradingview", json=_alert(secret="nope"))
    assert r.status_code == 401
    assert r.json()["detail"] == "invalid secret"


def test_header_secret_accepted():
    r = client().post(
        "/webhook/tradingview",
        json=_alert(secret=None),
        headers={"X-Tradebot-Secret": "s3cret"},
    )
    assert r.status_code == 200


def test_invalid_payload():
    r = client().post("/webhook/tradingview", json=_alert(side="hold"))
    assert r.status_code == 422


def test_non_finite_qty_rejected():
    # Standard JSON cannot encode inf; overflowed numbers still reach the API as inf.
    body = (
        '{"secret":"s3cret","symbol":"BTC/USDT","side":"buy","qty":1e1000,"price":60000}'
    )
    r = client().post(
        "/webhook/tradingview",
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 422
    assert "non-finite" in r.text


def test_duplicate_alert_rejected():
    c = client()
    first = c.post("/webhook/tradingview", json=_alert())
    second = c.post("/webhook/tradingview", json=_alert())
    assert first.status_code == 200
    assert second.status_code == 409


def test_duplicate_alert_id_rejected():
    c = client()
    first = c.post("/webhook/tradingview", json=_alert(alert_id="tv-1"))
    second = c.post("/webhook/tradingview", json=_alert(alert_id="tv-1", qty=0.02))
    assert first.status_code == 200
    assert second.status_code == 409
    assert first.json()["position"] == 0.01


def test_stale_timestamp_rejected():
    app = create_app(PaperExecutor(fee_bps=0), secret="s3cret", clock=lambda: 1_700_000_000.0)
    r = TestClient(app).post(
        "/webhook/tradingview",
        json=_alert(timestamp=1_700_000_000.0 - 1_000),
    )
    assert r.status_code == 401


def test_payload_size_limit():
    huge = _alert(symbol="B" * (MAX_PAYLOAD_BYTES + 10))
    r = client().post("/webhook/tradingview", json=huge)
    assert r.status_code in {413, 422}


def test_risk_halt_returns_423():
    ex = PaperExecutor(cash=10_000.0, fee_bps=0)
    c = client(ex)
    assert c.post("/webhook/tradingview", json=_alert(alert_id="open")).status_code == 200
    ex.engage_kill_switch("test")
    halted = c.post("/webhook/tradingview", json=_alert(alert_id="again", qty=0.02))
    assert halted.status_code == 423
