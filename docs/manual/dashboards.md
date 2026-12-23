# Dashboards

These examples use only Home Assistant's built-in cards, so nothing else needs installing. To use one, edit a dashboard, add a card, choose **Manual**, and paste the YAML. Replace `lawn` and `verge` with your zones' names as they appear in your entity ids. Leave out the **Tank full** and tank lines if you have no tank (an unlimited supply has neither).

Sprink-O-Matic also has [a page of its own](panel.md) in the sidebar, with nothing to set up.

## Controls

```yaml
type: entities
title: Irrigation
entities:
  - entity: select.sprink_o_matic_mode
  - entity: sensor.sprink_o_matic_phase
    secondary_info: last-changed
  - entity: switch.sprink_o_matic_zone_paused_lawn
  - entity: switch.sprink_o_matic_zone_skip_tonight_lawn
  - entity: switch.sprink_o_matic_zone_paused_verge
  - entity: switch.sprink_o_matic_zone_skip_tonight_verge
  - type: divider
  - entity: select.sprink_o_matic_budget_care
  - entity: button.sprink_o_matic_tank_full
  - entity: button.sprink_o_matic_cut
```

## An alert, only when there is one

```yaml
type: conditional
conditions:
  - condition: state
    entity: binary_sensor.sprink_o_matic_alert
    state: "on"
card:
  type: markdown
  content: >
    **Irrigation:** {{ state_attr('binary_sensor.sprink_o_matic_alert', 'text') }}
```

## Tonight and last night

The two sensors' states are sentences, cut at 255 characters. This card shows them whole, with each zone's numbers:

```yaml
type: markdown
title: Tonight and last night
content: >
  {% set p = states.sensor.sprink_o_matic_summary %}
  **{{ 'Plan' if p.attributes.plan else 'Tonight' }}:** {{ p.state }}

  {% for key, z in (p.attributes.zones or {}).items() %}
  - {{ key }}: {{ z.minutes }} min in {{ z.passes }} passes,
    {{ z.litres }} L ({{ z.mm }} mm), held back by {{ z.limited_by }}
  {% endfor %}

  {% set n = states.sensor.sprink_o_matic_last_night %}
  **Last night ({{ n.attributes.night }}):** {{ n.state }}
```

## How dry each zone is

A gauge per zone, on a scale from full (0) to the zone's cap (default 25 mm). Set the yellow band at the zone's due mark:

```yaml
type: horizontal-stack
cards:
  - type: gauge
    entity: sensor.sprink_o_matic_zone_deficit_lawn
    name: Lawn
    min: 0
    max: 25
    needle: true
    severity:
      green: 0
      yellow: 9
      red: 18
  - type: gauge
    entity: sensor.sprink_o_matic_zone_deficit_verge
    name: Verge
    min: 0
    max: 25
    needle: true
    severity:
      green: 0
      yellow: 7
      red: 18
```

And over the last week:

```yaml
type: history-graph
title: Deficit
hours_to_show: 168
entities:
  - entity: sensor.sprink_o_matic_zone_deficit_lawn
  - entity: sensor.sprink_o_matic_zone_deficit_verge
```

## Water and money

Water per day, from real runs:

```yaml
type: statistics-graph
title: Water per day
chart_type: bar
period: day
days_to_show: 30
stat_types:
  - change
entities:
  - entity: sensor.sprink_o_matic_zone_water_lawn
  - entity: sensor.sprink_o_matic_zone_water_verge
```

The month's money:

```yaml
type: glance
title: Budget
entities:
  - entity: sensor.sprink_o_matic_month_cost
  - entity: sensor.sprink_o_matic_budget_left
  - entity: sensor.sprink_o_matic_year_cost
  - entity: sensor.sprink_o_matic_tank
  - entity: binary_sensor.sprink_o_matic_yolo
```

**Not in 2026.12.4 yet:** what the budget covers of the need, and the budgets side by side ([Budget and need](budget-need.md)):

```yaml
type: vertical-stack
cards:
  - type: gauge
    entity: sensor.sprink_o_matic_budget_coverage
    name: This month's need covered
    min: 0
    max: 100
  - type: entities
    title: Budget a month, this season
    entities:
      - type: attribute
        entity: sensor.sprink_o_matic_budget_full
        attribute: budget_summer
        name: Mine, in summer
      - type: attribute
        entity: sensor.sprink_o_matic_budget_full
        attribute: budget_winter
        name: Mine, in winter
      - entity: sensor.sprink_o_matic_budget_good
      - entity: sensor.sprink_o_matic_budget_full
```

## The trace on a dashboard

For a debugging view: each zone's checks for the plan (or tonight), with the deciding one in bold. See [The debug trace](trace.md) for how to read it.

```yaml
type: markdown
title: Why
content: >
  {% set t = state_attr('sensor.sprink_o_matic_summary', 'trace') %}
  {% if t %}{% for zone, steps in t.zones.items() %}
  **{{ zone }}**
  {% for s in steps %}
  - {{ '**' if s.out == 'decided' }}{{ s.check }}{{ '**' if s.out == 'decided' }}: {{ s.says }}
  {% endfor %}
  {% endfor %}{% endif %}
```

Change `sensor.sprink_o_matic_summary` to `sensor.sprink_o_matic_last_night` to see the last night's decisions instead. What the night did step by step is in `t.run`, a plain list of steps:

```yaml
type: markdown
title: Last night, step by step
content: >
  {% set t = state_attr('sensor.sprink_o_matic_last_night', 'trace') %}
  {% for s in (t.run if t else []) %}
  - {{ s.at }} {{ s.check }}: {{ s.says }}
  {% endfor %}
```
