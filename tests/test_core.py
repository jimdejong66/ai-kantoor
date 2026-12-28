"""Fast checks without network or costs: python -m pytest tests  (or: python -m tests.test_core)"""
import os
import tempfile
from pathlib import Path

os.environ["AI_KANTOOR_DATA"] = tempfile.mkdtemp()
os.environ["MOCK_MODE"] = "1"

from ops import bot  # noqa: E402
from ops.media_engine import render  # noqa: E402
from ops.workflows import config, costs, db, deliberation  # noqa: E402

db.init()
# Both branches are off by default (Jim 27 Dec 2026); their own tests need them on.
config.CLIPPING_ON_FLAG.touch()
config.EMBERFALL_ON_FLAG.touch()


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



def test_mob_switched_off_starts_no_new_video_and_commands_say_so():
    from ops import run
    config.MOB_ACTIVE_FLAG.touch()  # even with the old 'running' flag: MOB_ENABLED=0 wins
    started = []
    saved = run.in_progress, run.wf2_script.start_next_video, run.refresh_dashboard
    run.in_progress, run.refresh_dashboard = (lambda: []), (lambda: None)
    run.wf2_script.start_next_video = lambda: started.append(1)
    sent = []
    old_send = bot.telegram.send
    bot.telegram.send = lambda text, **kw: sent.append(text)
    from ops.workflows import emberfall
    old_produce = emberfall.produce_next
    emberfall.produce_next = lambda: "test"
    try:
        run.tick()
        sent.clear()  # the pinned 'wacht op jou' message
        config.TELEGRAM_OWNER_CHAT_ID = "42"
        for cmd in ("/hervat", "/overmaken", "/tiktok", "/koppelinsta abc", "/koppeltiktok emberfall"):
            bot.handle({"update_id": 90, "message": {"text": cmd, "chat": {"id": 42}, "from": {"id": 42}}})
    finally:
        run.in_progress, run.wf2_script.start_next_video, run.refresh_dashboard = saved
        bot.telegram.send = old_send
        emberfall.produce_next = old_produce
        config.MOB_ACTIVE_FLAG.unlink(missing_ok=True)
    assert config.mob_paused() and not started
    assert len(sent) == 5 and all(t.startswith("⏹️") for t in sent)
    assert "Made or Broke" in sent[1] and "TikTok" in sent[2] and "TikTok" in sent[4]


def test_clipdrop_off_by_default_and_switchable():
    config.CLIPPING_ON_FLAG.unlink(missing_ok=True)
    assert not config.clipping_on() and bot.switched_off("/clips")
    bot.clipdrop_switch(" aan")
    assert config.clipping_on() and not bot.switched_off("/clips")
    bot.clipdrop_switch(" uit")
    assert not config.clipping_on() and bot.switched_off("/clips")
    config.CLIPPING_ON_FLAG.touch()  # the clip tests below need it on


def test_emberfall_paused_by_default_and_switchable():
    from ops.workflows import emberfall, outliers
    config.TELEGRAM_OWNER_CHAT_ID = "42"
    config.EMBERFALL_ON_FLAG.unlink(missing_ok=True)
    made, started, sent = [], [], []
    saved = emberfall.make, bot._background, bot.telegram.send
    emberfall.make = lambda n: made.append(n) or f"Part {n} gemaakt"
    bot._background = lambda *a: started.append(a)
    bot.telegram.send = lambda text, **kw: sent.append(text)

    def say(text):
        bot.handle({"update_id": 91, "message": {"text": text, "chat": {"id": 42}, "from": {"id": 42}}})
    try:
        emberfall.save({"parts": {"5": {"status": "scheduled", "publish_at": "2099-01-01T18:00:00Z", "youtube_id": "abc"}}})
        assert emberfall.produce_next() == "op pauze" and not made
        assert outliers.weekly() is False and emberfall.overview()["paused"]
        say("/emberfall 6")
        assert not started and "pauze" in sent[-1]
        say("/emberfall uit")
        assert "studio.youtube.com/video/abc/edit" in sent[-1] and not started
        say("/emberfall aan")
        assert config.emberfall_on() and not started
        emberfall.save({"parts": {}})
        assert emberfall.produce_next() == "Part 2 gemaakt" and made == [2]
        say("/emberfall 6")
        assert started == [("cartoon", 6)]
        say("/emberfall uit")
        assert not config.emberfall_on() and emberfall.produce_next() == "op pauze"
    finally:
        emberfall.make, bot._background, bot.telegram.send = saved
        config.EMBERFALL_ON_FLAG.touch()


def test_tiktok_and_meta_cannot_reach_the_network():
    from ops.integrations import instagram, switched_off, tiktok
    for mod in (tiktok, instagram):
        try:
            mod.requests.post("https://example.com")
            raise AssertionError("network call was not blocked")
        except switched_off.SocialOff:
            pass
    assert config.mock("tiktok") and config.mock("instagram") and config.mock("tiktok_emberfall")


def _budget_room():
    """Tests add costs to one shared database; give the Emberfall tests room under the monthly stop."""
    saved = config.MONTHLY_HARD_STOP_EUR, config.MONTHLY_BUDGET_EUR
    config.MONTHLY_HARD_STOP_EUR = config.MONTHLY_BUDGET_EUR = 10_000
    return saved


def test_emberfall_part_card_schedule_youtube_only():
    import datetime as dt
    from ops.workflows import emberfall
    config.TELEGRAM_OWNER_CHAT_ID = "42"
    st = {"parts": {}}
    wed_night = dt.datetime(2026, 12, 16, 21, 30, tzinfo=dt.timezone.utc)
    assert emberfall.next_slot(st, wed_night) == "2026-12-18T18:00:00Z"  # Friday 19:00 Amsterdam
    sat = dt.datetime(2026, 12, 19, 9, 0, tzinfo=dt.timezone.utc)
    assert emberfall.next_slot(st, sat) == "2026-12-21T18:00:00Z"  # Mon/Wed/Fri: Sunday skipped (Jim 17 Dec)
    video = config.DATA / "ef_test.mp4"
    video.write_bytes(b"x")
    emberfall.offer(2, video, 0.7)
    assert emberfall.load()["parts"]["2"]["status"] == "waiting"
    bot.handle({"update_id": 95, "callback_query": {"id": "x", "from": {"id": 7}, "data": "ef:ok:2"}})
    assert emberfall.load()["parts"]["2"]["status"] == "waiting"  # only Jim
    bot.handle({"update_id": 95, "callback_query": {"id": "x", "from": {"id": 42}, "data": "ef:ok:2"}})
    part = emberfall.load()["parts"]["2"]
    assert part["status"] == "scheduled" and part["youtube_id"].startswith("MOCKEF_") and "tiktok" not in part
    sent = []
    old_video = emberfall.telegram.send_video
    emberfall.telegram.send_video = lambda path, caption="", **kw: sent.append(caption)
    try:
        emberfall.due(dt.datetime(2030, 1, 1, tzinfo=dt.timezone.utc))
        emberfall.due(dt.datetime(2030, 1, 2, tzinfo=dt.timezone.utc))  # only once
    finally:
        emberfall.telegram.send_video = old_video
    assert emberfall.load()["parts"]["2"]["status"] == "online"
    assert len(sent) == 1 and "TikTok" in sent[0] and "#emberfall" in sent[0]
    assert any(r["state"].startswith("online") for r in emberfall.overview()["parts"])


def test_emberfall_hybrid_shots_move_only_hook_cliffhanger_and_one_action():
    from ops.experiments import emberfall_story as story
    for n in (1, 2):
        sh = story.shots(n)
        moving = [i for i, s in enumerate(sh) if s["animate"]]
        assert moving[0] == 0 and moving[-1] == len(sh) - 1 and len(moving) <= 3
        assert all(s["motion"] for s in sh if s["animate"])
    chars = [s["char"] for s in story.shots(1)]
    assert "rook" in chars and "aldric" in chars and "cinder" in chars


def test_emberfall_dry_run_writes_script_and_costs_without_images_or_voice():
    from ops.experiments import emberfall_pilot as pilot
    from ops.workflows import emberfall
    saved = _budget_room()
    try:
        emberfall.save({"parts": {"2": {"status": "online", "publish_at": "2026-12-18T18:00:00Z"}}})
        q = "SELECT COUNT(*) FROM costs WHERE service IN ('fal', 'elevenlabs')"
        with db.connect() as con:
            before = con.execute(q).fetchone()[0]
        text = pilot.dry_run(3)
        with db.connect() as con:
            after = con.execute(q).fetchone()[0]
    finally:
        config.MONTHLY_HARD_STOP_EUR, config.MONTHLY_BUDGET_EUR = saved
    assert before == after  # no fal.ai, no ElevenLabs
    assert "THE FIRST TRIAL" in text and "Totaal" in text and "bewegend" in text
    est = pilot.estimate(3)
    assert est["animations"] == 3 and 1.0 < est["total_eur"] < 2.5  # hook + action + cliffhanger, ±€1.80-2.00
    from ops.experiments import emberfall_story as story
    assert story.has_script(3) and len(story.shots(3)) == 10


def test_emberfall_schedule_makes_next_part_waits_for_jim_and_pauses_at_cap():
    import datetime as dt
    from ops.workflows import emberfall
    made = []
    saved_make = emberfall.make
    emberfall.make = lambda n: made.append(n) or f"Part {n} gemaakt"
    now = dt.datetime(2026, 12, 17, 9, 0, tzinfo=dt.timezone.utc)
    try:
        emberfall.save({"parts": {"2": {"status": "scheduled", "publish_at": "2026-12-18T18:00:00Z"}}})
        assert emberfall.produce_next(now) == "Part 3 gemaakt" and made == [3]
        emberfall.save({"parts": {"3": {"status": "waiting"}}})
        assert emberfall.produce_next(now) == "wacht op Jim"
        emberfall.save({"parts": {"3": {"status": "scheduled", "publish_at": "2026-12-20T18:00:00Z"},
                                  "4": {"status": "scheduled", "publish_at": "2026-12-21T18:00:00Z"}}})
        assert emberfall.produce_next(now) == "genoeg ingepland"
        emberfall.save({"parts": {}, "budget_paused": config.budget_period(now)["start"]})
        assert emberfall.produce_next(now) == "budgetpauze"
    finally:
        emberfall.make = saved_make
    saved = config.EMBERFALL_MONTHLY_CAP_EUR
    config.EMBERFALL_MONTHLY_CAP_EUR = 0.0  # cap reached: the guard stops before any paid call
    try:
        from ops.experiments import emberfall_pilot as pilot
        try:
            pilot.guard(0.05)
            raise AssertionError("cap did not stop")
        except costs.BudgetStop as e:
            assert "Emberfall-maandgrens" in str(e)
    finally:
        config.EMBERFALL_MONTHLY_CAP_EUR = saved


def test_update_server_only_after_jims_confirm():
    config.TELEGRAM_OWNER_CHAT_ID = "42"
    config.UPDATE_REQUEST_FLAG.unlink(missing_ok=True)
    sent = []
    old_send = bot.telegram.send
    bot.telegram.send = lambda text, **kw: sent.append((text, kw.get("buttons")))
    try:
        bot.handle({"update_id": 96, "message": {"text": "/update_server", "chat": {"id": 42}, "from": {"id": 42}}})
        assert not config.UPDATE_REQUEST_FLAG.exists() and sent[-1][1][0][0][1] == "up:ok:"
        bot.handle({"update_id": 97, "callback_query": {"id": "x", "from": {"id": 7}, "data": "up:ok:"}})
        assert not config.UPDATE_REQUEST_FLAG.exists()  # a stranger's tap does nothing
        bot.handle({"update_id": 98, "callback_query": {"id": "x", "from": {"id": 42}, "data": "up:ok:"}})
        assert config.UPDATE_REQUEST_FLAG.exists()
    finally:
        bot.telegram.send = old_send
        config.UPDATE_REQUEST_FLAG.unlink(missing_ok=True)
    units = sorted(p.name for p in (config.ROOT / "deploy" / "systemd").iterdir())
    assert "ai-kantoor-update.timer" in units and "ai-kantoor-clips.timer" in units  # automatic again (Jim 17 Dec)
    config.AUTOUPDATE_OFF_FLAG.unlink(missing_ok=True)
    assert "AAN" in bot.autoupdate_switch("")
    bot.autoupdate_switch(" uit")
    assert config.AUTOUPDATE_OFF_FLAG.exists() and "UIT" in bot.autoupdate_switch("")
    bot.autoupdate_switch(" aan")
    assert not config.AUTOUPDATE_OFF_FLAG.exists()
    assert "ai-kantoor-update.path" in units


def test_only_jim_can_approve():
    config.TELEGRAM_OWNER_CHAT_ID = "42"
    db.create_video("t2", "t")
    db.set_status("t2", "awaiting_gate3")
    bot.handle({"update_id": 2, "callback_query": {"id": "x", "from": {"id": 42}, "data": "g3:no:t2"}})
    assert db.video("t2")["status"] == "awaiting_gate3"  # Made or Broke is switched off: the button does nothing
    config.MOB_ENABLED = True
    try:
        bot.handle({"update_id": 1, "callback_query": {"id": "x", "from": {"id": 7}, "data": "g3:ok:t2"}})
        assert db.video("t2")["status"] == "awaiting_gate3"
        bot.handle({"update_id": 2, "callback_query": {"id": "x", "from": {"id": 42}, "data": "g3:no:t2"}})
        assert db.video("t2")["status"] == "rejected"
    finally:
        config.MOB_ENABLED = False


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
           {"start": 100, "end": 105, "hook": "too short", "title": "c"},       # under 15 s: dropped
           {"start": 180, "end": 360, "hook": "too long", "title": "d"}]        # cut to max length
    out = clipping.clean_moments(raw, words)
    assert [m["title"] for m in out] == ["a", "d"]
    assert len(out[0]["hook"].split()) <= 16
    assert all(m["end"] - m["start"] <= config.CLIP_MAX_S + 0.3 for m in out)
    assert abs(clipping.eur_from_views(10000, 1.0) - 10 * 0.9 * config.USD_TO_EUR) < 1e-9


def test_tiktok_check_reports_and_resends():
    from ops.workflows import clipping
    clipping.ensure_schema()
    assert "Geen geplaatste clip" in clipping.tiktok_check("") or "klaar" in clipping.tiktok_check("")
    camp = clipping._q("SELECT id FROM clip_campaigns ORDER BY id DESC LIMIT 1")
    if camp:
        vid = config.DATA / "tt_test.mp4"
        vid.write_bytes(b"x")
        clipping._x("INSERT INTO clip_sources(campaign_id, url) VALUES (?, 'x')", (camp[0][0],))
        src = clipping._q("SELECT id FROM clip_sources ORDER BY id DESC LIMIT 1")[0][0]
        clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, status, path, tt_publish_id, posted_at) "
                    "VALUES (?, ?, 0, 30, 'posted', ?, 'MOCK', '2099-01-01')", (src, camp[0][0], str(vid)))
        assert "staat klaar" in clipping.tiktok_check("")
        assert "opnieuw gestuurd" in clipping.tiktok_check(" opnieuw")
        assert "staat klaar" in clipping.tiktok_check(" alles")


def test_clip_card_fold_and_pinned():
    from ops.workflows import clipping, pinned
    from ops.integrations import telegram
    clipping.add_campaign(" https://whop.com/card/ https://example.com/v.mp4 1")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    clipping._x("INSERT INTO clip_sources(campaign_id, url) VALUES (?, 'x')", (cid,))
    sid = clipping._q("SELECT MAX(id) FROM clip_sources")[0][0]
    clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, hook, title, status, path) "
                "VALUES (?,?,0,31,'h & <b>','T','awaiting_jim','/tmp/none.mp4')", (sid, cid))
    iid = clipping._q("SELECT MAX(id) FROM clip_items")[0][0]
    t = clipping.card_text(iid)
    assert "Plaatsen op het clipkanaal" in t and "&lt;b&gt;" in t and clipping.card_buttons(iid)[0][0][1] == f"cl:ok:{iid}"
    clipping._x("UPDATE clip_items SET status = 'posted', youtube_id = 'abc', posted_at = '2026-12-14 18:00:00' WHERE id = ?", (iid,))
    clipping.card_set(iid, tt={"s": "wait"}, ig={"s": "ok", "url": "https://instagram.com/reel/x", "story": True})
    t = clipping.card_text(iid)
    assert "youtube.com/shorts/abc" in t and "TikTok: wordt verwerkt" in t and "vóór 19:30" in t
    assert clipping._visible(t) <= 1024 and clipping.card_buttons(iid) == [[("✅ Ingediend", f"cl:sub:{iid}")]]
    long = "📊 Weekrapport\n\n" + "\n".join(f"- regel {i} met wat tekst <x>" for i in range(80))
    f = telegram.fold(long)
    assert f.startswith("📊 Weekrapport") and "<blockquote expandable>" in f and "&lt;x&gt;" in f and len(f) <= 4096
    assert "clip" in pinned.text() or "Niets" in pinned.text()


def test_clip_cap_blocks_only_clipping():
    costs.record("clipping", config.CLIP_MONTHLY_CAP_EUR, "x")
    try:
        costs.guard(0.05, service="clipping")
        assert False, "clip cap should stop"
    except costs.BudgetStop:
        pass
    costs.guard(0.05)  # the main pipeline is not blocked by the clip cap


def test_only_jim_can_post_clip():
    config.SOCIAL_ENABLED = True  # this test checks the TikTok/Instagram path of the branch (mock mode)
    try:
        _only_jim_can_post_clip()
    finally:
        config.SOCIAL_ENABLED = False


def _only_jim_can_post_clip():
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
    words = [{"w": "No,", "start": 0.5, "end": 0.9}, {"w": "what?", "start": 1.0, "end": 1.4},
             {"w": "really.", "start": 1.5, "end": 2.0}]
    ass = clipper.captions(words, 0, 25, pathlib.Path(config.DATA) / "t.ass", emphasis=["really"],
                           labels=[{"at": 3.0, "text": "laughs"}, {"at": 99, "text": "outside"}]).read_text()
    lines = [x for x in ass.splitlines() if x.startswith("Dialogue: 0")]
    assert [x.rsplit("}", 1)[1] for x in lines] == ["NO", "WHAT?", "REALLY"]  # one word at a time
    assert r"\fscx125" in lines[1] and r"\fscx125" in lines[2] and r"\fscx125" not in lines[0]  # punch words bigger
    assert "*LAUGHS*" in ass and "OUTSIDE" not in ass and "fontsdir" not in ass
    assert clipper.split_emoji("no way he SAID that 😭") == ("no way he SAID that", "😭")


def test_clip_growth_plan():
    from ops.workflows import clipping
    words = [{"w": "x", "start": float(i), "end": i + 0.5} for i in range(60)]
    m = clipping.clean_moments([{"start": 2, "end": 30, "hook": "no way she SAID that 😭", "title": "t",
                                 "tags": ["#Kai Cenat", "roast"], "emphasis": ["WHAT"],
                                 "labels": [{"at": 10, "text": "*receives a call*"}, {"at": 50, "text": "late"}]}], words)[0]
    assert m["tags"] == ["kaicenat", "roast"] and m["labels"] == [{"at": 10.0, "text": "receives a call"}]
    assert m["hook"].endswith("😭") and m["emphasis"] == ["WHAT"]
    clipping.add_campaign(" https://contentrewards.com/growth https://example.com/g.mp4 1 Growth")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    clipping.set_rules(f"{cid} Use #streamhousela")
    clipping._x("INSERT INTO clip_sources(campaign_id, url) VALUES (?, 'x')", (cid,))
    sid = clipping._q("SELECT MAX(id) FROM clip_sources")[0][0]
    clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, hook, title, status, tags) "
                "VALUES (?,?,0,20,'h','Kai gets roasted live #kai','posted','kaicenat roast funny moment clips stream')",
                (sid, cid))
    iid = clipping._q("SELECT MAX(id) FROM clip_items")[0][0]
    tt, ig = clipping.social_caption(iid, "tiktok"), clipping.social_caption(iid, "instagram")
    assert tt.startswith("Kai gets roasted live\n") and "#fyp" in tt and tt.split()[-10:][0].startswith("#")
    assert tt.index("#streamhousela") < tt.index("#kaicenat") and len([w for w in tt.split() if w.startswith("#")]) == 10
    assert "#fyp" not in ig and len([w for w in ig.split() if w.startswith("#")]) == 5
    # TikTok views per clip: matched on the title at the start of the caption Jim pasted
    hits = clipping.match_tiktok([{"video_description": "Kai gets roasted live\n\n#fyp", "view_count": 1234},
                                  {"video_description": "something else", "view_count": 9}],
                                 [{"id": iid, "title": "Kai gets roasted live #kai", "hook": "h"}])
    assert hits == {iid: 1234}
    assert clipping.set_frame("breed").startswith("🖼️") and clipping.frame_mode() == "fit"
    clipping.set_frame("vol")
    assert clipping.frame_mode() == "fill" and config.CLIPS_PER_DAY == 3
    from ops.workflows import pinned
    clipping._x("UPDATE clip_items SET status = 'skipped' WHERE status = 'awaiting_jim'")
    assert pinned.buttons() == []
    for _ in range(2):
        clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, status) VALUES (?,?,0,20,'awaiting_jim')",
                    (sid, cid))
    assert pinned.buttons() == [[("🚀 Alles plaatsen (2)", "cl:all:0")]]
    assert clipping.waiting_ids()[-2:] == sorted(clipping.waiting_ids())[-2:]
    clipping._x("UPDATE clip_items SET status = 'skipped' WHERE status = 'awaiting_jim'")


def test_growth_plan_packaging_and_thumbnail_test():
    import datetime as dt
    import json
    from ops.integrations import youtube
    from ops.workflows import thumb_test
    base = {"curiosity": 4, "evergreen": 4, "visual_fit": 4, "affiliate": 3, "risk": 4, "originality": 3}
    ranked = deliberation.rank_topics([dict(base, title="weak cover", packaging=2), dict(base, title="good", packaging=4),
                                       dict(base, title="old format")])
    assert [r["title"] for r in ranked] == ["good", "old format"]  # packaging < 3 never passes
    # Thumbnail test: Jim's choice first; below 5% clicks the other options get a turn; the best one stays.
    vid = "thumbtest"
    final = config.DATA / vid / "final"
    final.mkdir(parents=True, exist_ok=True)
    for i in (1, 2, 3):
        (final / f"thumb_{i}.jpg").write_bytes(b"x")
    thumb_test.record_jim_choice(vid, 2)
    ctrs = iter([3.0, 6.5, 4.0])
    swaps = []
    orig = youtube.thumbnail_ctr, youtube.set_thumbnail
    youtube.thumbnail_ctr = lambda *a: {"impressions": 1000, "ctr": next(ctrs)}
    youtube.set_thumbnail = lambda yid, path: swaps.append(path.name) or ""
    try:
        d0 = dt.date(2027, 1, 1)
        assert thumb_test.step(vid, "YT", "2027-01-01", today=d0 + dt.timedelta(days=1)) == "wacht"
        for k in (3, 6, 9):
            thumb_test.step(vid, "YT", "2027-01-01", today=d0 + dt.timedelta(days=k))
    finally:
        youtube.thumbnail_ctr, youtube.set_thumbnail = orig
    state = json.loads((final / "thumb_test.json").read_text())
    assert state["order"][0] == 2 and state["done"] and state["kept"] == 1
    assert swaps == ["thumb_1.jpg", "thumb_3.jpg", "thumb_1.jpg"]
    from ops.media_engine import render
    assert render._outro({"outro": "the ending is in the full video now please"}) == "FULL STORY ON THE CHANNEL"
    assert render._outro({"outro": "How it ended: full video"}) == "How it ended: full video"
    assert render._outro({}) == "FULL STORY ON THE CHANNEL"


def test_writer_model_test_picks_only_the_next_video():
    from ops.workflows import wf2_script
    old, old_n = config.TEST_WRITER_UNTIL, config.TEST_WRITER_VIDEOS
    config.TEST_WRITER_VIDEOS = 1
    try:
        for i, until in enumerate(["2000-01-01", "2999-01-01", "2999-01-01"]):
            config.TEST_WRITER_UNTIL = until
            vid = f"wm{i}"
            db.create_video(vid, "t")
            (config.DATA / vid).mkdir(parents=True, exist_ok=True)
            wf2_script.pick_for_test(vid)
        assert wf2_script.writer_model("wm0") == config.MODEL_WRITER  # test window closed
        assert wf2_script.writer_model("wm1") == "claude-fable-5-2"  # first video in the window
        assert wf2_script.writer_model("wm2") == config.MODEL_WRITER  # only one test video
        assert config.PRICES["claude-fable-5-2"][1] == 40.00
        config.TEST_WRITER_VIDEOS = 0
        assert wf2_script.writer_model("wm1") == config.MODEL_WRITER  # test off: back to the normal model
    finally:
        config.TEST_WRITER_UNTIL, config.TEST_WRITER_VIDEOS = old, old_n


def test_api_credit_days_left_and_warning():
    import datetime as dt
    from ops.workflows import apicredit, config, db
    now = dt.datetime(2026, 12, 14, 20, 0)
    per_eur = config.USD_TO_EUR * config.VAT  # $1 in euro incl. btw
    with db.connect() as con:
        for d in range(8):  # $2 per day for over a week, plus a mock call that must not count
            at = (now - dt.timedelta(days=d, hours=1)).strftime("%Y-%m-%d %H:%M:%S")
            con.execute("INSERT INTO costs(service, units, cost_eur_incl_vat, at) VALUES ('anthropic', ?, ?, ?)",
                        ("writer claude-sonnet-5-5 out=1", 2 * per_eur, at))
        con.execute("INSERT INTO costs(service, units, cost_eur_incl_vat, at) VALUES ('anthropic', 'mock x', 5, ?)",
                    (now.strftime("%Y-%m-%d %H:%M:%S"),))
    assert apicredit.status(now=now)["usd"] is None and "/tegoed" in apicredit.set_text("")
    apicredit._save({"usd": 30.0, "at": "2026-12-14 12:00:00", "warned": False})
    st = apicredit.status(now=now)
    assert abs(st["per_day"] - 2.0) < 0.01 and abs(st["usd"] - 28.0) < 0.01 and 13 < st["days"] < 15, st
    assert "± 14 dagen" in apicredit.summary(st) and not apicredit.low(st)
    apicredit._save({"usd": 10.0, "at": now.strftime("%Y-%m-%d %H:%M:%S"), "warned": False})
    sent = []
    assert apicredit.check_warn(send=sent.append, now=now) and "bijna op" in sent[0]  # fixed time: the test
    assert not apicredit.check_warn(send=sent.append, now=now) and len(sent) == 1  # broke on 17 Dec 20:00 UTC  # maar één keer per saldo
    assert "opgeslagen" in apicredit.set_text(" $25,50")
    assert apicredit.saved()["usd"] == 25.5 and not apicredit.saved()["warned"]


def test_failed_step_explains_and_retries_temporary_trouble():
    from ops import run

    class OverloadedError(Exception):
        pass
    assert run.explain(Exception("Your credit balance is too low to access the Anthropic API"))[1] == "stop"
    assert "maandlimiet" in run.explain(Exception("You have reached your specified API usage limits"))[0]
    db.create_video("err1", "Error test")
    (config.DATA / "err1").mkdir(parents=True, exist_ok=True)
    v = db.video("err1")
    for _ in range(run.MAX_TEMP_RETRIES):
        run.handle_error(v, OverloadedError("overloaded"))
        assert db.video("err1")["status"] != "failed"
    run.handle_error(v, OverloadedError("overloaded"))
    assert db.video("err1")["status"] == "failed"
    assert "tijdelijke storing" in (config.DATA / "err1" / "last_error.txt").read_text()
    assert "Vorige keer" in run.retry()


def test_views_chart_is_cumulative_and_matches_blocks():
    import datetime as dt
    import json
    from ops.dashboard import growth
    (config.DATA / "views_daily.json").write_text(json.dumps({"2026-12-13": {"Clipping|YouTube": 300}}))
    rows = [{"name": "Made or Broke", "where": "YouTube · video's", "views": 3},
            {"name": "Made or Broke", "where": "YouTube · shorts", "views": 35},
            {"name": "Clipping", "where": "YouTube", "views": 793}, {"name": "Clipping", "where": "TikTok", "views": 713}]
    g = growth.collect(rows, dt.date(2026, 12, 14), {"daily": {"Made or Broke": {"2026-12-12": 2}}, "notes": []})
    ends = {se["name"]: se["values"][-1] for se in g["series"]}
    assert ends == {"Made or Broke": 38, "Clips YouTube": 793, "TikTok": 713}
    assert len(g["dates"]) == growth.MIN_DAYS and g["last7"] == 38 + 793 + 713


def test_dashboard_checklist_ticks_itself_and_week_goals_count_online():
    import datetime as dt
    import json
    from ops.dashboard import agenda, build
    store = Path(os.environ["AI_KANTOOR_DATA"]) / "agenda.json"
    store.write_text(json.dumps({"items": [{"when": "", "what": "Testpunt dat vanzelf klaar is", "who": "Jim",
                                            "auto": "campagne"}], "done": []}))
    assert any(i["what"] == "Testpunt dat vanzelf klaar is" for i in agenda.load())
    items = agenda.load(include_done=True, auto={"campagne": True})
    assert not any(i["what"] == "Testpunt dat vanzelf klaar is" for i in agenda.load())   # afgevinkt en bewaard
    assert any(i["what"] == "Testpunt dat vanzelf klaar is" for i in agenda.recent(items=items))
    store.unlink()

    now = dt.datetime(2026, 12, 16, 18, tzinfo=dt.timezone.utc)   # woensdag
    week = build.week_start_utc(now)
    vl = [{"id": "a", "status": "published", "publish_at": "2026-12-14T15:00:00Z"},    # deze week online
          {"id": "b", "status": "video_approved", "publish_at": "2026-12-18T15:00:00Z"},  # voorraad
          {"id": "c", "status": "published", "publish_at": "2026-12-11T15:00:00Z"}]       # vorige week
    vl = [{**v, "title": v["id"]} for v in vl]
    assert week == "2026-12-13 23:00:00"
    online = [v for v in vl if week <= build.norm_db(v["publish_at"]) <= build.norm_db(now.isoformat())]
    assert [v["id"] for v in online] == ["a"]
    assert build.pipeline(vl, now)["stock"] == 1


def test_budget_month_runs_from_the_21st_and_buffer_lifts_stop_to_max_100():
    import datetime as dt
    utc = dt.timezone.utc
    p = config.budget_period(dt.datetime(2026, 12, 16, 12, tzinfo=utc))
    assert (p["first"], p["last"]) == (dt.date(2026, 11, 21), dt.date(2026, 12, 20))
    assert p["start"] == "2026-11-20 23:00:00"                      # 21 nov 00:00 Nederlandse tijd
    p = config.budget_period(dt.datetime(2026, 12, 21, 9, tzinfo=utc))
    assert p["first"] == dt.date(2026, 12, 21) and p["last"] == dt.date(2027, 1, 20)
    assert config.budget_period(dt.datetime(2027, 1, 5, tzinfo=utc))["first"] == dt.date(2026, 12, 21)
    fixed = sum(config.FIXED_MONTHLY_EUR.values())
    rows = [{"at": "2026-12-01 10:00:00", "cost_eur_incl_vat": 10.0}]   # budgetmaand 21 nov - 20 dec
    now = dt.datetime(2027, 1, 25, tzinfo=utc)                        # twee maanden voorbij
    b = costs.buffer_eur(rows, now)
    assert len(b["months"]) == 2 and b["eur"] == round(2 * (90 - fixed) - 10, 2)
    assert costs.buffer_eur(rows, dt.datetime(2026, 12, 16, tzinfo=utc))["eur"] == 0   # lopende maand telt niet
    assert costs.hard_stop_eur(0) == 90 and costs.hard_stop_eur(4) == 94 and costs.hard_stop_eur(50) == 100
    assert costs.hard_stop_eur(-20) == 90



def test_emberfall_outliers_pick_lessons_and_weekly_once():
    import datetime as dt
    from unittest import mock
    from ops.workflows import outliers
    vids = [{"id": "a", "title": "Dragon egg cracks", "channel": "A", "channel_id": "ca", "views": 900_000, "subs": 20_000,
             "channel_started": dt.date.today().isoformat(), "published": "", "query": "", "description": ""},
            {"id": "b", "title": "Big channel", "channel": "B", "channel_id": "cb", "views": 900_000, "subs": 2_000_000,
             "channel_started": "2015-01-01", "published": "", "query": "", "description": ""},
            {"id": "c", "title": "Tiny lucky", "channel": "C", "channel_id": "cc", "views": 60_000, "subs": 3,
             "channel_started": "2020-01-01", "published": "", "query": "", "description": ""}]
    top = outliers.pick([dict(v) for v in vids])
    assert [v["id"] for v in top] == ["c", "a"]  # big channel is no outlier; 3 subs counts as 1,000
    saved = _budget_room()
    try:
        with mock.patch.object(outliers, "search", return_value=[dict(v) for v in vids]), \
                mock.patch.object(outliers, "_token", return_value="x"):
            msg = outliers.run()
            assert "Outliers deze week" in msg and "🆕" in msg and "Mock lesson" in outliers.inspiration()
            from ops.integrations import telegram
            with mock.patch.object(telegram, "send") as send:
                sunday = dt.datetime(2030, 1, 6, 10, 30, tzinfo=outliers.NL)  # week waarin de tick nooit draait (anders faalt dit op zondag na 10:00)
                assert not outliers.weekly(sunday.replace(hour=9))
                assert outliers.weekly(sunday) and not outliers.weekly(sunday.replace(hour=11))
                assert send.call_count == 1
    finally:
        config.MONTHLY_HARD_STOP_EUR, config.MONTHLY_BUDGET_EUR = saved
    from ops.workflows.context import prompt
    assert "Mock lesson" in prompt("emberfall_script", inspiration=outliers.inspiration())


def test_emberfall_motion_proef_moves_every_shot_and_stays_under_its_cap():
    """/proef_beweging (Jim 19 Dec): every shot becomes video with the cheaper model, hard cuts, own cap."""
    from ops.experiments import emberfall_motion as motion
    from ops.experiments import emberfall_pilot as pilot
    from ops.media_engine.render import duration
    assert pilot._image_key("fal-ai/kling-video/v2.6/pro/image-to-video") == "start_image_url"
    assert pilot._image_key(config.EMBERFALL_FULL_I2V_MODEL) == "image_url"
    assert motion.clip_seconds(4.0) == 5 and motion.clip_seconds(5.5) == 5 and motion.clip_seconds(6.5) == 10
    est = motion.estimate(1)
    assert 2.0 < est < config.EMBERFALL_PROEF_CAP_EUR  # 10 shots x 5 s x $0.042, incl. VAT
    saved = _budget_room()
    try:
        final, paid = motion.run(1)
    finally:
        config.MONTHLY_HARD_STOP_EUR, config.MONTHLY_BUDGET_EUR = saved
    moves = sorted((pilot.OUT / "motion").glob("move_*.mp4"))
    assert final.exists() and len(moves) == len(pilot.shots(1)) and paid == 0.0  # mock mode: nothing paid
    assert abs(duration(final) - sum(t[1] for t in pilot.plan([duration(v) for v in
                                                              sorted(pilot.OUT.glob("line_*.mp3"))]))) < 0.5
    saved_cap = config.EMBERFALL_PROEF_CAP_EUR
    config.EMBERFALL_PROEF_CAP_EUR = 0.5
    try:
        for m in moves:
            m.unlink()
        motion.run(1)
        assert False, "should stop at the proef cap"
    except costs.BudgetStop:
        pass
    finally:
        config.EMBERFALL_PROEF_CAP_EUR = saved_cap


def test_dashboard_has_3d_office_tab():
    import tempfile
    from ops.dashboard import build
    out = build.render({"x": 1}, Path(tempfile.mkdtemp()) / "index.html").read_text(encoding="utf-8")
    assert 'id="k3d"' in out and "window.AIK = D;" in out and "<!--__OFFICE3D__-->" not in out
    assert out.count('{"x": 1}') == 1  # gegevens maar één keer in de pagina


def test_morning_message_numbers_sunday_reminder_and_key():
    """09:00 message (Jim 27 Dec): numbers since yesterday, planning, Sunday reminder; the key never stays in chat."""
    import datetime as dt
    from ops.integrations import buffer, telegram
    from ops.workflows import morning

    def post(pid, service, text, at, views=None, status="sent"):
        return {"id": pid, "channelService": service, "text": text, "dueAt": at, "status": status,
                "sentAt": at if status == "sent" else None, "metrics": {} if views is None else {"views": views, "reactions": 2},
                "metricsUpdatedAt": "2026-12-27T20:38:55.791Z",
                "externalLink": "https://www.youtube.com/shorts/vdKQXXGdYpE" if service == "youtube" else None}
    hide = "In this world, a giant screen in the sky gives everyone a new rule every morning. "
    data = {"sent": [post("y1", "youtube", hide + "\n#shorts", "2026-12-27T19:06:06.000Z", 510),
                     post("t1", "tiktok", hide + "#story", "2026-12-27T19:32:41.000Z", 105),
                     post("i1", "instagram", hide + "#story", "2026-12-27T19:38:06.000Z"),
                     post("old", "instagram", "Clip Drop Daily", "2026-12-14T18:14:51.000Z", 9999)],
            "scheduled": [post(f"s{d}{c}", c, f"Video van {d} #x", f"{d}T20:00:00.000Z", status="scheduled")
                          for d in ("2026-12-28", "2026-12-30") for c in ("youtube", "tiktok")],
            "error": []}
    saved = buffer.posts, config.BUFFER_KEY_FILE, telegram.send, telegram.delete
    live = morning.live_views
    config.BUFFER_KEY_FILE = config.DATA / "test_buffer_key"
    try:
        monday = dt.datetime(2026, 12, 28, 9, tzinfo=morning.NL)
        assert "/koppelbuffer" in morning.text(monday)  # not linked yet: says how
        buffer.posts = lambda status: data[status]
        said, deleted = [], []
        telegram.send = lambda text, *a, **k: said.append(text)
        telegram.delete = deleted.append
        me = {"id": config.TELEGRAM_OWNER_CHAT_ID}
        bot.handle({"message": {"message_id": 7, "from": me, "text": "/koppelbuffer sleutel123"}})
        assert deleted == [7] and buffer.key() == "sleutel123" and len(said) == 2 and "sleutel123" not in str(said)
        first = morning.text(monday, save=True)
        assert "615 weergaven\n" in first and "9.999" not in first and "Instagram: nog geen cijfers" in first
        assert "vandaag 21:00, Video van 2026-12-28" in first and "maakdag" not in first
        assert "TikTok: 105, 2 likes · stand gisteren 21:38" in first  # Buffer's numbers say how old they are
        morning.live_views = lambda ids: {i: {"views": 1510, "likes": 30} for i in ids}  # YouTube itself: right now
        second = morning.text(monday + dt.timedelta(days=1), save=True)
        assert "YouTube: 1.510 (+1.000), 30 likes · live 09:00" in second and "1.615 weergaven (+1.000)" in second and "sinds gisterochtend" in second
        assert morning.text(monday + dt.timedelta(days=1), save=True) == second  # a second run changes nothing
        yt = {**data["sent"][0], "metrics": {}, "sentAt": None}
        data["error"] = [{**yt, "id": "e1", "dueAt": "2026-12-28T20:00:00.000Z"},
                         {**yt, "id": "e2", "dueAt": "2026-12-28T20:00:00.000Z", "text": "Other video"}]
        problems = morning.text(monday + dt.timedelta(days=1))
        assert problems.count("Niet geplaatst") == 1 and "Other video" in problems  # placed by hand = solved
        data["error"] = []
        data["sent"][1].update(externalLink="https://www.tiktok.com/@strangeroria/video/77240?utm=1")
        tiktok, morning.live_tiktok = morning.live_tiktok, lambda: {"77240": {"views": 240, "likes": 12}}
        assert "TikTok: 240 (+135), 12 likes · live 09:00" in morning.text(monday + dt.timedelta(days=1))
        morning.live_tiktok = tiktok
        edited, edit = [], telegram.edit
        telegram.edit = lambda mid, *a, **k: edited.append(mid)
        bot.handle({"callback_query": {"id": "1", "from": me, "data": "cf:refresh:0", "message": {"message_id": 8}}})
        telegram.edit = edit
        assert edited == [8]
        sunday = morning.text(dt.datetime(2026, 12, 27, 9, tzinfo=morning.NL))
        assert "maakdag" in sunday and "2 van de 4 klaar, dus nog 2 te maken" in sunday

        def broken(status):
            raise buffer.BufferError("sleutel werkt niet")
        buffer.posts = broken
        assert "sleutel werkt niet" in morning.text(monday)  # still a message, no crash
        assert morning.link("nieuw").startswith("⚠️") and buffer.key() == "sleutel123"  # a bad key keeps the old one
    finally:
        buffer.posts, config.BUFFER_KEY_FILE, telegram.send, telegram.delete = saved
        morning.live_views = live


def test_live_tiktok_link_and_views():
    """/livetiktok (Jim 28 Dec): read-only link; asks for no posting right, refreshes the token, reads all pages."""
    import json
    from urllib.parse import parse_qs, urlparse
    from ops.integrations import tiktok_stats
    saved = config.TIKTOK_APP_FILE, config.TIKTOK_STATS_TOKEN_FILE, config.PUBLIC_MEDIA_URL, tiktok_stats.requests
    config.TIKTOK_APP_FILE = str(config.DATA / "test_tt_app.json")
    Path(config.TIKTOK_APP_FILE).write_text('{"client_key": "k", "client_secret": "s"}')
    config.TIKTOK_STATS_TOKEN_FILE, config.PUBLIC_MEDIA_URL = config.DATA / "test_tt_token.json", "https://x.test"
    grants = []

    class Answer:
        status_code = 200

        def __init__(self, body):
            self.json = lambda: body

    class Fake:
        @staticmethod
        def post(url, data=None, **k):
            grants.append(data["grant_type"])
            return Answer({"access_token": "a", "refresh_token": "r", "expires_in": 0, "scope": "user.info.basic,video.list"})

        @staticmethod
        def request(method, url, json=None, **k):
            if "user/info" in url:
                return Answer({"data": {"user": {"display_name": "strangeroria"}}, "error": {"code": "ok"}})
            n = 2 if "cursor" in json else 1
            return Answer({"data": {"videos": [{"id": n, "view_count": n * 10, "like_count": n}], "has_more": n == 1,
                                    "cursor": 5}, "error": {"code": "ok"}})
    try:
        tiktok_stats.requests = Fake
        q = parse_qs(urlparse(tiktok_stats.auth_url()).query)
        assert "upload" not in q["scope"][0] and "publish" not in q["scope"][0]
        back = "https://x.test/tiktok-callback?code=c&state="
        assert "lukte niet" in bot.live_tiktok_finish(back + "wrong") and not tiktok_stats.linked()
        assert "strangeroria" in bot.live_tiktok_finish(back + q["state"][0]) and not tiktok_stats.waiting()
        assert tiktok_stats.videos() == {"1": {"views": 10, "likes": 1}, "2": {"views": 20, "likes": 2}}
        assert grants == ["authorization_code", "refresh_token"]
    finally:
        config.TIKTOK_APP_FILE, config.TIKTOK_STATS_TOKEN_FILE, config.PUBLIC_MEDIA_URL, tiktok_stats.requests = saved


def test_posted_message_once_per_video_with_links_and_failures():
    """Jim 27 Dec: a message when a video is online; one per video, never twice, few Buffer requests."""
    import datetime as dt
    from ops.integrations import buffer, telegram
    from ops.workflows import posted
    saved = buffer.posts, config.BUFFER_KEY_FILE, telegram.send
    config.BUFFER_KEY_FILE = config.DATA / "test_buffer_key2"
    buffer.save_key("x")
    due = "2026-12-28T20:00:00.000Z"
    data = [{"id": s, "channelService": s, "text": "Max is hiding #" + s, "status": "scheduled", "dueAt": due,
             "sentAt": None, "externalLink": None, "error": None, "metrics": {}} for s in ("instagram", "tiktok", "youtube")]
    data.append({**data[0], "id": "old", "status": "sent", "dueAt": "2026-12-27T19:38:06.000Z"})
    said, asked = [], []
    buffer.posts = lambda *a, **k: asked.append(1) or data
    telegram.send = lambda text, **k: said.append(text)
    start = dt.datetime(2026, 12, 28, 18, 2, tzinfo=dt.timezone.utc)
    at = lambda minutes: posted.check(start + dt.timedelta(minutes=minutes))  # planned time = minute 118
    try:
        for m in range(0, 118, 5):
            at(m)
        assert not said and len(asked) <= 3  # quiet, and hardly any requests, before the planned time
        data[2].update(status="sent", sentAt="2026-12-28T20:00:09.000Z", externalLink="https://www.youtube.com/shorts/abc")
        data[1].update(status="sending")
        assert at(120) == 0  # TikTok is still busy: wait for one complete message
        data[1].update(status="sent", sentAt="2026-12-28T20:01:00.000Z")
        data[0].update(status="error", error={"message": "Token <expired>"})
        assert at(125) == 1 and at(130) == 0 and at(300) == 0
        assert said[0].startswith("❗") and "shorts/abc" in said[0] and "TikTok: geplaatst" in said[0]
        assert "Token &lt;expired&gt;" in said[0]
        for p, s in zip(data, ("sending", "sent", "sent")):  # second video: Instagram stays busy, then works
            p.update(id=p["id"] + "2", text="Sixty seconds", status=s, dueAt="2026-12-30T20:00:00.000Z", sentAt=None)
        day3 = 2 * 1440 + 118
        assert at(day3 + 5) == 0 and at(day3 + 35) == 1 and "nog bezig" in said[1] and at(day3 + 40) == 0
        data[0].update(status="sent")
        assert at(day3 + 45) == 1 and said[2].startswith("✅") and "YouTube" not in said[2]
    finally:
        buffer.posts, config.BUFFER_KEY_FILE, telegram.send = saved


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


def test_clip_source_from_time():
    from ops.workflows import clipping
    assert clipping.parse_from("x vanaf 2:46:29 1")[1] == 2 * 3600 + 46 * 60 + 29
    msg = clipping.add_campaign(" https://contentrewards.com/c/campaigns/abc https://www.youtube.com/watch?v=s "
                                "vanaf 2:46:29 1 Speed Expedia")
    assert "vanaf 2:46:29" in msg and "$1.00" in msg
    src = clipping._q("SELECT * FROM clip_sources ORDER BY id DESC LIMIT 1")[0]
    camp = clipping._q("SELECT * FROM clip_campaigns ORDER BY id DESC LIMIT 1")[0]
    assert src["from_s"] == 9989 and camp["cpm_usd"] == 1.0 and camp["name"] == "Speed Expedia"
    assert "vanaf 0:10:00" in clipping.add_source(f" {camp['id']} https://youtu.be/y from 10:00")
    clipping.stop_campaign(str(camp["id"]))


def test_youtube_cookies_requeue():
    from ops.workflows import clipping
    import pathlib
    config.YOUTUBE_COOKIES_FILE = str(pathlib.Path(config.DATA) / "secrets" / "yt.txt")
    assert "geen cookies.txt" in clipping.save_youtube_cookies(b"hello")
    clipping.add_campaign(" https://contentrewards.com/c/x https://youtu.be/a 1 Cookie test")
    sid = clipping._q("SELECT MAX(id) FROM clip_sources")[0][0]
    clipping._x("UPDATE clip_sources SET status = 'failed', error = 'YouTube blokkeert downloads vanaf de server.' WHERE id = ?", (sid,))
    msg = clipping.save_youtube_cookies(b"# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tx\n")
    assert msg.startswith("🍪") and "1 geblokkeerde" in msg
    assert clipping._q("SELECT status FROM clip_sources WHERE id = ?", (sid,))[0][0] == "queued"
    assert oct(pathlib.Path(config.YOUTUBE_COOKIES_FILE).stat().st_mode)[-3:] == "600"
    clipping._x("UPDATE clip_sources SET status = 'done' WHERE id = ?", (sid,))


def test_clip_moments_not_the_same():
    from ops.workflows import clipping
    words = [{"w": "x", "start": float(i), "end": i + 0.5} for i in range(900)]
    raw = [{"start": 100, "end": 130, "hook": "Speed gives a fan a trip to Japan", "title": "a"},
           {"start": 140, "end": 170, "hook": "totally different moment", "title": "b"},   # 10 s later: too close
           {"start": 400, "end": 430, "hook": "Speed gives fan trip to Japan!", "title": "c"},  # same story
           {"start": 600, "end": 630, "hook": "Speed races a jet ski", "title": "d"}]
    assert [m["title"] for m in clipping.clean_moments(raw, words)] == ["a", "d"]
    clipping.add_campaign(" https://contentrewards.com/dup https://example.com/d.mp4 1 Dup")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    clipping._x("INSERT INTO clip_sources(campaign_id, url) VALUES (?, 'x')", (cid,))
    sid = clipping._q("SELECT MAX(id) FROM clip_sources")[0][0]
    for st, s0, hook in (("posted", 100, "Speed jet ski race"), ("planned", 150, "other"), ("planned", 900, "new thing")):
        clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, hook, title, status) "
                    "VALUES (?,?,?,?,?,?,?)", (sid, cid, s0, s0 + 30, hook, hook, st))
    rows = clipping._q("SELECT * FROM clip_items WHERE source_id = ? AND status = 'planned' ORDER BY start_s", (sid,))
    assert clipping.is_duplicate(rows[0]) and not clipping.is_duplicate(rows[1])
    clipping.stop_campaign(str(cid))


def test_trim_cuts_only_the_unsupported_sentence():
    script = {"scenes": [{"n": 1, "narration": "Yahoo said no. The first was Microsoft’s value at announcement. Then it fell."},
                         {"n": 2, "narration": "Eight years later Verizon bought it for 4.5 billion dollars."}]}
    fact = {"verdict": "fail", "missing": [{"scene": 1, "quote": "The first was Microsoft's value at announcement"}], "policy": "ok"}
    assert deliberation.can_trim(fact, {"verdict": "revise"})
    out, removed = deliberation.trim(script, fact["missing"])
    assert out["scenes"][0]["narration"] == "Yahoo said no. Then it fell."
    assert len(removed) == 1 and script["scenes"][0]["narration"].count(".") == 3  # original untouched
    assert deliberation.trim(script, [{"scene": 1, "quote": "something never said"}]) is None
    assert not deliberation.can_trim({**fact, "policy": "sounds like financial advice"}, {})
    assert not deliberation.can_trim(fact, {"verdict": "escalate"})
    assert not deliberation.can_trim({"missing": [{"quote": "x"}] * 4, "policy": "ok"}, {})


def test_stopped_campaign_clips_leave_room_today():
    from ops.workflows import clipping
    clipping.add_campaign(" https://contentrewards.com/stop https://example.com/s.mp4 1 Stopped")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    clipping._x("INSERT INTO clip_sources(campaign_id, url) VALUES (?, 'x')", (cid,))
    sid = clipping._q("SELECT MAX(id) FROM clip_sources")[0][0]
    before = clipping.offered_today()
    clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, status, rendered_at) "
                "VALUES (?,?,0,20,'posted',datetime('now'))", (sid, cid))
    assert clipping.offered_today() == before + 1
    clipping.stop_campaign(str(cid))
    assert clipping.offered_today() == before


def test_rejected_clip_gets_a_stand_in_but_not_endless():
    from ops.workflows import clipping, config
    clipping.add_campaign(" https://contentrewards.com/rej https://example.com/r.mp4 1 Rejects")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    clipping._x("INSERT INTO clip_sources(campaign_id, url) VALUES (?, 'x')", (cid,))
    sid = clipping._q("SELECT MAX(id) FROM clip_sources")[0][0]
    before = clipping.offered_today()
    for _ in range(config.CLIP_MAX_REPLACEMENTS):
        clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, status, rendered_at) "
                    "VALUES (?,?,0,20,'skipped',datetime('now'))", (sid, cid))
    assert clipping.offered_today() == before  # each ❌ leaves room for a stand-in
    clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, status, rendered_at) "
                "VALUES (?,?,0,20,'skipped',datetime('now'))", (sid, cid))
    assert clipping.offered_today() == before + 1  # the 4th ❌ of the day counts again
    clipping.stop_campaign(str(cid))


def test_instagram_block_means_post_it_yourself():
    from ops.workflows import clipping
    clipping.add_campaign(" https://contentrewards.com/sh https://example.com/h.mp4 1 Stream House LA")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    clipping._x("INSERT INTO clip_sources(campaign_id, url) VALUES (?, 'x')", (cid,))
    sid = clipping._q("SELECT MAX(id) FROM clip_sources")[0][0]
    clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, status, title, hook, youtube_id, "
                "path, posted_at, rendered_at) VALUES (?,?,0,20,'posted','A title','A hook','abc','x.mp4',datetime('now'),"
                "datetime('now'))",
                (sid, cid))
    item = clipping._q("SELECT MAX(id) FROM clip_items")[0][0]
    assert clipping._ig_block_error("API access blocked.")
    clipping._save_state(ig_blocked=clipping._now(), ig_probe=clipping._now())
    try:
        clipping.post_social(item)
        assert clipping.card(item)["ig"]["s"] == "self"
        text = clipping.card_text(item)
        assert "zelf plaatsen" in text and "cwenetwork.com" in text and "⬜" in text
        assert clipping.story_link("Some campaign", "Story: post a story with https://x.example/go") == "https://x.example/go"
        assert clipping.story_link("Other", "#tag") == ""
        clipping._x("UPDATE clip_items SET posted_at = datetime('now', '-2 hours') WHERE id = ?", (item,))
        clipping.recover_missing()  # blocked + probed just now: leaves Instagram alone, no crash
        assert clipping.card(item)["ig"]["s"] == "self"
    finally:
        clipping._save_state(ig_blocked="")


def test_dashboard_clip_money_respects_payout_threshold_and_api_breakdown():
    import datetime as dt
    from ops.dashboard import build
    now = dt.datetime(2026, 12, 16, 10, tzinfo=dt.timezone.utc)
    db = {"clip_campaigns": [{"id": 1, "name": "Speed", "cpm_usd": 1.0, "active": 0},
                             {"id": 2, "name": "Stream", "cpm_usd": 0.5, "active": 1}],
          "clip_items": [{"id": 1, "campaign_id": 1, "status": "submitted", "hook": "a", "title": "a", "views": 793,
                          "tt_views": 713, "youtube_id": "y", "tt_publish_id": "t", "ig_url": "i",
                          "posted_at": "2026-12-14 10:00:00", "rendered_at": "2026-12-14 09:00:00"},
                         {"id": 2, "campaign_id": 2, "status": "posted", "hook": "b", "title": "b", "views": 12000,
                          "tt_views": 0, "youtube_id": "y2", "posted_at": "2026-12-15 10:00:00",
                          "rendered_at": "2026-12-16 08:00:00"},
                         {"id": 3, "campaign_id": 1, "status": "skipped", "rendered_at": "2026-12-16 08:00:00"}],
          "clip_sources": [{"id": 1, "campaign_id": 1, "status": "failed"}, {"id": 2, "campaign_id": 1, "status": "done"}],
          "costs": []}
    k = build.clip_summary(db, now)
    assert k["submissions"] == 3 and k["submitted"] == 1          # Content Rewards telt per platform
    assert k["paying"] == 1 and k["best"] == 12000                # alleen de clip boven 10.000 views betaalt
    assert k["expected_eur"] == round(12 * 0.5 * 0.9 * 0.86, 2)
    assert k["today"] == 1                                         # gestopte campagne telt niet mee
    assert all(c["failed"] == 0 for c in k["campaigns"])          # oude mislukte bron, later wel gelukt / gestopt
    costs = [{"service": "anthropic", "units": "researcher-sources m", "cost_eur_incl_vat": 1.0, "video_id": "v",
              "at": "2026-12-15 10:00:00"},
             {"service": "clipping", "units": "clip-scout m", "cost_eur_incl_vat": 0.4, "video_id": None,
              "at": "2026-12-15 11:00:00"},
             {"service": "fal", "units": "1 image", "cost_eur_incl_vat": 0.5, "video_id": "v", "at": "2026-12-15 11:00:00"},
             {"service": "anthropic", "units": "scriptwriter m", "cost_eur_incl_vat": 9.0, "video_id": "v",
              "at": "2026-11-01 10:00:00"}]
    a = build.api_breakdown(costs, [{"id": "v", "status": "escalated"}], now)
    assert a["total"] == 1.4 and a["wasted"] == 1.0 and a["rows"][0]["name"] == "Bronnen zoeken (web)"


def test_out_of_clip_material_is_told_once_a_day(monkeypatch):
    from ops.workflows import clipping
    sent = []
    monkeypatch.setattr(clipping.telegram, "send", lambda text, *a, **k: sent.append(text))
    clipping.add_campaign(" https://contentrewards.com/e https://example.com/e.mp4 1 Empty")
    clipping._x("UPDATE clip_sources SET status = 'done'")
    clipping._x("UPDATE clip_items SET status = 'skipped' WHERE status = 'planned'")
    clipping._save_state(empty_told="")
    clipping.offer_clips()
    clipping.offer_clips()
    assert len(sent) == 1 and "/bron" in sent[0]


def test_looks_alternate_then_prefer_the_winner():
    import json
    from ops.workflows import clipping
    clipping.add_campaign(" https://contentrewards.com/lk https://example.com/l.mp4 1 Looks")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    clipping._x("INSERT INTO clip_sources(campaign_id, url) VALUES (?, 'x')", (cid,))
    sid = clipping._q("SELECT MAX(id) FROM clip_sources")[0][0]
    first = clipping.choose_look(rand=lambda: 0.9)
    assert set(first) == {"cap", "hook", "layout"} and first["cap"] in clipping.LOOKS["cap"]
    for i in range(12):  # 6 clips per caption look; 'phrase' gets far more views
        look = {"cap": "phrase" if i % 2 else "word", "hook": "box" if i % 2 else "big"}
        clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, status, youtube_id, views, tt_views, "
                    "posted_at, rendered_at, extras) VALUES (?,?,0,?,'posted','y',?,0,datetime('now','-3 days'),"
                    "datetime('now','-3 days'),?)", (sid, cid, 20 if i % 2 else 40, 900 if i % 2 else 50,
                                                      json.dumps({"look": look})))
    assert clipping.choose_look(rand=lambda: 0.9)["cap"] == "phrase"   # 7 in 10: the winner
    assert clipping.look_stats()["len"]["kort"][0] >= 6
    lines = clipping.look_lines()
    assert any("3 witte woorden" in ln and "beste: 3 witte woorden" in ln for ln in lines)
    clipping.stop_campaign(str(cid))


def test_clip_look_captions_and_big_hook(tmp_path):
    from ops.media_engine import clip
    words = [{"w": w, "start": i * 0.4, "end": i * 0.4 + 0.35} for i, w in enumerate("he really did that no way".split())]
    ass = clip.captions(words, 0, 3, tmp_path / "a.ass", style="phrase").read_text()
    assert ",Phr," in ass and "HE REALLY DID" in ass and ",Cap," not in ass
    png = clip.big_text_image("He really did that 😭", tmp_path / "h.png")
    assert png.exists()


def test_follow_takes_newest_stream_when_clips_run_out(monkeypatch):
    from ops.integrations import clipsource
    from ops.workflows import clipping
    sent = []
    monkeypatch.setattr(clipping.telegram, "send", lambda text, *a, **k: sent.append(text))
    assert clipsource.channel_listing("twitch.tv/lacy") == "https://twitch.tv/lacy/videos?filter=archives&sort=time"
    clipping.add_campaign(" https://contentrewards.com/f https://example.com/f.mp4 1 Follow")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    assert "volgt nu" in clipping.set_follow(f" {cid} twitch.tv/lacy")
    monkeypatch.setattr(clipsource, "latest_finished", lambda url: ("https://www.twitch.tv/videos/999", 5 * 3600))
    clipping._save_state(follow_checked="")
    assert clipping.follow_new_source()
    row = clipping._q("SELECT url, from_s, status FROM clip_sources WHERE campaign_id = ? ORDER BY id DESC", (cid,))[0]
    assert row["url"].endswith("/999") and row["from_s"] == clipping.FOLLOW_FROM_S
    clipping._save_state(follow_checked="")
    assert not clipping.follow_new_source()  # same stream again: nothing new
    assert not clipping.follow_new_source()  # and not more than once an hour
    assert "uit" in clipping.set_follow(f" {cid} uit") or "niet meer" in clipping.set_follow(f" {cid} uit")
    clipping.stop_campaign(str(cid))


def test_waiting_clip_of_stopped_campaign_does_not_block():
    from ops.workflows import clipping
    clipping.add_campaign(" https://contentrewards.com/old https://example.com/o.mp4 1 Old")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    clipping._x("INSERT INTO clip_sources(campaign_id, url) VALUES (?, 'x')", (cid,))
    sid = clipping._q("SELECT MAX(id) FROM clip_sources")[0][0]
    before = clipping.awaiting()
    clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, status) VALUES (?,?,0,20,'awaiting_jim')",
                (sid, cid))
    assert clipping.awaiting() == before + 1
    clipping.stop_campaign(str(cid))
    assert clipping.awaiting() == before


def test_tiktok_caption_always_has_brand_tag():
    from ops.workflows import clipping
    clipping.add_campaign(" https://contentrewards.com/b https://example.com/b.mp4 1 Brand")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    clipping.set_rules(f" {cid} #Lacy #streamer #twitch")
    clipping._x("INSERT INTO clip_sources(campaign_id, url) VALUES (?, 'x')", (cid,))
    sid = clipping._q("SELECT MAX(id) FROM clip_sources")[0][0]
    clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, status, title, tags) "
                "VALUES (?,?,0,20,'posted','Lacy loses it','a b c d e f g h i j')", (sid, cid))
    item = clipping._q("SELECT MAX(id) FROM clip_items")[0][0]
    cap = clipping.social_caption(item, "tiktok")
    assert "#ClipAndChill" in cap and cap.count("#ClipAndChill") == 1 and "#Lacy" in cap
    assert "#ClipAndChill" not in clipping.social_caption(item, "instagram")
    clipping.stop_campaign(str(cid))


def test_short_clips_get_punch_zoom_and_own_reaction():
    from ops.workflows import clipping
    assert config.CLIP_MIN_S == 10 and config.CLIP_MAX_S == 20
    words = [{"w": "w", "start": i * 0.5, "end": i * 0.5 + 0.4} for i in range(120)]
    out = clipping.clean_moments([
        {"start": 2, "end": 16, "hook": "he SAID that 😭", "title": "t", "punch": 9.5,
         "reaction": "he did NOT see that coming 💀 at all no way really"},
        {"start": 300 / 10 + 120, "end": 175, "hook": "other", "title": "u", "punch": 999}], words)
    assert out[0]["punch"] == 9.5 and out[0]["reaction"].split()[:3] == ["he", "did", "NOT"]
    assert len(out[0]["reaction"].split()) <= 8 and all(m["end"] - m["start"] <= 20.3 for m in out)
    assert all(m["punch"] is None for m in out[1:])  # a punch outside the clip is dropped


def test_herknip_recuts_waiting_clips_without_a_new_pick(monkeypatch):
    import json
    from ops.workflows import clipping
    monkeypatch.setattr(clipping.telegram, "send", lambda *a, **k: None)
    monkeypatch.setattr(clipping.telegram, "edit", lambda *a, **k: True)
    rendered = []
    def fake_render(item):
        rendered.append(dict(item))
        clipping._x("UPDATE clip_items SET status = 'awaiting_jim', rendered_at = datetime('now') WHERE id = ?", (item["id"],))
        clipping.card_set(item["id"], msg=7)
    monkeypatch.setattr(clipping, "render_and_send", fake_render)
    monkeypatch.setattr(clipping.llm, "ask_json", lambda *a, **k: [{"id": -1}])
    clipping.add_campaign(" https://contentrewards.com/h https://example.com/h.mp4 1 Herknip")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    sid = clipping._x("INSERT INTO clip_sources(campaign_id, url, status) VALUES (?, 'x', 'picked')", (cid,))
    folder = config.DATA / clipping.FOLDER / f"source_{sid}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "source.mp4").write_bytes(b"x")
    (folder / "words.json").write_text(json.dumps([{"w": "w", "start": i * 0.5, "end": i * 0.5 + 0.4} for i in range(200)]))
    old = clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, hook, title, status, rendered_at, "
                      "extras) VALUES (?,?,10,50,'h','t','awaiting_jim',datetime('now'),'{}')", (sid, cid))
    monkeypatch.setattr(clipping.llm, "ask_json", lambda *a, **k: [{"id": old, "punch": 45.0, "reaction": "no WAY 💀"}])
    today = clipping.offered_today()
    assert "1 clip" in clipping.restyle()
    new = rendered[0]
    ex = json.loads(new["extras"])
    assert new["end_s"] == 50 and 30 <= new["start_s"] < 40 and ex["punch"] == 45.0 and ex["reaction"] == "no WAY 💀"
    assert clipping._q("SELECT status FROM clip_items WHERE id = ?", (old,))[0][0] == "replaced"
    assert "Vervangen" in clipping.card_text(old) and clipping.card_buttons(old) == []
    assert clipping.offered_today() == today - 1  # neither the replaced one nor its /herknip version is a new clip
    assert "geen clips" in clipping.restyle()  # nothing old-style left
    clipping.stop_campaign(str(cid))


def test_herknip_keeps_the_old_clip_when_the_new_one_fails(monkeypatch):
    import json
    from ops.workflows import clipping
    sent = []
    monkeypatch.setattr(clipping.telegram, "send", lambda text, *a, **k: sent.append(text))
    monkeypatch.setattr(clipping.telegram, "edit", lambda *a, **k: True)
    monkeypatch.setattr(clipping, "render_and_send", lambda item: clipping._x(
        "UPDATE clip_items SET status = 'failed' WHERE id = ?", (item["id"],)))
    monkeypatch.setattr(clipping.llm, "ask_json", lambda *a, **k: [])
    clipping.add_campaign(" https://contentrewards.com/k https://example.com/k.mp4 1 Keep")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    sid = clipping._x("INSERT INTO clip_sources(campaign_id, url, status) VALUES (?, 'x', 'picked')", (cid,))
    folder = config.DATA / clipping.FOLDER / f"source_{sid}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "source.mp4").write_bytes(b"x")
    (folder / "words.json").write_text(json.dumps([{"w": "w", "start": i * 0.5, "end": i * 0.5 + 0.4} for i in range(100)]))
    old = clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, hook, title, status, extras) "
                      "VALUES (?,?,0,15,'h','t','awaiting_jim','{}')", (sid, cid))
    assert f"Clip {old} lukte niet" in clipping.restyle()
    assert clipping._q("SELECT status FROM clip_items WHERE id = ?", (old,))[0][0] == "awaiting_jim"
    # a clip lost by the old /herknip (replaced, new one failed) comes back
    lost = clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, status) VALUES (?,?,0,15,'replaced')",
                       (sid, cid))
    gone = clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, status) VALUES (?,?,0,15,'failed')",
                       (sid, cid))
    clipping.card_set(lost, new=gone, msg=5)
    assert clipping.restore_lost_restyles() == 1 and any("weer klaar" in t for t in sent)
    assert clipping._q("SELECT status FROM clip_items WHERE id = ?", (lost,))[0][0] == "awaiting_jim"
    clipping.stop_campaign(str(cid))


def test_paste_text_always_on_card_without_tiktok_link(monkeypatch):
    from ops.workflows import clipping
    monkeypatch.setattr(clipping, "linked", lambda service: False)
    clipping.add_campaign(" https://contentrewards.com/p https://example.com/p.mp4 1 Paste")
    cid = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    sid = clipping._x("INSERT INTO clip_sources(campaign_id, url) VALUES (?, 'x')", (cid,))
    iid = clipping._x("INSERT INTO clip_items(source_id, campaign_id, start_s, end_s, hook, title, tags, status, "
                      "rendered_at) VALUES (?,?,0,15,'h','Lacy loses it','lacy','awaiting_jim',datetime('now'))", (sid, cid))
    assert "Plaktekst" in clipping.card_text(iid) and "#ClipAndChill" in clipping.card_text(iid)
    clipping._x("UPDATE clip_items SET status = 'posted', youtube_id = 'y' WHERE id = ?", (iid,))
    t = clipping.card_text(iid)
    assert "Plaktekst" in t and "zelf uploaden" in t and clipping._visible(t) <= 1024
    assert "Lacy loses it" in clipping.paste_text(str(iid)) and f"Clip {iid}" in clipping.paste_text("")
    clipping.stop_campaign(str(cid))




def test_split_screen_look_renders_clip_on_top_and_filler_below(tmp_path, monkeypatch):
    import subprocess
    from ops.media_engine import clip
    monkeypatch.setattr(clip, "FILLER_DIR", tmp_path / "filler")
    src = tmp_path / "s.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=8",
                    "-f", "lavfi", "-i", "sine=duration=8", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                    "-shortest", str(src)], check=True)
    words = [{"w": w, "start": 1 + i * 0.4, "end": 1.35 + i * 0.4} for i, w in enumerate("no way he did that".split())]
    assert clip.filler_input(5)[:2] == ["-f", "lavfi"]  # no gameplay yet: the free animation
    out = clip.render(src, 1, 6, words, "he did NOT 😭", tmp_path / "c.mp4", look={"layout": "split"}, punch=3,
                      reaction="chat lost it")
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "csv=p=0",
                            str(out)], capture_output=True, text=True).stdout
    assert "video,1080,1920" in probe and "audio" in probe
    ass = clip.captions(words, 1, 6, tmp_path / "a.ass", cap_bottom=clip.SPLIT_CAP_BOTTOM).read_text()
    assert f",{clip.SPLIT_CAP_BOTTOM},1" in ass
    (tmp_path / "filler").mkdir()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=4",
                    str(tmp_path / "filler" / "filler_01.mp4")], check=True)
    assert clip.filler_input(2)[-1].endswith("filler_01.mp4")
    clip.render(src, 1, 6, words, "", tmp_path / "d.mp4", look={"layout": "split"})  # short filler loops
    assert (tmp_path / "d.mp4").stat().st_size > 0


def test_campaign_with_only_a_kick_channel_follows_it(monkeypatch):
    from ops.integrations import clipsource
    from ops.workflows import clipping
    monkeypatch.setattr(clipping.telegram, "send", lambda *a, **k: None)
    assert clipping.is_channel("https://kick.com/cartier2real") and clipping.is_channel("https://www.youtube.com/@x")
    assert not clipping.is_channel("https://kick.com/cartier2real/videos/0a1b2c3d-1111-2222-3333-444455556666")
    assert not clipping.is_channel("https://www.twitch.tv/videos/123")
    assert clipsource.channel_listing("kick.com/cartier2real") == "https://kick.com/cartier2real/videos"
    msg = clipping.add_campaign(" https://contentrewards.com/c/campaigns/k https://kick.com/cartier2real 1 Cartier")
    a = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    assert "volgt https://kick.com/cartier2real" in msg
    assert not clipping._q("SELECT 1 FROM clip_sources WHERE campaign_id = ?", (a,))
    clipping.add_campaign(" https://kick.com/deenthegreat 1 Deen")
    b = clipping._q("SELECT MAX(id) FROM clip_campaigns")[0][0]
    seen = []
    monkeypatch.setattr(clipsource, "latest_finished", lambda url: seen.append(url) or (url + "/videos/1", 3 * 3600))
    for want in (a, b):  # both followed streamers take turns, the one without a stream first
        clipping._save_state(follow_checked="")
        assert clipping.follow_new_source()
    assert {r[0] for r in clipping._q("SELECT campaign_id FROM clip_sources WHERE campaign_id IN (?, ?)", (a, b))} == {a, b}
    clipping.stop_campaign(str(a))
    clipping.stop_campaign(str(b))


def test_vulbeeld_without_link_explains_and_wis_clears(tmp_path, monkeypatch):
    from ops.media_engine import clip
    from ops.workflows import clipping
    monkeypatch.setattr(clip, "FILLER_DIR", tmp_path)
    assert "gratis animatie" in clipping.add_filler("")
    (tmp_path / "filler_01.mp4").write_bytes(b"x")
    assert "1 vulbeeld" in clipping.add_filler("")
    assert "gewist" in clipping.add_filler("wis") and not clip.filler_files()


def test_sitescan_marks_an_old_site_and_skips_a_modern_one():
    import datetime as dt
    from ops.workflows import sitescan
    today = dt.date(2026, 12, 20)
    old = ("<html><head><title>Bouwbedrijf Oud</title></head><body><table></table><table></table><table></table>"
           "<table></table>Welkom! Bouwbedrijf Oud B.V. KvK 12345678 info@oud.nl &copy; 2015</body></html>")
    new = ('<html><head><meta name="viewport" content="width=device-width"></head><body><form></form>'
           "© 2026 Nieuw BV, info@nieuw.nl</body></html>")
    a = sitescan.analyse("http://oud.nl/", old, today)
    b = sitescan.analyse("https://nieuw.nl/", new, today)
    assert a["score"] >= 8 and "jaartal 2015" in a["signs"] and a["bv"] == "ja"
    assert a["email"] == "info@oud.nl" and a["kvk"] == "12345678"
    assert b["score"] == 0 and b["bv"] == "ja"


def test_sitescan_knows_one_man_businesses_and_ranks_bv_first():
    from ops.workflows import sitescan
    vof = sitescan.analyse("http://x.nl", "<body>Klusbedrijf Jansen V.O.F. © 2014</body>")
    assert vof["bv"] == "nee (eenmanszaak/vof)"
    rows = sitescan.rank([{"name": "a", "score": 6, "bv": "nee (eenmanszaak/vof)"},
                          {"name": "b", "score": 6, "bv": "ja"}, {"name": "c", "score": 9, "bv": "onbekend"}])
    assert [r["name"] for r in rows] == ["c", "b", "a"]


def test_sitescan_reads_overpass_and_drops_duplicates():
    from ops.workflows import sitescan
    data = {"elements": [{"tags": {"name": "A", "craft": "carpenter", "website": "www.a.nl"}},
                         {"tags": {"name": "A2", "craft": "builder", "website": "https://a.nl/"}},
                         {"tags": {"name": "B", "office": "construction_company", "contact:website": "https://b.nl"}},
                         {"tags": {"name": "C", "craft": "roofer"}}]}
    out = sitescan.companies_from_overpass(data)
    assert [c["name"] for c in out] == ["A", "B"] and out[0]["site"] == "http://www.a.nl"
    assert "construction_company" in sitescan.overpass_query()


def test_sitescan_summary_never_lists_one_man_businesses(tmp_path):
    from ops.workflows import sitescan
    rows = [{"name": "Vof", "score": 9, "bv": "nee (eenmanszaak/vof)", "signs": "x", "url": "http://v.nl"},
            {"name": "Bv", "score": 7, "bv": "ja", "signs": "jaartal 2016", "url": "http://b.nl", "email": "i@b.nl"}]
    text = sitescan.summary(rows, tmp_path / "s.csv")
    assert "Bv" in text and "Vof</b>" not in text and "niemand gemaild" in text


def test_satisfying_loops_fill_the_split_screen(tmp_path, monkeypatch):
    from ops.media_engine import clip, satisfying
    monkeypatch.setattr(clip, "FILLER_DIR", tmp_path / "none")
    monkeypatch.setattr(satisfying, "AUTO_DIR", tmp_path / "auto")
    for kind in satisfying.KINDS:
        satisfying.make(kind, satisfying.AUTO_DIR / f"{kind}.mp4", seconds=1)
    args = clip.filler_input(3)
    assert args[-1].endswith(("balls.mp4", "pendulum.mp4")) and "-stream_loop" in args


def test_oddworlds_style_test_mock():
    """/proef_werelden (Jim 27 Dec): 6 stills in mock mode, free, reused on a second run."""
    from ops.experiments import oddworlds_style
    oddworlds_style.main(["A", "B", "C"])
    assert len(list(oddworlds_style.OUT.glob("*.jpg"))) == 6
    assert oddworlds_style.spent() == 0.0
    oddworlds_style.main(["D", "E"])
    assert len(list(oddworlds_style.OUT.glob("*.jpg"))) == 10
    oddworlds_style.main(["R"])
    assert len(list(oddworlds_style.OUT.glob("*.jpg"))) == 12


def test_oddworlds_short_mock():
    """/proef_wereldshort (Jim 27 Dec): World 1 Part 1 in style R, hard cuts, one word per caption, free in mock."""
    from ops.experiments import oddworlds_short
    from ops.media_engine.render import duration
    final, paid = oddworlds_short.build()
    assert final.exists() and paid == 0.0
    assert len(list(oddworlds_short.OUT.glob("shot_*.jpg"))) == sum(len(p) for _, p in oddworlds_short.SCRIPT)
    assert duration(final) > 5
    cap = (oddworlds_short.OUT / "captions.ass").read_text()
    assert "PART 2?" in cap and ",Word,," in cap


def test_oddworlds_busy_marker():
    """The 3D office shows the studio as busy while a strange-worlds proef runs (Jim 27 Dec)."""
    from ops.dashboard import build as dash
    from ops.experiments import oddworlds_short
    oddworlds_short.running(True)
    assert dash.oddworlds_status()["task"].startswith("Maakt proefshort")
    oddworlds_short.running(False)
    assert dash.oddworlds_status() is None
