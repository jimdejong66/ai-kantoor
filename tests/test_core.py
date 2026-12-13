"""Fast checks without network or costs: python -m pytest tests  (or: python -m tests.test_core)"""
import os
import tempfile

os.environ["AI_KANTOOR_DATA"] = tempfile.mkdtemp()
os.environ["MOCK_MODE"] = "1"

from ops import bot  # noqa: E402
from ops.media_engine import render  # noqa: E402
from ops.workflows import config, costs, db, deliberation  # noqa: E402

db.init()


def test_script_outcome():
    ok = {"verdict": "pass"}
    assert deliberation.script_outcome(ok, {"verdict": "pass"}, 0) == "final"
    assert deliberation.script_outcome({"verdict": "fail"}, {"verdict": "pass"}, 0) == "revise"
    assert deliberation.script_outcome({"verdict": "fail"}, {"verdict": "pass"}, 2) == "escalate"
    assert deliberation.script_outcome(ok, {"verdict": "escalate"}, 0) == "escalate"


def test_shots_change_every_8_seconds():
    timings = [{"start": 0, "end": 20}, {"start": 20, "end": 25}]
    shots = render.plan_shots(timings, 30)
    assert all(s <= config.SHOT_SECONDS + 1 for _, s in shots)
    assert abs(sum(s for _, s in shots) - 30) < 0.01


def test_budget_guard_blocks_over_package_cap():
    db.create_video("t1", "t")
    costs.record("fal", config.PACKAGE_CAP_EUR - 0.01, "x", "t1")
    try:
        costs.guard(0.05, "t1")
        assert False, "should stop"
    except costs.BudgetStop:
        pass


def test_stop_flag_blocks_everything():
    config.STOP_FLAG.touch()
    try:
        costs.guard(0.0)
        assert False
    except costs.BudgetStop:
        pass
    finally:
        config.STOP_FLAG.unlink()


def test_only_jim_can_approve():
    config.TELEGRAM_OWNER_CHAT_ID = "42"
    db.create_video("t2", "t")
    db.set_status("t2", "awaiting_gate3")
    bot.handle({"update_id": 1, "callback_query": {"id": "x", "from": {"id": 7}, "data": "g3:ok:t2"}})
    assert db.video("t2")["status"] == "awaiting_gate3"
    bot.handle({"update_id": 2, "callback_query": {"id": "x", "from": {"id": 42}, "data": "g3:no:t2"}})
    assert db.video("t2")["status"] == "rejected"


def test_clip_campaign_and_moments():
    from ops.workflows import clipping
    msg = clipping.add_campaign(" https://whop.com/acme/rewards/ https://drive.google.com/file/d/x 1,25")
    assert msg.startswith("✂️")
    camp = clipping._q("SELECT * FROM clip_campaigns ORDER BY id DESC LIMIT 1")[0]
    assert camp["cpm_usd"] == 1.25 and "whop.com" in camp["whop_url"]
    assert "Stuur de campagne" in clipping.add_campaign(" https://whop.com/only-whop/")
    clipping.add_campaign(" https://drive.google.com/x https://contentrewards.com/c/abc 0,8")
    assert "contentrewards.com" in clipping._q("SELECT whop_url FROM clip_campaigns ORDER BY id DESC LIMIT 1")[0][0]
    words = [{"w": "word", "start": i * 0.5, "end": i * 0.5 + 0.4} for i in range(400)]
    raw = [{"start": 10, "end": 40, "hook": "one two three four five six seven eight nine", "title": "a", "score": 9},
           {"start": 20, "end": 50, "hook": "overlaps", "title": "b"},          # overlaps the first: dropped
           {"start": 100, "end": 105, "hook": "too short", "title": "c"},       # under 20 s: dropped
           {"start": 120, "end": 300, "hook": "too long", "title": "d"}]        # cut to max length
    out = clipping.clean_moments(raw, words)
    assert [m["title"] for m in out] == ["a", "d"]
    assert len(out[0]["hook"].split()) <= 8
    assert all(m["end"] - m["start"] <= config.CLIP_MAX_S + 0.3 for m in out)
    assert abs(clipping.eur_from_views(10000, 1.0) - 10 * 0.9 * config.USD_TO_EUR) < 1e-9


def test_clip_cap_blocks_only_clipping():
    costs.record("clipping", config.CLIP_MONTHLY_CAP_EUR, "x")
    try:
        costs.guard(0.05, service="clipping")
        assert False, "clip cap should stop"
    except costs.BudgetStop:
        pass
    costs.guard(0.05)  # the main pipeline is not blocked by the clip cap


def test_only_jim_can_post_clip():
    from ops.workflows import clipping
    config.TELEGRAM_OWNER_CHAT_ID = "42"
    clipping.add_campaign(" https://whop.com/b/ https://example.com/v.mp4 2")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    sid = clipping._x("INSERT INTO clip_sources(campaign_id, url) VALUES (?, 'x')", (cid,))
    iid = clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, hook, status, path) "
                      "VALUES (?,?,0,25,'h','awaiting_jim','/tmp/none.mp4')", (sid, cid))
    status = lambda: clipping._q("SELECT status FROM clip_items WHERE id = ?", (iid,))[0][0]
    bot.handle({"update_id": 3, "callback_query": {"id": "x", "from": {"id": 7}, "data": f"cl:ok:{iid}"}})
    assert status() == "awaiting_jim"
    bot.handle({"update_id": 4, "callback_query": {"id": "x", "from": {"id": 42}, "data": f"cl:ok:{iid}"}})
    assert status() == "posted"
    bot.handle({"update_id": 5, "callback_query": {"id": "x", "from": {"id": 42}, "data": f"cl:sub:{iid}"}})
    assert status() == "submitted"
    assert "Clip-afdeling" in clipping.status_text()
    clipping.set_rules(f"{cid} Tag @streamhousela #cwetv. Cast: Vegas Ky @vegas_ky")
    clipping._x("UPDATE clip_items SET title = 'Vegas Ky said THIS', mentions = '@vegas_ky' WHERE id = ?", (iid,))
    cap = clipping.social_caption(iid)
    assert "Vegas Ky said THIS" in cap and "@streamhousela @vegas_ky" in cap and "#cwetv" in cap
    social = clipping.post_social(iid)
    assert "Instagram Reel" in social and "TikTok" in social
    assert clipping.set_rules(f"{cid} Use #tjr and tag @TJRTrades").startswith("📋")
    assert clipping.set_cta(f"{cid} Watch full episodes on CWE Network").startswith("📣")
    assert "2 oproepen" in clipping.set_cta(f"{cid} Watch on CWETV | Download CWETV")
    assert clipping.cta_for("A | B", 1) == "B" and clipping.cta_for("", 3) == ""
    always, cast = clipping.split_rules("Tag @streamhousela #cwetv. Cast: India Love @indialove, Vegas Ky @vegas_ky")
    assert always == ["@streamhousela"] and cast == ["@indialove", "@vegas_ky"]
    moments = clipping.clean_moments([{"start": 0, "end": 25, "hook": "h", "mentions": ["vegas_ky"]}],
                                     [{"w": "x", "start": 0, "end": 0.4}, {"w": "y", "start": 24, "end": 25}])
    assert moments[0]["mentions"] == ["@vegas_ky"]
    from ops.integrations import youtube_branding
    assert (youtube_branding.BRAND_CLIPS / "banner.png").exists() and "@streamhousela" in \
        (youtube_branding.BRAND_CLIPS / "description.txt").read_text()
    from ops.media_engine import clip as clipper
    import pathlib
    ass = clipper.captions([{"w": "hi", "start": 0.5, "end": 0.9}], "hook", 0, 25, pathlib.Path(config.DATA) / "t.ass",
                           "Watch full episodes")
    assert "Cta,,0,0,0,,Watch full episodes" in ass.read_text()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)


def test_research_note_sent_once():
    from ops.workflows import report
    first = report.research_for_report()
    assert first and all(len(s) < 4000 for s in first)
    assert report.research_for_report() == []


def test_training_round_gives_each_employee_its_own_lessons():
    from ops.dashboard import build
    from ops.workflows import context, training
    assert "Nog geen lessen" in training.lessons_text()
    assert training.run() == "Scriptschrijver: begin met een verrassend getal."
    assert "surprising number" in context.system_for("script")
    assert "surprising number" not in context.system_for("factcheck")
    assert "verrassend getal" in training.lessons_text()
    books = build.lesson_books(training.LESSONS_DIR)
    assert books["scriptwriter"]["lessons"][0]["nl"] == "Begin met een verrassend getal."
    assert training.run() == ""  # nothing new the second time: no Telegram message
