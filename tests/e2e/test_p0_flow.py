"""Browser regression for P0. Each test runs on an isolated static origin/context."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import expect

from test_reading_mixed_flow import isolated_page, static_site  # noqa: F401


PROGRESS = {
    "school_grade": "g8", "user_name": "测试",
    "checkins": [{"date": "2026-12-13", "grammar_id": "old", "score": "2/3"}],
    "vocab_mastered": ["river"],
    "wrong_words": [{"word": "book", "date": "2026-12-13"}],
}
MOCK_SPEECH = """
Object.defineProperty(window, 'speechSynthesis', {value: {
  getVoices: () => [{name: 'Test English', lang: 'en-US', localService: true}],
  speak: utterance => setTimeout(() => utterance.onend(), 10),
  cancel() {}
}});
window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
"""


def enter(page, url, route="home", *, speech=MOCK_SPEECH, previous=None, day=14):
    seed = dict(PROGRESS)
    seed.update(previous or {})
    page.route("**/*supabase.co/**", lambda request: request.abort())
    page.clock.install(time=datetime(2026, 12, day, 10, tzinfo=timezone.utc))
    page.add_init_script(
        speech + "\nif (!localStorage.getItem('ck_progress_v1')) "
        + f"localStorage.setItem('ck_progress_v1', {json.dumps(json.dumps(seed))});"
    )
    page.add_locator_handler(page.locator("#account-modal .modal-x"), lambda close: close.click())
    page.goto(f"{url}/#/{route}")


def progress(page):
    return page.evaluate("JSON.parse(localStorage.getItem('ck_progress_v1'))")


def choose_wrong(page, item):
    options = page.locator('#p0-answer input[type=radio][name=answer]')
    if options.count():
        wrong = next(option for option in options.all() if option.input_value() not in item["answers"])
        wrong.check()
        return wrong.input_value()
    page.locator('#p0-answer input[name=answer]').fill("wrong answer")
    return "wrong answer"


def finish_foundation(page, *, refresh=False, started=False):
    if not started:
        page.locator("#p0-start-foundation").click()
    expect(page.get_by_text("基础掌握 · 词汇", exact=False)).to_be_visible()
    title = page.locator(".top-bar .title")
    remaining = int(re.search(r"/\s*(\d+)", title.inner_text()).group(1))
    for index in range(remaining):
        page.locator("#reveal-btn").click()
        page.locator("#next-btn").click()
        if refresh and index == 0 and remaining > 1:
            current = title.inner_text()
            page.reload()
            expect(title).to_have_text(current)
    expect(page.locator("#p0-foundation-section")).to_be_visible()


def test_daily_answer_count_updates_when_specialty_is_selected(isolated_page, static_site):
    page = isolated_page
    enter(page, static_site, route="p0")
    summary = page.locator("#p0-selected-answers")
    expect(summary).to_have_text("每日目标 20 道 · 已选 20 道")
    listening = page.locator('input[name=weak][value=listening]')
    expect(listening).to_be_checked()
    label = listening.locator("..").inner_text()
    listening_units = int(re.search(r"(\d+) 道", label).group(1))
    listening.uncheck()
    expect(summary).to_have_text(f"每日目标 20 道 · 已选 {20 - listening_units} 道")
    listening.check()
    expect(summary).to_have_text("每日目标 20 道 · 已选 20 道")
    page.locator('input[name=foundation][value=vocab]').uncheck()
    expect(summary).to_have_text("每日目标 20 道 · 已选 20 道")


def test_daily_mobile_refresh_wrong_answers_and_legacy_progress(isolated_page, static_site):
    page = isolated_page
    enter(page, static_site, previous={"p0": {"settings": {"starts": {"listening": 0}}}})
    page.evaluate("""() => {
      const render = window.P0UI.render;
      window.P0UI.render = (app, api, params) => {
        window.testRuntimeBank = api.bank;
        return render(app, api, params);
      };
    }""")
    page.get_by_role("link", name="🚀 开始今日打卡 →").click()
    expect(page.locator("#p0-weak-section")).to_be_visible()
    expect(page.locator("#p0-foundation-section")).to_be_visible()
    expect(page.locator("main")).not_to_contain_text("原有打卡入口")
    expect(page.locator("#p0-checkin-options button[type=submit]")).to_have_count(1)
    assert page.locator('input[name=foundation]:checked').evaluate_all("(inputs) => inputs.map(i => i.value)") == ["vocab"]
    assert page.locator('input[name=weak]:enabled:not(:checked)').count() == 0
    page.locator("#p0-start-checkin").click()
    expect(page.locator("#p0-answer")).to_be_visible()
    session = progress(page)["p0"]["sessions"]["2026-12-14:daily"]
    assert {"forms", "logic", "open", "listening"} <= {block["key"] for block in session["blocks"]}
    entries = [entry for block in session["blocks"] for entry in block["entries"]]
    bank = {item["id"]: item for item in page.evaluate("window.testRuntimeBank")}
    answer_count = sum(len(bank[entry["itemId"]].get("fields") or [None]) for entry in entries)
    assert answer_count == 20
    assert len({bank[entry["itemId"]]["family"] for entry in entries}) == len(entries)
    first_answers = []
    for index, entry in enumerate(entries):
        item = bank[entry["itemId"]]
        if item.get("audio"):
            expect(page.locator(".p0")).not_to_contain_text(item["audio"])
            page.locator("#p0-play").click(timeout=8000)
            expect(page.locator("#p0-audio-count")).to_contain_text("完整播放 1 次")
            page.locator('select[name=oral]').select_option("口答与书写不同")
        first_answers.append(choose_wrong(page, item))
        if index == 0:
            page.reload()
            expect(page.locator('#p0-answer input[name=answer]')).to_have_value(first_answers[0])
        page.get_by_role("button", name="锁定首次答案").click()
        if index == 0:
            page.reload()
            expect(page.get_by_text("首次答案 待复盘")).to_be_visible()
            expect(page.get_by_text(first_answers[0], exact=True)).to_be_visible()
        page.locator("#p0-explain").click()
        if item.get("pos"):
            page.locator("select[name=pos]").select_option(item["pos"])
        for evidence_index in item.get("required", []):
            page.locator(f'input[name=evidence][value="{evidence_index}"]').check()
        if not item.get("options"):
            page.locator('#p0-answer input[name=answer]').fill(item["answers"][0])
        else:
            options = page.locator('#p0-answer input[name=answer]').all()
            next(option for option in options if option.input_value() == item["answers"][0]).check()
        page.get_by_role("button", name="确认复盘并继续").click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(page.locator("#p0-finish")).to_have_count(0)
    assert len(progress(page)["checkins"]) == 1
    finish_foundation(page, refresh=True)
    page.locator("#p0-start-checkin").click()
    page.locator("#p0-finish").click()
    expect(page.locator("#p0-finish-status")).to_contain_text("今日已完成打卡")
    saved = progress(page)
    assert saved["checkins"][0] == PROGRESS["checkins"][0]
    assert saved["vocab_mastered"] == PROGRESS["vocab_mastered"]
    assert saved["wrong_words"] == PROGRESS["wrong_words"]
    assert saved["checkins"][-1]["score"] == f"0/{answer_count}"
    assert saved["checkins"][-1]["first_accuracy"] == {"correct": 0, "total": answer_count}
    assert saved["checkins"][-1]["types"] == ["vocab", "p0"]
    assert saved["streak"] == 2
    attempts = saved["p0"]["attempts"]
    assert [attempt["first"]["answer"] for attempt in attempts] == first_answers
    assert all(attempt["finalGrade"] and not attempt["firstGrade"]["correct"] for attempt in attempts)
    assert all(attempt["finalGrade"]["posCorrect"] for attempt in attempts if attempt["track"] == "forms")
    audio_attempts = [attempt for attempt in attempts if attempt["track"] == "listening"]
    assert audio_attempts and all(attempt["first"]["plays"] == 1 for attempt in audio_attempts)
    assert all(attempt["first"]["oral"] == "口答与书写不同" for attempt in audio_attempts)
    page.reload()
    expect(page.locator("#p0-finish")).to_have_count(0)
    assert len(progress(page)["checkins"]) == 2


def test_english_voice_failure_keeps_audio_hidden_and_draft(isolated_page, static_site):
    page = isolated_page
    speech = """
    Object.defineProperty(window, 'speechSynthesis', {value: {
      getVoices: () => [{name: '中文语音', lang: 'zh-CN'}],
      speak: () => { throw Error('must not use non-English fallback'); },
      cancel() {}
    }});
    """
    enter(page, static_site, "p0/listening", speech=speech,
          previous={"p0": {"settings": {"starts": {"listening": 0},
                                        "audio": {"preReadSeconds": 0}}}})
    page.locator("#p0-start").click()
    session = progress(page)["p0"]["sessions"]["2026-12-14:listening"]
    item_id = session["blocks"][0]["entries"][0]["itemId"]
    transcript = page.evaluate("(id) => P0Bank.find(item => item.id === id).audio", item_id)
    page.locator("#p0-play").click()
    expect(page.locator("#p0-audio-status")).to_contain_text("没有可用的英语语音")
    expect(page.locator(".p0")).not_to_contain_text(transcript)
    expect(page.locator("#p0-audio-count")).to_contain_text("0 次")
    page.get_by_role("button", name="锁定首次答案").click()
    expect(page.locator("#p0-status")).to_contain_text("先完整播放")
    assert not progress(page)["p0"].get("attempts")
    page.locator("#p0-audio-defer").click()
    expect(page).to_have_url(static_site + "/#/home")
    assert "2026-12-14:listening" in progress(page)["p0"]["sessions"]


def test_evidence_grades_source_and_answer_separately(isolated_page, static_site):
    page = isolated_page
    enter(page, static_site, "p0/evidence")
    page.locator("#p0-start").click()
    session = progress(page)["p0"]["sessions"]["2026-12-14:evidence"]
    item_id = session["blocks"][0]["entries"][0]["itemId"]
    item = page.evaluate("(id) => P0Bank.find(row => row.id === id)", item_id)
    page.locator('#p0-answer input[name=answer]').fill(item["answers"][0])
    for evidence_index in item["required"][:-1]:
        page.locator(f'input[name=evidence][value="{evidence_index}"]').check()
    page.get_by_role("button", name="锁定首次答案").click()
    saved = progress(page)["p0"]["attempts"][0]
    assert saved["firstGrade"]["answerCorrect"]
    assert saved["firstGrade"]["evidenceMissing"]
    assert not saved["firstGrade"]["evidenceCorrect"]
    expect(page.get_by_text("证据", exact=False).first).to_be_visible()


def test_delayed_validation_has_no_evidence_coaching_or_answers_before_submit(isolated_page, static_site):
    page = isolated_page
    trained = {
        "id": "old-evidence", "itemId": "p0-evidence-train-0-total", "family": "p0-evidence-train-0-total",
        "track": "evidence", "stage": 0, "mode": "train", "practice": "training", "date": "2026-12-11",
        "tags": ["数量"],
        "startedAt": "2026-12-11T09:00:00Z", "finishedAt": "2026-12-11T09:01:00Z",
        "first": {"answer": "9"}, "firstGrade": {"correct": False}, "finalGrade": {"correct": True},
    }
    old_forms = dict(trained, id="old-forms", itemId="p0-forms-train-0-noun",
                     family="p0-forms-train-0-noun", track="forms")
    enter(page, static_site, "p0/verify", previous={"p0": {"attempts": [trained, old_forms]}})
    page.locator("#p0-start").click()
    session = progress(page)["p0"]["sessions"]["2026-12-14:verify"]
    entries = session["blocks"][0]["entries"]
    items = page.evaluate("(ids) => ids.map(id => P0Bank.find(row => row.id === id))",
                          [entry["itemId"] for entry in entries])
    assert entries and {entry["practice"] for entry in entries} == {"transfer"}
    assert all(item["mode"] == "test" and item["family"] != trained["family"] for item in items)
    expect(page.locator("input[name=evidence]")).to_have_count(0)
    expect(page.locator("#p0-explain")).to_have_count(0)
    expect(page.locator(".p0")).not_to_contain_text(items[0]["explanation"])
    choose_wrong(page, items[0])
    page.get_by_role("button", name="提交并继续").click()
    expect(page.locator(".p0")).not_to_contain_text(items[0]["explanation"])
    assert progress(page)["p0"]["attempts"][-1]["practice"] == "transfer"


def test_listening_weekly_five_blanks_hides_transcript_and_records_conditions(isolated_page, static_site):
    page = isolated_page
    enter(page, static_site, "p0/listening-weekly", day=19,
          previous={"p0": {"settings": {"audio": {"preReadSeconds": 0, "rate": 1.2, "testPlays": 2}}}})
    page.locator("#p0-start").click()
    session = progress(page)["p0"]["sessions"]["2026-12-19:listening-weekly"]
    item_id = session["blocks"][0]["entries"][0]["itemId"]
    item = page.evaluate("(id) => P0Bank.find(item => item.id === id)", item_id)
    assert item["mode"] == "test" and item["stage"] == 5
    expect(page.locator("#p0-listening-table")).to_be_visible()
    blanks = page.locator("input[name=field-answer]")
    expect(blanks).to_have_count(5)
    expect(page.locator("[data-p0-segment]")).to_have_count(0)
    expect(page.locator("main")).not_to_contain_text(item["sentences"][0])
    page.locator("#p0-play").click()
    expect(page.locator("#p0-audio-count")).to_contain_text("完整播放 1 次")
    page.locator("#p0-play").click()
    expect(page.locator("#p0-audio-count")).to_contain_text("完整播放 2 次")
    expect(page.locator("#p0-play")).to_be_disabled()
    blanks.first.fill(item["fields"][0]["answers"][0])
    page.reload()
    expect(blanks.first).to_have_value(item["fields"][0]["answers"][0])
    expect(page.locator("main")).not_to_contain_text(item["sentences"][0])
    page.locator("#p0-answer button[type=submit]").click()
    expect(page.get_by_role("heading", name="练习完成")).to_be_visible()
    record = progress(page)["p0"]["attempts"][-1]
    assert record["firstGrade"]["listening"]["strict"] == 1
    assert record["firstGrade"]["listening"]["blanks"] == 4
    assert record["first"]["playback"]["full"] == 2
    assert record["first"]["playback"]["rate"] == 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_no_english_audio_on_daily_can_check_in_without_scoring(isolated_page, static_site):
    page = isolated_page
    unavailable = """
    Object.defineProperty(window, 'speechSynthesis', {value: {
      getVoices: () => [], cancel() {}
    }});
    """
    enter(page, static_site, "p0", speech=unavailable, previous={"p0": {"settings": {
        "minutes": {"forms": 0, "logic": 0, "combined": 0, "listening": 5, "review": 0},
        "audio": {"preReadSeconds": 0},
    }}})
    page.locator('input[name=foundation][value=vocab]').uncheck()
    page.locator("#p0-start-checkin").click()
    expect(page.locator("#p0-play")).to_be_visible()
    session = progress(page)["p0"]["sessions"]["2026-12-14:daily"]
    planned = sum(len(block["entries"]) for block in session["blocks"])
    assert planned > 0
    page.locator("#p0-play").click()
    expect(page.locator("#p0-audio-status")).to_contain_text("没有可用的英语语音")
    page.locator("#p0-audio-defer").click()
    page.locator("#p0-finish").click()
    saved = progress(page)
    assert saved["checkins"][-1]["first_accuracy"] == {"correct": 0, "total": 0}
    assert saved["checkins"][-1]["skipped_audio"] == planned
    assert not saved["p0"].get("attempts")


def test_listening_contrast_locks_written_before_text_and_keeps_oral_local(isolated_page, static_site):
    page = isolated_page
    weekly = {
        "id": "old-weekly", "track": "listening", "stage": 5,
        "mode": "test", "practice": "weekly", "date": "2026-12-12",
        "startedAt": "2026-12-12T09:00:00Z", "finishedAt": "2026-12-12T09:01:00Z",
        "first": {"condition": "whole", "fieldAnswers": ["", "", "", "", ""]},
        "firstGrade": {"correct": False}, "finalGrade": {"correct": False},
    }
    items = json.loads((Path(__file__).resolve().parents[2] /
                        "data" / "p0_bank.json").read_text())
    test = next(item for item in items if item["track"] == "listening"
                and item["mode"] == "test" and item["stage"] == 5)
    weekly.update(itemId=test["id"], family=test["family"])
    enter(page, static_site, "p0/contrast", previous={"p0": {
        "settings": {"audio": {"preReadSeconds": 0}}, "attempts": [weekly],
    }})
    page.locator("#p0-start").click()
    session = progress(page)["p0"]["sessions"]["2026-12-14:contrast"]
    item_id = session["blocks"][0]["entries"][0]["itemId"]
    item = next(row for row in items if row["id"] == item_id)
    assert item["mode"] == "contrast" and item["contrastFor"] == test["id"]
    assert item["family"] != test["family"]
    expect(page.locator("main")).not_to_contain_text(item["sentences"][0])
    page.locator("input[name=oral-answer]").first.fill("local oral observation")
    for count, button in enumerate(page.locator("[data-p0-segment]").all(), 1):
        button.click()
        expect(page.locator("#p0-audio-count")).to_contain_text(f"逐句 {count} 次")
    page.get_by_role("button", name="进入书面填写").click()
    expect(page.locator("main")).not_to_contain_text(item["sentences"][0])
    page.locator("input[name=field-answer]").first.fill("written before text")
    page.get_by_role("button", name="锁定书面答案").click()
    expect(page.locator("#p0-listening-transcript")).to_contain_text(item["sentences"][0])
    page.locator("input[name=field-answer]").first.fill(item["fields"][0]["answers"][0])
    page.get_by_role("button", name="提交文本对照").click()
    stored = progress(page)
    record = stored["p0"]["attempts"][-1]
    assert record["practice"] == "contrast"
    assert record["first"]["fieldAnswers"][0] == "written before text"
    assert record["first"]["oralFields"][0] == "recorded"
    assert record["finalGrade"]["conditions"]["text"]["strict"] == 1
    assert "local oral observation" not in json.dumps(stored)
    assert page.evaluate("Object.keys(localStorage).some(key => key.startsWith('ck_p0_oral_v1:') "
                         "&& localStorage.getItem(key).includes('local oral observation'))")


def test_unified_entry_resumes_existing_plan_and_preserves_makeup(isolated_page, static_site):
    page = isolated_page
    plan = {"date": "2026-12-14", "target_date": "2026-12-14", "queue": ["vocab", "translate-en"],
            "completed": [], "created_at": "2026-12-14T07:00:00Z"}
    enter(page, static_site, "p0", previous={"daily_checkin_plan": plan})
    page.evaluate("""localStorage.setItem('ck_checkin_draft_v1', JSON.stringify({
        date: '2026-12-14', route: 'vocab', idx: 1, answers: []
    }))""")
    page.get_by_role("button", name="继续打卡").click()
    expect(page.locator(".top-bar .title")).to_contain_text("词汇 2 /")
    assert progress(page)["daily_checkin_plan"] == plan
    page.evaluate("location.hash = '#/checkin-config/2026-12-12'")
    expect(page.locator("#checkin-date")).to_have_value("2026-12-12")
    expect(page.locator("#checkin-start")).to_contain_text("开始补打卡")


def test_checkin_can_select_only_basics_and_rejects_empty_selection(isolated_page, static_site):
    page = isolated_page
    enter(page, static_site, "p0")
    for box in page.locator('input[name=weak]:enabled').all():
        box.uncheck()
    vocab = page.locator('input[name=foundation][value=vocab]')
    vocab.uncheck()
    expect(page.locator("#p0-start-checkin")).to_be_disabled()
    vocab.check()
    page.locator("#p0-start-checkin").click()
    finish_foundation(page, started=True)
    page.locator("#p0-start-checkin").click()
    page.locator("#p0-finish").click()
    assert progress(page)["checkins"][-1]["types"] == ["vocab"]


def test_p1_baseline_and_manual_observation_are_separate(isolated_page, static_site):
    page = isolated_page
    enter(page, static_site, "p0")
    page.locator("#p0-start-checkin").click()
    session = progress(page)["p0"]["sessions"]["2026-12-14:daily"]
    assert session["ruleVersion"] == "p1.2"
    listening = next(block for block in session["blocks"] if block["key"] == "listening")
    assert listening["mode"] == "test"
    assert listening["entries"][0]["itemId"].startswith("p0-listening-l2b-")
    page.evaluate("location.hash = '#/p0/profile'")
    expect(page.get_by_role("heading", name="能力画像")).to_be_visible()
    page.get_by_text("家长记录与规则", exact=True).click()
    page.locator("#p1-observation input[name=source]").fill("模拟考试")
    page.locator("#p1-observation select[name=skill]").select_option("listeningPassage")
    page.locator("#p1-observation textarea").fill("观察样本 3/5")
    page.get_by_role("button", name="确认并保存观察").click()
    expect(page.get_by_text("连续语篇信息提取 · 待诊断", exact=True)).to_be_visible()
    assert not progress(page)["p0"].get("attempts")
    assert "观察样本" not in json.dumps(progress(page), ensure_ascii=False)
    backup = {"version": 1, "preferences": {}, "reflections": {}, "observations": [
        {"id": "imported-observation", "source": "历史诊断", "note": "手工记录", "date": ""}
    ]}
    file = {"name": "p1.json", "mimeType": "application/json", "buffer": json.dumps(backup).encode()}
    for _ in range(2):
        page.locator("#p1-import").set_input_files(file)
        expect(page.locator("#p1-status")).to_have_text("已合并备份。")
        page.get_by_text("家长记录与规则", exact=True).click()
    expect(page.get_by_text("手工记录", exact=False)).to_have_count(1)
