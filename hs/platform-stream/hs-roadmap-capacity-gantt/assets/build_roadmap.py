"""Render a static, no-JS HTML Gantt for the hs-roadmap-capacity-gantt skill.

Edit the CONFIG block (title, sprints, descriptions, items, ambient, capacity, cap_notes),
run, and it writes a self-contained HTML file whose sprint headers, bars, and capacity
strip are all literal ``<div>``s. Because nothing is built at view-time, the chart renders
in non-JS viewers (Slack/email link previews, sandboxed "safe HTML" renderers, artifact
attachments) - not just a blank gap. Hover/`title`/`aria-label` tooltips need no JS either.

Single source of truth: the effort summary in the header legend and the capacity-strip
header are both derived from the same computed totals as the demand line, so the typed
summary can't drift from what the chart shows (it did, in real use).

Usage:
    python build_roadmap.py                      # regenerate the worked 27R1 reference
    python build_roadmap.py --out roadmap.html   # write a plan to a chosen path
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from html import escape
from pathlib import Path

# ============================ CONFIG (edit this) =============================
# Compute `CAPACITY` with assets/capacity_template.py and paste the array in.
# Optionally use assets/schedule_fit.py to derive item start/span before filling ITEMS.

TITLE = "Release Roadmap"
EYEBROW = "Worked example - regenerate with build_roadmap.py"
SUBTITLE = (
    "Capacity across 13 two-week sprints, sequenced to fit per-sprint capacity. "
    "Initiatives over 1 MM carry a 0.2 MM early research phase in the prior sprint "
    "(hatched). Top: owned work; bottom: cross-team initiatives the team contributes "
    "to (hollow bars = team share only). The strip at the base compares net capacity "
    "against planned demand per sprint."
)

# (sprint number label, calendar-start label)
SPRINTS: list[tuple[str, str]] = [
    ("1", "Aug 3"),
    ("2", "Aug 17"),
    ("3", "Aug 31"),
    ("4", "Sep 14"),
    ("5", "Sep 28"),
    ("6", "Oct 12"),
    ("7", "Oct 26"),
    ("8", "Nov 9"),
    ("9", "Nov 23"),
    ("10", "Dec 7"),
    ("11", "Dec 21"),
    ("12", "Jan 4"),
    ("13", "Jan 18"),
]

# one line per initiative -> becomes hover + aria-label text.
DESCRIPTIONS: dict[str, str] = {
    "E2E Testing": "Build end-to-end test coverage for the platform stream flows.",
    "RAAS to WQL": "Migrate RAAS data communication over to WQL.",
    "Version Upgrade": "Version upgrade of the relevant platform component.",
    "Automatic Onboarding": "Productize the on-the-fly account creation flow as the first stage of the tenant lifecycle (stateless & stateful).",
    "Internal WQL Fetch GS": "Migrate Soap/External-WQL communication to Internal WQL to unlock plug-n-play Gold Standard onboarding.",
    "UTP Phase 2": "Complete provisioning APIs plus WMU, Phoenix, and CPS integrations.",
    "Harden timeouts": "Route heavy Celery tasks to dedicated queues with strict timeouts and a rescue DLQ, packaged as a reusable component.",
    "Light-weight Fetch GS": "Support an efficient light-weight Gold Standard integration with light-weight fetch recovery.",
    "Leverage self-service cell readiness": "Reuse already-tested self-service capabilities to validate cell readiness for any version.",
    "New Get Resume": "A new, efficient get-resume alternative that reduces sync delays (positive ROI).",
    "Reduce KTLO non-WD": "Add proactive detection and cut developer effort from 3 weeks to 3 days.",
    "Self Service - Hypercare": "Ongoing operational support for newly onboarded self-service clients - 1 MM spread across the whole half.",
    "UPAS": "Team share: full production deployment and launch of the UPAS feature (total 2.0 MM, mostly Applicative).",
    "Secrets per service": "Team share: enforce per-service secret declarations so each service reads only the AWS secrets it needs (total 3.5 MM).",
    "Environment Parity": "Team share: bring Workday integration environments into parity (total 3.0 MM).",
    "Employee Purge": "Team share: extend the Purge API to the Employee entity across Mongo, Postgres, Elastic (total 1.5 MM).",
    "Expand devenv": "Team share: cut devenv onboarding from 3 days to 3 hours with stateless/Argo support (total 4.5 MM).",
    "Retire legacy infra": "Team share: migrate off legacy DE/US infra to cut support cost and security risk (total 4.0 MM).",
}


@dataclass
class Poc:
    """An early-research block: start sprint (0-based), span, and MM effort."""

    start: int
    span: int
    mm: float


@dataclass
class Item:
    """One scheduled initiative. ``kind`` is owned | cross | ambient."""

    name: str
    start: int
    span: int
    mm: float
    rank: int
    kind: str = "owned"
    owner: str | None = None
    blocked: bool = False
    poc: Poc | None = None


# schedule: start = sprint idx (0-based), span = # sprints, mm = total effort.
ITEMS: list[Item] = [
    Item("E2E Testing", 0, 1, 0.5, 2, "owned"),
    Item("RAAS to WQL", 0, 1, 0.5, 2, "owned"),
    Item("UPAS", 0, 2, 0.5, 1, "cross", owner="Applicative"),
    Item("Version Upgrade", 10, 2, 0.5, 2, "owned", blocked=True),
    Item("Automatic Onboarding", 1, 4, 1.5, 1, "owned", poc=Poc(0, 1, 0.2)),
    Item("Internal WQL Fetch GS", 2, 5, 2.0, 1, "owned", poc=Poc(1, 1, 0.2)),
    Item("Secrets per service", 5, 4, 1.0, 1, "cross", owner="Applicative"),
    Item("Employee Purge", 6, 2, 0.5, 1, "cross", owner="Data"),
    Item("UTP Phase 2", 6, 4, 1.5, 2, "owned", poc=Poc(5, 1, 0.2)),
    Item("Environment Parity", 6, 4, 1.0, 1, "cross", owner="Applicative"),
    Item("Harden timeouts", 7, 2, 1.0, 2, "owned"),
    Item("Light-weight Fetch GS", 2, 7, 2.0, 2, "owned", poc=Poc(1, 1, 0.2)),
    Item("Expand devenv", 8, 2, 0.5, 2, "cross", owner="Cloud"),
    Item(
        "Leverage self-service cell readiness",
        9,
        4,
        2.0,
        2,
        "owned",
        poc=Poc(8, 1, 0.2),
    ),
    Item("Retire legacy infra", 10, 2, 0.5, 2, "cross", owner="Data"),
    Item("New Get Resume", 2, 3, 1.0, 3, "owned"),
    Item("Reduce KTLO non-WD", 11, 2, 1.0, 3, "owned"),
]

AMBIENT = Item("Self Service - Hypercare", 0, 13, 1.0, 1, "ambient")

# Paste the array printed by assets/capacity_template.py here:
CAPACITY: list[float] = [
    1.77,
    1.42,
    2.22,
    1.59,
    1.73,
    2.47,
    2.42,
    2.58,
    2.78,
    2.78,
    2.78,
    2.78,
    2.78,
]
CAP_NOTES: list[str] = [
    "Full team",
    "One engineer out",
    "Rosh Hashanah",
    "Two engineers half; fast day",
    "Yom Kippur + Sukkot chol hamoed",
    "TL on vacation (from mid-Oct)",
    "TL out; Simchat Torah",
    "One engineer back mid-Nov; TL back",
    "Full team",
    "Full team",
    "Full team",
    "Full team",
    "Full team",
]

# ============================================================================

CSS = """
  :root{
    --ink:#12203a;
    --paper:#f6f4ee;
    --line:#d8d3c6;
    --muted:#6b7488;
    /* priority palette */
    --p1:#1f6feb;   /* rank 1 - deep signal blue */
    --p1b:#3b82f6;
    --p2:#0f9d8c;   /* rank 2 - teal */
    --p2b:#14b8a6;
    --p3:#c98a1a;   /* rank 3 - amber */
    --p3b:#e0a52e;
    --grid:#e7e3d8;
    --weekend:#efe9db;
    --cols:__COLS__;
  }
  *{box-sizing:border-box}
  body{
    margin:0;
    background:var(--paper);
    color:var(--ink);
    font-family:"Segoe UI",-apple-system,BlinkMacSystemFont,Roboto,Helvetica,Arial,sans-serif;
    padding:34px 30px 60px;
  }
  header{max-width:1180px;margin:0 auto 26px}
  .eyebrow{
    font-size:11px;letter-spacing:.28em;text-transform:uppercase;
    color:var(--muted);font-weight:700;margin:0 0 6px;
  }
  h1{
    font-family:Georgia,"Times New Roman",serif;
    font-size:34px;line-height:1.05;margin:0 0 8px;font-weight:700;
    letter-spacing:-.01em;
  }
  .sub{font-size:14px;color:var(--muted);margin:0;max-width:720px;line-height:1.5}
  .legend{display:flex;gap:20px;flex-wrap:wrap;margin:20px auto 0;max-width:1180px;align-items:center}
  .legend .item{display:flex;align-items:center;gap:8px;font-size:12.5px;font-weight:600}
  .swatch{width:16px;height:16px;border-radius:4px;display:inline-block}
  .cap{font-size:12px;color:var(--muted);margin-left:auto;font-weight:500}

  .chart-wrap{max-width:1180px;margin:0 auto;overflow-x:auto}
  .chart{min-width:960px}

  /* header row of sprints */
  .sprint-head{
    display:grid;
    grid-template-columns:270px repeat(var(--cols,13),1fr);
    border-bottom:2px solid var(--ink);
    position:sticky;top:0;background:var(--paper);z-index:3;
  }
  .sprint-head .corner{padding:8px 10px;font-size:11px;font-weight:700;
    letter-spacing:.14em;text-transform:uppercase;color:var(--muted);
    display:flex;align-items:flex-end}
  .sp{
    padding:7px 4px 8px;text-align:center;border-left:1px solid var(--grid);
    font-size:11px;line-height:1.25;
  }
  .sp .num{font-weight:700;font-size:12px;display:block}
  .sp .date{color:var(--muted);font-size:10px}

  /* each initiative row */
  .row{
    display:grid;
    grid-template-columns:270px repeat(var(--cols,13),1fr);
    border-bottom:1px solid var(--grid);
    position:relative;
    min-height:52px;
    align-items:center;
  }
  .row:hover{background:rgba(31,111,235,.04)}
  .label{
    padding:8px 12px 8px 14px;
    border-right:2px solid var(--ink);
    height:100%;display:flex;flex-direction:column;justify-content:center;gap:3px;
  }
  .label .name{font-size:13px;font-weight:700;line-height:1.2}
  .label .meta{font-size:10.5px;color:var(--muted);font-weight:600;letter-spacing:.02em}
  .cell{border-left:1px solid var(--grid);height:100%}

  /* the bar itself, absolutely positioned over the grid area */
  .track{position:absolute;left:270px;right:0;top:0;bottom:0;pointer-events:none}
  .bar{
    position:absolute;height:26px;top:50%;transform:translateY(-50%);
    border-radius:6px;pointer-events:auto;cursor:default;
    display:flex;align-items:center;padding:0 9px;
    font-size:11px;font-weight:700;color:#fff;white-space:nowrap;overflow:hidden;
    box-shadow:0 1px 2px rgba(18,32,58,.18);
    transition:filter .15s ease, transform .15s ease;
  }
  .bar:hover{filter:brightness(1.08);transform:translateY(-50%) scale(1.01);z-index:5}
  .bar.p1{background:linear-gradient(180deg,var(--p1b),var(--p1))}
  .bar.p2{background:linear-gradient(180deg,var(--p2b),var(--p2))}
  .bar.p3{background:linear-gradient(180deg,var(--p3b),var(--p3))}

  /* full-span ambient work - lighter, striped */
  .bar.spread{
    opacity:.92;
    background-image:repeating-linear-gradient(45deg,
      rgba(255,255,255,.22) 0 8px, rgba(255,255,255,0) 8px 16px),
      linear-gradient(180deg,var(--p1b),var(--p1));
    font-weight:600;
  }
  /* cross-team bars - hollow/outlined so they read as "shared, not owned" */
  .bar.cross{
    color:var(--ink);
    box-shadow:inset 0 0 0 2px currentColor, 0 1px 2px rgba(18,32,58,.12);
  }
  .bar.cross.p1{background:rgba(31,111,235,.16);color:var(--p1)}
  .bar.cross.p2{background:rgba(15,157,140,.16);color:var(--p2)}
  .bar.cross.p3{background:rgba(201,138,26,.16);color:var(--p3)}

  .section-break{
    padding:18px 14px 10px;
    border-top:2px solid var(--ink);
    margin-top:6px;
    background:var(--paper);
  }

  /* capacity strip */
  .cap-strip{display:grid;grid-template-columns:270px 1fr;align-items:end}
  .cap-label{font-size:11px;font-weight:700;color:var(--muted);padding:0 12px 6px 14px;
    text-align:right;line-height:1.3;text-transform:uppercase;letter-spacing:.08em}
  .cap-bars{display:grid;grid-template-columns:repeat(var(--cols,13),1fr);gap:4px;
    height:120px;align-items:end;padding:0 2px;border-left:2px solid var(--ink)}
  .cap-col{position:relative;height:100%;display:flex;flex-direction:column;
    justify-content:flex-end;align-items:center;cursor:default}
  .cap-fill{width:70%;background:linear-gradient(180deg,#5fa8d3,#2f6f9c);
    border-radius:4px 4px 0 0;transition:filter .15s}
  .cap-fill.low{background:linear-gradient(180deg,#e08a6a,#c25a3a)}
  .cap-col:hover .cap-fill{filter:brightness(1.1)}
  .cap-val{font-size:10.5px;font-weight:700;color:var(--ink);margin-bottom:3px}
  /* early-research marker - small hatched marker, no text label */
  .bar.poc{
    height:16px;font-size:9px;font-weight:800;letter-spacing:.04em;
    background-image:repeating-linear-gradient(45deg,rgba(0,0,0,.28) 0 3px,transparent 3px 7px);
    opacity:.97;padding:0 5px;color:#12203a;
    text-shadow:0 1px 0 rgba(255,255,255,.35);
  }
  /* planned-demand marker line inside each capacity column */
  .dem-line{position:absolute;left:8%;right:8%;height:3px;border-radius:2px;
    background:#12203a;box-shadow:0 0 0 1px rgba(246,244,238,.7)}
  .dem-line.over{background:#c0392b;height:4px}
  .cap-legend{gap:18px;font-size:11px;color:var(--muted);font-weight:600;
    padding-left:270px;display:flex;align-items:center;flex-wrap:wrap;margin-top:8px}
  .cap-legend span{display:inline-flex;align-items:center;gap:6px}
  .cap-legend i{width:16px;height:10px;border-radius:2px;display:inline-block}
  .cap-legend .k-cap{background:linear-gradient(180deg,#5fa8d3,#2f6f9c)}
  .cap-legend .k-dem{height:3px;background:#12203a}
  .cap-legend .k-poc{background-image:repeating-linear-gradient(45deg,#888 0 3px,#ccc 3px 7px)}

  .footnote{max-width:1180px;margin:24px auto 0;font-size:12px;color:var(--muted);line-height:1.6}
  .footnote strong{color:var(--ink)}
  .qband{font-size:10px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);font-weight:700}
"""


def esc(value: object) -> str:
    """Escape a string for safe interpolation into HTML text or a double-quoted attribute."""
    return escape(str(value), quote=True)


def _bar(start: int, span: int, n: int, cls: str, label: str, aria: str) -> str:
    left = (start / n) * 100
    width = (span / n) * 100
    return (
        f'<div class="{cls}" style="left:{left:.4f}%;'
        f'width:calc({width:.4f}% - 6px);margin-left:3px" '
        f'title="{aria}" aria-label="{aria}">{label}</div>'
    )


def _row(item: Item, n: int) -> str:
    name = esc(item.name)
    desc = esc(DESCRIPTIONS.get(item.name, ""))
    per_sprint = item.mm / item.span
    owner_note = f" · {esc(item.owner)}-led" if item.owner else ""
    if item.kind == "ambient":
        kind_note = " · spread"
    elif item.kind == "cross":
        kind_note = " · cross-team"
    else:
        kind_note = ""
    block_note = " · blocked early, scheduled later" if item.blocked else ""

    out = ['<div class="row">']
    out.append(
        f'<div class="label"><span class="name">{name}</span>'
        f'<span class="meta">{item.mm:.1f} MM{kind_note}{block_note} '
        f"· Rank {item.rank}{owner_note}</span></div>"
    )
    out.extend('<div class="cell"></div>' for _ in range(n))
    out.append('<div class="track">')

    # early-research block (if any) - hatched, no text label
    if item.poc is not None:
        p = item.poc
        paria = (
            f"{name} · early research phase: {p.mm} MM in sprint "
            f"{p.start + 1} ({esc(SPRINTS[p.start][1])}) before the initiative ramps up."
        )
        out.append(_bar(p.start, p.span, n, f"bar p{item.rank} poc", "", paria))

    # main bar
    cls = f"bar p{item.rank}"
    if item.kind == "ambient":
        cls += " spread"
    if item.kind == "cross":
        cls += " cross"
    label = (
        f"{item.mm:.1f} MM spread across the half"
        if item.kind == "ambient"
        else f"{item.mm:.1f} MM"
    )
    aria = (
        f"{name}: {desc} Effort {item.mm} MM over {item.span} sprints "
        f"(~{per_sprint:.2f} MM/sprint), rank {item.rank}."
    )
    out.append(_bar(item.start, item.span, n, cls, label, aria))
    out.append("</div></div>")
    return "".join(out)


@dataclass
class Totals:
    """Every headline number, computed once so summary and strip can't drift."""

    demand: list[float]
    core: float
    research: float
    ambient: float
    cross: float
    total_demand: float
    total_capacity: float

    @property
    def summary(self) -> str:
        return (
            f"{self.core:.1f} MM core + {self.research:.1f} MM research + "
            f"{self.ambient:.1f} MM ambient + {self.cross:.1f} MM cross-team = "
            f"{self.total_demand:.1f} MM planned vs {self.total_capacity:.1f} MM net capacity"
        )


def compute_totals(items: list[Item], ambient: Item, capacity: list[float]) -> Totals:
    n = len(capacity)
    demand = [0.0] * n

    def add(start: int, span: int, mm: float) -> None:
        per = mm / span
        for k in range(span):
            demand[start + k] += per

    core = research = 0.0
    for it in items:
        add(it.start, it.span, it.mm)
        if it.kind == "owned":
            core += it.mm
        if it.poc is not None:
            add(it.poc.start, it.poc.span, it.poc.mm)
            research += it.poc.mm
    add(ambient.start, ambient.span, ambient.mm)
    cross = sum(it.mm for it in items if it.kind == "cross")

    return Totals(
        demand=demand,
        core=core,
        research=research,
        ambient=ambient.mm,
        cross=cross,
        total_demand=core + research + ambient.mm + cross,
        total_capacity=sum(capacity),
    )


def _capacity_strip(totals: Totals, capacity: list[float], cap_notes: list[str]) -> str:
    demand = totals.demand
    max_cap = max(capacity)
    total_cap = f"{totals.total_capacity:.1f}"
    total_dem = f"{totals.total_demand:.1f}"

    out = [
        '<div class="section-break"><span class="qband">Capacity vs planned demand per '
        "sprint · net capacity (bars) after vacations, holidays &amp; KTLO &nbsp;·&nbsp; "
        f"{total_cap} MM capacity vs {total_dem} MM planned</span></div>",
        '<div class="cap-strip"><div class="cap-label">Net MM<br>cap / plan</div>'
        '<div class="cap-bars">',
    ]
    for i, c in enumerate(capacity):
        h = round((c / max_cap) * 100)
        dh = round((demand[i] / max_cap) * 100)
        low = " low" if c < 1.8 else ""
        over = " over" if demand[i] > c + 0.02 else ""
        note = esc(cap_notes[i] if i < len(cap_notes) else "")
        date = esc(SPRINTS[i][1])
        out.append(
            f'<div class="cap-col" title="Sprint {i + 1} ({date}): capacity {c:.2f} MM, '
            f'planned {demand[i]:.2f} MM. {note}." aria-label="Sprint {i + 1}, {date}: net '
            f'capacity {c:.2f} man months, planned load {demand[i]:.2f}. {note}.">'
            f'<span class="cap-val">{c:.1f}</span>'
            f'<span class="cap-fill{low}" style="height:{h}%"></span>'
            f'<span class="dem-line{over}" style="bottom:{dh}%"></span></div>'
        )
    out.append("</div></div>")
    out.append(
        '<div class="cap-legend"><span><i class="k-cap"></i>Net capacity</span>'
        '<span><i class="k-dem"></i>Planned demand</span>'
        '<span><i class="k-poc"></i>Early research phase (0.2 MM)</span></div>'
    )
    return "".join(out)


def render(
    items: list[Item] = ITEMS,
    ambient: Item = AMBIENT,
    capacity: list[float] = CAPACITY,
    cap_notes: list[str] = CAP_NOTES,
    sprints: list[tuple[str, str]] = SPRINTS,
) -> str:
    """Build the complete static HTML document as a string."""
    n = len(sprints)
    totals = compute_totals(items, ambient, capacity)

    # sprint header row
    head = ['<div class="sprint-head"><div class="corner">Initiative</div>']
    for num, date in sprints:
        head.append(
            f'<div class="sp"><span class="num">S{esc(num)}</span>'
            f'<span class="date">{esc(date)}</span></div>'
        )
    head.append("</div>")

    body = ["".join(head)]
    for it in [i for i in items if i.kind == "owned"]:
        body.append(_row(it, n))
    body.append(_row(ambient, n))
    body.append(
        '<div class="section-break"><span class="qband">Cross-team initiatives · '
        "team capacity contribution</span></div>"
    )
    for it in [i for i in items if i.kind == "cross"]:
        body.append(_row(it, n))
    body.append(_capacity_strip(totals, capacity, cap_notes))

    css = CSS.replace("__COLS__", str(n))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(TITLE)}</title>
<style>{css}</style>
</head>
<body>
<header>
  <p class="eyebrow">{esc(EYEBROW)}</p>
  <h1>{esc(TITLE)}</h1>
  <p class="sub">{esc(SUBTITLE)}</p>
  <div class="legend">
    <span class="item"><span class="swatch" style="background:linear-gradient(180deg,var(--p1b),var(--p1))"></span>Rank 1 · highest</span>
    <span class="item"><span class="swatch" style="background:linear-gradient(180deg,var(--p2b),var(--p2))"></span>Rank 2</span>
    <span class="item"><span class="swatch" style="background:linear-gradient(180deg,var(--p3b),var(--p3))"></span>Rank 3</span>
    <span class="item"><span class="swatch" style="background-image:repeating-linear-gradient(45deg,rgba(255,255,255,.35) 0 5px,transparent 5px 10px),linear-gradient(180deg,var(--p1b),var(--p1))"></span>Spread / ambient</span>
    <span class="item"><span class="swatch" style="background:rgba(31,111,235,.16);box-shadow:inset 0 0 0 2px var(--p1)"></span>Cross-team share</span>
    <span class="cap">{esc(totals.summary)}</span>
  </div>
</header>

<div class="chart-wrap">
<div class="chart" id="chart">
{"".join(body)}
</div>
</div>

<p class="footnote">
<strong>How to read this:</strong> each bar spans the sprints an initiative occupies; per-sprint load = MM / span, so stretching an item over more sprints lowers its load. Hover any bar for its one-line description (also exposed as alt/title text for screen readers).
<br><br>
<strong>Note:</strong> this is a capacity-fitted plan, not a committed schedule - reorder as dependencies dictate. This file is generated by <code>build_roadmap.py</code>; edit the CONFIG block there and re-run rather than hand-editing the markup.
</p>
</body>
</html>
"""


def main() -> None:
    default_out = Path(__file__).with_name("gantt_template.html")
    parser = argparse.ArgumentParser(
        description="Render the static roadmap Gantt HTML."
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=default_out,
        help=f"output HTML path (default: {default_out.name} next to this script)",
    )
    args = parser.parse_args()

    html = render()
    args.out.write_text(html, encoding="utf-8")

    totals = compute_totals(ITEMS, AMBIENT, CAPACITY)
    over = [i + 1 for i, d in enumerate(totals.demand) if d > CAPACITY[i] + 0.02]
    print(f"wrote {args.out}")
    print(f"  {totals.summary}")
    print(f"  over-capacity sprints: {over if over else 'none - plan fits'}")


if __name__ == "__main__":
    main()
