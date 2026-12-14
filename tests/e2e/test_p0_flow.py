"""Browser regression for P0. Each test runs on an isolated static origin/context."""
import json
from datetime import datetime, timezone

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


def test_daily_mobile_refresh_wrong_answers_and_legacy_progress(isolated_page, static_site):
    page = isolated_page
    enter(page, static_site)
    page.get_by_role("link", name="🚀 开始今日打卡 →").click()
    expect(page.get_by_text("预计 25 分钟", exact=False)).to_be_visible()
    page.locator("#p0-start").click()
    session = progress(page)["p0"]["sessions"]["2026-12-14:daily"]
    assert [block["key"] for block in session["blocks"]] == ["forms", "logic", "open", "listening", "review"]
    entries = [entry for block in session["blocks"] for entry in block["entries"]]
    assert entries
    bank = {item["id"]: item for item in page.evaluate("window.P0Bank")}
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
        if not item.get("options"):
            page.locator('#p0-answer input[name=answer]').fill(item["answers"][0])
        page.get_by_role("button", name="确认复盘并继续").click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#p0-finish").click()
    expect(page.locator("#p0-finish-status")).to_contain_text("今日已完成打卡")
    saved = progress(page)
    assert saved["checkins"][0] == PROGRESS["checkins"][0]
    assert saved["vocab_mastered"] == PROGRESS["vocab_mastered"]
    assert saved["wrong_words"] == PROGRESS["wrong_words"]
    assert saved["checkins"][-1]["score"] == f"0/{len(entries)}"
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
          previous={"p0": {"settings": {"audio": {"preReadSeconds": 0}}}})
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
    page.locator(f'input[name=evidence][value="{item["required"][0]}"]').check()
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
