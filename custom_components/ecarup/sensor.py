"""Sensors for eCarUp stations and charging history."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfEnergy
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import ECarUpConfigEntry, ECarUpCoordinator
from .const import DOMAIN

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass, entry: ECarUpConfigEntry, async_add_entities
) -> None:
    coordinator: ECarUpCoordinator = entry.runtime_data.coordinator
    known_entity_ids: set[str] = set()

    @callback
    def _add_new_entities() -> None:
        entities = _build_entities(coordinator)
        new_entities = [
            entity for entity in entities if entity.unique_id not in known_entity_ids
        ]
        if new_entities:
            known_entity_ids.update(entity.unique_id for entity in new_entities)
            async_add_entities(new_entities)

    _add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_entities))


def _build_entities(coordinator: ECarUpCoordinator) -> list[Entity]:
    """Build station and connector entities for the current API snapshot."""
    entities: list[Entity] = []
    for station_id, data in coordinator.data.items():
        station = data["station"]
        entities.extend(
            [
                ECarUpEnergyTotalSensor(coordinator, station_id, station),
                ECarUpRevenueTotalSensor(coordinator, station_id, station),
                ECarUpMonthlyEnergySensor(coordinator, station_id, station),
                ECarUpMonthlyEarningsSensor(coordinator, station_id, station),
                ECarUpLastChargingEnergySensor(coordinator, station_id, station),
                ECarUpLastChargingEarningsSensor(coordinator, station_id, station),
            ]
        )
        for connector in station.get("connectors", []):
            connector_id = str(connector.get("id", ""))
            if connector_id:
                entities.append(
                    ECarUpConnectorStatusSensor(
                        coordinator, station_id, station, connector
                    )
                )
    return entities


class ECarUpStationEntity(CoordinatorEntity[ECarUpCoordinator], SensorEntity):
    """Base entity associated with one station."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: ECarUpCoordinator, station_id: str, station: dict[str, Any]
    ) -> None:
        super().__init__(coordinator)
        self.station_id = station_id
        self.station_name = station.get("name") or station_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, station_id)},
            name=self.station_name,
            manufacturer="eCarUp",
            model="Charging station",
        )

    @property
    def available(self) -> bool:
        """Unavailable when this station disappeared from the latest response."""
        return super().available and self.station_id in self.coordinator.data


class ECarUpEnergyTotalSensor(ECarUpStationEntity):
    """Cumulative energy from station meters, with charging history as fallback."""

    _attr_translation_key = "energy_total"
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 2

    @property
    def unique_id(self) -> str:
        return f"{self.station_id}_energy_total"

    @property
    def native_value(self) -> float | None:
        data = self.coordinator.data[self.station_id]
        return _station_total_energy_kwh(
            data["station"].get("connectors", []), data["history"]
        )


class ECarUpRevenueTotalSensor(ECarUpStationEntity):
    """Cumulative station-owner earnings from charging history."""

    _attr_translation_key = "revenue_total"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL

    @property
    def unique_id(self) -> str:
        return f"{self.station_id}_revenue_total"

    @property
    def _earnings_by_currency(self) -> dict[str, float]:
        return _sum_station_owner_earnings(
            self.coordinator.data[self.station_id]["history"]
        )

    @property
    def native_unit_of_measurement(self) -> str | None:
        currencies = self._earnings_by_currency
        return next(iter(currencies)) if len(currencies) == 1 else None

    @property
    def native_value(self) -> float | None:
        currencies = self._earnings_by_currency
        if len(currencies) != 1:
            return None
        return next(iter(currencies.values()))


class ECarUpMonthlyEnergySensor(ECarUpStationEntity):
    """Energy delivered during the current local calendar month."""

    _attr_translation_key = "monthly_energy"
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 2

    @property
    def unique_id(self) -> str:
        return f"{self.station_id}_monthly_energy"

    @property
    def native_value(self) -> float | None:
        station_data = self.coordinator.data[self.station_id]
        if not _history_is_complete(station_data):
            return None
        current_month = _current_month_history(station_data["history"], dt_util.now())
        if any(item.get("consumptionKwh") is None for item in current_month):
            return None
        return _monthly_energy_kwh(station_data["history"], dt_util.now())

    @property
    def last_reset(self) -> datetime:
        return _month_start(dt_util.now())


class ECarUpMonthlyEarningsSensor(ECarUpStationEntity):
    """Station-owner earnings for sessions started during the current month."""

    _attr_translation_key = "monthly_earnings"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL

    @property
    def unique_id(self) -> str:
        return f"{self.station_id}_monthly_earnings"

    @property
    def _earnings_by_currency(self) -> dict[str, float] | None:
        station_data = self.coordinator.data[self.station_id]
        if not _history_is_complete(station_data):
            return None
        monthly_earnings = _monthly_station_earnings(
            station_data["history"], dt_util.now()
        )
        if monthly_earnings is None:
            return None
        if monthly_earnings:
            return monthly_earnings
        all_earnings = _sum_station_owner_earnings(station_data["history"])
        currencies = set(all_earnings)
        if len(currencies) != 1:
            return None
        return {next(iter(currencies)): 0.0}

    @property
    def native_unit_of_measurement(self) -> str | None:
        currencies = self._earnings_by_currency
        if currencies is None:
            return None
        return next(iter(currencies)) if len(currencies) == 1 else None

    @property
    def native_value(self) -> float | None:
        currencies = self._earnings_by_currency
        if currencies is None:
            return None
        if len(currencies) != 1:
            return None
        return next(iter(currencies.values()))

    @property
    def last_reset(self) -> datetime:
        return _month_start(dt_util.now())


class ECarUpLastChargingEnergySensor(ECarUpStationEntity):
    """Energy used in the latest charging session."""

    _attr_translation_key = "last_charging_energy"
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2

    @property
    def unique_id(self) -> str:
        return f"{self.station_id}_last_charging_energy"

    @property
    def native_value(self) -> float | None:
        latest = _latest_charging(self.coordinator.data[self.station_id]["history"])
        if latest is None or latest.get("consumptionKwh") is None:
            return None
        return float(latest["consumptionKwh"])

class ECarUpLastChargingEarningsSensor(ECarUpStationEntity):
    """Station-owner earnings from the latest charging session."""

    _attr_translation_key = "last_charging_earnings"
    _attr_device_class = SensorDeviceClass.MONETARY

    @property
    def unique_id(self) -> str:
        return f"{self.station_id}_last_charging_earnings"

    @property
    def _latest_earnings(self) -> dict[str, float]:
        latest = _latest_charging(self.coordinator.data[self.station_id]["history"])
        if latest is None:
            return {}
        return _sum_station_owner_earnings([latest])

    @property
    def native_unit_of_measurement(self) -> str | None:
        currencies = self._latest_earnings
        return next(iter(currencies)) if len(currencies) == 1 else None

    @property
    def native_value(self) -> float | None:
        currencies = self._latest_earnings
        if len(currencies) != 1:
            return None
        return next(iter(currencies.values()))

class ECarUpConnectorStatusSensor(ECarUpStationEntity):
    """Expose the connector's reported status with only useful attributes."""

    def __init__(
        self,
        coordinator: ECarUpCoordinator,
        station_id: str,
        station: dict[str, Any],
        connector: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, station_id, station)
        self.connector_id = str(connector["id"])
        number = connector.get("number")
        name = connector.get("name") or (
            f"Connector {number}" if number is not None else "Connector"
        )
        self.entity_description = SensorEntityDescription(
            key="connector_status",
            translation_key="connector_status",
        )
        self._attr_translation_placeholders = {"connector": name}
        self._attr_unique_id = f"{station_id}_{self.connector_id}_status"

    @property
    def available(self) -> bool:
        """Unavailable when this connector is absent from the station response."""
        if not super().available:
            return False
        connectors = self.coordinator.data[self.station_id]["station"].get(
            "connectors", []
        )
        return any(
            str(connector.get("id")) == self.connector_id for connector in connectors
        )

    @property
    def _connector(self) -> dict[str, Any]:
        connectors = self.coordinator.data[self.station_id]["station"].get(
            "connectors", []
        )
        return next(
            (item for item in connectors if str(item.get("id")) == self.connector_id),
            {},
        )

    @property
    def native_value(self) -> str | None:
        """Return the raw eCarUp connector state."""
        state = self._connector.get("state")
        return str(state) if state is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        connector = self._connector
        attributes = {
            "connector_number": connector.get("number"),
            # Live responses report activePowerTotal in kW despite docs saying W.
            "active_power_kw": connector.get("activePowerTotal"),
        }
        charging = self.coordinator.data[self.station_id].get("active", {}).get(
            self.connector_id
        )
        if charging is not None and charging.get("status") is not None:
            attributes["charging_status"] = charging["status"]
        if self.connector_id in self.coordinator.data[self.station_id].get(
            "active_unavailable", set()
        ):
            attributes["active_session_details_unavailable"] = True
        return {key: value for key, value in attributes.items() if value is not None}


def _latest_charging(histories: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Return the newest session with a parseable start time."""
    dated_histories = [
        (dt_util.parse_datetime(item.get("startTime") or ""), item)
        for item in histories
    ]
    dated_histories = [(start, item) for start, item in dated_histories if start]
    if not dated_histories:
        return None
    return max(
        dated_histories, key=lambda dated_item: dt_util.as_utc(dated_item[0])
    )[1]


def _current_month_history(
    histories: list[dict[str, Any]], now: datetime
) -> list[dict[str, Any]]:
    """Return sessions whose start time falls within the current local month."""
    local_now = now.astimezone() if now.tzinfo is not None else dt_util.as_local(now)
    month_start = _month_start(local_now)
    next_month = (
        month_start.replace(year=month_start.year + 1, month=1)
        if month_start.month == 12
        else month_start.replace(month=month_start.month + 1)
    )
    current: list[dict[str, Any]] = []
    for item in histories:
        start_time = dt_util.parse_datetime(item.get("startTime") or "")
        if start_time is None:
            continue
        local_start = (
            start_time.astimezone()
            if start_time.tzinfo is not None
            else dt_util.as_local(start_time)
        )
        if month_start <= local_start < next_month:
            current.append(item)
    return current


def _month_start(now: datetime) -> datetime:
    """Get the start of the current local calendar month."""
    local_now = now.astimezone() if now.tzinfo is not None else dt_util.as_local(now)
    return local_now.replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )


def _history_is_complete(station_data: dict[str, Any]) -> bool:
    """Avoid publishing a misleading monthly subtotal from partial history."""
    return station_data.get("history_backfill_complete", False) and not station_data.get(
        "history_has_more", False
    )


def _monthly_energy_kwh(
    histories: list[dict[str, Any]], now: datetime
) -> float | None:
    """Sum monthly kWh only when every session has an energy reading."""
    current = _current_month_history(histories, now)
    if any(item.get("consumptionKwh") is None for item in current):
        return None
    values = [float(item["consumptionKwh"]) for item in current]
    return round(sum(values), 3)


def _sum_import_energy_kwh(connectors: list[dict[str, Any]]) -> float | None:
    """Sum complete connector import counters, which the API reports in Wh."""
    if not connectors:
        return None
    if any(connector.get("activeEnergyImport") is None for connector in connectors):
        return None
    return round(
        sum(float(connector["activeEnergyImport"]) for connector in connectors) / 1000,
        3,
    )


def _sum_history_energy_kwh(histories: list[dict[str, Any]]) -> float | None:
    """Sum energy in history entries when every session has a reading."""
    if not histories:
        return 0.0
    if any(item.get("consumptionKwh") is None for item in histories):
        return None
    return round(sum(float(item["consumptionKwh"]) for item in histories), 3)


def _station_total_energy_kwh(
    connectors: list[dict[str, Any]], histories: list[dict[str, Any]]
) -> float | None:
    """Use the higher complete meter or history total to tolerate meter resets."""
    totals = [
        total
        for total in (
            _sum_import_energy_kwh(connectors),
            _sum_history_energy_kwh(histories),
        )
        if total is not None
    ]
    return max(totals) if totals else None


def _monthly_station_earnings(
    histories: list[dict[str, Any]], now: datetime
) -> dict[str, float] | None:
    """Sum monthly earnings only when every session has currency information."""
    current = _current_month_history(histories, now)
    if any(
        not (item.get("stationOwnerEarnings") or {}).get("currency")
        for item in current
    ):
        return None
    return _sum_station_owner_earnings(current)


def _sum_station_owner_earnings(histories: list[dict[str, Any]]) -> dict[str, float]:
    """Sum station-owner earnings separately by currency."""
    totals: dict[str, float] = {}
    for charging in histories:
        earnings = charging.get("stationOwnerEarnings") or {}
        currency = earnings.get("currency")
        if not currency:
            continue
        amount = sum(
            float(earnings.get(component) or 0)
            for component in ("energy", "time", "penalty")
        )
        totals[currency] = totals.get(currency, 0) + amount
    return {currency: round(amount, 2) for currency, amount in totals.items()}
