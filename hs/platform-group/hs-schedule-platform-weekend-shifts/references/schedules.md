# PagerDuty schedules

| Schedule | ID | Timezone | URL |
|---|---|---|---|
| Platform Applicative | `P6169H0` | `Asia/Jerusalem` | https://hiredscore.pagerduty.com/schedules/P6169H0 |
| Platform Data | `P4WWRVB` | `Asia/Jerusalem` | https://hiredscore.pagerduty.com/schedules/P4WWRVB |

## Weekend window

- **Start:** Friday 09:00 (Israel time)
- **End:** Sunday 09:00 (Israel time)

For `create_schedule_override`, always set explicit `start` / `end` timestamps (see [mcp-calls.md](mcp-calls.md)) — do not rely on layer metadata.

Both schedules have a **Weekends** layer (`start_day_of_week: 5`, `start_time_of_day: "09:00:00"`, `duration_seconds: 172800` in PagerDuty) that defines the base rotation window. Weekday coverage comes from separate layers (`Layer 1`) and **must not be modified**.

## Timezone

Always use `Asia/Jerusalem` in ISO 8601 with correct offset:

| Season | Offset | Friday 09:00 IL → UTC |
|---|---|---|
| IDT (summer, ~Mar–Oct) | `+03:00` | 06:00 UTC |
| IST (winter) | `+02:00` | 07:00 UTC |

Example (IDT): `2026-08-21T09:00:00+03:00` → `2026-08-23T09:00:00+03:00`
