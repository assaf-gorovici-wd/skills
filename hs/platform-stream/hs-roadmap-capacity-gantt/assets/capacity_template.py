"""Capacity calculator for the hs-roadmap-capacity-gantt skill.

Adapt the CONFIG block, run, and copy the printed ``capacity`` array into the ``CAPACITY``
list in ``build_roadmap.py`` (which renders the static HTML).

Model: 2 full people for 1 sprint = 1 MM. One person for one sprint = 0.5 MM.
Net capacity per sprint = (available person-fractions * working_day_fraction) / 2 * (1 - KTLO).
"""

from datetime import date, timedelta

# ----------------------- CONFIG (edit this) -----------------------
N_SPRINTS = 13
SPRINT0 = date(2026, 8, 3)  # first sprint start
SPRINT_DAYS = 14
KTLO = 0.30  # keep-the-lights-on reserve (default 0.30; confirm with manager)

# person -> baseline capacity fraction of one full-time engineer.
# Convention: the team lead defaults to 0.5 (50% delivery time) but is EDITABLE - use whatever
# the manager states. Everyone else defaults to 1.0 unless told otherwise.
TEAM = {
    "TL": 0.50,  # team lead default - rename and adjust % as given
    "Eng1": 1.0,
    "Eng2": 1.0,
    "Eng3": 1.0,
    "Eng4": 1.0,
    "Eng5": 1.0,
}

# Work week. Python weekday(): Mon=0, Tue=1, Wed=2, Thu=3, Fri=4, Sat=5, Sun=6.
# Israel (Sun-Thu): weekend = {4, 5} (Fri, Sat). Most other regions (Mon-Fri): weekend = {5, 6}.
WEEKEND = {4, 5}
WORKDAYS_PER_SPRINT = 10  # clean-sprint working days (10 for a 5-day week over 2 weeks)

# Public holidays that fall on working days -> full day lost.
# SEARCH THE WEB for the exact holiday dates in this team's country/region for the period.
# The example below is Israel, Sep-Oct 2026 (Rosh Hashanah, Yom Kippur, Simchat Torah).
FULL_HOLIDAYS = {
    date(2026, 9, 13),
    date(2026, 9, 20),
    date(2026, 9, 21),
    date(2026, 10, 4),
}

# Reduced/half working days (e.g. Sukkot chol hamoed, or a local half-day custom) -> 0.5 each.
HALF_DAYS = set()
_d = date(2026, 9, 27)
while _d <= date(2026, 10, 2):
    if _d.weekday() not in WEEKEND:
        HALF_DAYS.add(_d)
    _d += timedelta(days=1)


def vacation(person: str, si: int) -> float | None:
    """Return the available FRACTION of ``person``'s baseline for sprint index ``si`` (0-based).

    Return None to use the baseline. Resolve plain-language leave ("out until mid-Nov",
    "second half of August") to sprint indices here by comparing sprint_start(si) to the
    leave dates. Replace the examples below with the manager's actual vacations.
    """
    # EXAMPLES - delete/replace:
    # if person == "Eng1" and si == 1:
    #     return 0.0  # out for sprint 2 entirely
    # if person == "Eng2" and si in (0, 1):
    #     return 0.0  # out both opening sprints
    # if person == "Eng2" and si == 3:
    #     return 0.5  # out half of sprint 4
    # if person == "TL" and si in (6, 7):
    #     return 0.5  # partial leave mid-period
    return None


# ------------------------------------------------------------------


def sprint_start(si: int) -> date:
    return SPRINT0 + timedelta(days=SPRINT_DAYS * si)


def working_days(si: int) -> float:
    start = sprint_start(si)
    total = 0.0
    for k in range(SPRINT_DAYS):
        day = start + timedelta(days=k)
        if day.weekday() in WEEKEND:
            continue
        if day in FULL_HOLIDAYS:
            continue
        total += 0.5 if day in HALF_DAYS else 1.0
    return total


def net_capacity(si: int) -> float:
    wd_frac = working_days(si) / WORKDAYS_PER_SPRINT
    people = 0.0
    for person, base in TEAM.items():
        v = vacation(person, si)
        people += base if v is None else base * v
    gross = (people * wd_frac) / 2.0  # 2 people = 1 MM
    return gross * (1 - KTLO)


def main() -> None:
    capacity = [round(net_capacity(si), 2) for si in range(N_SPRINTS)]
    for si in range(N_SPRINTS):
        label = sprint_start(si).strftime("%b %d")
        print(
            f"S{si + 1:2d} {label}  workdays={working_days(si):4.1f}  net={capacity[si]:.2f} MM"
        )
    print("\ncapacity =", capacity)
    print("total net capacity =", round(sum(capacity), 1), "MM")


if __name__ == "__main__":
    main()
