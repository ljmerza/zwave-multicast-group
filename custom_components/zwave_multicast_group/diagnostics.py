"""Diagnostics for a Z-Wave multicast group.

Nothing here is secret: the group has no credentials, and members are listed by entity
ID and Z-Wave value ID (node, command class, endpoint), never by the unique ID that
carries the controller's home ID.
"""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from . import ZwaveMulticastGroupConfigEntry
from .const import CONF_ENTITIES


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ZwaveMulticastGroupConfigEntry
) -> dict[str, Any]:
    """The group's options, each member's registry and state, and how it'd be sent."""
    ent_reg = er.async_get(hass)
    members: list[dict[str, Any]] = []
    for entity_id in entry.options[CONF_ENTITIES]:
        registry_entry = ent_reg.async_get(entity_id)
        state = hass.states.get(entity_id)
        members.append(
            {
                "entity_id": entity_id,
                "in_registry": registry_entry is not None,
                "platform": registry_entry.platform if registry_entry else None,
                "disabled": registry_entry.disabled if registry_entry else None,
                "state": state.state if state else None,
            }
        )
    loaded = entry.state is ConfigEntryState.LOADED
    entity = entry.runtime_data.entity if loaded else None
    return {
        "entry": {
            "title": entry.title,
            "version": f"{entry.version}.{entry.minor_version}",
            "state": entry.state.value,
            "options": dict(entry.options),
        },
        "members": members,
        "group": entity.diagnostics() if entity is not None else None,
    }
