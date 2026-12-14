---
name: hs-roadmap-capacity-gantt
description: >-
  Build an interactive HTML Gantt / roadmap chart for an engineering team's release period:
  schedule initiatives across fixed-length sprints, size each by man-month (MM) effort, color
  by priority, split owned vs cross-team work, and prove the plan fits real per-sprint capacity
  after vacations, public holidays, and a KTLO reserve. Use whenever the user pastes a roadmap or
  initiative list (often a spreadsheet copy-paste) and wants a sprint timeline, or talks about
  sprint capacity, man-months, team availability, vacations/holidays affecting a plan, KTLO cuts,
  or "will this fit." Also trigger on bare asks like "help me plan my team's next release" or
  "I need a sprint roadmap" - the skill then runs a short guided intake (initiatives, sprint
  range, team capacity, KTLO, vacations) so any engineering manager can use it with zero prep.
  Relevant for HiredScore / Platform Stream release planning (e.g. "27R1 roadmap").
---

# Roadmap Capacity Gantt

Turn a list of initiatives into an interactive HTML Gantt that schedules work across sprints,
sizes it in man-months, colors it by priority, separates owned vs. cross-team work, and proves
the plan fits the team's real capacity after vacations, holidays, and KTLO.

## Start here: guided intake

This skill is meant to be usable by any engineering manager with no prep. When it triggers,
DO NOT silently start building. First run the intake below so the manager just answers a few
questions. Ask them as a short numbered list in ONE message (not one-at-a-time), state the
defaults inline so they can accept by staying silent, and tell them they can paste answers in
any order. Only re-ask for anything genuinely missing that has no safe default.

Present this intake (adapt wording, keep it friendly and short):

> I'll build you a capacity-aware sprint roadmap. Paste answers to whatever you can - defaults
> in brackets are used if you skip a question.
>
> 1. **Initiatives** - paste your list (a spreadsheet copy-paste is perfect). Ideal columns:
>    `Initiative | Owning team | Business rank (1-3) | Effort in man-months | Selected? (Yes/No)`.
>    Tip: rather than filtering to rows where your team is the *owner*, include every row where
>    your team has **more than zero effort** in its capacity/discipline column - that way
>    initiatives another team leads but yours contributes to (cross-team work) are captured too.
>    **If your sheet has several per-team/discipline effort columns (Stream/Applicative/Data/Cloud
>    etc.), please include the header row** - with multiple effort columns, column position alone
>    isn't reliable evidence for which one is your team's own effort, and guessing costs us a
>    round-trip. Tell me which column header is your team.
>    Don't have all the columns? Paste what you have - I'll fill gaps and flag my assumptions.
> 2. **Sprints** - how many, how long, and the start date? [default: 13 sprints x 2 weeks]
> 3. **Team lead capacity** - what % of time does the TL spend on delivery? [default: 50%]
> 4. **Rest of the team** - names + capacity % each (e.g. "Dana 100%, Sam 90%"). If you just
>    give a headcount I'll assume 100% each.
> 5. **KTLO reserve** - what fraction of capacity goes to keep-the-lights-on? [default: 30% -
>    tell me if yours is higher/lower].
> 6. **Vacations & leave** - any known time off in the period? Plain words are fine
>    ("Sam out until mid-November", "Dana the second half of August"). I'll handle public
>    holidays myself.
> 7. **Anything fixed** - initiatives that must start a specific sprint, are blocked, or belong
>    to a certain quarter? [default: none - I'll sequence by priority and capacity]

**Defaults to apply when the manager stays silent:**
- 13 sprints, 2 weeks each. If no start date is given, ask once for the start date (it's the one
  thing with no safe default, since holidays and calendar math depend on it).
- Team lead at 50% delivery capacity (0.5). Always treat this as editable - if they name a
  different TL %, use it.
- Every other named member at 100% unless told otherwise.
- KTLO 30%. Because this materially changes the answer, briefly confirm it rather than assuming
  silently ("Using 30% KTLO - correct?").
- Business rank defaults to 2 (mid) if an initiative has no rank.
- If effort (MM) is missing for an item, ask for it or propose a t-shirt estimate (S=0.5,
  M=1.0, L=2.0) and label it as an assumption.

After intake, echo back a one-line summary of what you understood (period, team FTE, KTLO,
notable vacations) before computing, so the manager can correct fast. Then proceed to the
capacity calculation and chart.

### Copy-paste starter (offer this if the manager seems unsure what to send)

```
Build me a capacity-aware sprint roadmap.

Initiatives (Initiative | Team | Rank 1-3 | MM effort | Selected Yes/No):
- <paste rows here>

Sprints: 13 x 2 weeks starting <DATE>
Team lead: <name> at 50%
Team: <name 100%>, <name 90%>, ...
KTLO: 30%
Vacations: <name out <when>>, ...
Fixed: <any must-start-sprint-X / blocked / quarter constraints, or "none">
```

## Core model (memorize these conventions)

- **Sprint length**: 2 weeks. The period is a fixed number of sprints (commonly 13) with an explicit start date. Compute each sprint's calendar start by adding 14 days per sprint.
- **Effort unit**: man-month (MM). **1 MM = 2 sprints of one person, and 2 full people for one sprint = 1 MM.** So one person for one sprint = 0.5 MM. A sprint's *capacity* in MM = (sum of person-fractions available that sprint) / 2, scaled by the fraction of normal working days that sprint actually has.
- **Bars are placed by `start` (0-based sprint index) and `span` (number of sprints)**, with effort spread evenly: per-sprint load = mm / span. Stretching an item over more sprints lowers its per-sprint load - the main lever for fitting the holiday dip.
- **Priority = business rank** (1 highest). Color bars by rank: rank 1 blue, rank 2 teal, rank 3 amber. Keep this palette unless the user asks otherwise.

## Capacity calculation (do this in Python, show the numbers)

Always compute capacity in a script so the numbers are defensible, then paste the resulting
per-sprint array into the `CAPACITY` list in `build_roadmap.py`. Steps:

1. **Baseline team**: each member has a capacity fraction. Default the team lead to 0.5 (50% delivery time) unless the manager gives a different number, and everyone else to 1.0. Sum them for full-strength FTE.
2. **Working days per sprint**: set the work week to match the team's region - Sunday-Thursday for Israel-based teams (Fri/Sat weekend), Monday-Friday for most others (the `WEEKEND` set in the script is configurable). A clean sprint has 10 working days. Subtract public holidays that land on working days; count reduced/half-days (e.g. Sukkot chol hamoed) as 0.5. Search the web for the exact holiday dates in the period rather than guessing - Israeli High Holidays (Rosh Hashanah, Yom Kippur, Sukkot, Simchat Torah) mostly fall in September/October and vary year to year.
3. **Vacations**: map each person's vacation to the sprint(s) it covers and zero-out or halve their availability for those sprints. Phrases like "until mid-November" or "mid-October to mid-November" map to specific sprint indices via the calendar dates - resolve them explicitly and state your mapping so the user can correct it.
4. **Gross MM per sprint** = (available person-fractions x working-day-fraction) / 2.
5. **KTLO reserve**: apply the team's KTLO cut (commonly 30%) as `net = gross x (1 - ktlo)`. KTLO is unavailable capacity, not schedulable.

The output is a `capacity[]` array of net MM per sprint. Sum it and compare to total planned demand.

See `assets/capacity_template.py` for a ready-to-adapt script.

## Scheduling rules

- **Research phase for large items**: any initiative over 1 MM gets a small research block (default 0.2 MM) in the sprint *before* it ramps up. Render it as a short hatched marker attached to the same row, with **no "POC" text label** (the user dislikes that word) - describe it as "early research phase" in tooltips/legend. Its effort counts toward capacity.
- **Owned vs cross-team**: initiatives the team owns get solid bars in the top section. Initiatives another team leads but this team contributes capacity to get hollow/outlined bars in a separate "Cross-team" section, labeled with the owning team and showing only this team's MM share (note the full cross-team total in the tooltip).
- **Ambient/spread work**: ongoing work like hypercare is a fixed MM (e.g. 1 MM) spread thinly across all sprints - render as one striped bar spanning the whole period, with per-sprint load = mm / total_sprints.
- **Respect explicit user placement**: if the user says an item starts a given sprint, is blocked, or belongs to a quarter, honor it even when auto-balancing would prefer otherwise. Tag blocked items in their meta line.
- **Fit to capacity**: after placing everything, compute per-sprint demand (including research blocks and ambient) and verify every sprint's demand <= its net capacity. Where a sprint (usually the holiday dip) goes over, stretch the widest flexible item across more sprints or shift lower-priority/cross-team work into emptier back-half sprints. Rather than eyeballing this by hand, use `assets/schedule_fit.py` - a reusable greedy best-fit scheduler. Give it the items (mm, rank, min/max span, optional `fixed_start` for explicit placement, optional `quarter` window, optional research mm) and the `capacity[]` array from `capacity_template.py`; it places each item to minimize peak utilization (which spreads work to flatten the holiday dip), honors fixed/quarter constraints, and returns start/span per item plus `residual_overflow()` for any sprint that still can't fit. Feed the resulting placements into the render step. Then report any compromise (e.g. "you asked for sprints 3-4; I used 3-5 because sprint 4 is the Yom Kippur sprint").

## Rendering the HTML

Render with `assets/build_roadmap.py`. **Do not build the chart with runtime JavaScript.**
The generator emits a self-contained file (no external libraries, no browser storage) whose
markup is **literal `<div>`s written directly into the file** - so it renders in non-JS viewers
(Slack/email link previews, sandboxed "safe HTML" renderers, artifact/attachment renderers), not
just a blank gap where the chart should be. `assets/gantt_template.html` is the generated static
output for the worked 27R1 example; regenerate it by running `build_roadmap.py` with no args.

Edit the CONFIG block at the top of `build_roadmap.py` (`TITLE`, `SPRINTS`, `DESCRIPTIONS`,
`ITEMS`, `AMBIENT`, `CAPACITY`, `CAP_NOTES`) - paste the `CAPACITY` array printed by
`capacity_template.py` and the placements from `schedule_fit.py` - then run it. The sprint count
is derived from `len(SPRINTS)` (drives the grid columns via the `--cols` CSS var and the bar
geometry), so for a plan with a different number of sprints just supply the matching `SPRINTS`
list. Do not hand-edit the generated markup; change CONFIG and re-run.

**Single source of truth (do not hand-type the summary).** `build_roadmap.py` computes demand
and the effort breakdown once (`compute_totals`) and uses it for both the header legend summary
line ("X.X MM core + Y.Y MM research + Z.Z MM ambient + W.W MM cross-team = ... vs ... net
capacity") and the capacity-strip header, so the two can never drift. Never re-type those totals
separately.

The output has:

- A sticky sprint header row (S1..Sn with calendar dates).
- One row per initiative: a left label (name + meta line "X.X MM - kind - Rank N - owner") and an absolutely-positioned bar over an n-column grid, positioned by `left:(start/n)*100%` and `width:(span/n)*100%`.
- Priority classes `.p1/.p2/.p3`; modifiers `.spread` (striped, for ambient), `.cross` (outlined, for cross-team), `.poc` (short hatched research marker, dark readable text, no label).
- A "Cross-team" section divider.
- A capacity strip at the base: one column per sprint showing net capacity (filled bar) with a planned-demand overlay line that turns red if demand exceeds capacity, plus a small legend.

Every bar carries the one-line initiative description in BOTH `title` (hover) and `aria-label` (accessibility). Research markers and capacity columns also get descriptive `aria-label`s. This alt-text requirement is important - the user relies on it, and it needs no JS.

### Output location

Write the generated file with `build_roadmap.py --out <path>`. Save it to the current working
directory (the directory where you invoked the skill) as `roadmap-<team-or-release>.html`
(e.g. `roadmap-platform-data-27R1.html`). With no `--out`, the script regenerates the bundled
`gantt_template.html` reference instead - use `--out` for real plans. After writing, tell the
user the absolute path and present the file.

## Data intake

Users typically paste a spreadsheet region. Parse for: a Yes/No "selected" column (only include
Yes), a business rank, and per-discipline/per-team effort columns (sum the team's columns into MM).

**Ask for the header row when the paste has multiple effort columns.** When a sheet carries several
per-team/discipline effort columns (Stream/Applicative/Data/Cloud etc.) with no header row, column
position alone is not reliable evidence for which column is *this* team's own effort - do not guess
from position. Explicitly ask the user to include the header row (or name which column is their
team) before parsing. A single unambiguous effort column needs no header.

For deciding which rows belong to this team, prefer filtering by **nonzero effort** - include any
selected row where the team's own capacity/discipline column is greater than zero - rather than
filtering by the owning-team name. This captures cross-team initiatives another team leads but this
team contributes capacity to, which a team-name filter would drop. Use the owning-team column only
to classify each included row as owned (this team is the owner) vs cross-team (another owner, but
nonzero effort here). If a needed field (owner, rank, exact MM share) is missing, make a reasonable
assumption and state it inline so the user can correct - don't block on it.

## Output formatting conventions

- Use regular hyphens (-), never em or en dashes, in all generated text and chart content.
- Keep prose replies concise; lead with what changed, then the capacity headline (total planned MM vs total net capacity, and which sprints are tightest).

## Worked reference

`assets/example_27R1.md` contains a fully worked example (team, vacations, holidays, the resulting
capacity array, and the final schedule) to pattern-match against.
