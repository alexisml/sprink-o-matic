# Sprink-O-Matic

> [!CAUTION]
> **In development. Experimental. Not ready for general use.**
>
> Sprink-O-Matic is being built and tested on a single installation. Its
> behaviour, settings, entities and stored data may change or break without
> notice, and an update may need manual steps. Do not rely on it to water a
> garden unattended. Use it only if you are comfortable reading the code and
> fixing things yourself.

A Home Assistant custom integration that plans and runs night irrigation
within a money budget.

> ⚠️ **Disclaimer: use at your own risk.**
>
> This integration is provided **as-is**, without any warranty of any kind,
> express or implied. It does not replace your controller's own limits or
> someone looking at the garden. You are solely responsible for any
> consequences of its use.

> 🤖 **AI disclosure**
>
> A significant part of this project (code, documentation and design) was
> developed with the help of AI tools (large language models). The output has
> been reviewed, but audit the code yourself before relying on it.

## What it does

Each night it decides whether each zone needs water, and how much:

- **A soil-water balance per zone**, hour by hour, from your weather
  station: FAO-56 Penman-Monteith reference evapotranspiration (ET0), less
  the rain, plus what the valves gave.
- **A money budget.** The water bill is reckoned from your tariff, and
  watering stays under monthly and 12-month ceilings. Each night is held to
  its part of the money left, and a short night is shared by need and by a
  weight per zone.
- **Blocks of watering with a pause after each**, up to a maximum you
  set, so the water soaks in and a tank can refill.
- **Waits** for wind, rain, a rain forecast, the tank, and any entity you
  list (a light, say) that should pause or delay watering.
- **A plan before the night**, refreshed every hour, and a decision trace
  that says why each zone waters or not.
- **A page of its own in the sidebar**: tonight, the zones, the money, and
  buttons to force a watering now or tonight.
- **Soil probes**, optional, blended with the balance by a trust you set.
- **A simulator** that replays the rules over your recorder's history.
- **Events** for each step of a night, with a blueprint to send them.

Everything runs locally. The only outside data is Home Assistant's own
weather forecast entity.

### Modes

| Mode | What happens |
|---|---|
| Off | The balance and the books are kept; the night never runs. Installs start here. |
| Dry run | The night runs on paper, in real time, and is logged. No valve opens, nothing is sent (**not in 2026.12.3 yet:** only the weekly reminder of undismissed warnings is). |
| Live | The night opens and closes the valves through your controller. Only an administrator can select it. Valves move only through `actuator.py`, the safety message only through `notifier.py`. |

The mode survives a restart as it was.

## Install

The integration is not in the HACS default store.

**HACS (custom repository)**

1. In [HACS](https://hacs.xyz/), open ⋮ → Custom repositories and add
   `https://github.com/alexisml/sprink-o-matic` as an **Integration**.
2. Download Sprink-O-Matic, then restart Home Assistant.

**Manual**

1. Copy `custom_components/sprink_o_matic/` into your Home Assistant
   `config/custom_components/`.
2. Restart Home Assistant.

## Configuration

Add it from Settings → Devices & services → Add integration →
Sprink-O-Matic. Setup is a form per part, or everything pasted as YAML:

1. **Settings**: site, tariff, budget, tank, waits and the night's window.
2. **Zones**: each zone's area, flow and doses, then its valve and,
   optionally, its run-time number, last-run minutes and soil sensors.
3. **Inputs**, the entities it reads. Required: temperature, humidity, wind,
   gust, solar radiation, and rain (a sensor, or a weather entity with an
   hourly forecast). Optional: pressure, the controller's state and limits,
   and "pause while on" or "wait while on" entities.

**Configure** opens a menu of the same forms, and can change any of them
later.

**Optional prefill.** If `/config/sprink_o_matic/defaults.json` exists, both
flows start from it. It holds `{"settings": {...}, "entities": {...}}` in the
same shape as the flows; keys that start with `_` are notes and are ignored.
It lives outside `custom_components/`, so an update never overwrites it.

## Documentation

| Doc | What it is |
|---|---|
| [docs/manual/](docs/manual/index.md) | **The user manual**: install, setup, every setting, entities, messages, troubleshooting. Start here. |
| [docs/AI-INSTRUCTIONS.md](docs/AI-INSTRUCTIONS.md) | **Instructions for your AI assistant**: hand it this file to set up Sprink-O-Matic with you, simulate your own past, and recommend settings and hardware. |
| [docs/FEATURES.md](docs/FEATURES.md) | Every feature with a stable id, its rules, status and tests. |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, data flow, state, what runs when, entities. |
| [docs/DESIGN.md](docs/DESIGN.md) | Decisions with the options weighed and rejected, open questions, changelog. |
| [docs/DECISIONS.md](docs/DECISIONS.md) | The night as yes/no trees, tagged with trace checks. |

## Development

[uv](https://docs.astral.sh/uv/) provides Python and the packages:

```bash
uv run --group dev --group ha pytest -n auto
```

The core (`core/`) imports nothing from Home Assistant, and its tests run
without the `ha` group. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Apache 2.0, see [LICENSE](LICENSE).
