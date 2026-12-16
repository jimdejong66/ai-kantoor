"""Weekly report (analyst): YouTube numbers + costs + production status, in simple Dutch, sent to Telegram.
Proposed learnings are appended to data/learnings_live.md (read by the team; copied to brain/ with Jim's OK).
Research notes in brain/research/*.md with 'status: voor rapport' are added once, as their own message
(the section '## Samenvatting voor rapport', sent as written: no extra API cost)."""
import json
import re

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
            "costs_month_eur": round(costs.month_total_eur(), 2), "hard_stop_eur": costs.hard_stop_eur(), "buffer_eur": costs.buffer_eur()["eur"],
            "elevenlabs_credits_used": costs.elevenlabs_credits_this_month(),
            "elevenlabs_credits_limit": config.ELEVENLABS_MONTHLY_CREDITS}
    data["style_comparison"] = style_comparison()
    data["per_video"] = per_video()
    out = llm.ask_json("analyst", "analytics", prompt("report", data=json.dumps(data, ensure_ascii=False)),
                       model=config.MODEL_CHECKER, max_tokens=2000, estimate_eur=0.02)
    report = out.get("report_nl", "")
    telegram.send("📊 Weekrapport\n\n" + report)
    if out.get("learnings"):
        config.DATA.mkdir(parents=True, exist_ok=True)
        with open(config.LIVE_LEARNINGS, "a") as f:
            f.write("\n" + "\n\n".join(out["learnings"]) + "\n")
    from . import milestones
    ypp = milestones.ypp_note(data["youtube"])
    if ypp:
        telegram.send(ypp)
    milestones.check()  # sends the Shopify nudge itself, once
    for summary in research_for_report():
        telegram.send(summary)
    try:  # weekly training round: every employee updates its lesson book from this week's work
        from . import training
        training.run(data)
    except Exception as e:  # a failed training round must never block the report
        db.event("general-manager", f"trainingsronde mislukt: {e}")
    db.event("analyst", "weekrapport verstuurd")
    return report


def per_video(limit: int = 12) -> list[dict]:
    """Per published long video: title, views, % watched, viewers left after 30 s, thumbnail CTR.
    This is what the team learns from (which titles get clicked, which openings keep viewers)."""
    import datetime as dt
    vids = [v for v in db.videos("published") if v["youtube_id"]][-limit:]
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    vids = [v for v in vids if (v["publish_at"] or "") <= now]
    if not vids:
        return []
    try:
        stats = youtube.video_stats([v["youtube_id"] for v in vids], days=90)
    except Exception as e:
        return [{"error": str(e)[:200]}]
    out = []
    for v in vids:
        st = stats.get(v["youtube_id"], {})
        row = {"title": v["title"], "published": (v["publish_at"] or "")[:10], "views": st.get("views", 0),
               "avg_view_pct": st.get("avg_view_pct"), "avg_view_s": st.get("avg_view_s")}
        pct, secs = st.get("avg_view_pct") or 0, st.get("avg_view_s") or 0
        if pct and secs:
            row["still_watching_after_30s_pct"] = youtube.retention_at(v["youtube_id"], 30, secs / (pct / 100), days=90)
        ctr = youtube.thumbnail_ctr(v["youtube_id"], row["published"] or dt.date.today().isoformat())
        if ctr:
            row["thumbnail_impressions"], row["thumbnail_ctr_pct"] = ctr["impressions"], ctr["ctr"]
        test = config.DATA / v["id"] / "final" / "thumb_test.json"
        if test.exists():
            row["thumbnail_test"] = json.loads(test.read_text()).get("results", {})
        out.append(row)
    return out


def style_comparison() -> dict:
    """Average views and watch % per visual style (robot / cartoon), long-form and shorts apart."""
    from . import style
    rows = []
    for vid, look in style.all_styles().items():
        f = config.DATA / vid / "final" / "youtube.json"
        if f.exists():
            ids = json.loads(f.read_text())
            rows += [(ids.get("main"), look, "long")] + [(s, look, "short") for s in ids.get("shorts", [])]
    try:
        stats = youtube.video_stats([r[0] for r in rows])
    except Exception as e:
        return {"error": str(e)[:200]}
    out = {}
    for yid, look, kind in rows:
        if yid in stats:
            b = out.setdefault(f"{look}_{kind}", {"videos": 0, "views": 0, "avg_view_pct_sum": 0.0})
            b["videos"] += 1
            b["views"] += stats[yid]["views"]
            b["avg_view_pct_sum"] += stats[yid]["avg_view_pct"]
    for b in out.values():
        b["avg_view_pct"] = round(b.pop("avg_view_pct_sum") / b["videos"], 1)
    return out


def research_for_report(mark_sent: bool = True) -> list[str]:
    """Summaries of research notes marked 'status: voor rapport' that were not sent before.
    What was sent is remembered in data/ (not in git), so 'git pull' on the server never conflicts."""
    sent_file = config.DATA / "research_sent.json"
    sent = set(json.loads(sent_file.read_text())) if sent_file.exists() else set()
    out, new = [], []
    for path in sorted((config.ROOT / "brain" / "research").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if path.name in sent or not re.search(r"^status:\s*voor rapport\s*$", text, re.M | re.I):
            continue
        m = re.search(r"^## Samenvatting voor rapport\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
        if m and m.group(1).strip():
            out.append(m.group(1).strip())
            new.append(path.name)
    if mark_sent and new:
        config.DATA.mkdir(parents=True, exist_ok=True)
        sent_file.write_text(json.dumps(sorted(sent | set(new))))
    return out
