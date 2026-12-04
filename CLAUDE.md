# zwave-multicast-group

Home Assistant custom integration (domain `zwave_multicast_group`, a helper). Groups Z-Wave JS
covers, lights, switches or fans into one entity that commands them with one `zwave_js`
multicast frame so they act together. One config entry = one group of one domain
(`options["group_type"]`). Built 2026-10-31 for the Bonus Room roller shades (nodes 142/143); see
`../ai/hvac/automations.md` §7c for how the house uses it.

## Layout

- `members.py`, `commands.py`, `const.py`: pure logic. **No Home Assistant imports**, so keep
  it that way. `members.py` parses unique IDs, filters which values each domain accepts and
  batches members; `commands.py` maps a group command to each member's Z-Wave value (or
  `ONE_BY_ONE`), and decides from a member's state whether the command arrived.
- `entity.py`: the shared machinery every platform inherits. Resolve members → multicast
  per batch (one immediate retry) → one-by-one for the rest → settle time → poll →
  re-send one by one to members that missed. Stop: multicast, then the normal stop as a
  backstop (no target to verify). Each group is a service device named after the entry; the
  entity has `name = None`, so it takes the device's name.
- `cover.py`, `light.py`, `switch.py`, `fan.py`: state mirroring, building a `Command`, and the
  normal service that is the one-by-one equivalent (`_one_by_one_call`).
- `config_flow.py`: `SchemaConfigFlowHandler` helper flow with a group-type menu, like HA's
  group helper. HA 2026.10 validates flow schemas with `probatio` (a voluptuous fork); the
  import falls back to voluptuous on older HA.
- `__init__.py`: forwards to the entry's one platform; `async_migrate_entry` turns 1.1
  entries (0.1.x, no `group_type`) into 1.2 cover groups.
- `__init__.py` also keeps `entry.runtime_data.entity` (set while the entity is added) and raises
  a `missing_members_<entry_id>` repair issue while a member is gone from the entity registry.
  `diagnostics.py` reads the entity.
- `quality_scale.yaml` holds every quality-scale rule (manifest says platinum). Hassfest doesn't
  check it for custom integrations, so keep it honest when something changes.
- Reaches into `zwave_js` via its config entry `runtime_data.client` (not a public API).
  Re-check on HA upgrades. `tests/test_parity.py` checks the copied conversions against
  HA's own code.

## Rules learned the hard way

- After a multicast, Z-Wave JS marks members at the target **immediately**. Never use member
  state to decide "did it move" until after the travel time / verify delay plus a poll.
- Only non-secure, classic (not Long Range) members are batched. S0 can't multicast, and S2
  gains nothing.
- HA's own Window Covering open/close uses `levelChangeUp/Down` (start level change); this
  integration multicasts `targetValue` instead. That was the only path tested live.
- The first multicast after an HA restart failed live with ZW0204 ("did not acknowledge";
  multicast is unacknowledged, likely zwave-js #7198) and the next one landed. Hence one
  immediate retry before the one-by-one fallback, which loses the sync.
- Value mapping must mirror HA's zwave_js platforms (`light.py`, `fan.py`, `cover.py` in
  `projects/hass/core`), including 255 = "previous level" for Multilevel Switch on.
- Don't add `zwave_js` to `dependencies` or `after_dependencies` in the manifest: a hard
  dependency once cancelled zwave_js's own setup during boot.
- Never group locks, sirens, barriers/garage doors, gates, climate or config parameters
  (see README "Not supported, on purpose").

## Tests

CI (`ci.yml`) runs pytest twice and mypy on the newest: `requirements_test_min.txt` is the
`hacs.json` minimum (HA 2026.10.0) and `requirements_test.txt` is the newest HA (2026.12.0).
Run it the same way, one fresh venv per file, because the two harnesses can't be installed
together:

```bash
# newest HA, 2026.12.0, then mypy in the same venv
uv venv -p 3.14 --clear .venv && uv pip install --prerelease allow -r requirements_test.txt
.venv/bin/pytest -W ignore::RuntimeWarning
uv pip install mypy && .venv/bin/mypy   # strict, settings in mypy.ini
# oldest supported HA, 2026.10.0
uv venv -p 3.14 --clear .venv && uv pip install --prerelease allow -r requirements_test_min.txt
.venv/bin/pytest -W ignore::RuntimeWarning
uvx ruff check .
```

Pure modules alone: `uv run --no-project --with pytest pytest -q --noconftest
tests/test_members.py tests/test_commands.py`.

- The harness pins `homeassistant`. pytest-homeassistant-custom-component ended at 0.13.375
  (HA 2026.10.4; 0.13.371 = 2026.10.0). From HA 2026.11 it's core's `pytest-homeassistant`,
  whose version is the HA version. Bump it in the requirements file together with
  `zwave-js-server-python` (zwave_js's pin for that HA) and `aiohasupervisor` (HA's pin;
  zwave_js imports hassio, and only the old harness installs it).
- `tests/conftest.py` imports `MockConfigEntry` and `async_fire_time_changed` from whichever
  harness is installed; test files import them from `.conftest`. `pytest.ini` has
  `-p no:respx`, as pytest-homeassistant's README asks; collection fails without it.
- Never `pip install --user` on z2; use uv.

## CI and releases

`ci.yml` and `release.yml` call the shared workflows in `ljmerza/misc-actions`; `stale.yml` closes
stale issues. CI is hassfest, HACS, Ruff, pytest on both HA versions and mypy.

To release:

1. Bump `version` in `custom_components/zwave_multicast_group/manifest.json`.
2. Add a `## [X.Y.Z] - YYYY-MM-DD` section to `CHANGELOG.md`, plus its link at the bottom.
3. Merge to `main`, then `git tag vX.Y.Z` on that commit and `git push origin vX.Y.Z`.

`release.yml` fails if the tag doesn't match the manifest, runs both test runs, then publishes
"Z-Wave Multicast Group vX.Y.Z" with the CHANGELOG section as the notes. There's no zip: HACS
installs from the tag's source.

## Deploy

Bind-mounted into the `hass` container by `../../docker-compose.home.yml`:
`projects/hass/zwave-multicast-group/custom_components/zwave_multicast_group` →
`/config/custom_components/zwave_multicast_group`. Changes need an HA restart.
