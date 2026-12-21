from tradebot.logging_utils import redact_mapping


def test_redact_mapping_hides_secrets():
    raw = {
        "secret": "s3cret",
        "api_key": "abc",
        "symbol": "BTC/USDT",
        "nested": {"password": "x", "qty": 1},
    }
    redacted = redact_mapping(raw)
    assert redacted["secret"] == "***REDACTED***"
    assert redacted["api_key"] == "***REDACTED***"
    assert redacted["symbol"] == "BTC/USDT"
    assert redacted["nested"]["password"] == "***REDACTED***"
    assert redacted["nested"]["qty"] == 1
    assert raw["secret"] == "s3cret"
