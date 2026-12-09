"""Weekly report (analyst): YouTube numbers + costs + production status, in simple Dutch, sent to Telegram.
Proposed learnings are appended to brain/LEARNINGS.md with status 'proposed'."""
import json

from ops.integrations import telegram, youtube

from . import config, costs, db, llm
from .context import prompt


def run() -> str:
    with db.connect() as con:
        made = con.execute("SELECT status, COUNT(*) FROM videos WHERE created_at >= datetime('now','-7 days') "
                           "GROUP BY status").fetchall()
        rejected = con.execute("SELECT video_id, note FROM approvals WHERE decision = 'rejected' "
                               "AND decided_at >= datetime('now','-7 days')").fetchall()
    data = {"youtube": youtube.weekly_stats(), "videos_last_7_days": dict(made),
            "rejections": [dict(video=r[0], note=r[1]) for r in rejected],
            "costs_month_eur": round(costs.month_total_eur(), 2), "hard_stop_eur": config.MONTHLY_HARD_STOP_EUR,
            "elevenlabs_credits_used": costs.elevenlabs_credits_this_month(),
            "elevenlabs_credits_limit": config.ELEVENLABS_MONTHLY_CREDITS}
    out = llm.ask_json("analyst", "analytics", prompt("report", data=json.dumps(data, ensure_ascii=False)),
                       model=config.MODEL_CHECKER, max_tokens=2000, estimate_eur=0.02)
    report = out.get("report_nl", "")
    telegram.send("📊 Weekrapport\n\n" + report)
    if out.get("learnings"):
        with open(config.ROOT / "brain" / "LEARNINGS.md", "a") as f:
            f.write("\n" + "\n\n".join(out["learnings"]) + "\n")
    db.event("analyst", "weekrapport verstuurd")
    return report
