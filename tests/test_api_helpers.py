"""Small unit tests for integration data conversions."""

import json
from datetime import UTC, datetime
from pathlib import Path

from custom_components.ecarup.diagnostics import _diagnostic_station_data
from custom_components.ecarup.sensor import (
    _history_is_complete,
    _latest_charging,
    _monthly_energy_kwh,
    _station_total_energy_kwh,
    _sum_station_owner_earnings,
)


def test_diagnostic_station_data_excludes_coordinates_and_history_payloads() -> None:
    result = _diagnostic_station_data(
        {
            "station-1": {
                "station": {
                    "id": "station-1",
                    "name": "Home charger",
                    "latitude": 1.0,
                    "longitude": 2.0,
                },
                "history": [{"driverIdentifier": "private", "id": "charge-1"}],
                "history_has_more": False,
                "history_backfill_complete": True,
            }
        }
    )

    assert "latitude" not in result["station-1"]["station"]
    assert "longitude" not in result["station-1"]["station"]
    assert result["station-1"]["history_count"] == 1
    assert "history" not in result["station-1"]


def test_sum_station_owner_earnings_by_currency() -> None:
    histories = [
        {"stationOwnerEarnings": {"currency": "CHF", "energy": 2.1, "time": 0.5}},
        {"stationOwnerEarnings": {"currency": "CHF", "energy": 3.4, "penalty": 0.1}},
        {"stationOwnerEarnings": {"currency": "EUR", "energy": 4}},
    ]

    assert _sum_station_owner_earnings(histories) == {"CHF": 6.1, "EUR": 4.0}


def test_monthly_energy_uses_start_time_month() -> None:
    timezone = datetime.now().astimezone().tzinfo
    now = datetime(2026, 11, 28, 12, tzinfo=timezone)
    histories = [
        {
            "startTime": datetime(2026, 11, 1, 0, tzinfo=timezone).isoformat(),
            "consumptionKwh": 2.25,
        },
        {
            "startTime": datetime(2026, 10, 31, 23, 30, tzinfo=timezone).isoformat(),
            "consumptionKwh": 3.5,
        },
        {
            "startTime": datetime(2026, 11, 28, 10, tzinfo=timezone).isoformat(),
            "consumptionKwh": 1.25,
        },
    ]

    assert _monthly_energy_kwh(histories, now) == 3.5
    assert _latest_charging(histories) == histories[2]


def test_monthly_energy_is_unknown_if_a_session_has_no_reading() -> None:
    now = datetime(2026, 11, 28, 12, tzinfo=UTC)
    histories = [
        {"startTime": "2026-11-01T00:00:00Z", "consumptionKwh": 2.25},
        {"startTime": "2026-11-02T00:00:00Z", "consumptionKwh": None},
    ]

    assert _monthly_energy_kwh(histories, now) is None


def test_owner_earnings_sum_treats_omitted_components_as_zero() -> None:
    assert _sum_station_owner_earnings(
        [{"stationOwnerEarnings": {"currency": "EUR", "energy": 2.75}}]
    ) == {"EUR": 2.75}


def test_total_energy_uses_larger_complete_meter_or_history_sum() -> None:
    histories = [
        {"consumptionKwh": 4.0},
        {"consumptionKwh": 3.0},
    ]

    assert _station_total_energy_kwh([{"activeEnergyImport": 5000}], histories) == 7.0
    assert _station_total_energy_kwh([{"activeEnergyImport": 9000}], histories) == 9.0


def test_history_completeness_rejects_partial_or_truncated_backfill() -> None:
    assert _history_is_complete({"history_backfill_complete": True})
    assert not _history_is_complete({"history_backfill_complete": False})
    assert not _history_is_complete(
        {"history_backfill_complete": True, "history_has_more": True}
    )


def test_example_history_station_owner_earnings_are_summable() -> None:
    fixture_path = Path(__file__).parent / "fixtures" / "charging_history_sample.json"
    response = json.loads(fixture_path.read_text())
    histories = response["histories"]

    assert len(histories) == 5
    assert _sum_station_owner_earnings(histories) == {"EUR": 39.6}
    assert "stationOwnerEarnings" in histories[0]
    assert histories[0]["stationOwnerEarnings"]["energy"] == 4.8


def test_monthly_energy_returns_zero_for_an_empty_month() -> None:
    assert _monthly_energy_kwh([], datetime(2026, 11, 28, tzinfo=UTC)) == 0
