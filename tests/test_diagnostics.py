"""Config entry diagnostics."""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from custom_components.zwave_multicast_group.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import HOME_ID, LEFT, RIGHT, setup_group


async def test_diagnostics(hass: HomeAssistant, zwave) -> None:
    entry = await setup_group(
        hass, "cover", "Bonus Blinds", [LEFT, RIGHT, "cover.gone"], travel_time=45
    )
    diag = await async_get_config_entry_diagnostics(hass, entry)

    assert diag["entry"] == {
        "title": "Bonus Blinds",
        "version": "1.2",
        "state": "loaded",
        "options": {
            "group_type": "cover",
            "name": "Bonus Blinds",
            "entities": [LEFT, RIGHT, "cover.gone"],
            "travel_time": 45,
        },
    }
    assert diag["members"] == [
        {"entity_id": LEFT, "in_registry": True, "platform": "zwave_js", "disabled": False,
         "state": "open"},
        {"entity_id": RIGHT, "in_registry": True, "platform": "zwave_js", "disabled": False,
         "state": "open"},
        {"entity_id": "cover.gone", "in_registry": False, "platform": None, "disabled": None,
         "state": None},
    ]

    group = diag["group"]
    assert group["entity_id"] == "cover.bonus_blinds"
    assert group["available"] is True
    assert group["attributes"]["multicast_failures"] == 0
    assert group["unresolved_members"] == ["cover.gone"]
    left = group["resolved_members"][0]
    assert left["entity_id"] == LEFT
    assert left["ref"]["node_id"] == 143
    assert left["ref"]["value_id"] == "143-106-0-currentValue-13"
    assert left["stop_property"] == "levelChangeUp"
    assert left["multicast"] is True
    # The unique ID carries the controller's home ID; diagnostics never include it.
    assert str(HOME_ID) not in str(diag)


async def test_diagnostics_of_an_unloaded_group(hass: HomeAssistant, zwave) -> None:
    entry = await setup_group(hass, "cover", "Bonus Blinds", [LEFT, RIGHT])
    assert await hass.config_entries.async_unload(entry.entry_id)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["entry"]["state"] == "not_loaded"
    assert diag["group"] is None
