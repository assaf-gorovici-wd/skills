# On-call pool (fixed rotation order)

| # | Display | PagerDuty name | User ID |
|---|---|---|---|
| 1 | Leon | Leon Lantsman | `PD39MUA` |
| 2 | Shai | Shai Katzir | `P3NSO24` |
| 3 | Noam E | Noam Elyashiv | `P7TR0AA` |
| 4 | Lena | Lena Carny | `PSOJB0X` |
| 5 | Heelee | Heelee Amitai | `PQJIQHJ` |
| 6 | Tom | Tom Sender | `PNC9ZXC` |
| 7 | Or | Or Hasson | `P8Q6WY8` |
| 8 | Noam B | Noam Ben Yechiel | `P2M0TQC` |
| 9 | Liran | liran cohen | `PSAJO8F` |
| 10 | Ofir | ofir.reuven@workday.com | `PWS2ERE` |
| 11 | Maayan | Maayan Cohen | `PZ5VCVC` |
| 12 | Itamar | itamar.yacoby@workday.com | `POFUBSA` |
| 13 | Ahmad | Ahmad Lobany | `PNJ3DJ7` |
| 14 | Rezo | rezo.megrelidze@workday.com | `PI9UWQ9` |

## Name disambiguation

| Shorthand | Person | User ID |
|---|---|---|
| Noam E | Noam Elyashiv | `P7TR0AA` |
| Noam B / Noma B | Noam Ben Yechiel | `P2M0TQC` |

## Rotation and load

1. Query `list_oncalls` for both schedules — **last 12 weeks** lookback plus target range
2. Count **synced** weekends per pool member (same person on Applicative + Data)
3. Draft the target range using `SKILL.md` load rules:
   - No consecutive weekends for the same person
   - Fair share ≈ `total_weekends ÷ 14`; prefer anyone at **0**, avoid pushing anyone to **3+** without reason
   - Skip anyone on leave / unavailable
   - Pool order breaks ties only
4. Suggest overrides when:
   - **Required** — mismatch, gap, or on-leave replacement
   - **Rebalance (🔄)** — synced but unfair (e.g. swap Or → Maayan when Or has 3 and Maayan has 0)
5. A later override for the same window **supersedes** an earlier one — use this for rebalance swaps
