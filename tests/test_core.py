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
