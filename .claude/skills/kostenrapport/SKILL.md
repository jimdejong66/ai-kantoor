---
name: kostenrapport
description: Make the monthly or weekly cost and budget report from data/costs.csv against the €100/month limit.
---
1. Read `data/costs.csv` (columns: date, video_id, service, units, cost_eur) and fixed costs in `brain/GOALS.md`.
2. Sum this month per service, add fixed costs, compare with €90 (hard stop) and €100 (limit).
3. Give cost per video package (1 long-form + 3 shorts) and a forecast for the month end.
4. Output in Dutch for Jim: a 3-line summary, then a small table. Flag anything above 80% of budget.
