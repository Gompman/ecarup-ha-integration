"""Tests for sanitizing stored charging history."""

from custom_components.ecarup import _sanitize_history_item


def test_history_cache_strips_private_and_large_payload_fields() -> None:
    item = {
        "id": "charge-id",
        "driverIdentifier": "private-driver-id",
        "signedTransaction": {"format": "OCMF", "data": "large-signed-payload"},
        "station": {"id": "station-id", "name": "Station"},
        "consumptionKwh": 12.5,
    }

    cached = _sanitize_history_item(item)

    assert "driverIdentifier" not in cached
    assert "signedTransaction" not in cached
    assert cached["consumptionKwh"] == 12.5
