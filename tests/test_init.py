"""Entry lifecycle: naming, unload, migration, missing-member repairs, availability logs."""

from __future__ import annotations

import logging
from unittest.mock import patch

from pytest_homeassistant_custom_component.common import MockConfigEntry
import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)

from custom_components.zwave_multicast_group.const import DOMAIN

from .conftest import HOME_ID, LEFT, PLUG_A, PLUG_B, RIGHT, set_member, setup_group

GROUP = "cover.bonus_blinds"


def _issue_id(entry: MockConfigEntry) -> str:
    return f"missing_members_{entry.entry_id}"


async def test_name_is_the_entry_title(hass: HomeAssistant, zwave) -> None:
    """The group is a service device named after the entry; the entity takes its name."""
    entry = await setup_group(hass, "cover", "Bonus Blinds", [LEFT, RIGHT])
    state = hass.states.get(GROUP)
    assert state.attributes["friendly_name"] == "Bonus Blinds"
    reg_entry = er.async_get(hass).async_get(GROUP)
    assert reg_entry.unique_id == entry.entry_id
    assert reg_entry.has_entity_name
    assert reg_entry.original_name is None
    device = dr.async_get(hass).async_get(reg_entry.device_id)
    assert device is not None
    assert device.identifiers == {(DOMAIN, entry.entry_id)}
    assert device.name == "Bonus Blinds"
    assert device.entry_type is dr.DeviceEntryType.SERVICE
    assert device.config_entry_id == entry.entry_id
    assert entry.runtime_data.entity is not None


async def test_upgrade_keeps_entity_id_and_name(hass: HomeAssistant, zwave) -> None:
    """A 0.2.0 group (no device, entity ID changed by the user) keeps both on upgrade."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Bonus Blinds",
        version=1,
        minor_version=2,
        options={"group_type": "cover", "name": "Bonus Blinds", "entities": [LEFT, RIGHT],
                 "travel_time": 45},
    )
    entry.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    ent_reg.async_get_or_create(
        "cover",
        DOMAIN,
        entry.entry_id,
        suggested_object_id="blinds_by_the_tv",
        config_entry=entry,
        original_name="Bonus Blinds",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(GROUP) is None
    state = hass.states.get("cover.blinds_by_the_tv")
    assert state.attributes["friendly_name"] == "Bonus Blinds"
    reg_entry = ent_reg.async_get("cover.blinds_by_the_tv")
    assert reg_entry.device_id is not None
    assert dr.async_get(hass).async_get(reg_entry.device_id).name == "Bonus Blinds"


async def test_removing_the_entry_removes_its_device(hass: HomeAssistant, zwave) -> None:
    entry = await setup_group(hass, "cover", "Bonus Blinds", [LEFT, RIGHT])
    dev_reg = dr.async_get(hass)
    assert dev_reg.async_get_device_by_identifier((DOMAIN, entry.entry_id), entry.entry_id) is not None
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert dev_reg.async_get_device_by_identifier((DOMAIN, entry.entry_id), entry.entry_id) is None
    assert er.async_get(hass).async_get(GROUP) is None


async def test_unload_and_reload(hass: HomeAssistant, zwave) -> None:
    entry = await setup_group(hass, "cover", "Bonus Blinds", [LEFT, RIGHT])
    data = entry.runtime_data
    assert data.entity is not None
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert hass.states.get(GROUP).state == "unavailable"
    assert data.entity is None

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(GROUP).state == "open"


async def test_migration_from_a_newer_major_version_fails(hass: HomeAssistant, zwave) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Future",
        version=2,
        options={"group_type": "cover", "name": "Future", "entities": [LEFT, RIGHT]},
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR


async def test_entry_from_a_newer_minor_version_is_left_alone(
    hass: HomeAssistant, zwave
) -> None:
    """A 1.3 entry (a newer release, then a downgrade) loads as it is."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Bonus Blinds",
        version=1,
        minor_version=3,
        options={"group_type": "cover", "name": "Bonus Blinds", "entities": [LEFT, RIGHT]},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.minor_version == 3
    assert hass.states.get(GROUP).state == "open"


async def test_failed_unload_keeps_the_repair(hass: HomeAssistant, zwave) -> None:
    issues = ir.async_get(hass)
    entry = await setup_group(hass, "cover", "Bonus Blinds", [LEFT, "cover.gone"])
    with patch.object(
        hass.config_entries, "async_unload_platforms", return_value=False
    ):
        assert not await hass.config_entries.async_unload(entry.entry_id)
    assert issues.async_get_issue(DOMAIN, _issue_id(entry)) is not None


async def test_missing_member_raises_a_repair(hass: HomeAssistant, zwave) -> None:
    issues = ir.async_get(hass)
    entry = await setup_group(hass, "cover", "Bonus Blinds", [LEFT, "cover.gone"])
    issue = issues.async_get_issue(DOMAIN, _issue_id(entry))
    assert issue is not None
    assert issue.translation_key == "missing_members"
    assert issue.translation_placeholders == {"group": "Bonus Blinds", "members": "cover.gone"}
    assert not issue.is_fixable

    # Unloading (disable, delete) takes it away; setting up checks again.
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert issues.async_get_issue(DOMAIN, _issue_id(entry)) is None


async def test_repair_follows_member_registry_changes(hass: HomeAssistant, zwave) -> None:
    issues = ir.async_get(hass)
    ent_reg = er.async_get(hass)
    entry = await setup_group(hass, "switch", "Plugs", [PLUG_A, PLUG_B])
    assert issues.async_get_issue(DOMAIN, _issue_id(entry)) is None

    # Renaming a member's entity ID leaves the group pointing at the old one.
    ent_reg.async_update_entity(PLUG_B, new_entity_id="switch.plug_renamed")
    await hass.async_block_till_done()
    issue = issues.async_get_issue(DOMAIN, _issue_id(entry))
    assert issue is not None
    assert issue.translation_placeholders["members"] == PLUG_B

    hass.states.async_remove(PLUG_B)
    ent_reg.async_update_entity("switch.plug_renamed", new_entity_id=PLUG_B)
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, _issue_id(entry)) is None

    # Deleting a member.
    ent_reg.async_remove(PLUG_A)
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, _issue_id(entry)) is not None

    # Changes to other entities don't touch it.
    ent_reg.async_get_or_create("switch", "zwave_js", f"{HOME_ID}.99-37-0-currentValue")
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, _issue_id(entry)) is not None


async def test_removing_the_entry_removes_its_repair(hass: HomeAssistant, zwave) -> None:
    issues = ir.async_get(hass)
    entry = await setup_group(hass, "cover", "Bonus Blinds", [LEFT, "cover.gone"])
    assert issues.async_get_issue(DOMAIN, _issue_id(entry)) is not None
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, _issue_id(entry)) is None


async def test_unavailable_is_logged_once_and_back_once(
    hass: HomeAssistant, zwave, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="custom_components.zwave_multicast_group")
    await setup_group(hass, "cover", "Bonus Blinds", [LEFT, RIGHT])

    hass.states.async_set(LEFT, "unavailable", {})
    await hass.async_block_till_done()
    assert hass.states.get(GROUP).state == "open"  # one member left
    hass.states.async_set(RIGHT, "unavailable", {})
    await hass.async_block_till_done()
    hass.states.async_set(RIGHT, "unavailable", {"friendly_name": "still down"})
    await hass.async_block_till_done()
    assert hass.states.get(GROUP).state == "unavailable"
    assert caplog.text.count("is unavailable because none of its members are") == 1

    set_member(hass, LEFT, 100)
    await hass.async_block_till_done()
    set_member(hass, RIGHT, 100)
    await hass.async_block_till_done()
    assert hass.states.get(GROUP).state == "open"
    assert caplog.text.count("is available again") == 1


async def test_unavailable_at_start_is_not_logged(
    hass: HomeAssistant, zwave, caplog: pytest.LogCaptureFixture
) -> None:
    """Members are often unavailable until Z-Wave JS loads; that isn't news."""
    caplog.set_level(logging.INFO, logger="custom_components.zwave_multicast_group")
    hass.states.async_set(LEFT, "unavailable", {})
    hass.states.async_set(RIGHT, "unavailable", {})
    await setup_group(hass, "cover", "Bonus Blinds", [LEFT, RIGHT])
    assert hass.states.get(GROUP).state == "unavailable"

    set_member(hass, LEFT, 100)
    await hass.async_block_till_done()
    assert hass.states.get(GROUP).state == "open"
    assert "unavailable because" not in caplog.text
    assert "available again" not in caplog.text
