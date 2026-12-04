# Z-Wave Multicast Group

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories/)
[![GitHub Release](https://img.shields.io/github/v/release/ljmerza/zwave-multicast-group)](https://github.com/ljmerza/zwave-multicast-group/releases)
[![CI](https://github.com/ljmerza/zwave-multicast-group/actions/workflows/ci.yml/badge.svg)](https://github.com/ljmerza/zwave-multicast-group/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/ljmerza/zwave-multicast-group)](LICENSE)

A Home Assistant helper that groups Z-Wave JS covers, lights, switches or fans into one
entity and commands them with a **single Z-Wave multicast frame**, so they act at the same
moment.

## Why

A normal group calls each member separately. The Z-Wave controller then sends one
acknowledged frame per device, waiting for each acknowledgement before the next, so the
members start about a second apart. On a pair of roller shades, or a row of lights,
that's a visible stagger.

Home Assistant doesn't multicast group calls yet (see
[feature-requests #3976](https://github.com/orgs/home-assistant/discussions/3976) and
[architecture #1308](https://github.com/home-assistant/architecture/discussions/1308)).
Until it does, this helper gives you a group entity that does.

## What it does

One helper entry is one group of one type, like Home Assistant's own group helper.

| Group | Members | Multicast | Not offered by the group |
|---|---|---|---|
| Cover | Z-Wave JS covers that report a position (Multilevel Switch, Window Covering) | open, close, set position, **stop** | tilt; gates and garage doors can't be added |
| Light | Z-Wave JS lights on a Multilevel Switch (dimmers) or Binary Switch | on, off, brightness, transition | color, color temperature, effects |
| Switch | Z-Wave JS Binary Switches | on, off | |
| Fan | Z-Wave JS Multilevel Switch fans | on, off, percentage | preset modes |

For every group type:

- **One multicast per compatible batch**. Members are batched when they are on the same
  Z-Wave JS controller, use the same value (command class, endpoint, property key,
  range), are **non-secure**, and are classic Z-Wave, not Long Range. Everything else
  gets the normal per-device command. S0 can't multicast, S2 multicast falls back to
  per-node follow-ups with no sync gain, and Long Range nodes can't share a multicast
  with mesh nodes.
- **Retry, then fallback**: if a multicast fails, it is retried once straight away (the
  first multicast after a restart has been seen to fail with ZW0204 while the next one
  lands). If the retry fails too, the normal command goes to each member.
- **Delivery check**: multicast frames are not acknowledged, and Z-Wave JS marks every
  member at the target as soon as the frame is sent. After the travel time (covers) or
  verify delay (everything else), the group asks each multicast member for its real
  value and re-sends the normal command to any that didn't get there.
- **State** mirrors the members like Home Assistant's group helpers: on if any member
  is on, light brightness is the mean of the members that are on, fan percentage and
  cover position are the mean of all members.

What each command sends mirrors Home Assistant's own zwave_js entities:

- **Cover**: position 0-100 % scaled onto the value's range, to `targetValue`. The group
  shows opening/closing for the travel time, because members already read "arrived".
  **Stop** sets the stop value to false (Window Covering `levelChangeUp`; a Multilevel
  Switch cover's `Open`/`Up`/`On`), then sends the normal stop to each member as a
  backstop, since a stop has no target to check.
  Home Assistant's own Window Covering open/close uses `levelChangeUp/Down`; this group
  multicasts `targetValue` instead.
- **Light (dimmer)**: on = 255 (the device restores its previous level), off = 0,
  brightness 0-255 → 1-99. A transition is passed as `transitionDuration` when every
  member of the batch supports it, otherwise the batch goes without one. The verify
  waits for the transition on top of the verify delay.
- **Light (Binary Switch)**: on/off is `true`/`false`. These are color lights whose
  brightness lives in the color channels, so a brightness goes to them one by one.
- **Switch**: `true`/`false`.
- **Fan**: on = 255 (previous speed), off = 0, percentage → `ceil(% × 99 / 100)`. A fan that
  Home Assistant drives with a per-device speed table (`percentage_step` other than 1)
  gets percentages one by one, because the shared mapping would pick a different speed.

### Not supported, on purpose

- **Locks, sirens, garage doors / barriers, gates**: security-relevant. An unacknowledged
  frame that some members miss, or a fallback that unlocks/opens one at a time, is not a
  trade worth one second of sync. Gate and garage covers are refused by the set-up form.
- **Climate, thermostat fan modes, humidifiers**: stateful mode values with no visible
  stagger to fix.
- **Configuration parameters, indicators, Basic CC and Color Switch-only lights,
  config/diagnostic entities**: not group material, or no `targetValue` that means the
  same thing on every device.
- **Cover tilt**: Home Assistant finds tilt through three different device-specific
  paths (Window Covering slat angles on a 0-50-99 scale, a second Multilevel Switch
  endpoint, a Fibaro proprietary value), so there is no one value to batch. Tilt-only
  Window Covering entities can't be added to a cover group.
- **Light color**: members can have different color channels, and Home Assistant's
  Binary Switch color lights track their last color in memory. Set color on the members.

## Install

Needs Home Assistant 2026.10 or newer with the Z-Wave JS integration set up. The tests run on
Home Assistant 2026.10.0 (zwave-js-server-python 0.73.1) and 2026.12.0 (0.75.0).

### HACS

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ljmerza&repository=zwave-multicast-group&category=integration)

1. Click the button above, or open HACS and search for **Z-Wave Multicast Group**.
   If the search finds nothing, add it as a custom repository first: HACS → ⋮ →
   **Custom repositories** → `https://github.com/ljmerza/zwave-multicast-group`, type
   **Integration**.
2. Click **Download**.
3. Restart Home Assistant.

### Manual

1. Download the source zip of the
   [latest release](https://github.com/ljmerza/zwave-multicast-group/releases/latest).
2. Copy `custom_components/zwave_multicast_group` into the `custom_components/` folder of
   your Home Assistant config (create it if it doesn't exist).
3. Restart Home Assistant.

## Set up

Settings → Devices & services → Helpers → Create helper → **Z-Wave Multicast Group**, then
pick **Cover group**, **Fan group**, **Light group** or **Switch group**:

- **Name**: becomes the entity, e.g. `cover.bonus_room_blinds`, and the group's device.
- **Members**: two or more Z-Wave JS entities of that type.
- **Travel time** (covers): seconds the slowest member needs end to end (default 60).
- **Verify delay** (lights, switches, fans): seconds before the delivery check (default 5).

Groups created by 0.1.x are migrated to cover groups on first start.

To change the members, travel time or verify delay later, go to Settings → Devices & services
→ **Z-Wave Multicast Group** and pick **Configure** on the group's entry. The group reloads with
the new settings. A second group of the same type with the same members is refused. Two
groups that already share members (0.2.0 allowed it) keep working, and their settings can still
be changed.

## Remove

1. Settings → Devices & services → Helpers, open the group and pick **Delete**. Its entity
   and device go with it. The members aren't touched.
2. To remove the integration too, delete every group first, then remove **Z-Wave Multicast
   Group** in HACS, or delete `custom_components/zwave_multicast_group` for a manual install.
3. Restart Home Assistant.

## Attributes

| Attribute | Meaning |
|---|---|
| `entity_id` | Members |
| `last_command` | e.g. `open`, `set_position 50`, `stop`, `turn_on brightness 128`, `set_percentage 66` |
| `last_delivery` | e.g. `multicast 2, one by one 0`; notes a retry, a failed multicast, a stop backstop |
| `last_verify` | `pending`, `ok`, or `re-sent to <members>` |
| `multicast_failures` | Failed multicast attempts (a retry counts too) since Home Assistant started |

## Supported devices

Any Z-Wave JS device whose entity fits one of the member types in [What it does](#what-it-does).
That's roller shades and blinds (Window Covering or Multilevel Switch), in-wall dimmers and
switches, plug-in modules and Multilevel Switch fan controllers. What decides it is the Z-Wave
value behind the entity, not the brand or model, so the set-up form only offers Z-Wave JS
entities of the group's type and refuses the ones it can't multicast to.

The cover group runs live on a pair of Window Covering roller shades. Light, switch and fan
groups are covered by the tests against a simulated Z-Wave JS.

## How the group updates

The group doesn't poll. Its state follows the members' state changes as Home Assistant gets
them from Z-Wave JS, so it's as current as the members are. The only time it asks a device for
anything is the delivery check after a command, which polls each member that got the
multicast once. During a cover's travel time the group shows opening or closing itself,
because Z-Wave JS reports multicast members at the target straight away.

## Use cases

- A pair or a row of roller shades that should move as one, so the bottoms stay level the whole
  way.
- Dimmers in one room, like pot lights split over two switches, that should come on together.
- Plugs or switches that should flip at the same moment, like holiday lights on two outlets.
- Ceiling fans in one open room that should change speed together.

## Examples

Close the shades together at sunset.

```yaml
automation:
  - alias: Close the Bonus Room blinds at sunset
    triggers:
      - trigger: sun
        event: sunset
    actions:
      - action: cover.close_cover
        target:
          entity_id: cover.bonus_room_blinds
```

Bring a room's dimmers up together over two seconds (the transition goes out with the
multicast when every dimmer in the batch supports it).

```yaml
action: light.turn_on
target:
  entity_id: light.den_pot_lights
data:
  brightness_pct: 60
  transition: 2
```

Set two fans to the same speed.

```yaml
action: fan.set_percentage
target:
  entity_id: fan.living_room_fans
data:
  percentage: 66
```

## Known limitations

- Multicast frames aren't acknowledged. The group only finds out that a member missed one at
  the delivery check, after the travel time or verify delay, and then sends that member the
  normal command, so it moves late.
- Only non-secure, classic Z-Wave members share a multicast. S0 and S2 members, Long Range
  members, and members on another controller or with a different value range get the normal
  command one at a time.
- If a multicast fails twice, every member in that batch gets its own command, which brings
  back the stagger the group is there to avoid.
- Members are stored by entity ID. A member that's deleted or gets a new entity ID drops out of
  the group and raises a repair until you pick it again in the group's options.
- The group uses Z-Wave JS's own client, which isn't a public API, so a Home Assistant release
  that changes the Z-Wave JS internals can break it until this integration catches up.
- `multicast_failures` counts from the last Home Assistant start.
- Tilt, light color and fan presets aren't grouped. See [Not supported, on purpose](#not-supported-on-purpose).

## Troubleshooting

- **Members still start one after another.** Look at `last_delivery`. `one by one 2` means two
  members didn't get the multicast. Download the diagnostics from the group's entry on the
  integration page (⋮ → Download diagnostics) and check `resolved_members`. A member with
  `"multicast": false` is secure or of unknown security (`security_class` other than -1) or Long
  Range, and `unresolved_members` lists members whose Z-Wave JS entry isn't loaded or whose node
  can't be found.
- **`last_verify` says `re-sent to …`.** Those members missed the frame and got the normal
  command after the check. Now and then is expected. If it's the same member every time,
  look at its route and signal in Z-Wave JS.
- **`multicast_failures` keeps going up.** The controller is rejecting the multicast, and
  every command falls back to one by one. The reason is in the log at warning level.
- **A repair says the group has members that no longer exist.** A member was deleted or its
  entity ID changed. Pick **Configure** on the group's entry and choose the members again.
- **The group is unavailable.** It's available while any member is, so every member is
  unavailable. That's usually Z-Wave JS still loading, or the controller being offline.
- **Debug logs.** Turn on debug logging from the integration's page, or add this to
  `configuration.yaml` and reproduce the problem.

  ```yaml
  logger:
    logs:
      custom_components.zwave_multicast_group: debug
  ```

## Development

```bash
# pure helpers only
uv run --no-project --with pytest pytest -q --noconftest tests/test_members.py tests/test_commands.py
# everything, against a real in-memory Home Assistant 2026.12.0 (the harness pins homeassistant)
uv venv -p 3.14 --clear .venv && uv pip install --prerelease allow -r requirements_test.txt
.venv/bin/pytest
# the oldest supported, Home Assistant 2026.10.0, in a fresh venv
uv venv -p 3.14 --clear .venv && uv pip install --prerelease allow -r requirements_test_min.txt
.venv/bin/pytest
```

To release, bump `version` in `manifest.json`, add the version's section to `CHANGELOG.md`, and
push a `vX.Y.Z` tag. The Release workflow checks the tag against the manifest, runs the tests and
publishes the GitHub release with the changelog section as its notes.
