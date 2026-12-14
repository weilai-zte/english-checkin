"""Tests for site_static SPA: 11 borrowed features ported client-side."""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
APP_JS = ROOT / "site_static" / "app.js"
STYLE = ROOT / "site_static" / "style.css"
DIST_DATA = ROOT / "site_static" / "dist" / "assets" / "data.js"

APP_JS_SRC = APP_JS.read_text(encoding="utf-8")


def _present(name): return name in APP_JS_SRC
def _function_block(name):
    """Return full `function NAME(...) { ... }` block via brace-balance parsing."""
    m = re.search(r'function\s+' + re.escape(name) + r'\s*\([^)]*\)\s*\{', APP_JS_SRC)
    if not m: return ''
    i, depth = m.end(), 1
    while i < len(APP_JS_SRC) and depth > 0:
        c = APP_JS_SRC[i]
        if c == '{': depth += 1
        elif c == '}': depth -= 1
        i += 1
    return APP_JS_SRC[m.start():i]


# ─── Presence of new routes + helpers ───────────────────────────
def test_routes_registered():
    for r in ('review', 'achievements', 'vocab-import', 'dictation', 'chat'):
        assert re.search(r"'%s'\s*:" % r, APP_JS_SRC), f"route {r} missing"


def test_all_helper_functions_present():
    for fn in ('computeHeatmap', 'renderHeatmap', 'exportProgressJson', 'importProgressJson',
               'pickDailyWord', 'renderDailyWordCard', 'lastCheckinDate', 'renderReview',
               'fsrsReview', 'fsrsDueWords', 'evaluateAchievements', 'renderAchievements',
               'parsePastedVocab', 'renderVocabImport', 'findRoot', 'renderDictation',
               'callLlmChat', 'renderChat', 'getChatCfg', 'setChatCfg'):
        assert _present('function ' + fn), f"function {fn} missing"


# ─── Schema: defaultProgress adds new fields ────────────────────
def test_default_progress_has_new_fields():
    block = _function_block('defaultProgress')
    for f in ('custom_vocab', 'card_states', 'chat_history', 'achievements_unlocked', 'school_grade'):
        assert f + ':' in block or f + ',' in block or f + ' ' in block, \
            f"defaultProgress missing field {f}"


def test_school_grade_is_account_setting_and_required_on_first_visit():
    merge = _function_block('mergeProgress')
    prompt = _function_block('_maybePromptNickname')
    assert "'school_grade'" in merge
    assert '!progress.school_grade' in prompt
    assert 'openAccountModal' in prompt


def test_profile_and_signup_can_select_school_grade():
    profile = _function_block('renderProfile')
    login = _function_block('renderLogin')
    assert 'profile-grade' in profile and '年级' in profile
    assert 'login-grade' in login and "mode==='signup'" in login


def test_learning_plan_uses_selected_school_grade():
    block = _function_block('renderLearningPlanCard')
    assert 'schoolGradeLabel' in block


def test_site_title_is_junior_english_checkin():
    build = (ROOT / 'site_static' / 'build.py').read_text(encoding='utf-8')
    assert '<title>初中英语打卡</title>' in build


# ─── #3 heatmap: 5 levels, correct count for 16 weeks ───────────
def test_heatmap_emits_112_cells():
    block = _function_block('computeHeatmap')
    assert 'HEATMAP_WEEKS * 7' in block or 'HEATMAP_WEEKS*7' in block


def test_heatmap_palette_has_5_levels():
    block = _function_block('renderHeatmap')
    # palette array of 5 colors (GitHub green scale)
    m = re.search(r"palette\s*=\s*\[([^\]]+)\]", block)
    assert m, 'palette var not found'
    colors = re.findall(r"#[0-9a-fA-F]{3,6}", m.group(1))
    assert len(colors) == 5, f"expected 5 colors, got {len(colors)}: {colors}"


# ─── #14 backup: JSON.stringify + Blob ──────────────────────────
def test_export_progress_uses_blob():
    block = _function_block('exportProgressJson')
    assert 'JSON.stringify(progress' in block
    assert 'Blob(' in block and 'createObjectURL' in block


def test_import_progress_validates():
    block = _function_block('importProgressJson')
    assert 'JSON.parse' in block
    assert 'Array.isArray(data.checkins)' in block


# ─── #4 daily word: deterministic seed by day-of-year ───────────
def test_pick_daily_word_uses_day_of_year():
    block = _function_block('pickDailyWord')
    assert 'getFullYear' in block, 'should compute day-of-year seed'
    assert '% pool.length' in block or '% pool.length' in block.replace(' ', '')


# ─── #9 review: last checkin lookup ──────────────────────────────
def test_review_uses_last_checkin():
    block = _function_block('renderReview')
    assert 'lastCheckinDate()' in block
    assert 'progress.wrong_words' in block


# ─── #1 FSRS SM-2: interval/ease logic ───────────────────────────
def test_fsrs_state_changes_on_correct_and_wrong():
    block = _function_block('fsrsReview')
    assert 'card.interval =' in block
    assert 'card.ease' in block
    assert 'due' in block
    # both correct and wrong branches
    assert 'if (correct)' in block or 'if(correct)' in block
    # wrong branch should reset interval to 1
    assert 'interval = 1' in block


def test_fsrs_due_filters_by_date():
    block = _function_block('fsrsDueWords')
    assert 'st.due <= today' in block or "st.due <= today" in block


# ─── #7 achievements: categorized badge collection ───────────────
def test_achievements_count():
    block = _function_block('ACHIEVEMENTS')
    # not a function but a const; match differently
    m = re.search(r'const\s+ACHIEVEMENTS\s*=\s*\[(.*?)\];', APP_JS_SRC, re.DOTALL)
    assert m, 'ACHIEVEMENTS const not found'
    # 直接用 id: 'xxx' 模式抽取 (不分嵌套 — game 类用 function 而里面又含 {})
    items = re.findall(r"id:\s*'([^']+)'", m.group(1))
    assert len(items) >= 60, f'expected at least 60 achievements, got {len(items)}'
    # 至少 2 个明显跟游戏相关
    game_keys = ('game_', 'tower', 'wordle', 'memory')
    game_items = [i for i in items if any(k in i for k in game_keys)]
    assert len(game_items) >= 2, f'expected >=2 game-related achievements, got {len(game_items)} from {items}'


def test_achievements_have_categories_badges_and_details():
    m = re.search(r'const\s+ACHIEVEMENTS\s*=\s*\[(.*?)\];', APP_JS_SRC, re.DOTALL)
    assert m
    block = m.group(1)
    assert block.count('category:') >= 60
    assert block.count('badge:') >= 60
    render = _function_block('renderAchievements')
    assert 'achievement-tab' in render
    assert 'showAchievementDetail' in render
    assert 'ACHIEVEMENT_CATEGORIES' in APP_JS_SRC


def test_achievements_cover_three_year_growth():
    m = re.search(r'const\s+ACHIEVEMENTS\s*=\s*\[(.*?)\];', APP_JS_SRC, re.DOTALL)
    assert m
    block = m.group(1)
    assert "id: 'checkin_1095'" in block
    assert 'target: 1095' in block
    render = _function_block('renderAchievements')
    assert 'achievement-progress' in render
    assert '三年成长路线' in render


def test_achievement_badge_assets_exist():
    badge_dir = ROOT / 'site_static' / 'assets' / 'achievements'
    for category in ('checkin', 'vocab', 'grammar', 'review', 'games'):
        assert (badge_dir / f'badge-{category}.svg').exists()


# ─── #6 vocab import: parsePastedVocab handles 3 formats ─────────
def test_parse_vocab_handles_formats():
    block = _function_block('parsePastedVocab')
    # 3 formats
    assert block.count('match(') >= 3


# ─── #8 word roots: prefix + suffix tables ───────────────────────
def test_roots_present():
    assert 'const PREFIX_ROOTS' in APP_JS_SRC
    assert 'const SUFFIX_ROOTS' in APP_JS_SRC
    assert 'function findRoot' in APP_JS_SRC


# ─── #5 dictation: 10 words, masked first/last ───────────────────
def test_dictation_masks_letters():
    block = _function_block('renderDictation')
    assert "'_'.repeat" in block or '"_".repeat' in block or "'_'.repeat(" in block
    assert 'Math.min(10' in block
    assert '听 10 个词' in block


# ─── #12 chat: OpenAI-compatible endpoint ────────────────────────
def test_chat_calls_completions_endpoint():
    block = _function_block('callLlmChat')
    assert "'/chat/completions'" in block or '"/chat/completions"' in block
    assert 'Authorization' in block
    assert 'Bearer' in block


def test_chat_system_prompt_mentions_cefr():
    block = _function_block('CHAT_SYSTEM_PROMPT')
    p = re.search(r"const\s+CHAT_SYSTEM_PROMPT\s*=\s*'([^']+)'", APP_JS_SRC)
    assert p
    assert 'CEFR A2' in p.group(1)
    assert 'short' in p.group(1).lower()


# ─── Distribution artifacts regenerate ───────────────────────────
def test_dist_assets_present():
    assert (ROOT / 'site_static' / 'dist' / 'index.html').exists()
    assert (ROOT / 'site_static' / 'dist' / 'assets' / 'app.js').exists()
    assert (ROOT / 'site_static' / 'dist' / 'assets' / 'style.css').exists()
    assert (ROOT / 'site_static' / 'dist' / 'assets' / 'data.js').exists()


def test_dist_app_js_has_new_features():
    dist_js = (ROOT / 'site_static' / 'dist' / 'assets' / 'app.js').read_text(encoding='utf-8')
    for marker in ("function computeHeatmap", "function fsrsReview",
                   "function renderAchievements", "function renderChat",
                   "function parsePastedVocab", "renderDictation"):
        assert marker in dist_js, f"dist app.js missing {marker}"


def test_knowledge_uses_build_time_html():
    """知识课程应由 mistune 构建 HTML，不能退回不完整的前端正则解析。"""
    build_src = (ROOT / "site_static" / "build.py").read_text(encoding="utf-8")
    knowledge_block = _function_block("renderKnowledge")
    assert 'mistune.create_markdown(plugins=["table"])' in build_src
    assert '"knowledge_modules": knowledge_modules' in build_src
    assert "D.knowledge_modules" in knowledge_block
    assert "renderMarkdown(" not in knowledge_block
    assert "_normalize_table_boundaries" in build_src
    assert "is_table_header" in build_src


def test_setUserKey_helper_present():
    assert 'function setUserKey' in APP_JS_SRC
    assert 'localStorage.setItem(USER_KEY' in APP_JS_SRC


def test_loadFromRemoteByKey_helper_present():
    assert 'function loadFromRemoteByKey' in APP_JS_SRC
    assert "from('progress').select" in APP_JS_SRC


def test_daily_grammar_samples_from_all_group_exercises():
    block = _function_block('generateDailyTask')
    assert 'recentAvoidingPool(gram.练习' in block, "grammar 组内抽样必须经过 recent 去重过滤"
    assert "masteredG.has(g.id)) w = 0.15" in block


def test_tense_route_uses_unified_content_bank_by_difficulty():
    block = _function_block('renderTense')
    assert 'D.tense_questions' in block
    assert 'q.difficulty' in block


def test_translation_routes_use_their_respective_question_banks():
    assert 'translationPoolForDifficulty()' in _function_block('renderTranslate')
    assert 'translationPoolForDifficulty()' in _function_block('renderTranslateEn')
    assert 'D.reading_questions' in _function_block('translationPoolForDifficulty')
    assert 'schoolGradeLevel()' in _function_block('translationPoolForDifficulty')


def test_content_filter_supports_array_attributes():
    block = _function_block('filterContent')
    assert 'Array.isArray(actual)' in block
    assert 'actual.includes(expected)' in block


def test_profile_owns_cross_device_settings():
    """个人信息和跨设备设置集中在个人设置页。"""
    progress_block = _function_block('renderProgress')
    assert '跨设备同步' not in progress_block
    assert 'migrate-key-input' not in progress_block

    profile_block = _function_block('renderProfile')
    assert '设备与同步' in profile_block
    assert 'migrate-key-input' in profile_block
    assert 'mergeLegacyDevice' in profile_block
    # 应包含 union merge 函数 + 切换 modal 函数 (而非旧的直接覆盖)
    src = (ROOT / 'site_static' / 'app.js').read_text(encoding='utf-8')
    assert 'function mergeProgress' in src, "必须有 union merge 函数防止丢本地进度"
    assert 'function switchAccount' in src, "必须有 switchAccount 处理昵称切换"
    assert 'backupCurrentProgress' in src, "切换账号前必须本地备份"


def test_active_difficulty_buttons_use_white_text():
    css = (ROOT / 'site_static' / 'style.css').read_text(encoding='utf-8')
    for cls in ('active-easy', 'active-medium', 'active-hard'):
        m = re.search(r'\.diff-btn\.' + cls + r'\s*\{([^}]+)\}', css)
        assert m, f'{cls} rule missing'
        assert 'color: #ffffff' in m.group(1), f'{cls} not using white text'


def test_translate_live_validation_and_compact_result():
    block = _function_block('renderTranslate')
    assert "classList.toggle('correct'" in block
    assert "classList.toggle('wrong'" in block
    assert 'nextInput.focus()' in block
    assert 'tr-full' in block and 'tr-wrong-list' in block
    css = STYLE.read_text(encoding='utf-8')
    assert '.card .tr-input.correct' in css
    assert '.card .tr-input.wrong' in css


def test_mcq_checked_state_has_dark_mode_contrast():
    css = STYLE.read_text(encoding='utf-8')
    dark_css = css[css.index('@media (prefers-color-scheme: dark)'):]
    assert '.mcq-opt:has(input:checked)' in dark_css
    assert '.mcq-opt.is-selected' in dark_css
    assert 'color: #ffffff' in dark_css
    assert "classList.toggle('is-selected'" in _function_block('renderMCQ')


def test_error_book_uses_theme_aware_text_colors():
    css = STYLE.read_text(encoding='utf-8')
    for cls, token in (('error-word-en', '--text-1'),
                       ('error-word-cn', '--text-2'),
                       ('error-topic', '--text-2')):
        rule = re.search(r'\.' + cls + r'\s*\{([^}]+)\}', css)
        assert rule, f'{cls} rule missing'
        assert f'var({token})' in rule.group(1), f'{cls} must use {token}'


def test_vocab_mark_button_is_visible_and_accessible():
    block = _function_block('renderVocabList')
    css = STYLE.read_text(encoding='utf-8')
    assert 'aria-pressed=' in block and 'aria-label=' in block
    rule = re.search(r'\.vl-mark\s*\{([^}]+)\}', css)
    assert rule, 'vl-mark rule missing'
    assert 'width:' in rule.group(1) and 'height:' in rule.group(1)
    assert 'color:' in rule.group(1)


def test_section_label_darker():
    css = (ROOT / 'site_static' / 'style.css').read_text(encoding='utf-8')
    m = re.search(r'\.section-label\s*\{([^}]+)\}', css)
    assert m
    body = m.group(1)
    color = re.search(r'color:\s*(#[0-9a-fA-F]{3,6})', body)
    assert color, 'section-label missing color'
    # assert not the too-light #888888
    assert color.group(1).lower() != '#888888', \
        f'section-label color {color.group(1)} is too light (#888 was complaint)'


# ─── checkin-config (题型选择页) ─────────────────────
def test_checkin_type_picker_constants_and_route():
    assert 'CHECKIN_TYPES' in APP_JS_SRC
    for key in ('quiz', 'tense', 'preposition', 'translate', 'dictation',
                'phonetic', 'wordform', 'confusable', 'nonfinite', 'cloze'):
        assert f"key: '{key}'" in APP_JS_SRC, f"CHECKIN_TYPES missing {key}"
    assert "'checkin-config': renderCheckinConfig" in APP_JS_SRC
    assert 'function renderCheckinConfig' in APP_JS_SRC
    assert 'function appendCheckinNextStep' in APP_JS_SRC
    assert 'function advanceCheckinPlan' in APP_JS_SRC
    assert 'function finishMixedCheckin' in APP_JS_SRC


def test_render_home_cta_defaults_to_p0_with_custom_checkin_available():
    block = _function_block('renderHome')
    assert "? '#/checkin-config' : '#/p0'" in block
    assert 'href="#/checkin-config"' in block
    assert 'href="#/learn"' in block, "已打卡时仍保留 learn 入口"


def test_render_checkin_config_renders_type_picker():
    block = _function_block('renderCheckinConfig')
    # 模板字符串里是 ${t.key} 形式迭代 CHECKIN_TYPES
    assert 'CHECKIN_TYPES.map' in block
    assert 'data-key="${t.key}"' in block
    assert 'checkin-type' in block
    assert 'checkin-start' in block
    assert 'daily_checkin_plan' in block


def test_finish_mixed_checkin_writes_types_array():
    block = _function_block('finishMixedCheckin')
    assert 'types:' in block
    assert "grammar_id: 'mixed'" in block
    assert 'delete progress.daily_checkin_plan' in block


def test_advance_checkin_plan_marks_completed():
    block = _function_block('advanceCheckinPlan')
    assert 'plan.completed' in block
    assert 'plan.queue.indexOf(type)' in block
    assert "'finish'" in block


def test_each_exercise_routes_to_checkin_next_step():
    for type_key in ('quiz', 'tense', 'preposition', 'translate', 'dictation', 'cloze'):
        assert f"appendCheckinNextStep(app, '{type_key}')" in APP_JS_SRC, \
            f"{type_key} onSubmit 末尾未调 appendCheckinNextStep"
    # 4 个失分点专项共用 renderDrill, 按入参 type 推进打卡计划
    assert "appendCheckinNextStep(app, type)" in _function_block('renderDrill'), \
        "renderDrill 未按 type 推进打卡计划"

def test_render_grammar_calls_next_step():
    block = _function_block('renderGrammar')
    assert "appendCheckinNextStep(app, 'grammar')" in block, \
        "renderGrammar 应在 plan 中调 appendCheckinNextStep('grammar')"

def test_render_vocab_calls_advance_plan_on_last_card():
    block = _function_block('renderVocab')
    assert "advanceCheckinPlan('vocab')" in block, \
        "renderVocab 最后一词后应调 advanceCheckinPlan('vocab')"

def test_checkin_config_generates_daily_task_for_vocab_grammar():
    block = _function_block('renderCheckinConfig')
    assert 'generateDailyTask()' in block, \
        "checkin-config 开始按钮应在 queue 含 vocab/grammar 时生成 daily task"


def test_checkin_type_css_has_white_text_on_active():
    css = STYLE.read_text(encoding='utf-8')
    m = re.search(r'\.checkin-type\.active\s*\{([^}]+)\}', css)
    assert m, '.checkin-type.active 规则缺失'
    body = m.group(1)
    assert 'color: #ffffff' in body, '.checkin-type.active 必须用白字避免和 accent 背景撞色'
    assert 'background' in body


def test_render_progress_shows_checkin_types():
    block = _function_block('renderProgress')
    assert 'checkinTypeLabel' in block, 'renderProgress 应该按 types 显示打卡类型'


def test_render_quiz_no_longer_writes_checkins_directly():
    block = _function_block('renderQuiz')
    assert "grammar_id: 'quiz'" not in block, "renderQuiz 不应再直接 push checkins"


def test_grade_vocab_is_not_blocked_by_saved_difficulty():
    for fn in ('generateDailyTask', 'pickFlashcardWords', 'renderQuiz', 'renderDictation'):
        block = _function_block(fn)
        assert 'new Set(progress.school_grade ? [] : cfg.block_topics)' in block


def test_sample_unseen_does_not_pass_grammar_errors_to_quiz_key_fn():
    block = _function_block('sampleUnseen')
    assert "keyFn({ q: w.question, gid: w.type })" not in block
    assert "k.endsWith('::' + w.question)" in block


def test_render_grammar_no_longer_calls_submit_checkin():
    block = _function_block('renderGrammar')
    assert 'submitCheckin(' not in block, 'renderGrammar 不再调 submitCheckin（打卡走 checkin-config）'


def test_required_checkin_types_are_locked():
    # vocab 和 grammar 标记 required
    assert "required: true" in APP_JS_SRC
    assert "key: 'vocab'" in APP_JS_SRC
    assert "key: 'grammar'" in APP_JS_SRC
    # renderCheckinConfig 加 disabled 属性
    block = _function_block('renderCheckinConfig')
    assert "requiredKeys" in block
    assert "type=\"checkbox\"" in block
    assert "isRequired ? 'disabled'" in block or "'disabled'" in block
    assert "e.preventDefault()" in block


def test_translation_checkin_priority():
    assert "key: 'translate-en', label: '英译中与从句理解', icon: '📖', route: 'translate-en', required: true" in APP_JS_SRC
    assert "key: 'translate',    label: '中译英',    icon: '🔤', route: 'translate' }" in APP_JS_SRC
    assert "const DEFAULT_CHECKIN_TYPES = ['vocab', 'translate-en', 'cloze']" in APP_JS_SRC
    assert "appendCheckinNextStep(app, 'translate-en')" in _function_block('renderTranslateEn')


def test_optional_checkin_checkbox_updates_active_state():
    """取消可选题型时必须同步 active，否则它仍会进入打卡队列。"""
    block = _function_block('renderCheckinConfig')
    assert "input.addEventListener('change'" in block
    assert "el.classList.toggle('active', input.checked)" in block


# ─── games 模块 ──────────────────────────────────
def test_games_directory_has_five_modules_and_shared():
    games_dir = ROOT / 'site_static' / 'games'
    files = sorted(p.name for p in games_dir.glob('*.js'))
    assert '_shared.js' in files, "缺少 _shared.js"
    for name in ('memory.js', 'wordle.js', 'picture.js', 'builder.js', 'tower.js'):
        assert name in files, f"缺少 {name}"

def test_each_game_exposes_render_function():
    games_dir = ROOT / 'site_static' / 'games'
    expected = {
        'memory.js': 'window.renderMemoryMatch',
        'wordle.js': 'window.renderWordle',
        'picture.js': 'window.renderPictureMatch',
        'builder.js': 'window.renderSentenceBuilder',
        'tower.js': 'window.renderTowerDefense',
    }
    for fname, needle in expected.items():
        src = (games_dir / fname).read_text(encoding='utf-8')
        assert needle in src, f"{fname} 缺少 {needle}"
        assert 'function render' in src, f"{fname} 缺少 render 函数"

def test_shared_exposes_helpers():
    src = (ROOT / 'site_static' / 'games' / '_shared.js').read_text(encoding='utf-8')
    for helper in ('pickGameWords', 'WORD_EMOJI', 'gameShell', 'saveGameResult',
                   'getGameStats', 'buildDistractors', 'showGameFinish'):
        assert helper in src, f"_shared.js 缺少 {helper}"


def test_game_picker_uses_unified_vocab_grade():
    """游戏词池必须使用 content.json 的 grade，不能让 legacy 词绕过难度过滤。"""
    src = (ROOT / 'site_static' / 'games' / '_shared.js').read_text(encoding='utf-8')
    assert 'D.content.items' in src, '游戏词池应从统一 content.json 读取'
    assert "item.type === 'vocab'" in src, '游戏词池只能抽词汇内容'
    assert 'item.grade === levelKey' in src, '游戏词池必须按当前难度对应的 grade 过滤'


def test_picture_game_uses_same_difficulty_pool_and_feedback():
    """看图题的干扰项要同档位，答题后要显示词义，不能只闪过图标。"""
    src = (ROOT / 'site_static' / 'games' / 'picture.js').read_text(encoding='utf-8')
    assert 'requireEmoji: true' in src
    assert 'minLen' in src and 'maxLen' in src, '看图题应限制干扰项长度，增加有效辨析'
    assert 'correct.cn' in src, '答题反馈应显示中文含义'
    assert 'pm-feedback' in src, '答题反馈应有独立呈现区域'

def test_build_copies_games_to_dist():
    """build.py 必须把 games/ 目录整个拷到 dist/assets/games/"""
    dist_games = ROOT / 'site_static' / 'dist' / 'assets' / 'games'
    files = sorted(p.name for p in dist_games.glob('*.js'))
    assert len(files) >= 6, f"dist/assets/games/ 应有 6 个文件, 实际 {files}"
    assert '_shared.js' in files

def test_index_html_includes_all_game_scripts():
    html = (ROOT / 'site_static' / 'build.py').read_text(encoding='utf-8')
    for name in ('_shared.js', 'memory.js', 'wordle.js', 'picture.js',
                 'builder.js', 'tower.js'):
        assert f'games/{name}' in html, f"build.py INDEX_HTML 缺少 games/{name}"

def test_app_routes_cover_all_games():
    src = APP_JS_SRC
    for route in ('game/memory', 'game/wordle', 'game/picture',
                  'game/builder', 'game/tower'):
        assert f"'{route}':" in src, f"路由表缺少 {route}"

def test_home_includes_games_section():
    block = _function_block('renderHome')
    assert 'section-label">🎮 游戏' in block
    for g in ('memory', 'wordle', 'picture', 'builder', 'tower'):
        assert f'#/game/{g}' in block, f"首页游戏区缺少 game/{g} 入口"


def test_builder_uses_shuffled_for_token_lookup():
    """防"选了 tom 显示 than"回归: pool 渲染路径必须从 shuffled 取 token"""
    src = (ROOT / 'site_static' / 'games' / 'builder.js').read_text(encoding='utf-8')
    # 反模式: tokens[i] 用 pool 下标 i 当原序下标 (typo bug)
    assert 'tokens[i]' not in src, (
        "builder.js 不应再用 tokens[i] 作为 pool 按钮 token; "
        "pool 按钮 i 是 shuffled 下标, 应统一用 shuffled[i]"
    )
    # 正向: render 路径必须查 shuffled, 不能从 picked 里读缓存的 .tok
    assert 'shuffled[i]' in src, "pool 渲染/查表仍需从 shuffled 取"
    assert 'shuffled[p.idx]' not in src, (
        "新结构把 picked 改为存纯 idx, 渲染路径统一 shuffled[i]; "
        "若出现 shuffled[p.idx] 说明改回了老的 picked.tok 写法"
    )


def test_wordle_rounds_one_hint_and_shows_guess_cn():
    """防 Wordle 设计回归: 5 个一组 + 预填 1 个随机位置字母 + 每次猜词显示中文"""
    src = (ROOT / 'site_static' / 'games' / 'wordle.js').read_text(encoding='utf-8')
    # 1) 多 round: 有 ROUNDS 计数, 多个 target
    assert 'ROUNDS' in src, "Wordle 应该是多 round (>=3 个单词一组)"
    # 2) 长度桶: 根据 difficulty/随机 选 wordLen
    assert 'LEN_BUCKETS' in src or 'pickRoundLen' in src or 'MIN_LEN' in src, "Wordle 应按难度选词长 bucket"
    # 3) 预填 1 个字母 hint (用户希望至少知道单词中某个字母, 位置随机)
    assert 'pickHints' in src or 'wd-input-hint' in src, "Wordle 应预填 1 个字母 hint"
    # 4) 不强制自动提交: 没有 'filledAll(len) submit(len)' 这种自动提交调用
    assert 'filledAll' not in src, "Wordle 不应再输满自动提交, 改由 Enter/提交按钮触发"
    # 5) 每次猜词显示中文: guessCN / wd-guess-cn
    assert 'guessCN' in src and 'wd-guess-cn' in src, "Wordle 每次猜词后应显示 guess 的中文"


def test_tower_has_config_level_and_polish():
    """防塔防粗糙回归: 配置页 + 升级条 + 美化元素"""
    src = (ROOT / 'site_static' / 'games' / 'tower.js').read_text(encoding='utf-8')
    # 1) 配置页: 速度 + 每波怪物数 独立选择
    assert 'SPEED_PRESETS' in src and 'WAVE_PRESETS' in src, \
        "塔防应提供独立的速度 + 每波怪物数 选择"
    # 2) 升级条: level / xp / kills 状态
    assert 'var level' in src or 'let level' in src
    assert 'xp' in src and 'kills' in src, "塔防应有升级条 (level/xp/kills)"
    # 3) 子弹视觉随等级变化
    assert 'td-bullet-lv' in src or 'bulletPower' in src, \
        "子弹应按等级变化 (尺寸/颜色/动效)"
    # 4) 命中反馈: 爆破/震动/粒子
    assert 'spawnBurst' in src or 'td-shake' in src, \
        "命中应有强化反馈 (粒子/震动)"


def test_flashcard_errors_route_and_helper_refactor():
    """错题本一键复习: 必须有 flashcard-errors 路由 + helper 抽取"""
    src = (ROOT / 'site_static' / 'app.js').read_text(encoding='utf-8')
    # 1) 路由注册
    assert "'flashcard-errors': renderFlashcardErrors" in src, \
        "app.js 路由表缺少 flashcard-errors"
    # 2) 抽取的 helper
    assert 'function runFlashcardSession' in src, \
        "应抽出 runFlashcardSession helper 让两个 flashcard 视图复用"
    assert 'function pickFlashcardWords' in src, \
        "应抽出 pickFlashcardWords helper"
    # 3) 错题本按钮
    assert 'flashcard-errors' in src and '用这些错题复习' in src, \
        "错题本顶部应有 用这些错题复习 按钮"

def test_translate_toast_text_varies_with_score():
    # Toast for 中译英 should not call itself "完全正确" when score < total.
    # Root cause: 0/5 showed "0/5 完全正确" (always appended 完全正确).
    assert "完全正确" in APP_JS_SRC  # still used for per-question allOk result
    # Toast line must conditionally pick 答对 when not all correct
    assert "totalCorrect === sents.length ? ' 完全正确' : ' 答对'" in APP_JS_SRC
    # And must not have the old unconditional variant left over
    assert "完全正确`.toast" not in APP_JS_SRC  # no unconditional toast left

def test_vocab_import_merges_instead_of_overwriting():
    # 粘词表 / OCR 两条路径都覆盖了 progress.custom_vocab, 再次导入会清空历史。
    # 修复: 复用 unionObjects 按 word 去重追加。
    block = _function_block('renderVocabImport')
    # 粘词表保存分支
    assert 'custom_vocab = unionObjects(progress.custom_vocab, parsed' in block
    # OCR 导入分支
    assert 'custom_vocab = unionObjects(progress.custom_vocab, pendingStructured' in block
    # 清空仍然允许
    assert "progress.custom_vocab = []" in block
    # 旧写法 (直接赋值) 不能再出现在保存/导入分支
    save_branch = block.split('vocab-save-btn')[1].split('vocab-clear-btn')[0]
    assert 'progress.custom_vocab = parsed;' not in save_branch


def test_llm_unlock_is_prompted_only_when_ocr_is_requested():
    boot = _function_block('_postBoot')
    vocab_import = _function_block('renderVocabImport')
    assert 'maybePromptUnlock()' not in boot
    assert "openLlmSettingsModal(llmRaw.encrypted ? 'unlock' : 'setup')" in vocab_import

def test_checkin_config_defaults_to_focused_types():
    block = _function_block('renderCheckinConfig')
    assert "checkedSet = new Set([...requiredKeys, ...defaultCheckinTypes()])" in block
    assert "progress.checkin_types : DEFAULT_CHECKIN_TYPES" not in block


def test_checkin_defaults_for_weekday_and_weekend():
    constants = re.search(r"const DEFAULT_CHECKIN_TYPES = .*?;\s*const WEEKEND_CHECKIN_TYPES = .*?;", APP_JS_SRC, re.S)
    assert constants
    script = constants.group() + '\n' + _function_block('defaultCheckinTypes') + '''
const assert = require('assert');
const core = ['vocab', 'translate-en', 'cloze'];
const weekend = [...core, 'phonetic', 'wordform', 'confusable', 'nonfinite'];
assert.deepStrictEqual(defaultCheckinTypes(new Date(2026, 10, 13, 12)), core);
assert.deepStrictEqual(defaultCheckinTypes(new Date(2026, 10, 14, 12)), weekend);
assert.deepStrictEqual(defaultCheckinTypes(new Date(2026, 10, 15, 12)), weekend);
assert.deepStrictEqual(defaultCheckinTypes(new Date(2026, 10, 16, 12)), core);
assert(!weekend.includes('translate'));
'''
    subprocess.run(['node', '-e', script], check=True, capture_output=True, text=True)

def test_undo_today_checkin_helper_present():
    src = APP_JS_SRC
    # 撤销函数 + 两个入口 (checkin-config + home) + 绑定都到位
    assert "function undoTodayCheckin()" in src
    assert 'id="checkin-undo"' in src
    assert 'id="home-undo"' in src
    # 防御: 找不到今天的 checkin 应当直接 return, 不抛
    assert "if (i === -1) return false" in src
    # 删除后按剩余日期统一重算 streak，避免断档仍沿用旧值
    assert "refreshCheckinStats(progress);" in src


def test_checkin_stats_use_local_dates_and_recalculate_streak():
    assert 'getFullYear()' in APP_JS_SRC
    assert 'function refreshCheckinStats(p)' in APP_JS_SRC
    assert 'refreshCheckinStats(out)' in APP_JS_SRC
    assert 'new Date(`${dates[i]}T00:00:00`)' in APP_JS_SRC

def test_render_preposition_uses_combined_pool():
    # 用户反馈"每天重复同一题": 之前 renderPreposition 只用 prepositions 一项 (46 道),
    # 现合并 4 个 prepositions 相关 grammar item, 池子从 46 -> 61, 多样性显著提升.
    block = _function_block('renderPreposition')
    assert "['prepositions', 'prep_time', 'prep_place', 'prep_combined', 'curr_prepositions']" in block
    # 不能回退到只用一个 grammar item
    assert "const prepG = D.grammar.find(g => g.id === 'prepositions');" not in block
    # 题干不能直接 map prepG.练习, 而是用 items 合并
    assert "items.map(g => (g.练习 || [])" in block

def test_preposition_options_normalize_case():
    # 根因: 答案 "By" 大写, 干扰项 "at"/"over"/"out of" 小写, 一眼看出.
    # 修法: 生成选项时全统一小写, 并在 correct/判分时也走小写 (a: normA).
    block = _function_block('renderPreposition')
    assert "const normA = q.a.toLowerCase()" in block
    assert "return { ...q, a: normA, options: opts }" in block
    # pool 也小写
    assert "pool.filter(p => p.toLowerCase() !== normA).map(p => p.toLowerCase())" in block

def test_unfamiliar_words_feature_present():
    # 数据字段
    assert 'unfamiliar_words: []' in APP_JS_SRC
    # 渲染卡片
    assert 'function renderUnfamiliarCard()' in APP_JS_SRC
    # 增/删 helper
    assert 'function addUnfamiliarWords(' in APP_JS_SRC
    assert 'function removeUnfamiliarWord(' in APP_JS_SRC
    # 默认 progress 里加过
    assert "unknown_words: []" not in APP_JS_SRC  # 没有写错名字
    # home 卡片调用: 必须放在 '工具' section 之后 (用户要求挪到工具里)
    block = _function_block('renderHome')
    assert 'renderUnfamiliarCard()' in block
    pos_card = block.index('renderUnfamiliarCard()')
    pos_tool = block.index('🛠 工具')
    assert pos_card > pos_tool, 'unfamiliar card should be after 工具 section'
    # home 末尾绑定事件
    assert "inputEl.addEventListener('keydown'" in block

def test_auth_login_routes_and_helpers():
    # 路由表
    assert "'login': renderLogin" in APP_JS_SRC
    assert "'logout': renderLogout" in APP_JS_SRC
    # auth helpers
    for fn in ['signUpWithEmail', 'signInWithEmail', 'signOutAuth',
               'loadProgressFromAuth', 'saveProgressToAuth',
               'maybeImportLegacyData', 'refreshAuthSession', 'subscribeAuth']:
        assert f'function {fn}' in APP_JS_SRC, f'missing {fn}'
    # sync 分支: 有 auth session 时走 user_progress 表
    assert 'loadProgressFromAuth(userId)' in APP_JS_SRC
    assert 'saveProgressToAuth(userId)' in APP_JS_SRC
    # 旧 progress 表路径保留 (兜底)
    assert "from('progress').upsert" in APP_JS_SRC
    # 下载方向也必须读 user_progress（否则邮箱用户点"从云端下载"拉不到手机写入的数据）
    pull_block = _function_block('syncFromSupabase')
    assert 'loadProgressFromAuth(' in pull_block, "syncFromSupabase 未读取 user_progress，邮箱用户下载会漏数据"
    # profile 页: 账号登录卡片必须在选择头像之前 (用户提过一次找不到)
    block = _function_block('renderProfile')
    assert 'href="#/login"' in block
    assert 'href="#/logout"' in block
    pos_login = block.index('<div class="card">\n          <div class="card-title">账号登录</div>')
    pos_avatar = block.index('<div class="card">\n          <div class="card-title">选择头像</div>')
    assert pos_login < pos_avatar, '账号登录 必须在 选择头像 之前'
    # 启动时刷新 session
    assert 'refreshAuthSession().then' in APP_JS_SRC

def test_auth_password_change_and_reset():
    # 修改密码入口: profile 有按钮 + 函数
    assert "function openChangePasswordModal()" in APP_JS_SRC
    assert 'id="profile-change-pw"' in APP_JS_SRC
    # 用旧密码 reauth + updateUser (双保险)
    assert "signInWithPassword({ email, password: oldPw })" in APP_JS_SRC
    assert "sb.auth.updateUser({ password: newPw })" in APP_JS_SRC
    # 忘记密码: login 页面有入口, 调用 resetPasswordForEmail
    assert 'id="login-forgot"' in APP_JS_SRC
    assert "sb.auth.resetPasswordForEmail(email" in APP_JS_SRC
    # 错误提示让用户知道是 SMTP 问题
    assert "Supabase SMTP 已配置" in APP_JS_SRC


# ─── 白屏根因修复 (render() 必须兜底) ────────────────────────
def test_render_function_has_try_catch():
    """render() 必须 try/catch fn(app) — 否则子路由 throw 会留下 innerHTML='' 的白屏卡片。"""
    block = _function_block('render')
    assert 'try {' in block, "render() 缺少 try (throw 会让 app.innerHTML 永远空白, 即 '白屏')"
    assert 'fn(app, r.params);' in block, "render() 没调用 fn(app, r.params)"
    assert 'catch' in block, "render() 缺少 catch"
    # 兜底必须给出可见的"重试/回首页"按钮
    assert 'location.reload' in block, "render() 兜底缺少重新加载按钮"
    assert '#/home' in block, "render() 兜底缺少回首页链接"


def test_render_guards_missing_D():
    """D (CHECKIN_DATA) 未加载时, render() 不能继续走 fn(app) — 那样会立刻 throw 然后落进 catch 显示通用错误,
    但用户更需要明确告知'题库没加载到'。"""
    block = _function_block('render')
    assert 'if (!D)' in block, "render() 缺少 D 未加载守卫"
    assert 'data.js' in block or '题库没加载' in block, (
        "render() 缺少明确的 data.js 加载失败提示文案"
    )


def test_postboot_rendersafely():
    """_postBoot() 直接调 renderHome(app) 而不走 render(), 必须独立 try/catch 否则照样白屏。"""
    block = _function_block('_postBoot')
    assert 'renderHome(app)' in block, "_postBoot 没调 renderHome"
    # 必须 try 包住
    assert 'try { renderHome(app); }' in block or 'try{renderHome(app);}' in block, (
        "_postBoot 调 renderHome 没 try/catch, 失败仍白屏"
    )


def test_signup_redirect_preserves_app_subpath():
    """邮件确认 redirect 必须保留 hash (#/login)。origin + pathname 会丢 hash, 邮件链接一律落到子路径根, login 页签进不去。
    修复: pathname 强保留 + 手动拼 '#/login'。"""
    block = _function_block('signUpWithEmail')
    assert "'#/login'" in block, "signUpWithEmail 末尾手动拼 '#/login' 被丢"
    assert 'basePath' in block or 'pathname.replace' in block, "signUpWithEmail 没保留 pathname 子路径"
    # 不能仍用 origin+pathname+'#/login' 这种丢 hash 的写法
    assert "window.location.origin + window.location.pathname + '#/login'" not in block, (
        "signUpWithEmail 仍用 origin+pathname+'#/login' (会丢 hash)"
    )


# ─── 云端手动同步入口 (⬇️ 下载 / ⬆️ 上传) ─────────────────────
def test_profile_has_explicit_pull_and_push_buttons():
    """profile 页面必须有「从云端下载」和「上传到云端」两个明确方向的按钮 —
    旧版本「立即同步」不分方向, 用户看不出是拉还是推。"""
    app = APP_JS_SRC
    assert 'profile-pull-cloud' in app, "缺少「从云端下载」按钮 id"
    assert 'profile-push-cloud' in app, "缺少「上传到云端」按钮 id"
    # 不能仍用「profile-sync-now」当作入口 (排除旧不一致命名)
    assert "id=\"profile-sync-now\" class=\"btn-sm profile-sync-now\"" not in app, "旧「立即同步」按钮还在, 要拆成两个方向"

    # 文案必须明显区分方向
    for label in ('从云端下载', '上传到云端'):
        assert label in app, f"按钮文案缺少「{label}」"

    # handler 必须分别调用 syncFromSupabase / syncToSupabaseNow
    assert '_doPull' in app, "pull handler 未命名 _doPull"
    assert '_doPush' in app, "push handler 未命名 _doPush"


def test_pull_handler_calls_syncFromSupabase_only():
    """⬇️ 下载按钮必须只调 syncFromSupabase, 不能顺带又推一次。"""
    # 找到 _doPull 函数体
    m = re.search(r'async function _doPull\(\)\s*\{(.+?)^\s*\}', APP_JS_SRC, re.DOTALL | re.MULTILINE)
    assert m, "_doPull 函数体找不到"
    body = m.group(1)
    assert 'syncFromSupabase' in body, "_doPull 必须调 syncFromSupabase"
    assert 'syncToSupabaseNow' not in body, "_doPull 误推了云端 (用户期望是只下载)"


def test_push_handler_calls_syncToSupabaseNow_only():
    """⬆️ 上传按钮必须只调 syncToSupabaseNow, 不能先拉再推。"""
    m = re.search(r'async function _doPush\(\)\s*\{(.+?)^\s*\}', APP_JS_SRC, re.DOTALL | re.MULTILINE)
    assert m, "_doPush 函数体找不到"
    body = m.group(1)
    assert 'syncToSupabaseNow' in body, "_doPush 必须调 syncToSupabaseNow"
    assert 'syncFromSupabase' not in body, "_doPush 误下载了 (用户期望只上传)"


def test_sync_buttons_show_last_sync_time():
    """profile 必须显示上次同步时间, 让用户判断按钮是否起效。"""
    assert 'profile-last-sync' in APP_JS_SRC, "缺上次同步时间显示节点 id"
    assert '_updated_at' in APP_JS_SRC, "缺 _updated_at 字段 (已有, 这里防退化)"


# ─── 不熟悉的词跨设备同步 (mergeProgress 必须包含 unfamiliar_words) ──
def test_mergeProgress_handles_unfamiliar_words():
    """mergeProgress 必须 union remote.unfamiliar_words + local.unfamiliar_words,
    否则 saveProgress → syncToSupabaseNow 走 Object.assign(defaultProgress(), merged) 会把
    录入的不熟词清回 [], 录入一次同步即丢失.
    """
    block = _function_block('mergeProgress')
    assert 'unfamiliar_words' in block, (
        "mergeProgress 未处理 unfamiliar_words: 跨设备同步时会被 defaultProgress() 默认值 [] 覆盖, "
        "录入一次后立刻丢"
    )
    # 必须用 union (新加的比旧更全), 不能是赋值/覆盖
    assert 'unionObjects(remote.unfamiliar_words' in block, (
        "unfamiliar_words 没用 unionObjects 按 word 去重合并, 会被最后一个参数覆盖掉"
    )


def test_defaultProgress_has_unfamiliar_words_key():
    """defaultProgress 必须包含 unfamiliar_words: [] 默认值, 否则 _persistNow 等路径序列化漏字段。"""
    block = _function_block('defaultProgress')
    assert 'unfamiliar_words' in block, "defaultProgress 缺 unfamiliar_words 默认值字段"


def test_addUnfamiliarWords_triggers_save():
    """录入不熟词必须 saveProgress() (→ 本地 + 300ms 后云端), 否则跨设备看不到。"""
    block = _function_block('addUnfamiliarWords')
    assert 'saveProgress()' in block, "addUnfamiliarWords 没 saveProgress, 录入不写盘"


# ─── 打卡切后台恢复 (RIDEER 20260809181915) ─────────────────────
# 1) 当日题目确定化: seed = 日期+题型+难度, 重载后同一套题
def test_seeded_rng_infrastructure_present():
    """必须有可播种 PRNG + makeSeed, 且 shuffle 走 rand() (可替换随机源)。"""
    assert 'function seededRandom' in APP_JS_SRC, "缺 seededRandom (可播种 PRNG)"
    assert 'function mulberry32' in APP_JS_SRC, "缺 mulberry32"
    assert 'function makeSeed' in APP_JS_SRC, "缺 makeSeed (seed 构造)"
    block = _function_block('shuffle')
    assert 'rand()' in block, "shuffle 未接入 rand(), seed 无法生效"


def test_each_checkin_entry_sets_seed():
    """打卡题型入口必须各自设置 seed, 同一天重载题目一致。"""
    expected = {
        'generateDailyTask': "makeSeed('daily')",
        'renderTense': "makeSeed('tense')",
        'renderPreposition': "makeSeed('preposition')",
        'renderQuiz': "makeSeed('quiz')",
        'renderTranslate': "makeSeed('translate')",
        'renderDictation': "makeSeed('dictation')",
        'renderCloze': "makeSeed('cloze')",
    }
    for fn, marker in expected.items():
        block = _function_block(fn)
        assert marker in block, f"{fn} 未设置 seed (缺 {marker})"
    # 4 个失分点专项共用 renderDrill, seed 由 type 派生 (每个题型一个独立序列)
    drill = _function_block('renderDrill')
    assert 'makeSeed(type)' in drill, "renderDrill 未按 type 设置 seed"


def test_translate_en_sets_seed():
    """英译中(#/translate-en)也要设置 seed，否则刷新换题且答案回填错位。"""
    block = _function_block('renderTranslateEn')
    assert "makeSeed('translate_en')" in block, "renderTranslateEn 未设置 seed"


# ─── 失分点专项（语音辨析/词形变化/易混词辨析/非谓语动词/完形填空）─────
DRILL_ROUTES = {
    'phonetic': 'renderPhonetic',
    'wordform': 'renderWordform',
    'confusable': 'renderConfusable',
    'nonfinite': 'renderNonfinite',
    'cloze': 'renderCloze',
}


def test_drill_routes_are_registered():
    for route, fn in DRILL_ROUTES.items():
        assert f"function {fn}" in APP_JS_SRC, f"缺 {fn}"
        assert re.search(r"'%s'\s*:\s*%s" % (route, fn), APP_JS_SRC), \
            f"路由 {route} 未注册到 {fn}"


def test_drill_mcq_types_reuse_render_mcq():
    """4 个失分点专项复用 renderMCQ，避免各写一套判分/错题逻辑。"""
    for fn in ('renderPhonetic', 'renderWordform', 'renderConfusable', 'renderNonfinite'):
        block = _function_block(fn)
        assert 'renderDrill(app, ' in block, f"{fn} 应转调 renderDrill"
    drill = _function_block('renderDrill')
    assert 'renderMCQ(app, spec.title, questions' in drill, "renderDrill 应复用 renderMCQ"
    assert 'promptLabel: spec.promptLabel' in drill, "题面标签要按题型区分(不能都说'看英文选中文')"
    assert 'progress.wrong_grammar.push' in drill, "失分点专项错题要进错题本"


def test_passage_fill_uses_shared_word_bank_and_inline_text_inputs():
    block = _function_block('renderCloze')
    assert 'buildClozeStem(passage.passage, questions)' in block
    assert "makeSeed('cloze')" in block
    assert 'passage.blanks' in block
    assert 'progress.wrong_grammar.push' in block
    assert "appendCheckinNextStep(app, 'cloze')" in block
    assert 'inputs[invalid].focus()' in block
    assert 'passageAnswerMatches(q, picks[i])' in block
    assert 'if (submitted) return' in block
    slot = _function_block('clozeSlotHtml')
    assert 'type="text"' in slot and 'required' in slot
    assert 'type="radio"' not in block and 'clozeQuestionHtml' not in APP_JS_SRC
    assert 'q.a' not in slot and 'q.hint' not in slot and 'placeholder=' not in slot
    assert 'D.passage_fill_questions' in _function_block('clozePool')
    assert 'passageWordBank(passage)' in block
    assert block.index('passage-word-bank-title') < block.index('buildClozeStem(passage.passage, questions)')
    assert 'wordBank.map' in block


def test_passage_fill_is_a_locked_default_every_day():
    catalogue = APP_JS_SRC.split('const CHECKIN_TYPES = [', 1)[1].split('];', 1)[0]
    cloze = next(line for line in catalogue.splitlines() if "key: 'cloze'" in line)
    assert "label: '短文填空'" in cloze and 'required: true' in cloze
    assert '完形填空' not in _function_block('renderHome')


def test_mcq_prompt_label_is_overridable():
    """失分点专项的题面不是翻译，不能沿用'看英文选中文'。"""
    mcq = _function_block('renderMCQ')
    assert 'q.promptLabel ||' in mcq, "renderMCQ 未支持 q.promptLabel 覆盖"


def test_home_lists_drill_routes_with_counts():
    block = _function_block('renderHome')
    for route in DRILL_ROUTES:
        assert f'href="#/{route}"' in block, f"首页缺少 {route} 入口"
    counts = _function_block('sectionCounts')
    assert 'drillPool(key).length' in counts, "首页题量角标要按难度走 drillPool"
    assert 'clozePool().length' in counts, "首页完形篇数要走 clozePool"


def test_errors_view_groups_drill_wrong_answers():
    block = _function_block('renderErrors')
    assert 'DRILL_TYPES.includes(e.type)' in block, "错题本未按失分点专项归组"
    assert 'checkinTypeLabel(e.type)' in block, "错题本未显示题型名"


# 真实执行 PRNG：验证"同 seed 同序列、异 seed 异序列、shuffle 同 seed 同排列"
# （这是"重载后同一套题 + 选项顺序稳定可回填"的数学基础）。
_RNG_NODE_TEMPLATE = r'''
const fs = require('fs');
const src = fs.readFileSync('site_static/app.js', 'utf8');
function extractFn(name) {
  const i = src.indexOf('function ' + name);
  if (i < 0) throw new Error('missing ' + name);
  const start = src.indexOf('{', i);
  let depth = 1, j = start + 1;
  while (depth > 0 && j < src.length) { if (src[j]==='{') depth++; if (src[j]==='}') depth--; j++; }
  return src.slice(i, j);
}
globalThis.mulberry32 = new Function('return (' + extractFn('mulberry32') + ')')();
globalThis.hashStr = new Function('return (' + extractFn('hashStr') + ')')();
globalThis.seededRandom = new Function('return (' + extractFn('seededRandom') + ')')();
const out = {};
const a = seededRandom('2026-08-14::quiz::medium');
const b = seededRandom('2026-08-14::quiz::medium');
out.same_seed_same_seq = (() => { for (let i=0;i<20;i++) if (a() !== b()) return false; return true; })();
const c = seededRandom('2026-08-15::quiz::medium');
out.diff_seed_diff_seq = (() => { for (let i=0;i<20;i++) if (a() !== c()) return true; return false; })();
out.hash_deterministic = hashStr('abc') === hashStr('abc');
out.hash_sensitive = hashStr('abc') !== hashStr('abd');
const m1 = mulberry32(42), m2 = mulberry32(42);
out.mulberry_deterministic = (() => { for (let i=0;i<10;i++) if (m1() !== m2()) return false; return true; })();
const makeShuffle = new Function('rand', 'return (' + extractFn('shuffle') + ')');
const s1 = makeShuffle(seededRandom('2026-08-14::quiz::medium'))([1,2,3,4,5,6,7,8]);
const s2 = makeShuffle(seededRandom('2026-08-14::quiz::medium'))([1,2,3,4,5,6,7,8]);
out.shuffle_deterministic = JSON.stringify(s1) === JSON.stringify(s2);
console.log(JSON.stringify(out));
'''


def _run_rng_node():
    import subprocess
    r = subprocess.run(['node', '-e', _RNG_NODE_TEMPLATE], capture_output=True,
                       text=True, cwd=str(ROOT))
    assert r.returncode == 0, f"node 执行失败: {r.stderr}"
    return json.loads(r.stdout.strip())


def test_seeded_rng_deterministic():
    """真实执行 PRNG：同 seed 同序列、异 seed 异序列、shuffle 同 seed 同排列。"""
    out = _run_rng_node()
    assert out['same_seed_same_seq'] is True, "同 seed 序列不一致"
    assert out['diff_seed_diff_seq'] is True, "不同 seed 序列未变化"
    assert out['hash_deterministic'] is True, "hashStr 不确定"
    assert out['hash_sensitive'] is True, "hashStr 不敏感"
    assert out['mulberry_deterministic'] is True, "mulberry32 不确定"
    assert out['shuffle_deterministic'] is True, "shuffle 同 seed 排列不一致"


# 2) 跨天去重: 最近 7 天出现过的题/词优先避开
def test_recent_seen_mechanism_present():
    """defaultProgress 必须有 recent_seen 默认值 + markSeen/recentSeenKeys 助手。"""
    block = _function_block('defaultProgress')
    assert 'recent_seen' in block, "defaultProgress 缺 recent_seen 默认值"
    assert 'function markSeen' in APP_JS_SRC, "缺 markSeen (提交时记录已出现)"
    assert 'function recentSeenKeys' in APP_JS_SRC, "缺 recentSeenKeys (最近 N 天去重查询)"


def test_dedup_hooks_at_every_submit_point():
    """vocab/grammar/quiz/tense/prep/translate/dictation 提交时都要 markSeen。"""
    assert 'markSeen(' in _function_block('renderVocab'), "vocab 提交点缺 markSeen"
    assert 'markSeen(' in _function_block('renderGrammar'), "grammar 提交点缺 markSeen"
    assert 'markSeen(' in _function_block('renderMCQ'), "quiz/tense/prep 共用提交点缺 markSeen"
    assert 'markSeen(' in _function_block('renderTranslate'), "translate 提交点缺 markSeen"
    assert 'markSeen(' in _function_block('renderDictation'), "dictation 提交点缺 markSeen"


# 3) 草稿快照 + 自动恢复
def test_draft_snapshot_helpers_present():
    """必须有 DRAFT_KEY + save/collect/load/clear/restore 全套助手。"""
    assert "DRAFT_KEY" in APP_JS_SRC, "缺 DRAFT_KEY"
    for fn in ('saveDraft', 'collectAnswers', 'loadDraft', 'clearDraft', 'restoreAnswers'):
        assert f'function {fn}' in APP_JS_SRC, f"缺 {fn}()"
    persist = _function_block('_persistNow')
    assert 'saveDraft' in persist, "_persistNow 未联动 saveDraft (切后台不落草稿)"
    mixed = _function_block('finishMixedCheckin')
    assert 'clearDraft' in mixed, "finishMixedCheckin 未清草稿 (完成后残留)"


def test_auto_restore_guard_in_render():
    """render() 必须有一次性自动恢复 guard (didAutoRestore) 和回填逻辑。"""
    block = _function_block('render')
    assert 'didAutoRestore' in block, "render 缺 didAutoRestore 一次性恢复 guard"
    assert 'restoreAnswers' in block, "render 缺 restoreAnswers 回填调用"


def test_recent_avoiding_pool_stable_within_today():
    """当天抽题必须忽略今天的记录：vocab 点下一个即 markSeen，
    若不过滤，刷新恢复重建 currentTask 时候选池变化会导致换题。"""
    pool = _function_block('recentAvoidingPool')
    assert 'recentSeenKeys(7, true)' in pool or 'recentSeenKeys(7,true)' in pool, \
        "当天内抽题必须忽略今天的记录 (excludeToday)"
    keys = _function_block('recentSeenKeys')
    assert 'excludeToday' in keys, "recentSeenKeys 缺 excludeToday 参数"


def test_advance_checkin_plan_advances_draft():
    """提交完成必须把草稿推进到下一题型：否则提交后刷新会重抽已完成题型
    （quiz/tense/prep 权重变化尤其会换题）。"""
    block = _function_block('advanceCheckinPlan')
    assert 'routeForCheckinType(next)' in block, "advanceCheckinPlan 未把草稿推进到下一题型"
    assert 'answers: []' in block, "推进草稿时未清空答案"


def test_save_draft_keeps_advanced_route_after_submit():
    """提交后（草稿已推进）pagehide 保存不得用旧 URL 拉回已完成题型：
    否则刷新恢复时重抽已完成题型。"""
    block = _function_block('saveDraft')
    assert "includes(route)" in block, "saveDraft 未防止已完成题型被旧 URL 拉回"


# ─── 同步删除语义行为测试 (RIDEER 20260813235639) ─────────────
# 用 node 执行 app.js 里真实的 mergeProgress，验证删除标记不被 union 复活。
_MERGE_NODE_TEMPLATE = r'''
const fs = require('fs');
const src = fs.readFileSync('site_static/app.js', 'utf8');
const i = src.indexOf('function mergeProgress', 0);
const start = src.indexOf('{', i);
let depth = 1, j = start + 1;
while (depth > 0 && j < src.length) {
  if (src[j] === '{') depth++;
  if (src[j] === '}') depth--;
  j++;
}
const mergeProgress = new Function('return (' + src.slice(i, j) + ')')();
const today = '2026-08-13';
const KEY = '2026-08-13|quiz';
const out = {};
// 1) 撤销打卡：本地已删 + 删除标记，云端旧记录不得复活
out.undo = mergeProgress(
  { checkins: [], _deleted: { checkins: { [KEY]: true } }, _updated_at: '2026-08-13T10:00:00Z' },
  { checkins: [{ date: '2026-08-13', types: ['quiz'], score: '1/10' }], _updated_at: '2026-08-13T09:00:00Z' }
).checkins.length;
// 2) 完成打卡：本地删 plan + 标记，云端旧 plan 不得复活
const m2 = mergeProgress(
  { _deleted: { plan: true }, _updated_at: '2026-08-13T10:00:00Z' },
  { daily_checkin_plan: { date: '2026-08-13', queue: ['quiz'], completed: [] }, _updated_at: '2026-08-13T09:00:00Z' }
);
out.plan = m2.daily_checkin_plan ? true : false;
// 3) 解绑设备：本地已解绑 + 标记（ISO 时间戳），云端不得复活
out.unbind = JSON.stringify(mergeProgress(
  { bound_devices: ['AAA'], _deleted: { bound_devices: { BBB: '2026-08-13T10:00:00Z' } }, _updated_at: '2026-08-13T10:00:00Z' },
  { bound_devices: ['AAA', 'BBB'], _updated_at: '2026-08-13T09:00:00Z' }
).bound_devices);
// 4) 撤销后重新打卡（当天标记已清）：新记录必须保留
out.redo = mergeProgress(
  { checkins: [{ date: '2026-08-13', types: ['quiz'], score: '9/10' }], _deleted: { checkins: {} }, _updated_at: '2026-08-13T11:00:00Z' },
  { checkins: [], _updated_at: '2026-08-13T09:00:00Z' }
).checkins.length;
// 5) 设置字段防回归：本地较旧时云端设置仍然生效
const m5 = mergeProgress(
  { difficulty: 'easy', _updated_at: '2026-08-13T08:00:00Z' },
  { difficulty: 'hard', _updated_at: '2026-08-13T09:00:00Z' }
);
out.settings = m5.difficulty;
// 6) 真实时序：撤销已上传 tombstone，当天补打（新记录带 created_at）必须保留
out.redo_with_tombstone = mergeProgress(
  { checkins: [{ date: '2026-08-13', created_at: '2026-08-13T11:00:00Z', types: ['quiz'], score: '9/10' }], _deleted: { checkins: {} }, _updated_at: '2026-08-13T11:00:00Z' },
  { checkins: [], _deleted: { checkins: { [KEY]: '2026-08-13T09:00:00Z' } }, _updated_at: '2026-08-13T09:00:00Z' }
).checkins.length;
// 7) 真实时序：昨日完成打卡已上传 plan tombstone，今日新 plan（带 created_at）必须保留
const m7 = mergeProgress(
  { _deleted: {}, daily_checkin_plan: { date: '2026-08-13', created_at: '2026-08-13T19:00:00Z', queue: ['vocab', 'quiz'], completed: [] }, _updated_at: '2026-08-13T19:00:00Z' },
  { _deleted: { plan: '2026-08-12T20:00:00Z' }, _updated_at: '2026-08-12T20:00:00Z' }
);
out.next_plan = m7.daily_checkin_plan ? true : false;
// 8) 真实时序：解绑已上传 tombstone，重新绑定（_updated_at 更新）后设备必须保留
out.rebind = JSON.stringify(mergeProgress(
  { bound_devices: ['AAA', 'BBB'], _deleted: {}, _updated_at: '2026-08-13T11:00:00Z' },
  { bound_devices: ['AAA'], _deleted: { bound_devices: { BBB: '2026-08-13T09:00:00Z' } }, _updated_at: '2026-08-13T09:00:00Z' }
).bound_devices);
// 9) 同日完成→撤销→重新开始：plan tombstone 早于新 plan created_at，必须保留
const m9 = mergeProgress(
  { _deleted: {}, daily_checkin_plan: { date: '2026-08-13', created_at: '2026-08-13T10:30:00Z', queue: ['quiz'], completed: [] }, _updated_at: '2026-08-13T10:30:00Z' },
  { _deleted: { plan: '2026-08-13T08:00:00Z' }, _updated_at: '2026-08-13T08:00:00Z' }
);
out.same_day_plan = m9.daily_checkin_plan ? true : false;
console.log(JSON.stringify(out));
'''


def _run_merge_node():
    import subprocess
    r = subprocess.run(['node', '-e', _MERGE_NODE_TEMPLATE], capture_output=True,
                       text=True, cwd=str(ROOT))
    assert r.returncode == 0, f"node 执行失败: {r.stderr}"
    return json.loads(r.stdout.strip())


def test_merge_deletion_semantics():
    """撤销/完成打卡/解绑在合并后必须保持删除；重新打卡不被误删；设置回归不破坏。"""
    out = _run_merge_node()
    assert out['undo'] == 0, f"撤销后云端记录复活: {out['undo']}"
    assert out['plan'] is False, "完成打卡后 plan 幽灵复活"
    assert out['unbind'] == '["AAA"]', f"解绑设备被复活: {out['unbind']}"
    assert out['redo'] == 1, f"重新打卡被删除标记误删: {out['redo']}"
    assert out['settings'] == 'hard', "设置字段新者胜回归"


def test_merge_deletion_tombstone_timestamp_flow():
    """真实时序：云端残留 tombstone 时，重建的记录/计划/重绑设备必须保留（时间戳比较）。"""
    out = _run_merge_node()
    assert out['redo_with_tombstone'] == 1, f"云端残留 tombstone 时补打被误删: {out['redo_with_tombstone']}"
    assert out['next_plan'] is True, f"昨日 plan tombstone 把今日新 plan 置空: {out['next_plan']}"
    assert out['rebind'] == '["AAA","BBB"]', f"云端残留 tombstone 时重绑设备被移除: {out['rebind']}"
    assert out['same_day_plan'] is True, f"同日重开的 plan 被 tombstone 置空: {out['same_day_plan']}"


def test_deleted_field_and_vendor_banner_present():
    """defaultProgress 必须有 _deleted；index.html 必须引用本地 vendor；app.js 必须有同步失败提示条。"""
    block = _function_block('defaultProgress')
    assert '_deleted' in block, "defaultProgress 缺 _deleted 删除标记字段"
    build = (ROOT / 'site_static' / 'build.py').read_text(encoding='utf-8')
    assert 'assets/vendor/supabase.min.js' in build, "build.py 未引用本地 vendor supabase"
    assert '云同步暂不可用' in APP_JS_SRC, "app.js 缺同步失败提示条文案"


# ─── 闪卡复习优先不熟词行为测试 (RIDEER 20260830121603) ─────────
_FLASHCARD_NODE_TEMPLATE = r'''
const fs = require('fs');
const src = fs.readFileSync('site_static/app.js', 'utf8');
function extract(fname) {
  const i = src.indexOf('function ' + fname, 0);
  if (i === -1) throw new Error('not found: ' + fname);
  const start = src.indexOf('{', i);
  let depth = 1, j = start + 1;
  while (depth > 0 && j < src.length) {
    if (src[j] === '{') depth++;
    if (src[j] === '}') depth--;
    j++;
  }
  return src.slice(i, j);
}
const words = [
  { word: 'apple', cn: '苹果', topic: 'T', pron: '', example: '', hide: 'cn' },
  { word: 'banana', cn: '香蕉', topic: 'T', pron: '', example: '', hide: 'cn' },
  { word: 'cat', cn: '猫', topic: 'T', pron: '', example: '', hide: 'cn' },
  { word: 'dog', cn: '狗', topic: 'T', pron: '', example: '', hide: 'cn' },
  { word: 'egg', cn: '蛋', topic: 'T', pron: '', example: '', hide: 'cn' },
  { word: 'fish', cn: '鱼', topic: 'T', pron: '', example: '', hide: 'cn' },
];
const allWords = () => words;
const sample = (arr, n) => arr.slice(0, n);
const getDifficultyCfg = () => ({ flashcard_count: 3, block_topics: [], extra_block: [] });
const D = { simple_words: [], difficulty_config: {} };
const progress = {
  school_grade: '',
  vocab_mastered: [],
  unfamiliar_words: [{ word: 'banana', added_at: '2026-08-29' }],
  wrong_words: [{ word: 'cat', date: '2026-08-29' }],
  card_states: {},
  word_stats: {
    apple: { total: 5, correct: 5, wrong: 0, first_seen: '2026-08-01' },
  },
  recent_seen: [],
  question_seen_count: {},
  wrong_grammar: [],
};
const isWordWellKnown = new Function('return (' + extract('isWordWellKnown') + ')')();
const pick = new Function('allWords','sample','getDifficultyCfg','progress','D','isWordWellKnown',
  'return (' + extract('pickFlashcardWords') + ');')(allWords, sample, getDifficultyCfg, progress, D, isWordWellKnown);
const picks = pick().map(w => w.word);
const out = {
  picks,
  hasUnfamiliar: picks.includes('banana'),
  hasWrong: picks.includes('cat'),
  hasWellKnown: picks.includes('apple'),
  wellKnownJudge: isWordWellKnown('apple'),
  freshJudge: isWordWellKnown('dog'),
};
console.log(JSON.stringify(out));
'''


def _run_flashcard_node():
    import subprocess
    r = subprocess.run(['node', '-e', _FLASHCARD_NODE_TEMPLATE], capture_output=True,
                       text=True, cwd=str(ROOT))
    assert r.returncode == 0, f"node 执行失败: {r.stderr}"
    return json.loads(r.stdout.strip())


def test_flashcard_prioritizes_unfamiliar_words():
    """闪卡复习必须优先不熟词/错词，熟练词在普通池充足时不入选。"""
    out = _run_flashcard_node()
    assert out['hasUnfamiliar'], f"不熟词未入选: {out['picks']}"
    assert out['hasWrong'], f"错词未入选: {out['picks']}"
    assert not out['hasWellKnown'], f"熟练词不应入选: {out['picks']}"
    assert out['wellKnownJudge'] is True, "correct>=3 且无错题应判为熟练"
    assert out['freshJudge'] is False, "未熟练词不应判为熟练"


def test_flashcard_pick_uses_unfamiliar_sources():
    """pickFlashcardWords 必须引用不熟词/错词本/FSRS 到期，且有熟练判定函数。"""
    block = _function_block('pickFlashcardWords')
    assert 'unfamiliar_words' in block, "未引用孩子标记的不熟词"
    assert 'wrong_words' in block, "未引用错词本"
    assert 'card_states' in block, "未引用 FSRS 到期卡"
    assert 'isWordWellKnown' in block, "未调用熟练判定"
    assert 'function isWordWellKnown' in APP_JS_SRC, "缺 isWordWellKnown 函数"


# ─── 闪卡复习方向设置行为测试 (RIDEER 20260830122041) ─────────
_FLASHCARD_FACES_NODE_TEMPLATE = r'''
const fs = require('fs');
const src = fs.readFileSync('site_static/app.js', 'utf8');
function extract(fname) {
  const i = src.indexOf('function ' + fname, 0);
  if (i === -1) throw new Error('not found: ' + fname);
  const start = src.indexOf('{', i);
  let depth = 1, j = start + 1;
  while (depth > 0 && j < src.length) {
    if (src[j] === '{') depth++;
    if (src[j] === '}') depth--;
    j++;
  }
  return src.slice(i, j);
}
const escapeHtml = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[c]));
const faces = new Function('escapeHtml','rand',
  'return (' + extract('flashcardFaces') + ');')(escapeHtml, () => 0.9);
const w = { word: 'apple', cn: '苹果', pron: '/ˈæpl/' };
const cn2en = faces(w, 'cn2en', () => 0.9);
const en2cn = faces(w, 'en2cn', () => 0.9);
const mixedA = faces(w, 'mixed', () => 0.4);   // < 0.5 → 英译中
const mixedB = faces(w, 'mixed', () => 0.8);   // >= 0.5 → 中译英
console.log(JSON.stringify({ cn2en, en2cn, mixedA, mixedB }));
'''


def _run_flashcard_faces_node():
    import subprocess
    r = subprocess.run(['node', '-e', _FLASHCARD_FACES_NODE_TEMPLATE], capture_output=True,
                       text=True, cwd=str(ROOT))
    assert r.returncode == 0, f"node 执行失败: {r.stderr}"
    return json.loads(r.stdout.strip())


def test_flashcard_faces_directions():
    """三种方向的正反面与发音按钮位置必须正确，混合模式由随机函数决定。"""
    out = _run_flashcard_faces_node()
    # cn2en: 正面中文，背面英文+发音
    assert out['cn2en']['front'] == '苹果' and out['cn2en']['back'] == 'apple'
    assert out['cn2en']['frontSpeak'] is False
    # en2cn: 正面英文+发音，背面中文
    assert out['en2cn']['front'] == 'apple' and out['en2cn']['back'] == '苹果'
    assert out['en2cn']['frontSpeak'] is True
    # mixed: 随机函数 <0.5 英译中，>=0.5 中译英
    assert out['mixedA']['frontSpeak'] is True and out['mixedA']['front'] == 'apple'
    assert out['mixedB']['frontSpeak'] is False and out['mixedB']['front'] == '苹果'


def test_flashcard_direction_entries_present():
    """闪卡拆成中译英/英译中两个独立入口，runFlashcardSession 按 opts.direction 渲染。"""
    assert 'function renderFlashcardEn' in APP_JS_SRC, "缺英译中闪卡入口函数"
    assert "'flashcard-en': renderFlashcardEn" in APP_JS_SRC, "routes 未注册 flashcard-en"
    session = _function_block('runFlashcardSession')
    assert 'opts.direction' in session, "renderCard 未按 opts.direction 渲染"
    assert 'flashcardFaces' in session, "renderCard 未使用 flashcardFaces"
    home = _function_block('renderHome')
    assert '#/flashcard-en' in home, "首页缺英译中闪卡入口"
    assert '闪卡·中译英' in home and '闪卡·英译中' in home, "首页闪卡入口应带「闪卡」字样与翻译练习区分"
    assert 'function flashcardFaces' in APP_JS_SRC, "缺 flashcardFaces 函数"


def test_vocab_review_includes_both_directions():
    """词汇复习必须明确交替中译英/英译中，保证每天都有英译中内容。"""
    block = _function_block('generateDailyTask')
    assert 'i % 2 === 0' in block, "词汇复习未按索引交替分配方向"
    assert "'word' : 'cn'" in block or "'word': 'cn'" in block, "缺少两种方向的 hide 取值"


def test_vocab_daily_count_is_ten():
    """词汇复习每日 10 词（5 中译英 + 5 英译中），三个难度一致。"""
    app_src = (ROOT / 'app.py').read_text(encoding='utf-8')
    assert app_src.count('"daily_count": 10') >= 3, "三个难度的 daily_count 都应为 10"


# ─── 词表口径：课内核心 / 超前（data/vocab_scope.json）────────────
SCOPE = ROOT / "data" / "vocab_scope.json"
BUILD_PY = ROOT / "site_static" / "build.py"


def _scope_core():
    return set(json.loads(SCOPE.read_text(encoding="utf-8"))["core"])


def test_vocab_scope_contract():
    """白名单产物必须是排序去重的小写词，且各来源都登记在 meta 里。"""
    data = json.loads(SCOPE.read_text(encoding="utf-8"))
    core = data["core"]
    assert core == sorted(set(core)), "core 必须是排序去重的小写词"
    assert all(w == w.lower() for w in core), "core 必须全小写"
    assert 3000 <= len(core) <= 4000, f"白名单规模异常: {len(core)}"
    sizes = data["meta"]["source_sizes"]
    assert sizes["textbook_pep_up_to_8_1"] > 1000, "人教版课本词表来源缺失"
    assert sizes["textbook_pep_8_2"] > 300, "人教版八下课本词表来源缺失"
    assert sizes["cefrj_A1A2"] > 2000


def test_vocab_scope_keeps_exam_weak_words():
    """孩子这份试卷的丢分点所在词必须留在课内，不能被当成超前词挡掉。"""
    core = _scope_core()
    weak = ["borrow", "lend", "keep", "alone", "lonely", "bored", "boring",
            "die", "dead", "death", "thousand", "besides", "except", "hang",
            "compare", "ready", "join", "touch", "remind", "unforgettable"]
    missing = [w for w in weak if w not in core]
    assert not missing, f"试卷薄弱词被判超前: {missing}"


def test_vocab_scope_excludes_llm_junk():
    """LLM 生成的进阶词不得进每日流动池（这是孩子原来的失分来源）。"""
    core = _scope_core()
    junk = ["cylindrical", "muggy", "epoch", "hedgehog", "toss", "ponder",
            "limp", "dine", "referee", "spectator", "convince", "optimistic",
            "meditate", "stubborn", "pharmacist", "paramedic"]
    leaked = [w for w in junk if w in core]
    assert not leaked, f"超前词泄漏进白名单: {leaked}"


def test_vocab_scope_generator_is_reproducible():
    """重跑 scripts/gen_vocab_scope.py 必须产出逐字节相同的白名单。"""
    before = SCOPE.read_text(encoding="utf-8")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "gen_vocab_scope.py")],
                   cwd=ROOT, check=True, capture_output=True)
    assert SCOPE.read_text(encoding="utf-8") == before, "白名单与生成脚本不一致（不可复现）"


def test_build_exports_ahead_word_list():
    """build.py 必须把「超前词」清单导出到前端，否则过滤逻辑拿不到口径。"""
    src = BUILD_PY.read_text(encoding="utf-8")
    assert "vocab_scope_ahead" in src and "vocab_scope.json" in src
    if DIST_DATA.exists():
        s = DIST_DATA.read_text(encoding="utf-8")
        data = json.loads(s[s.index("=") + 1:s.rindex(";")])
        assert "vocab_scope_ahead" in data, "dist/assets/data.js 缺少 vocab_scope_ahead"
        assert len(data["vocab_scope_ahead"]) > 500


def test_app_js_blocks_ahead_words_in_daily_pool():
    """每日流动池的每个入口都要过滤超前词（闪卡/选择题/听写走 allWords）。"""
    assert "AHEAD_WORDS" in APP_JS_SRC and "function isAheadWord" in APP_JS_SRC
    for fn in ("allWords", "generateDailyTask", "pickDailyWord"):
        assert "isAheadWord(" in _function_block(fn), f"{fn} 未过滤超前词"


def test_vocab_list_marks_ahead_words():
    """「全部词汇」不隐藏超前词，但要打「超前」标。"""
    block = _function_block("renderVocabList")
    assert "AHEAD_WORDS" in block and "超前" in block


def test_drill_pool_restricts_grade_before_difficulty():
    block = _function_block('poolByDifficulty')
    assert 'const gradeBank = schoolGradePool(bank)' in block
    assert 'gradeBank.filter(q => q.difficulty === difficulty)' in block
    assert "gradeBank.filter(q => q.difficulty === 'medium')" in block


def test_makeup_checkin_records_selected_date_without_changing_today():
    helpers = '\n'.join(_function_block(n) for n in ('finishMixedCheckin', 'advanceCheckinPlan'))
    script = helpers + """
const today = () => '2026-11-17';
const checkinTypeLabel = t => t;
const refreshCheckinStats = () => {};
const clearDraft = () => {};
const saveProgress = () => {};
let progress = {checkins: [{date: today()}], daily_checkin_plan: {
  date: today(), target_date: '2026-11-06', queue: ['vocab'], completed: []
}};
if (advanceCheckinPlan('vocab') !== 'finish') throw Error('makeup plan did not advance');
finishMixedCheckin(['vocab']);
if (progress.checkins.length !== 2 || progress.checkins[1].date !== '2026-11-06'
    || !progress.checkins[1].makeup || !progress.checkins[1].created_at) throw Error('wrong makeup record');
progress.daily_checkin_plan = {date: today(), target_date: '2026-11-06'};
finishMixedCheckin(['vocab']);
if (progress.checkins.length !== 2) throw Error('duplicate makeup');
progress.daily_checkin_plan = {date: today(), target_date: '2026-11-18'};
finishMixedCheckin(['vocab']);
if (progress.checkins.length !== 2) throw Error('future checkin');
"""
    subprocess.run(['node', '-e', script], check=True, capture_output=True, text=True)


def test_passage_fill_accepts_reviewed_alternatives_but_rejects_wrong_forms():
    assert _function_block('passageAnswerMatches'), '缺少语境填空判分'
    script = '\n'.join(_function_block(n) for n in ('normalizePassageAnswer', 'passageAnswerMatches')) + """
const assert = require('assert');
const q = {word: 'travel', a: 'travelling', accepted_answers: ['traveling']};
for (const value of ['travelling', ' Traveling ', 'TRAVELLING', 'ＴＲＡＶＥＬＩＮＧ']) {
  assert(passageAnswerMatches(q, value), value);
}
for (const value of ['', '   ', 'travel', 'travels', 'was travelling']) {
  assert(!passageAnswerMatches(q, value), value);
}
assert(!passageAnswerMatches({a:'waters'}, 'water'));
assert(passageAnswerMatches({a:'travelling', accepted_answers:['traveling']}, 'traveling'));
"""
    subprocess.run(['node', '-e', script], check=True, capture_output=True, text=True)


def test_built_site_contains_current_passage_fill_bank():
    source_bank = json.loads((ROOT / 'data' / 'passage_fill_questions.json').read_text())
    src = DIST_DATA.read_text(encoding='utf-8')
    deployed_bank = json.loads(src[src.index('=') + 1:src.rindex(';')])
    assert source_bank
    assert deployed_bank['passage_fill_questions'] == source_bank


def test_passage_word_bank_is_shuffled_without_losing_or_revealing_words():
    helper = _function_block('passageWordBank')
    assert helper, '缺少候选词打乱逻辑'
    script = helper + """
const assert = require('assert');
const passage = {word_bank:['study','happy','book'],blanks:[{word:'study'},{word:'happy'},{word:'book'}]};
let shuffle = items => items; // Even a random identity permutation cannot reveal blank order.
const result = passageWordBank(passage);
assert.notDeepStrictEqual(result, passage.word_bank);
assert.deepStrictEqual([...result].sort(), [...passage.word_bank].sort());
assert.deepStrictEqual(passage.word_bank, ['study','happy','book']);
shuffle = items => items.reverse();
assert.deepStrictEqual(passageWordBank(passage), ['book','happy','study']);
"""
    subprocess.run(['node', '-e', script], check=True, capture_output=True, text=True)


def test_passage_drafts_only_restore_for_the_same_question_set():
    script = _function_block('restoreAnswers') + """
const assert = require('assert');
let draft = {route:'cloze',answers:['wrong-old-answer']};
let currentQuestions = [{_seenKey:'word-bank-fill::pf_001::1'}];
const loadDraft = () => draft;
const parseRoute = () => ({name:'cloze'});
const input = {type:'text',value:''};
const app = {querySelectorAll: () => [input]};
restoreAnswers(app);
assert.strictEqual(input.value, ''); // Legacy unprompted draft must not overwrite new questions.
draft.passage = 'word-bank-fill::pf_002::1';
restoreAnswers(app);
assert.strictEqual(input.value, '');
draft.passage = 'word-bank-fill::pf_001::1';
draft.answers = ['studied'];
restoreAnswers(app);
assert.strictEqual(input.value, 'studied');
"""
    subprocess.run(['node', '-e', script], check=True, capture_output=True, text=True)
