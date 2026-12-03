"""Z-Wave Multicast Group: group Z-Wave JS entities and drive them with one multicast frame."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, issue_registry as ir

from .const import CONF_ENTITIES, CONF_GROUP_TYPE, DOMAIN

if TYPE_CHECKING:
    from .entity import ZwaveMulticastGroupEntity

_LOGGER = logging.getLogger(__name__)


@dataclass
class ZwaveMulticastGroupData:
    """What a loaded group keeps: its entity, once it's added (for diagnostics)."""

    entity: ZwaveMulticastGroupEntity | None = None


type ZwaveMulticastGroupConfigEntry = ConfigEntry[ZwaveMulticastGroupData]


def _platforms(entry: ZwaveMulticastGroupConfigEntry) -> list[Platform]:
    return [Platform(entry.options[CONF_GROUP_TYPE])]


def _missing_members_issue_id(entry: ZwaveMulticastGroupConfigEntry) -> str:
    return f"missing_members_{entry.entry_id}"


@callback
def _async_check_members(hass: HomeAssistant, entry: ZwaveMulticastGroupConfigEntry) -> None:
    """Raise a repair issue while members are gone from the entity registry.

    A member that was deleted, or whose entity ID was changed, silently drops out of the
    group, because the group only knows the entity IDs it was set up with.
    """
    ent_reg = er.async_get(hass)
    missing = [
        entity_id
        for entity_id in entry.options[CONF_ENTITIES]
        if ent_reg.async_get(entity_id) is None
    ]
    issue_id = _missing_members_issue_id(entry)
    if not missing:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="missing_members",
        translation_placeholders={"group": entry.title, "members": ", ".join(missing)},
    )


async def async_setup_entry(hass: HomeAssistant, entry: ZwaveMulticastGroupConfigEntry) -> bool:
    """Set up a multicast group from a config entry."""
    entry.runtime_data = ZwaveMulticastGroupData()
    members = set(entry.options[CONF_ENTITIES])

    @callback
    def _member_registry_event(event_data: er.EventEntityRegistryUpdatedData) -> bool:
        old_entity_id = event_data.get("old_entity_id")
        return event_data["entity_id"] in members or old_entity_id in members

    @callback
    def _async_member_registry_updated(_event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        _async_check_members(hass, entry)

    _async_check_members(hass, entry)
    entry.async_on_unload(
        hass.bus.async_listen(
            er.EVENT_ENTITY_REGISTRY_UPDATED,
            _async_member_registry_updated,
            event_filter=_member_registry_event,
        )
    )
    await hass.config_entries.async_forward_entry_setups(entry, _platforms(entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ZwaveMulticastGroupConfigEntry) -> bool:
    """Unload a multicast group."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, _platforms(entry)):
        # Set-up checks again; a disabled or deleted group shouldn't leave a repair behind.
        ir.async_delete_issue(hass, DOMAIN, _missing_members_issue_id(entry))
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ZwaveMulticastGroupConfigEntry) -> None:
    """Drop the group's repair issue, if it still has one."""
    ir.async_delete_issue(hass, DOMAIN, _missing_members_issue_id(entry))


async def async_migrate_entry(
    hass: HomeAssistant, entry: ZwaveMulticastGroupConfigEntry
) -> bool:
    """1.1 -> 1.2: every 0.1.x group was a cover group; record that as its group type.

    Home Assistant refuses an entry from a newer major version before it gets here.
    """
    if entry.minor_version < 2:
        hass.config_entries.async_update_entry(
            entry,
            options={**entry.options, CONF_GROUP_TYPE: entry.options.get(CONF_GROUP_TYPE, "cover")},
            minor_version=2,
        )
        _LOGGER.debug("Migrated %s to 1.2 (group_type cover)", entry.title)
    return True
