"""One command for everything. Usage (from the repository folder, with the virtual environment active):

  python -m ops.run init      # create the database
  python -m ops.run tick      # do the next step(s); the server runs this every 30 minutes
  python -m ops.run bot       # start Jim's Telegram bot (runs all the time on the server)
  python -m ops.run report    # weekly report now (includes the training round)
  python -m ops.run train     # only the weekly training round (lesson book per employee)
  python -m ops.run topup     # credit top-up reminder now (the server sends it on the 21st)
  python -m ops.run status    # print status of all videos
  python -m ops.run retry     # put the newest failed video back where it stopped
  python -m ops.run clips     # clipping branch: next clips for Jim (the server runs this every 20 minutes)
  python -m ops.run sitescan  # outdated websites of building companies around Eindhoven (free; or give urls)
  python -m ops.run demo      # free test run with fake AI/voice/images: makes a real mp4 in data/

Order per video: topic_selected -> script_final -> assets_done -> rendered -> awaiting_gate3
-> (Jim's click) video_approved -> published (scheduled). Escalated or failed videos stop and Jim is told.
"""
import datetime as dt
import sys
import time
import traceback

from ops.integrations import telegram
from ops.workflows import config, costs, db, report, wf1_topics, wf2_script, wf3_assets, wf4_render, wf5_gate3

STEPS = {"topic_selected": wf2_script.run, "script_final": wf3_assets.run,
         "assets_done": wf4_render.run, "rendered": wf5_gate3.run}


def started_this_week() -> int:
    monday = dt.date.today() - dt.timedelta(days=dt.date.today().weekday())
    with db.connect() as con:
        return con.execute("SELECT COUNT(*) FROM videos WHERE date(created_at) >= ?", (monday.isoformat(),)).fetchone()[0]


def started_this_month() -> int:
    start = config.budget_period()["start"]  # budgetmaand: vanaf de 21e
    with db.connect() as con:
        return con.execute("SELECT COUNT(*) FROM videos WHERE created_at >= ?", (start,)).fetchone()[0]


def escalated_today() -> int:
    """Skipped scripts today. Each costs research + writing (~€1-2), so after MAX_SKIPS_PER_DAY we pause until tomorrow."""
    with db.connect() as con:
        return con.execute("SELECT COUNT(*) FROM videos WHERE status = 'escalated' AND date(updated_at) = date('now')"
                           ).fetchone()[0]


def ahead() -> int:
    """Finished videos waiting for Jim or scheduled but not yet live: the stock we work ahead on."""
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return len(db.videos("awaiting_gate3")) + len([v for v in db.videos("published") if (v["publish_at"] or "") > now])


def skip_reason(video_id: str) -> str:
    """One plain-Dutch line on why the AI team skipped a script (from deliberation.json)."""
    import json
    try:
        last = json.loads((config.DATA / video_id / "deliberation.json").read_text())[-1]
    except Exception:
        return "reden onbekend."
    fact, critic = last.get("fact_check") or {}, last.get("critic") or {}
    if critic.get("verdict") == "escalate" or critic.get("policy_doubt"):
        p = (critic.get("problems") or [{}])[0]
        return f"de critic twijfelde over de YouTube-regels ({str(p.get('fix') or p.get('quote') or '')[:140]})."
    missing = fact.get("missing") or []
    if missing:
        return (f"na 3 rondes stonden er nog {len(missing)} bewering(en) in die de bronnen niet onderbouwen "
                f"(bijv. \"{str(missing[0].get('quote', ''))[:100]}\").")
    return "de fact-check keurde het script niet goed."


def in_progress() -> list:
    return [v for s in STEPS for v in db.videos(s)]


MAX_TEMP_RETRIES = 3  # tijdelijke storing (overbelast, verbinding weg): zo vaak vanzelf opnieuw bij de volgende ronde
BILLING = "https://console.anthropic.com/settings/billing"
LIMITS = "https://console.anthropic.com/settings/limits"


def explain(e: Exception) -> tuple[str, str]:
    """Plain-Dutch reason for a failed step, and its kind: 'temporary' (retry by itself), 'model' (the test model
    is not available for this API key), or 'stop' (Jim has to do something, or a real error)."""
    name, text = type(e).__name__, str(e).lower()
    if "credit balance is too low" in text:
        return (f"het Claude API-tegoed is op. Opwaarderen: {BILLING} (daarna /tegoed <saldo> en /opnieuw)", "stop")
    if "usage limit" in text or "spend limit" in text or "reached your specified" in text:
        return (f"de maandlimiet voor uitgaven in de Anthropic Console is bereikt ({LIMITS}). Die limiet verhogen is "
                "jouw keuze (budget); anders gaat het de 1e van de maand vanzelf weer", "stop")
    if name in ("NotFoundError", "PermissionDeniedError") or ("model" in text and ("not found" in text or "access" in text)):
        return (f"het AI-model is niet beschikbaar voor deze API-sleutel ({str(e)[:120]})", "model")
    if name in ("RateLimitError", "InternalServerError", "APIConnectionError", "APITimeoutError", "OverloadedError") \
            or "overloaded" in text or "529" in text or "peer closed" in text or "incomplete chunked read" in text:
        return ("tijdelijke storing bij Claude (druk of verbinding weg)", "temporary")
    return (f"{name}: {str(e)[:200]}", "stop")


def handle_error(vid, e: Exception) -> None:
    """A step failed. Temporary trouble: try again next round by itself (max 3x). Test model unavailable: go on
    with the normal model. Otherwise: status 'failed' and one clear message with what to do."""
    reason, kind = explain(e)
    vid_id = vid["id"] if vid else None
    db.event("general-manager", f"fout: {reason}", vid_id)
    if not vid:
        telegram.send(f"❗ Er ging iets mis: {reason}.")
        return
    folder = config.DATA / vid_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "last_error.txt").write_text(reason)
    if kind == "model" and wf2_script.writer_model(vid_id) != config.MODEL_WRITER:
        (folder / "writer_model.txt").unlink(missing_ok=True)
        telegram.send(f"ℹ️ '{vid['title']}': het testmodel {config.TEST_WRITER_MODEL} werkt niet met de API-sleutel "
                      f"({reason}). De video gaat vanzelf verder met het gewone model; je hoeft niets te doen.")
        return
    tries_f = folder / "temp_errors"
    tries = int(tries_f.read_text() or 0) if tries_f.exists() else 0
    if kind == "temporary" and tries < MAX_TEMP_RETRIES:
        tries_f.write_text(str(tries + 1))
        print(f"{vid_id}: tijdelijke storing ({tries + 1}/{MAX_TEMP_RETRIES}), volgende ronde opnieuw")
        return
    tries_f.unlink(missing_ok=True)
    db.set_status(vid_id, "failed")
    telegram.send(f"❗ '{vid['title']}' is vastgelopen: {reason}.\nStuur /opnieuw als dat opgelost is; "
                  "wat al klaar was, wordt hergebruikt.")


def take_lock():
    """One heavy job at a time on the small server (tick, /nu and the clipping branch share this lock).
    Returns the open lock file, or None when another job is running."""
    import fcntl
    config.DATA.mkdir(parents=True, exist_ok=True)
    lock = open(config.DATA / "tick.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("Er loopt al een stap; niets gedaan.")
        return None
    return lock


def restyle() -> None:
    """/herknip: waiting clips again in the new style (waits for a running clip round to finish)."""
    from ops.integrations import telegram
    from ops.workflows import clipping
    for _ in range(60):
        lock = take_lock()
        if lock:
            break
        time.sleep(30)
    else:
        telegram.send("⚠️ /herknip: het team was te lang bezig; probeer het over een half uur nog eens.")
        return
    try:
        telegram.send(clipping.restyle())
    except Exception as e:
        telegram.send(f"⚠️ /herknip mislukt: {type(e).__name__}: {str(e)[:150]}")
        traceback.print_exc()


def clips() -> None:
    if not config.clipping_on():  # /clipdrop uit in Telegram (Jim, 17 Dec 2026)
        print("Clip-afdeling staat uit (/clipdrop aan in Telegram); niets gedaan.")
        return
    from ops.workflows import clipping
    lock = take_lock()
    if not lock:
        return
    try:
        clipping.run()
    except Exception as e:
        db.event("clip-editor", f"fout: {type(e).__name__}: {str(e)[:150]}")
        traceback.print_exc()
    finally:
        refresh_dashboard()


def tick() -> None:
    lock = take_lock()  # noqa: F841 (held until the process ends)
    if not lock:
        return
    db.init()
    if config.STOP_FLAG.exists():
        print("Noodstop staat aan; niets gedaan.")
        return
    try:
        if config.MOB_ENABLED:
            made_or_broke()
    except costs.BudgetStop as e:
        telegram.send(f"⛔ Gepauzeerd om binnen budget te blijven: {e}")
        db.event("general-manager", f"budgetstop: {e}")
    except Exception as e:
        traceback.print_exc()
        handle_error((in_progress() or [None])[0], e)
    finally:
        after_tick()


def made_or_broke() -> None:
    """One Made or Broke step (switched off since 16 Dec 2026: config.MOB_ENABLED)."""
    # One video at a time keeps the server light and the costs predictable.
    if not in_progress() and config.mob_paused():
        print("Made or Broke staat op pauze (/hervat in Telegram); geen nieuwe video gestart.")
    elif not in_progress() and ahead() < config.BUFFER_VIDEOS and escalated_today() >= config.MAX_SKIPS_PER_DAY:
        flag = config.DATA / f"skip_pause_{dt.date.today().isoformat()}"
        if not flag.exists():
            flag.write_text("1")
            telegram.send(f"⏸️ Vandaag zijn {escalated_today()} scripts niet door de fact-check gekomen. Om geen geld te "
                          "verspillen pauzeert het team tot morgen; dan gaat het vanzelf verder.")
        return
    if not in_progress() and not config.mob_paused() and ahead() < config.BUFFER_VIDEOS \
            and started_this_month() < config.MAX_VIDEOS_PER_MONTH:
        if not db.next_topic():
            wf1_topics.run()
        vid = wf2_script.start_next_video()
        if not vid:
            telegram.send("⚠️ Het team vond deze week geen onderwerp dat 20/30 haalt. Ik probeer het bij de volgende ronde opnieuw.")
            return
    for v in in_progress()[:1]:
        status = v["status"]
        if status == "rendered" and wf5_gate3.upload_wait_active():
            print(f"{v['id']}: wacht op YouTube-uploadlimiet")
            continue
        if status == "rendered" and not config.FORCE_MOCK and config.mock("youtube"):
            # Wait instead of failing: the video is finished, only the YouTube link is missing.
            flag = config.ROOT / "data" / v["id"] / "waiting_for_youtube"
            if not flag.exists():
                flag.write_text("1")
                telegram.send(f"🎬 Video '{v['title']}' is klaar, maar YouTube is nog niet gekoppeld. "
                              "Ik wacht tot de koppeling er is en upload hem dan.")
            print(f"{v['id']}: wacht op YouTube-koppeling")
            continue
        STEPS[status](v["id"])
        new = db.video(v["id"])["status"]
        (config.DATA / v["id"] / "temp_errors").unlink(missing_ok=True)  # stap gelukt: teller tijdelijke storingen op 0
        print(f"{v['id']}: {status} -> {new}")
        if new == "escalated":
            telegram.send(f"⚠️ Script '{v['title']}' overgeslagen: {skip_reason(v['id'])} "
                          "Het team kiest een ander onderwerp; je hoeft niets te doen.")


def after_tick() -> None:
    """Every tick: Emberfall (the only active series), then the light checks and the dashboard."""
    try:  # Emberfall: mark parts that went live, and make the next part when the schedule needs one
        from ops.workflows import emberfall
        emberfall.due()
        emberfall.produce_next()
    except Exception as e:
        traceback.print_exc()
        print("Emberfall-stap mislukt:", e)
    try:  # Sunday 10:00 NL: weekly outlier scan, lessons for the Emberfall scriptwriter (free search + ~€0.02)
        from ops.workflows import outliers
        outliers.weekly()
    except Exception as e:
        traceback.print_exc()
        print("outlier-scan mislukt:", e)
    if config.MOB_ENABLED:
        try:
            wf5_gate3.retry_pending_shorts()
        except Exception as e:
            print("shorts later uploaden mislukt:", e)
        try:  # once a day: thumbnail test on live videos (free, only reads YouTube numbers)
            from ops.workflows import thumb_test
            thumb_test.run()
        except Exception as e:
            print("thumbnailtest mislukt:", e)
    try:  # Claude API-tegoed: één waarschuwing als het binnen 7 dagen op is
        from ops.workflows import apicredit
        apicredit.check_warn()
    except Exception as e:
        print("tegoedwaarschuwing mislukt:", e)
    refresh_dashboard()
    try:
        from ops.workflows import pinned
        pinned.refresh()
    except Exception as e:
        print("vastgepind bericht mislukt:", e)


def trimmable(video_id: str) -> bool:
    """A skipped script with only a few unsupported lines: /opnieuw cuts those lines (no new writing costs)."""
    import json
    from ops.workflows import deliberation
    f = config.DATA / video_id / "deliberation.json"
    if not f.exists() or not (config.DATA / video_id / "script.json").exists():
        return False
    last = (json.loads(f.read_text()) or [{}])[-1]
    return last.get("outcome") == "escalate" and deliberation.can_trim(last.get("fact_check", {}), last.get("critic", {}))


def retry() -> str:
    """Put the newest failed video back at the step where it stopped; files already made are reused."""
    db.init()
    # Also: a video whose Gate 3 message never arrived (error after the private upload, 15 Dec 2026), and a
    # skipped script that only had a few unsupported lines (those lines are cut).
    unsent = [v for v in db.videos("awaiting_gate3") if (config.DATA / v["id"] / "final" / "youtube.json").exists()
              and not (config.DATA / v["id"] / "final" / "gate3_sent").exists()]
    failed = db.videos("failed") or unsent or [v for v in db.videos("escalated") if trimmable(v["id"])]
    if not failed:
        return "Er staat geen mislukte video klaar om opnieuw te proberen."
    v = sorted(failed, key=lambda r: r["updated_at"])[-1]
    folder = config.DATA / v["id"]
    if (folder / "final" / "main.mp4").exists():
        status = "rendered"
    elif (folder / "visuals.json").exists():
        status = "assets_done"
    elif (folder / "metadata.json").exists():
        status = "script_final"
    else:
        status = "topic_selected"
    db.set_status(v["id"], status)
    db.event("general-manager", f"opnieuw geprobeerd vanaf {status}", v["id"])
    last = (folder / "last_error.txt").read_text().strip() if (folder / "last_error.txt").exists() else ""
    (folder / "temp_errors").unlink(missing_ok=True)
    why = f"\nVorige keer liep hij vast op: {last}." if last else ""
    return f"🔁 '{v['title']}' gaat opnieuw verder vanaf stap '{status}' bij de volgende ronde (binnen 30 min).{why}"


def remake(keep_voice: bool = False) -> str:
    """Jim rejected the sound of the video waiting at Gate 3: new voice-over and music, same script and images.
    keep_voice=True (/nieuweshorts): only render again (new shorts style), no new voice-over costs.
    The old private drafts on YouTube are removed so Studio stays tidy."""
    import json
    from ops.integrations import youtube
    db.init()
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # Waiting at Gate 3, or approved but not yet live (scheduled = still private on YouTube).
    # Also a video Jim just rejected (still private): he may reject first and then ask for a remake.
    candidates = (db.videos("awaiting_gate3") + db.videos("rejected")
                  + [v for v in db.videos("published") if (v["publish_at"] or "") > now])
    if not candidates:
        return "Er is geen video die nog niet live staat; opnieuw maken kan alleen vóór publicatie."
    v = sorted(candidates, key=lambda r: r["updated_at"])[-1]
    yt = config.DATA / v["id"] / "final" / "youtube.json"
    if yt.exists():
        ids = json.loads(yt.read_text())
        for vid in [ids.get("main")] + ids.get("shorts", []):
            youtube.delete_if_private(vid)
        yt.unlink()
    if keep_voice:
        db.set_status(v["id"], "assets_done", youtube_id=None, publish_at=None)
        db.event("general-manager", "opnieuw monteren: shorts in de nieuwe stijl (Jims feedback)", v["id"])
        return (f"🔁 '{v['title']}' wordt opnieuw gemonteerd met de shorts in de nieuwe stijl (stem en beelden "
                f"blijven hetzelfde). De oude privéversies zijn van YouTube gehaald. Je krijgt hem binnen ± 1 uur "
                f"opnieuw ter beoordeling.")
    db.set_status(v["id"], "script_final", youtube_id=None, publish_at=None)
    db.event("general-manager", "opnieuw maken: nieuwe stem en muziek (Jims feedback)", v["id"])
    music = list((config.ROOT / "assets" / "music").glob("*.mp3"))
    note = "" if music else "\n⚠️ Er staat nog geen muziek op de server; de video wordt zonder muziek gemaakt."
    return (f"🔁 '{v['title']}' wordt opnieuw gemaakt met de nieuwe stem en muziek (beelden worden hergebruikt). "
            f"De oude privéversies zijn van YouTube gehaald. Je krijgt hem binnen ± 2 uur opnieuw ter beoordeling.{note}")


def refresh_dashboard() -> None:
    """Keeps Jim's dashboard current when it is installed (ops/dashboard/build.py)."""
    script = config.ROOT / "ops" / "dashboard" / "build.py"
    if script.exists():
        import subprocess
        subprocess.run([sys.executable, str(script)], cwd=config.ROOT, check=False)


def demo() -> None:
    """Full chain with fake AI, voice and images (no costs). Ends at the Gate 3 message (printed, not sent)."""
    config.FORCE_MOCK = True
    db.init()
    if not db.next_topic() and not in_progress():
        wf1_topics.run()
    vid = in_progress()[0]["id"] if in_progress() else wf2_script.start_next_video()
    while db.video(vid)["status"] in STEPS:
        status = db.video(vid)["status"]
        STEPS[status](vid)
        print(f"{vid}: {status} -> {db.video(vid)['status']}")
    print(f"\nKlaar. Bekijk: {config.DATA / vid / 'final'}")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "init":
        db.init()
        print("Database klaar:", config.DB_PATH)
    elif cmd == "tick":
        tick()
    elif cmd == "bot":
        from ops import bot
        bot.main()
    elif cmd == "report":
        # The weekly report and training round are about Made or Broke and cost Claude API money: off with it.
        print(report.run() if config.MOB_ENABLED else "Weekrapport staat uit (Made or Broke is uitgeschakeld).")
    elif cmd == "train":
        from ops.workflows import training
        print(training.run() or "Niets nieuws geleerd.")
    elif cmd == "topup":
        from ops.workflows import topup
        print(topup.run())
    elif cmd == "morning":  # every day 09:00: StrangeRoria's numbers, on Sunday also the reminder to make videos
        from ops.workflows import morning
        print(morning.run())
    elif cmd == "remake":
        print(remake())
    elif cmd == "retry":
        print(retry())
    elif cmd == "clips":
        clips()
    elif cmd == "outliers":  # /outliers in Telegram: the weekly scan now
        from ops.integrations import telegram
        from ops.workflows import outliers
        db.init()
        try:
            telegram.send(outliers.run(), html=True)
        except Exception as e:
            telegram.send(f"🔎 Outlier-zoeker mislukt: {str(e)[:300]}")
    elif cmd == "sitescan":  # /sitescan in Telegram: outdated websites of building companies (free)
        from ops.integrations import telegram
        from ops.workflows import sitescan
        try:
            text, path = sitescan.run(sys.argv[2:] or None)
            telegram.send(text, html=True)
            telegram.send_document(path, "Websitescan (open in Excel of Numbers)")
        except Exception as e:
            telegram.send(f"🏗️ Websitescan mislukt: {str(e)[:300]}")
    elif cmd == "restyle":
        restyle()
    elif cmd == "filler":  # /vulbeeld <link>: download gameplay for split-screen clips (in the background)
        from ops.integrations import telegram
        from ops.workflows import clipping
        db.init()
        try:
            telegram.send(clipping.add_filler(" ".join(sys.argv[2:])))
        except Exception as e:
            telegram.send(f"⚠️ /vulbeeld mislukt: {type(e).__name__}: {str(e)[:150]}")
    elif cmd == "demo":
        demo()
    else:
        db.init()
        for v in db.videos():
            print(f"{v['status']:15} {v['id']}  {v['publish_at'] or ''}")
        print(f"Kosten deze budgetmaand: €{costs.month_total_eur():.2f} (stop bij €{costs.hard_stop_eur():.2f})")


if __name__ == "__main__":
    main()
