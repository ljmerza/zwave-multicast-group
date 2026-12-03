"""Config and options flow: group-type menu, per-domain steps, member validation."""

from __future__ import annotations

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.zwave_multicast_group.const import DOMAIN

from .conftest import (
    COLOR_BULB,
    DIM_A,
    DIM_B,
    FAN_A,
    FAN_B,
    HOME_ID,
    LEFT,
    PLUG_A,
    PLUG_B,
    RIGHT,
    setup_group,
)


async def _start(hass: HomeAssistant, group_type: str) -> dict:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.MENU
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": group_type}
    )


async def _finish(hass: HomeAssistant, flow_id: str, user_input: dict) -> dict:
    """Resubmit valid input on a flow that showed an error; it creates the entry."""
    result = await hass.config_entries.flow.async_configure(flow_id, user_input)
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    # Groups have no unique ID: a duplicate is found by comparing type and members.
    assert result["result"].unique_id is None
    return result


VALID = {
    "cover": {"name": "x", "entities": [LEFT, RIGHT], "travel_time": 30},
    "light": {"name": "x", "entities": [DIM_A, DIM_B], "verify_delay": 5},
    "switch": {"name": "x", "entities": [PLUG_A, PLUG_B], "verify_delay": 5},
    "fan": {"name": "x", "entities": [FAN_A, FAN_B], "verify_delay": 5},
}


async def test_menu_offers_every_group_type(hass: HomeAssistant, zwave) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.MENU
    assert list(result["menu_options"]) == ["cover", "fan", "light", "switch"]


async def test_create_cover_group(hass: HomeAssistant, zwave) -> None:
    result = await _start(hass, "cover")
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "cover"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"name": "Bonus Room Blinds", "entities": [LEFT, RIGHT], "travel_time": 45},
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Bonus Room Blinds"
    assert result["options"]["group_type"] == "cover"
    assert result["options"]["entities"] == [LEFT, RIGHT]
    assert result["options"]["travel_time"] == 45
    assert result["result"].minor_version == 2
    assert result["result"].unique_id is None
    assert hass.states.get("cover.bonus_room_blinds") is not None


@pytest.mark.parametrize(
    ("group_type", "entities", "entity_id"),
    [
        ("light", [DIM_A, DIM_B], "light.den"),
        ("switch", [PLUG_A, PLUG_B], "switch.den"),
        ("fan", [FAN_A, FAN_B], "fan.den"),
    ],
)
async def test_create_other_groups(
    hass: HomeAssistant, zwave, group_type: str, entities: list[str], entity_id: str
) -> None:
    result = await _start(hass, group_type)
    assert result["step_id"] == group_type
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Den", "entities": entities, "verify_delay": 4}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == {
        "group_type": group_type,
        "name": "Den",
        "entities": entities,
        "verify_delay": 4,
    }
    assert result["result"].unique_id is None
    assert hass.states.get(entity_id) is not None


async def test_needs_two_members(hass: HomeAssistant, zwave) -> None:
    result = await _start(hass, "cover")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "x", "entities": [LEFT], "travel_time": 45}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "too_few_entities"}
    await _finish(hass, result["flow_id"], VALID["cover"])


async def test_rejects_non_zwave_cover(hass: HomeAssistant, zwave) -> None:
    hass.states.async_set("cover.template_thing", "open", {"current_position": 100})
    result = await _start(hass, "cover")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"name": "x", "entities": [LEFT, "cover.template_thing"], "travel_time": 45},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "not_position_cover"}
    await _finish(hass, result["flow_id"], VALID["cover"])


async def test_rejects_member_of_another_domain(hass: HomeAssistant, zwave) -> None:
    from homeassistant.data_entry_flow import InvalidData

    result = await _start(hass, "light")
    with pytest.raises(InvalidData):  # the entity selector already pins the domain
        await hass.config_entries.flow.async_configure(
            result["flow_id"], {"name": "x", "entities": [DIM_A, PLUG_A], "verify_delay": 5}
        )
    await _finish(hass, result["flow_id"], VALID["light"])


@pytest.mark.parametrize(
    ("domain", "value_id", "group_type"),
    [
        ("switch", "60-112-0-12", "switch"),  # configuration parameter switch
        ("switch", "61-135-0-value", "switch"),  # indicator switch
        ("light", "62-51-0-currentColor", "light"),  # Color Switch-only light
        ("light", "63-32-0-currentValue", "light"),  # Basic CC light
        ("fan", "64-68-0-mode", "fan"),  # thermostat fan mode
        ("cover", "65-102-0-currentState", "cover"),  # barrier operator (garage door)
        ("cover", "66-106-0-currentValue-23", "cover"),  # slat tilt only
    ],
)
async def test_rejects_unsupported_zwave_values(
    hass: HomeAssistant, zwave, domain: str, value_id: str, group_type: str
) -> None:
    ent_reg = er.async_get(hass)
    entry = ent_reg.async_get_or_create(
        domain, "zwave_js", f"{HOME_ID}.{value_id}", config_entry=zwave.entry
    )
    good = {"cover": LEFT, "light": DIM_A, "switch": PLUG_A, "fan": FAN_A}[group_type]
    delay = {"travel_time": 30} if group_type == "cover" else {"verify_delay": 5}
    result = await _start(hass, group_type)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "x", "entities": [good, entry.entity_id], **delay}
    )
    expected = "not_position_cover" if group_type == "cover" else "unsupported_member"
    assert result["errors"] == {"base": expected}
    await _finish(hass, result["flow_id"], VALID[group_type])


async def test_rejects_config_category_entity(hass: HomeAssistant, zwave) -> None:
    from homeassistant.const import EntityCategory

    ent_reg = er.async_get(hass)
    led = ent_reg.async_get_or_create(
        "light",
        "zwave_js",
        f"{HOME_ID}.1-37-0-currentValue",
        config_entry=zwave.entry,
        entity_category=EntityCategory.CONFIG,
    )
    result = await _start(hass, "light")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "x", "entities": [DIM_A, led.entity_id], "verify_delay": 5}
    )
    assert result["errors"] == {"base": "unsupported_member"}
    await _finish(hass, result["flow_id"], VALID["light"])


async def test_rejects_gate(hass: HomeAssistant, zwave) -> None:
    ent_reg = er.async_get(hass)
    gate = ent_reg.async_get_or_create(
        "cover",
        "zwave_js",
        f"{HOME_ID}.70-38-0-currentValue",
        config_entry=zwave.entry,
        original_device_class="gate",
    )
    result = await _start(hass, "cover")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "x", "entities": [LEFT, gate.entity_id], "travel_time": 30}
    )
    assert result["errors"] == {"base": "unsafe_member"}
    await _finish(hass, result["flow_id"], VALID["cover"])


async def test_cover_options_flow(hass: HomeAssistant, zwave) -> None:
    entry = await setup_group(
        hass, "cover", "Bonus Blinds", [LEFT, RIGHT], travel_time=45
    )
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "cover"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"entities": [LEFT, RIGHT], "travel_time": 30}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["travel_time"] == 30
    assert entry.options["group_type"] == "cover"


async def test_light_options_flow(hass: HomeAssistant, zwave) -> None:
    entry = await setup_group(hass, "light", "Den", [DIM_A, DIM_B], verify_delay=5)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "light"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"entities": [DIM_A, DIM_B], "verify_delay": 9}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["verify_delay"] == 9


async def test_same_members_twice_aborts(hass: HomeAssistant, zwave) -> None:
    await setup_group(hass, "cover", "Bonus Blinds", [LEFT, RIGHT])
    result = await _start(hass, "cover")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Again", "entities": [RIGHT, LEFT], "travel_time": 45}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_same_members_in_another_group_type_is_fine(hass: HomeAssistant, zwave) -> None:
    await setup_group(hass, "light", "Den", [DIM_A, DIM_B])
    await setup_group(hass, "switch", "Plugs", [PLUG_A, PLUG_B])
    result = await _start(hass, "light")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Den too", "entities": [DIM_A, DIM_B, COLOR_BULB],
                            "verify_delay": 5}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id is None


async def test_options_cant_copy_another_group(hass: HomeAssistant, zwave) -> None:
    await setup_group(hass, "light", "Den", [DIM_A, DIM_B])
    entry = await setup_group(hass, "light", "Den and bulb", [DIM_A, DIM_B, COLOR_BULB])
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"entities": [DIM_B, DIM_A], "verify_delay": 5}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "already_configured"}

    # Saving its own members unchanged is fine.
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"entities": [DIM_A, DIM_B, COLOR_BULB], "verify_delay": 6}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["verify_delay"] == 6


async def test_existing_duplicate_pair_stays_editable(hass: HomeAssistant, zwave) -> None:
    """0.2.0 allowed two groups with the same members; their settings still save."""
    await setup_group(hass, "cover", "Bonus Blinds", [LEFT, RIGHT], travel_time=45)
    entry = await setup_group(hass, "cover", "Bonus Blinds 2", [LEFT, RIGHT], travel_time=45)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"entities": [RIGHT, LEFT], "travel_time": 30}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["travel_time"] == 30


def _gate(hass: HomeAssistant, zwave) -> str:
    return er.async_get(hass).async_get_or_create(
        "cover",
        "zwave_js",
        f"{HOME_ID}.70-38-0-currentValue",
        config_entry=zwave.entry,
        original_device_class="gate",
    ).entity_id


def _config_led(hass: HomeAssistant, zwave) -> str:
    from homeassistant.const import EntityCategory

    return er.async_get(hass).async_get_or_create(
        "light",
        "zwave_js",
        f"{HOME_ID}.1-37-0-currentValue",
        config_entry=zwave.entry,
        entity_category=EntityCategory.CONFIG,
    ).entity_id


@pytest.mark.parametrize(
    ("group_type", "bad_members", "error"),
    [
        ("cover", lambda hass, zwave: [LEFT], "too_few_entities"),
        ("cover", lambda hass, zwave: [LEFT, "cover.template_thing"], "not_position_cover"),
        ("cover", lambda hass, zwave: [LEFT, _gate(hass, zwave)], "unsafe_member"),
        ("light", lambda hass, zwave: [DIM_A], "too_few_entities"),
        ("light", lambda hass, zwave: [DIM_A, _config_led(hass, zwave)], "unsupported_member"),
        ("switch", lambda hass, zwave: [PLUG_A, "switch.not_zwave"], "unsupported_member"),
        ("fan", lambda hass, zwave: [FAN_A, "fan.not_zwave"], "unsupported_member"),
    ],
)
async def test_options_flow_errors_recover(
    hass: HomeAssistant, zwave, group_type: str, bad_members, error: str
) -> None:
    """Each member error the options flow can show, then a fix that saves."""
    valid = dict(VALID[group_type])
    valid.pop("name")
    delay_key = "travel_time" if group_type == "cover" else "verify_delay"
    entry = await setup_group(
        hass, group_type, "Group", valid["entities"], **{delay_key: valid[delay_key]}
    )
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == group_type
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**valid, "entities": bad_members(hass, zwave)}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**valid, delay_key: valid[delay_key] + 1}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[delay_key] == valid[delay_key] + 1
    assert entry.options["entities"] == valid["entities"]
