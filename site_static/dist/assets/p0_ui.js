(function () {
  'use strict';

  const labels = {
    forms: '词汇与词形', logic: '逻辑专项', evidence: '多信息整合', listening: '听力',
    open: '开放式语篇填空', cloze: '完形填空', wordbank: '选词变形', discourse: '篇章逻辑',
    contrast: '听力对照', 'listening-weekly': '每周听力验证', verify: '陌生题验证', light: '轻量复习', review: '错题复盘'
  };
  const logicStages = ['中文关系诊断', '英文句意', '英文关系识别', '连接词生成', '完整语篇迁移'];
  const listeningStages = ['单词听写', '句子选择', '单句精确填空', '两至三句微语篇', '四至六句语篇', '完整短文五空'];
  const listeningSteps = { length: '扩展句数', fields: '增加填写空格', fullLength: '完整篇幅预备' };
  const listeningConditions = { whole: '整段播放', segment: '逐句播放', oral: '口头复述',
    written: '听后书面填写', text: '文本阅读后填写' };
  const practiceLabels = {
    training: '训练独立作答', review: '原题或同题族复习', baseline: '陌生题基线', transfer: '延迟新题验证', segment: '辅助重听后作答', 'spot-check': '间隔抽查', weekly: '每周完整短文验证', contrast: '听力对照'
  };
  const sessionTypes = Object.keys(labels);
  const posChoices = ['名词', '动词', '形容词', '副词'];
  let cancelPlayback;
  let preReadTimer;

  const confidenceLabels = { unknown: '未标记', certain: '确定', uncertain: '不确定', guess: '猜测' };

  function confidenceField(value) {
    return '<label class="p0-field">你有多确定？（选填）<select name="confidence">' +
      Object.entries(confidenceLabels).map(([key, label]) =>
        '<option value="' + key + '"' + (key === value ? ' selected' : '') + '>' + label + '</option>').join('') +
      '</select></label>';
  }

  function stopPlayback() {
    window.clearTimeout(preReadTimer);
    if (typeof cancelPlayback === 'function') cancelPlayback();
    cancelPlayback = undefined;
  }

  function render(app, api, params) {
    stopPlayback();

    const engine = window.P0Engine;
    const state = api.state;
    const settings = engine.config(state.settings);
    const escape = api.escapeHtml;
    const route = (Array.isArray(params) ? params[0] : params) || 'overview';
    const isDaily = route === 'daily';
    const isOverview = route === 'overview';
    const foundation = api.foundation || { minutes: 5, done: false, active: false, legacyPending: false };
    const attempts = state.attempts || (state.attempts = []);
    const sessions = state.sessions || (state.sessions = {});
    const itemsById = new Map(api.bank.map(item => [item.id, item]));
    const attemptById = new Map(attempts.map(item => [item.id, item]));
    const answerUnits = item => item ? (window.P1Page?.answerUnits?.(item) ?? (item.fields?.length || 1)) : 1;
    const blockItems = block => block.items || block.entries.map(entry => itemsById.get(entry.itemId));
    const countAnswers = items => items.reduce((sum, item) => sum + answerUnits(item), 0);
    const countBlocks = blocks => countAnswers(blocks.flatMap(blockItems));
    const subnav = '<nav class="p0-nav" aria-label="打卡导航">' +
      '<a href="#/p0">今日任务</a><a href="#/p0/history">练习记录</a>' +
      '<a href="#/p0/profile">能力画像</a><a href="#/p0/settings">训练设置</a></nav>';

    function page(title, content) {
      app.innerHTML = api.topBar(title) + '<main class="container p0">' + subnav + content + '</main>';
    }

    function saveSession(session) {
      session.updatedAt = new Date().toISOString();
      api.save();
    }

    function renderAgain() {
      render(app, api, params);
    }

    function trackLinks() {
      return '<details class="p0-attempt"><summary>按需加练</summary><div class="p0-links">' +
        ['forms', 'logic', 'evidence', 'listening', 'listening-weekly', 'contrast', 'review', 'verify']
          .map(key => '<a class="btn btn-secondary" href="#/p0/' + key + '">' + labels[key] + '</a>').join('') +
        '</div></details>';
    }

    function scoreText(correct) {
      return correct ? '正确' : '待复盘';
    }

    function recordsSummary(values) {
      const groups = new Map();
      for (const attempt of values) {
        const key = attempt.track;
        const group = groups.get(key) || { training: [0, 0], review: [0, 0],
          baseline: [0, 0], transfer: [0, 0], segment: [0, 0], 'spot-check': [0, 0], weekly: [0, 0], contrast: [0, 0], revised: 0 };
        const listening = attempt.firstGrade.listening;
        const tally = group[listening && (attempt.first.condition === 'segment' || attempt.first.playback?.extra) ?
          'segment' : attempt.practice] ||
          group.training;
        if (listening) {
          tally[0] += listening.strict;
          tally[1] += listening.total;
        } else {
          tally[0] += Number(attempt.firstGrade.correct);
          tally[1]++;
        }
        group.revised += Number(attempt.practice === 'training' && !attempt.firstGrade.correct &&
          Boolean(attempt.hintLevel) && attempt.finalGrade.correct);
        groups.set(key, group);
      }
      return Array.from(groups, ([track, group]) => {
        const categories = Object.entries(practiceLabels).flatMap(([practice, label]) => {
          const [correct, total] = group[practice];
          return total ? [label + ' ' + correct + '/' + total] : [];
        });
        if (group.revised) categories.push('提示后答对 ' + group.revised + ' 题');
        return '<li><strong>' + escape(labels[track] || track) + '</strong> · ' +
          categories.join(' · ') + '</li>';
      }).join('');
    }

    function listeningPlayback(response) {
      const p = response.playback || {};
      const segments = (p.sentences || []).reduce((total, count) => total + count, 0);
      return '整段完整播放 ' + Number(p.full || 0) + ' 次 · 逐句 ' + segments + ' 次 · 语速 ' +
        Number(p.rate || 1) + ' · 预读 ' + Number(p.preReadSeconds || 0) + ' 秒' +
        (p.extra ? ' · 超出轮次 ' + Number(p.extra) + ' 次' : '');
    }

    function listeningResults(item, grade, values, title, showReferences, oral = []) {
      if (!grade) return '';
      const oralGrade = oral.some(Boolean) ? engine.grade(item, { fieldAnswers: oral }).listening : null;
      const rows = grade.fields.map((value, index) => {
        const field = item.fields[index];
        const status = value.strict ? '严格正确' : value.blank ? '空白' :
          value.extra ? '信息命中，含额外内容' : value.spelling ? '疑似拼写问题' :
          value.information ? '信息命中，格式待核对' : '未命中';
        const oralStatus = oralGrade?.fields[index];
        const oralLabel = !oralStatus ? '' : oralStatus.strict ? '严格匹配' :
          oralStatus.information ? '信息匹配' : '未匹配参考';
        return '<li><strong>' + escape(field.label) + '</strong> · ' + status +
          '<p>填写 ' + escape(values[index] || '（空白）') + '</p>' +
          (oral[index] ? '<p>家长口答记录（本机） ' + escape(oral[index]) + ' · ' + oralLabel + '</p>' : '') +
          (showReferences ? '<p>参考 ' + field.answers.map(escape).join(' / ') + '</p>' +
            (field.explanation ? '<p>' + escape(field.explanation) + '</p>' : '') : '') + '</li>';
      }).join('');
      return '<section class="p0-feedback p0-listening-result"><h2>' + title + '</h2><p>严格正确 ' +
        grade.strict + '/' + grade.total + ' · 信息命中 ' + grade.information + '/' + grade.total +
        ' · 空白 ' + grade.blanks + '/' + grade.total + '</p><ol>' + rows + '</ol></section>';
    }

    function attemptDetail(attempt) {
      const item = itemsById.get(attempt.itemId);
      if (!item) return '';
      const grade = attempt.firstGrade;
      const final = attempt.finalGrade;
      const confidence = confidenceLabels[attempt.first.confidence] ||
        (attempt.first.unsure ? confidenceLabels.uncertain : confidenceLabels.unknown);
      const confidenceDetail = '<p>首次作答确定性 · ' + confidence + '</p>';
      const steps = attempt.final?.diagnosticSteps || attempt.final?.diagnosis || [];
      const diagnosticDetail = Array.isArray(steps) && steps.length ?
        '<p>思路检查 · ' + steps.map(step => escape(step.answer || '已跳过')).join(' / ') + '</p>' : '';
      if (item.fields?.length && grade.listening) {
        const isContrast = item.mode === 'contrast';
        const oral = api.readOral?.(attempt.id) || [];
        const first = listeningResults(item, grade.listening, attempt.first.fieldAnswers || [],
          isContrast ? '逐句后书面填写' : '首次答案', true, oral);
        const prior = isContrast && attempts.find(value =>
          value.itemId === item.contrastFor && value.firstGrade?.listening);
        const matched = prior ? '<p>配对材料的整段独立作答 · 严格正确 ' +
          prior.firstGrade.listening.strict + '/' + prior.firstGrade.listening.total + '</p>' : '';
        const oralConditions = attempt.first.conditionPlayback?.oral;
        const oralExposure = oralConditions ? '<p>口头复述前 · ' +
          listeningPlayback({ playback: oralConditions }) + '</p>' : '';
        const afterText = final.conditions?.text;
        const followup = afterText ? listeningResults(item, afterText, attempt.final.conditionAnswers?.text || [],
          '文本阅读后填写', true) :
          (attempt.hintLevel ? listeningResults(item, final.listening, attempt.final.fieldAnswers || [],
            '复盘后修订答案', false) : '');
        return '<details class="p0-attempt"><summary>听力 · ' +
          escape(practiceLabels[attempt.practice] || '练习') + '</summary><p>' + escape(item.prompt) +
          '</p><p>首次作答条件 ' + escape(listeningConditions[attempt.first.condition] || '整段播放') +
          ' · ' + listeningPlayback(attempt.first) + '</p>' + confidenceDetail + matched + oralExposure + first + followup +
          (isContrast && !oral.some(Boolean) ? '<p>口答未记录。</p>' : '') +
          '<p lang="en">' + item.sentences.map(escape).join(' ') + '</p></details>';
      }
      const evidence = grade.evidenceCorrect == null ? '' :
        '<p>' + (grade.evidenceCorrect
          ? grade.answerCorrect ? '证据完整，结论正确。' : '证据完整，复查计算或推理。'
          : '证据选择与参考有差异，复查涉及的条件。') + '</p>';
      const pos = final.posCorrect == null ? '' : '<p>词性判断 ' + scoreText(final.posCorrect) +
        ' · 词形结果 ' + scoreText(final.answerCorrect) + '</p>';
      const audio = item.audio ? '<p>首次作答前完整播放 ' + Number(attempt.first.plays || 0) + ' 次 · 本题共 ' +
        Number(attempt.final.plays || 0) + ' 次</p>' +
        (attempt.first.oral ? '<p>家长口答观察 ' + escape(attempt.first.oral) + '</p>' : '') +
        '<p lang="en">' + escape(item.audio) + '</p>' : '';
      return '<details class="p0-attempt"><summary>' + escape(labels[item.track]) + ' · ' +
        escape(practiceLabels[attempt.practice] || '练习') + ' · ' + scoreText(grade.correct) +
        '</summary><p>' + escape(item.prompt) + '</p><p>首次答案 ' +
        escape(attempt.first.answer) + '</p>' + confidenceDetail + diagnosticDetail +
        '<p>最后作答 ' + escape(attempt.final.answer) + ' · ' + scoreText(final.correct) +
        '</p><p>参考答案 ' + item.answers.map(escape).join(' / ') + '</p><p>' +
        escape(item.explanation) + '</p>' + evidence + pos + audio + '</details>';
    }

    if (route === 'history') {
      // Exclude the test results of an active session until that section is submitted.
      const hidden = new Set(Object.values(sessions).flatMap(session =>
        session.blocks.filter(block => block.mode === 'test' && !block.submittedAt)
          .flatMap(block => block.entries.map(entry => entry.attemptId))));
      const complete = attempts.filter(item => item.finalGrade && !hidden.has(item.id));
      const recent = [...complete].sort((a, b) => b.finishedAt.localeCompare(a.finishedAt)).slice(0, 30);
      page('练习记录', '<div class="card"><h1>练习记录</h1>' +
        (complete.length
          ? '<ul class="p0-summary">' + recordsSummary(complete) + '</ul>' + recent.map(attemptDetail).join('')
          : '<p>完成一次练习后，这里会显示作答记录。</p>') + '</div>');
      return;
    }

    if (route === 'settings') {
      function numberField(name, label, value, min, max, step = 1) {
        return '<label class="p0-field">' + label + '<input type="number" required name="' + name +
          '" value="' + value + '" min="' + min + '" max="' + max + '" step="' + step + '"></label>';
      }
      function startField(name, label, value, stages, auto) {
        return '<label class="p0-field">' + label + '<select name="' + name + '">' +
          (auto ? '<option value="-1"' + (value === -1 ? ' selected' : '') + '>单句精填与微语篇交替</option>' : '') +
          stages.map((stage, index) => '<option value="' + index + '"' + (index === value ? ' selected' : '') +
            '>' + stage + '</option>').join('') + '</select></label>';
      }
      page('训练设置', '<div class="card"><form id="p0-settings"><h1>训练设置</h1>' +
        '<p>自动编排以每天 20 道专项作答题为目标，结合学习表现与时间设置调整题型比例。' +
        '手动编排按时间预算安排练习。已开始的任务保留原编排。</p><fieldset><legend>弱项时间预算（分钟）</legend>' +
        Object.entries(settings.minutes).map(([key, value]) =>
          numberField(key, labels[key] || '当天综合', value, 0, 60)).join('') +
        '</fieldset><fieldset><legend>训练起点</legend>' +
        startField('logicStart', '逻辑', settings.starts.logic, logicStages) +
        startField('listeningStart', '听力', settings.starts.listening, listeningStages, true) +
        '</fieldset><fieldset><legend>听力与延迟验证</legend>' +
        numberField('rate', '播放语速（正常为 1）', settings.audio.rate, 0.6, 1.25, 0.05) +
        numberField('preReadSeconds', '预读秒数', settings.audio.preReadSeconds, 0, 60) +
        numberField('testPlays', '验证整段完整播放次数', settings.audio.testPlays, 1, 5) +
        numberField('promotionCount', '晋级所需独立达标材料数', settings.listening.promotionCount, 2, 5) +
        numberField('promotionPercent', '晋级参考正确率（%）', settings.listening.promotionPercent, 50, 100) +
        numberField('regressionCount', '回退前连续未达标材料数', settings.listening.regressionCount, 1, 5) +
        numberField('spotCheckDays', '基础听力抽查间隔（天）', settings.listening.spotCheckDays, 7, 60) +
        numberField('delayDays', '延迟复测至少相隔（天）', settings.delayDays, 2, 30) +
        '</fieldset><button class="btn btn-primary" type="submit">保存设置</button>' +
        '<p role="status" id="p0-settings-status"></p></form></div>');
      app.querySelector('#p0-settings').addEventListener('submit', event => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        const read = key => Number(fields.get(key));
        const minutes = Object.fromEntries(Object.keys(settings.minutes).map(key => [key, read(key)]));
        if (!Object.values(minutes).some(Boolean)) {
          app.querySelector('#p0-settings-status').textContent = '请至少为一个模块分配时间。';
          return;
        }
        state.settings = engine.config({
          minutes,
          starts: { logic: read('logicStart'), listening: read('listeningStart') },
          audio: { rate: read('rate'), preReadSeconds: read('preReadSeconds'), testPlays: read('testPlays') },
          listening: { promotionCount: read('promotionCount'), promotionPercent: read('promotionPercent'),
            regressionCount: read('regressionCount'), spotCheckDays: read('spotCheckDays') },
          delayDays: read('delayDays')
        });
        state.settingsUpdatedAt = new Date().toISOString();
        api.save();
        app.querySelector('#p0-settings-status').textContent = '设置已保存。';
      });
      return;
    }

    function prepareBlocks() {
      const reserved = new Set(Object.values(sessions).flatMap(session =>
        session.blocks.filter(block => block.mode === 'test' && !block.submittedAt)
          .flatMap(block => block.entries.map(entry => itemsById.get(entry.itemId)?.family))));
      const exposed = Object.values(sessions).flatMap(session => session.blocks.flatMap(block =>
        block.entries.filter(entry => entry.deferred?.exposed).map(entry => itemsById.get(entry.itemId)?.family)));
      const unavailable = new Set([...reserved, ...exposed]);
      const available = api.bank.filter(item => item.mode !== 'test' || !unavailable.has(item.family));
      const weeklyPending = Object.values(sessions).some(session => session.date === api.date &&
        session.blocks.some(block => block.mode === 'test' && !block.submittedAt &&
          block.entries.some(entry => entry.practice === 'weekly' && !entry.deferred)));
      const scheduled = weeklyPending ? attempts.concat({ practice: 'weekly', date: api.date }) : attempts;
      if (isDaily || isOverview) return (api.plan || engine.plan)(available, api.date, settings, scheduled);
      if (route === 'listening-weekly') {
        return [{ key: 'listening', minutes: 0, mode: 'test',
          items: engine.weeklyListening(available, api.date, scheduled) }];
      }
      if (route === 'contrast') {
        const seen = Object.values(sessions).flatMap(session => session.blocks.flatMap(block =>
          block.entries.filter(entry => entry.deferred?.exposed).map(entry => entry.itemId)));
        return [{ key: 'contrast', minutes: 0, mode: 'contrast',
          items: engine.contrast(available.filter(item => !seen.includes(item.id)), attempts).slice(0, 1) }];
      }
      const key = sessionTypes.includes(route) ? route : 'forms';
      if (key === 'verify' || key === 'review') {
        const items = key === 'verify'
          ? engine.due(available, api.date, attempts, settings)
          : engine.review(api.bank, attempts);
        return [{ key, minutes: 0, mode: key === 'verify' ? 'test' : 'review', items: items.slice(0, 6) }];
      }
      const items = engine.trainingItems(api.bank, key, api.date, attempts, settings, 4);
      return [{ key, minutes: 0, mode: 'train', items }];
    }

    function createSession(blocks, fromOverview = false, foundationTypes = ['vocab']) {
      const session = {
        date: api.date, index: 0, audio: settings.audio, createdAt: new Date().toISOString(),
        ruleVersion: blocks.find(block => block.ruleVersion)?.ruleVersion,
        ...(isDaily || isOverview ? { integrated: true, foundationTypes } : {}),
        blocks: blocks.map(block => ({
          key: block.key, minutes: block.minutes, mode: block.mode, reason: block.reason, budget: block.budget,
          dailyTarget: block.dailyTarget,
          entries: block.items.map(item => ({ itemId: item.id, practice: item.practice, p1: item.p1 }))
        }))
      };
      sessions[sessionKey] = session;
      saveSession(session);
      if (fromOverview && foundationTypes.length && !blocks.some(block => block.items.length)) {
        api.startFoundation(foundationTypes);
      } else if (fromOverview) api.navigate('p0/daily');
      else renderAgain();
    }

    const sessionKey = api.date + ':' + (isOverview ? 'daily' : route);
    const session = sessions[sessionKey];

    function foundationLabel() {
      if (foundation.legacyPending) return '继续待完成的打卡';
      return foundation.active ? '继续基础掌握' : '开始基础掌握';
    }

    function bindFoundation() {
      app.querySelector('#p0-start-foundation')?.addEventListener('click', () => api.startFoundation(session?.foundationTypes));
    }

    if (isOverview) {
      const blocks = session ? session.blocks : prepareBlocks();
      const locked = Boolean(session || foundation.active || foundation.legacyPending || api.checkedIn);
      const picked = session?.foundationTypes ?? ['vocab'];
      const target = blocks.find(block => block.dailyTarget)?.dailyTarget;
      const totalLabel = count => (target ? '每日目标 ' + target + ' 道 · ' : '') + '已选 ' + count + ' 道';
      page('每日打卡', `<form id="p0-checkin-options">
        <header class="p0-daily-header"><h1>每日打卡</h1>
          <p>${api.checkedIn ? '今日已完成打卡。' : locked ? '已开始的任务可以接着做。' : '勾选今天要做的内容，专项练习优先。'}</p></header>
        <fieldset class="card p0-daily-weak" id="p0-weak-section">
          <legend>专项练习</legend>
          <p id="p0-selected-answers" role="status">${totalLabel(countBlocks(blocks))}</p>
          <p class="p0-count-note">听力按作答空数计入，基础掌握另计。</p>
          ${blocks.filter(block => block.minutes || (block.entries || block.items).length).map(block => {
            const count = countAnswers(blockItems(block));
            return `<label class="p0-choice"><input type="checkbox" name="weak" value="${block.key}"
              ${count ? 'checked' : ''} ${locked || !count ? 'disabled' : ''}>
              <span>${labels[block.key]} · ${count ? count + ' 道' : '暂无待做内容'}</span></label>`;
          }).join('')}
        </fieldset>
        <fieldset class="card" id="p0-foundation-section">
          <legend>基础掌握</legend>
          ${[['vocab', '词汇卡复习'], ['tense', '基础时态'], ['preposition', '基础介词']].map(([key, label]) =>
            `<label class="p0-choice"><input type="checkbox" name="foundation" value="${key}"
              ${picked.includes(key) ? 'checked' : ''} ${locked ? 'disabled' : ''}><span>${label}</span></label>`).join('')}
        </fieldset>
        ${!api.checkedIn ? `<button id="p0-start-checkin" class="btn btn-primary" type="submit">
          ${locked ? '继续打卡' : '开始打卡'}</button>` : ''}
      </form>${trackLinks()}`);
      const form = app.querySelector('#p0-checkin-options');
      const start = form.querySelector('#p0-start-checkin');
      if (!start) return;
      const update = () => {
        start.disabled = !locked && !form.querySelector('input:checked');
        const selected = new Set([...form.querySelectorAll('input[name=weak]:checked')].map(input => input.value));
        const chosen = blocks.filter(block => selected.has(block.key));
        const assigned = new Set(chosen.filter(block => block.key !== 'review').flatMap(blockItems).map(item => item?.id));
        const count = session ? countBlocks(chosen) : countAnswers(chosen.flatMap(block => block.key === 'review'
          ? blockItems(block).filter(item => !assigned.has(item?.id)) : blockItems(block)));
        form.querySelector('#p0-selected-answers').textContent = totalLabel(count);
      };
      form.addEventListener('change', update);
      update();
      form.addEventListener('submit', event => {
        event.preventDefault();
        if (foundation.legacyPending || (foundation.active && !session)) return api.startFoundation();
        if (session) return api.navigate('p0/daily');
        const values = new FormData(form);
        const selected = values.getAll('weak');
        const chosen = blocks.filter(block => selected.includes(block.key));
        const assigned = new Set(chosen.filter(block => block.key !== 'review')
          .flatMap(block => block.items.map(item => item.id)));
        createSession(chosen.map(block => block.key === 'review'
          ? { ...block, items: block.items.filter(item => !assigned.has(item.id)) } : block),
        true, values.getAll('foundation'));
      });
      return;
    }
    if (isDaily && !session) { api.navigate('p0'); return; }
    if (!session) {
      const blocks = prepareBlocks();
      const label = isDaily ? '弱项练习' : labels[route] || '练习';
      const totalMinutes = blocks.reduce((total, block) => total + block.minutes, 0);
      const hasItems = blocks.some(block => block.items.length);
      page(label, '<section class="card"><h1>' + label + '</h1>' +
        (route === 'daily' ? '<p>预计 ' + totalMinutes + ' 分钟 · ' +
          (api.checkedIn ? '今日已打卡，可继续练习。' : '完成弱项练习和基础掌握后可以打卡。') + '</p>' : '') +
        '<ul class="p0-plan">' + blocks.map(block =>
          '<li><strong>' + labels[block.key] + '</strong>' +
          (block.minutes ? ' · ' + block.minutes + ' 分钟' : '') +
          ' · ' + (block.items.length ? countAnswers(block.items) + ' 道' :
            block.key === 'light' ? '可选自主阅读' : '暂无可做题目') + '</li>').join('') + '</ul>' +
        (blocks.some(block => block.key === 'light' && block.minutes) ?
          '<p>周日可以自主阅读英语材料，或从错题复盘中挑题复习。</p>' : '') +
        (hasItems ? '<button id="p0-start" class="btn btn-primary">开始练习</button>' :
          '<p>' + (route === 'verify' ? '达到延迟间隔且有未见题族时，验证题会出现在这里。' :
            route === 'review' ? '有需要复盘的作答后，这里会提供原题重练。' :
              route === 'contrast' ? '独立完成对应的完整短文验证后，这里会提供一篇新材料做听力对照。' :
                route === 'listening-weekly' ? '本周已完成验证，或请回到今日任务继续已开始的验证。' :
                  '当前暂无可用题目。') + '</p>') +
        '</section>');
      app.querySelector('#p0-start')?.addEventListener('click', () => createSession(blocks));
      return;
    }

    const queue = session.blocks.flatMap((block, blockIndex) => block.entries.map(entry => ({ block, blockIndex, entry })));
    const queueAnswers = entries => entries.reduce((sum, { entry }) => sum + answerUnits(itemsById.get(entry.itemId)), 0);
    const current = queue[session.index];
    if (!current) {
      const completed = queue.map(({ entry }) => attemptById.get(entry.attemptId)).filter(attempt => attempt?.finalGrade);
      const completedAnswers = queueAnswers(queue.filter(({ entry }) => attemptById.get(entry.attemptId)?.finalGrade));
      const plannedAnswers = queueAnswers(queue);
      const skipped = queue.filter(({ entry }) => entry.deferred).length;
      const independent = completed.filter(attempt =>
        !attempt.firstGrade.listening || (attempt.first.condition === 'whole' && !attempt.first.playback?.extra));
      const total = independent.reduce((count, attempt) => count + (attempt.firstGrade.listening?.total ?? 1), 0);
      const correct = independent.reduce((count, attempt) =>
        count + (attempt.firstGrade.listening?.strict ?? Number(attempt.firstGrade.correct)), 0);
      const needsFoundation = isDaily && session.integrated && (session.foundationTypes ?? ['vocab']).length > 0 && !foundation.done && !api.checkedIn;
      const nextBlocks = isDaily ? [] : prepareBlocks();
      const canRepeat = nextBlocks.some(block => block.items.length);
      page(isDaily ? '弱项练习结果' : '练习完成', '<div class="card"><h1>练习完成</h1>' +
        '<p>已完成 ' + completedAnswers + '/' + plannedAnswers + ' 道' +
        (total ? ' · 独立作答严格正确 ' + correct + '/' + total + ' 空或题' : '') + '</p>' +
        (skipped ? '<p>音频不可用，暂缓 ' + skipped + ' 项听力，暂缓项不计分。</p>' : '') +
        '<ul class="p0-summary">' + recordsSummary(completed) + '</ul>' +
        (needsFoundation ? '<p>' + (foundation.legacyPending
          ? '弱项练习已完成。今天还有一组已开始的打卡任务，可以接着完成。'
          : '弱项练习已完成。再完成基础掌握，就可以打卡。') + '</p>' +
          '<button class="btn btn-primary" id="p0-start-foundation">' + foundationLabel() + '</button>' : '') +
        (isDaily && !needsFoundation && !api.checkedIn && (queue.length || session.integrated) &&
          completed.length + skipped === queue.length ?
          '<button class="btn btn-primary" id="p0-finish">完成今日打卡</button>' : '') +
        '<p id="p0-finish-status" role="status">' +
        (isDaily && api.checkedIn ? '今日已完成打卡。' : '') + '</p>' +
        '</div><div class="card"><h2>逐题复盘</h2>' + completed.map(attemptDetail).join('') + '</div>' +
        (canRepeat ? '<button class="btn btn-primary" id="p0-repeat">再练一组</button>' : '') +
        '<a class="btn btn-secondary" href="#/p0">返回今日任务</a>');
      bindFoundation();
      app.querySelector('#p0-repeat')?.addEventListener('click', () => createSession(nextBlocks));
      app.querySelector('#p0-finish')?.addEventListener('click', event => {
        if (api.finish({ correct, total, skippedAudio: skipped, types: session.blocks.filter(block => block.entries.length).map(block => block.key) })) {
          event.currentTarget.remove();
          app.querySelector('#p0-finish-status').textContent = '今日已完成打卡。';
        } else {
          app.querySelector('#p0-finish-status').textContent = '今日已有打卡或无法保存，请返回首页核对。';
        }
      });
      return;
    }

    const { block, blockIndex, entry } = current;
    const bankItem = itemsById.get(entry.itemId);
    if (!bankItem) {
      page('练习', '<div class="card"><p>这项任务引用的题目暂不可用。</p>' +
        '<a class="btn btn-secondary" href="#/home">返回首页</a></div>');
      return;
    }
    const item = { ...bankItem, practice: entry.practice };
    const test = block.mode === 'test';
    const attempt = attemptById.get(entry.attemptId);
    const draft = session.draft || (session.draft = block.savedDraft || { itemId: item.id, shownAt: Date.now() });
    delete block.savedDraft;
    function advance(updated) {
      if (updated) {
        const i = attempts.findIndex(value => value.id === updated.id);
        if (i >= 0) attempts[i] = updated;
        else attempts.push(updated);
        entry.attemptId = updated.id;
      }
      session.index++;
      while (queue[session.index]?.entry.deferred) session.index++;
      delete session.draft;
      if (queue[session.index]?.blockIndex !== blockIndex) block.submittedAt = new Date().toISOString();
      if (session.index === queue.length) session.completedAt = new Date().toISOString();
      saveSession(session);
      renderAgain();
      const heading = app.querySelector('main h1');
      heading?.setAttribute('tabindex', '-1');
      heading?.focus();
    }

    function deferAudio(details) {
      entry.deferred = { ...details, draft: session.draft };
      if (route === 'daily') {
        for (const queued of queue.slice(session.index + 1)) {
          const queuedItem = itemsById.get(queued.entry.itemId);
          if (!queued.entry.attemptId && (queuedItem?.audio || queuedItem?.sentences?.length)) {
            queued.entry.deferred = { reason: details.reason, at: details.at, exposed: false };
          }
        }
      }
      advance();
    }

    const canDefer = isDaily && block.mode === 'train' && !attempt && !block.deferredByLearner &&
      block.entries[0] === entry && queue.slice(session.index + 1).some(next => next.blockIndex > blockIndex);
    const deferControl = canDefer ? '<button type="button" class="btn btn-secondary" id="p0-defer-task">这项放到最后</button>' : '';
    function bindDefer() {
      app.querySelector('#p0-defer-task')?.addEventListener('click', () => {
        block.deferredByLearner = new Date().toISOString();
        if (session.draft) block.savedDraft = session.draft;
        session.blocks.push(...session.blocks.splice(blockIndex, 1));
        delete session.draft;
        saveSession(session);
        renderAgain();
      });
    }
    if (item.fields?.length && item.sentences?.length) {
      const firstAnswer = queueAnswers(queue.slice(0, session.index)) + 1;
      const lastAnswer = firstAnswer + answerUnits(item) - 1;
      const range = firstAnswer === lastAnswer ? firstAnswer : firstAnswer + '–' + lastAnswer;
      renderListening({ item, test, attempt, draft, advance, save: () => saveSession(session),
        renderAgain, page, api, app, escape, engine, listeningResults, stage: listeningStages[item.stage] + (listeningSteps[item.step] ?
          ' · ' + listeningSteps[item.step] : ''),
        position: range + ' / ' + queueAnswers(queue) + ' 道',
        audio: session.audio || settings.audio, oralKey: sessionKey + ':' + session.createdAt + ':' + item.id,
        lock(started) {
          attempts.push(started);
          entry.attemptId = started.id;
        },
        defer: deferAudio, deferControl });
      bindDefer();
      return;
    }
    const locked = Boolean(attempt);
    const needsReview = locked && !attempt.firstGrade.correct && !test;
    const hintLevel = draft.hintLevel || 0;
    const showPos = needsReview && Boolean(item.pos);
    const needsCorrection = needsReview;
    const showExplanation = needsReview && hintLevel >= 2;
    const showFeedback = locked && !test;
    const limit = (session.audio || settings.audio).testPlays;
    const stage = (item.track === 'logic' ? logicStages : item.track === 'listening' ? listeningStages : [])[item.stage];
    const progress = (queueAnswers(queue.slice(0, session.index)) + 1) + ' / ' + queueAnswers(queue) + ' 道';
    const feedback = !showFeedback ? '' :
      '<section class="p0-feedback"><h2>首次答案 ' + scoreText(attempt.firstGrade.correct) + '</h2><p>' +
      escape(attempt.first.answer) + '</p>' +
      (attempt.firstGrade.evidenceMissing ? '<p>还缺支持答案的证据。</p>' : '') +
      (attempt.firstGrade.evidenceExtra ? '<p>部分已选证据与题目要求无关。</p>' : '') +
      (attempt.firstGrade.evidenceCorrect === true && !attempt.firstGrade.answerCorrect ?
        '<p>证据选齐了，再核对推理或计算。</p>' : '') +
      (hintLevel === 1 && item.hint ? '<p>' + escape(item.hint) + '</p>' : '') +
      (attempt.firstGrade.correct || showExplanation ?
        '<p>参考答案 ' + item.answers.map(escape).join(' / ') + '</p><p>' +
        escape(item.explanation) + '</p>' + (item.audio ? '<p lang="en">' + escape(item.audio) + '</p>' : '') : '') +
      '</section>';

    function answerField() {
      if (locked && !needsCorrection) return '';
      if (item.options?.length) {
        return '<fieldset><legend>' + (locked ? '再选一次' : '选择答案') + '</legend>' +
          item.options.map(value => '<label class="p0-choice"><input type="radio" name="answer" value="' +
            escape(value) + '"' + (draft.answer === value ? ' checked' : '') + '><span>' + escape(value) +
            '</span></label>').join('') + '</fieldset>';
      }
      return '<label class="p0-field">' + (locked ? '再写一次' : '填写答案') +
        '<input name="answer" type="text" maxlength="280" spellcheck="false" autocapitalize="off" autocomplete="off"' +
        ' value="' + escape(draft.answer || '') + '"></label>';
    }

    function evidenceFields() {
      if (test || !item.evidence?.length || (locked && !needsCorrection)) return '';
      const selected = draft.evidence || [];
      return '<fieldset><legend>选择支持你答案的证据</legend>' + item.evidence.map((line, i) =>
        '<label class="p0-choice"><input type="checkbox" name="evidence" value="' + i + '"' +
        (selected.includes(i) ? ' checked' : '') + '><span lang="en">' + escape(line) +
        '</span></label>').join('') + '</fieldset>';
    }

    function posField() {
      if (!showPos || !needsCorrection) return '';
      return '<label class="p0-field">空格需要什么词性？<select name="pos"><option value="">选择词性</option>' +
        posChoices.map(pos => '<option' + (pos === draft.pos ? ' selected' : '') + '>' + pos + '</option>').join('') +
        '</select></label>';
    }

    const audioSection = item.audio ? '<section class="p0-audio"><p id="p0-audio-count">' +
      '完整播放 ' + (draft.plays || 0) + ' 次' + (test ? ' / 最多 ' + limit + ' 次' : '') + '</p>' +
      '<button type="button" id="p0-play" class="btn btn-secondary">播放英文</button>' +
      '<p id="p0-audio-status" role="status"></p>' +
      '<button type="button" class="btn btn-secondary" id="p0-audio-defer" hidden>暂缓听力，继续其他任务</button></section>' : '';
    const diagnostic = needsCorrection && !showExplanation ? (
      item.track === 'logic' ? [
        ['meaning', '用自己的话说说前后两句分别表达什么。'],
        ['relation', '这两句是什么关系？']
      ] : item.track === 'evidence' ? [['evidence', '哪条证据或哪个条件需要再核对？']] :
        item.pos ? [['word-form', '你会用什么依据判断这个空需要的词性？']] : []) : [];
    const diagnosticFields = diagnostic.length ? '<details class="p0-attempt"><summary>检查思路（可跳过）</summary>' +
      diagnostic.map(([kind, prompt]) => '<label class="p0-field">' + prompt +
        '<input type="text" name="diagnostic-' + kind + '" maxlength="160" value="' +
        escape(draft.diagnostics?.[kind] || '') + '"></label>').join('') + '</details>' : '';
    const optional = !locked ? confidenceField(draft.confidence || (draft.unsure ? 'uncertain' : 'unknown')) + '<label class="p0-choice"><input type="checkbox" name="unsure"' +
      (draft.unsure ? ' checked' : '') + '>我对这个答案不确定</label>' +
      (item.audio ? '<label class="p0-field">家长口答观察（选填）<select name="oral">' +
        ['', '口答和书写一致', '口答与书写不同', '未能口答'].map(oral =>
          '<option value="' + oral + '"' + (draft.oral === oral ? ' selected' : '') + '>' +
          (oral || '未记录') + '</option>').join('') + '</select></label>' : '') : '';
    const submitLabel = locked ? (needsCorrection ? (showExplanation ? '确认复盘并继续' : '检查修订答案') : '继续') :
      (test ? '提交并继续' : '锁定首次答案');

    page(labels[block.key], '<article class="card"><p class="p0-step">' + labels[block.key] + ' · ' + progress +
      (stage ? ' · ' + stage : '') + (test ? ' · 验证' : '') + '</p><h1>' + escape(item.prompt) + '</h1>' +
      (item.passage ? '<div class="p0-passage" lang="en">' + escape(item.passage) + '</div>' : '') +
      audioSection + feedback + '<form id="p0-answer">' + evidenceFields() + posField() +
      answerField() + optional + diagnosticFields + '<div class="p0-actions"><button class="btn btn-primary" type="submit">' +
      submitLabel + '</button>' +
      (needsCorrection && !showExplanation && item.hint && !hintLevel ?
        '<button class="btn btn-secondary" id="p0-hint" type="button">看提示</button>' : '') +
      (needsCorrection && !showExplanation ?
        '<button class="btn btn-secondary" id="p0-explain" type="button">查看解析</button>' : '') +
      deferControl + '</div><p id="p0-status" role="status"></p></form></article>');
    bindDefer();

    const form = app.querySelector('#p0-answer');
    const status = form.querySelector('#p0-status');
    function readFields() {
      const fields = new FormData(form);
      draft.answer = String(fields.get('answer') || '').trim();
      draft.evidence = fields.getAll('evidence').map(Number);
      draft.pos = String(fields.get('pos') || '');
      if (!locked) {
        draft.confidence = fields.get('confidence') || 'unknown';
        draft.unsure = draft.confidence === 'unknown' ? fields.has('unsure') :
          draft.confidence === 'uncertain' || draft.confidence === 'guess';
        draft.oral = String(fields.get('oral') || '');
      }
      for (const [kind] of diagnostic) {
        (draft.diagnostics ||= {})[kind] = String(fields.get('diagnostic-' + kind) || '').trim();
      }
      if (diagnostic.length) draft.diagnosticKinds = diagnostic.map(([kind]) => kind);
    }
    function snapshot() {
      const diagnosticSteps = (draft.diagnosticKinds || []).map(kind => {
        const answer = draft.diagnostics?.[kind] || '';
        return { kind, answer, status: answer ? 'answered' : 'skipped' };
      });
      return { confidence: draft.confidence === 'unknown' && draft.unsure ? 'uncertain' : draft.confidence,
        diagnosticSteps, elapsedSeconds: Math.max(0, Math.round((Date.now() - draft.shownAt) / 1000)), answer: draft.answer || '', evidence: draft.evidence, pos: draft.pos, unsure: draft.unsure,
        oral: draft.oral, plays: draft.plays || 0, hintLevel: draft.hintLevel || 0 };
    }

    const posInput = form.querySelector('[name=pos]');
    function updateWordForm() {
      if (!posInput) return;
      form.querySelectorAll('[name=answer]').forEach(answer => {
        answer.disabled = !posInput.value;
      });
    }
    updateWordForm();
    form.addEventListener('input', () => {
      updateWordForm();
      readFields();
      saveSession(session);
    });
    function changeHint(level) {
      readFields();
      draft.hintLevel = level;
      saveSession(session);
      renderAgain();
    }
    form.querySelector('#p0-hint')?.addEventListener('click', () => changeHint(1));
    form.querySelector('#p0-explain')?.addEventListener('click', () => changeHint(2));
    form.addEventListener('submit', event => {
      event.preventDefault();
      if (!locked || needsCorrection) readFields();
      if (item.audio && !draft.plays) {
        status.textContent = '请先完整播放一次英文。若无法播放，请查看播放区域的提示。';
        return;
      }
      if (showPos && !draft.pos) {
        status.textContent = '请先选择你判断的词性，再写词形。';
        return;
      }
      if ((!locked || needsCorrection) && !draft.answer && !showExplanation) {
        status.textContent = '请先填写或选择答案。';
        return;
      }

      const now = new Date().toISOString();
      if (!locked) {
        const currentAttempt = engine.start(item, snapshot(), now, api.date);
        if (test) {
          advance(engine.correct(item, currentAttempt, currentAttempt.first, now));
          return;
        }
        attempts.push(currentAttempt);
        entry.attemptId = currentAttempt.id;
        // A correction begins with a fresh answer field. The first response is stored separately.
        draft.answer = '';
        saveSession(session);
        renderAgain();
        return;
      }

      if (!needsCorrection) {
        advance(engine.correct(item, attempt, { ...attempt.first, plays: draft.plays || 0 }, now));
        return;
      }
      const response = snapshot();
      const result = engine.grade(item, response);
      if (result.correct || showExplanation) {
        advance(engine.correct(item, attempt, response, now));
        return;
      }
      status.textContent = '修订答案仍需核对。可以看提示或查看解析后继续。';
    });

    if (!item.audio) return;
    const audio = session.audio || settings.audio;
    const play = app.querySelector('#p0-play');
    const audioStatus = app.querySelector('#p0-audio-status');
    const count = app.querySelector('#p0-audio-count');
    function updateAudioControl() {
      const remaining = Math.max(0, draft.shownAt + audio.preReadSeconds * 1000 - Date.now());
      if (remaining && !draft.plays) {
        play.disabled = true;
        audioStatus.textContent = '先读题，还有 ' + Math.ceil(remaining / 1000) + ' 秒可播放。';
        preReadTimer = window.setTimeout(updateAudioControl, Math.min(1000, remaining));
        return;
      }
      play.disabled = test && (draft.plays || 0) >= limit;
      audioStatus.textContent = play.disabled ? '已达到验证播放上限。' : '';
    }
    updateAudioControl();
    app.querySelector('#p0-audio-defer').addEventListener('click', () => {
      if (attempt) return;
      if (route !== 'daily') {
        api.navigate('home');
        return;
      }
      deferAudio({ reason: 'audio-unavailable', exposed: Boolean(draft.plays), at: new Date().toISOString() });
    });
    play.addEventListener('click', () => {
      play.disabled = true;
      audioStatus.textContent = '正在播放…';
      function failure(message) {
        if (!play.isConnected) return;
        play.disabled = false;
        app.querySelector('#p0-audio-defer').hidden = false;
        audioStatus.textContent = (typeof message === 'string' && message) || '英文播放失败。请检查设备语音和音量，或换一个浏览器再试。';
      }
      if (typeof api.playEnglish !== 'function') {
        failure('当前环境无法播放英文，请换一个支持英文语音的浏览器。');
        return;
      }
      cancelPlayback = api.playEnglish(item.audio, audio.rate, {
        onend() {
          if (!play.isConnected) return;
          draft.plays = (draft.plays || 0) + 1;
          saveSession(session);
          count.textContent = '完整播放 ' + draft.plays + ' 次' + (test ? ' / 最多 ' + limit + ' 次' : '');
          updateAudioControl();
        },
        onerror: failure
      });
    });
  }

  function renderListening(context) {
    const { item, test, attempt, draft, advance, save, renderAgain, page, api,
      app, escape, engine, listeningResults, stage, position, audio, oralKey, defer, deferControl } = context;
    const contrast = item.mode === 'contrast';
    const phase = contrast ? (attempt ? 'text' : draft.phase || 'oral') : 'written';
    const playback = draft.playback || (draft.playback = {
      full: 0, extra: 0, sentences: item.sentences.map(() => 0), rate: test ? 1 : audio.rate,
      preReadSeconds: audio.preReadSeconds
    });
    const segmentCount = () => playback.sentences.reduce((total, count) => total + count, 0);
    const oral = api.readOral?.(attempt?.id || oralKey) || [];
    const correction = Boolean(attempt) && !contrast;
    const fieldsOpen = !correction || !attempt.firstGrade.correct;
    const instructions = test ? '先预读表格。按题目顺序完成，听不清可以留空，交卷前检查填写范围。'
      : phase === 'oral' ? '逐句听新材料。请孩子先口头复述或回答，家长可在本机逐项记录原话。'
        : phase === 'text' ? '听后书面答案已保存。现在读原文，再独立填写同一张表。'
          : correction ? '对照参考和自己的首次答案，核对信息、拼写与填写范围。'
            : '先预读表格，想一想每空要填哪类信息。顺着表格定位，先简记，最后回读检查。';
    const table = '<table id="p0-listening-table"><caption>' +
      (phase === 'oral' ? '家长口答记录（选填，仅本机）' : '听力信息表') + '</caption><thead>' +
      '<tr><th scope="col">要找的信息</th><th scope="col">答案</th></tr></thead><tbody>' +
      item.fields.map((field, index) => {
        const name = phase === 'oral' ? 'oral-answer' : 'field-answer';
        const entered = phase === 'oral' ? oral[index] : (draft.fieldAnswers || [])[index];
        const category = !test && item.listeningVariant !== 'L2-B' && phase === 'written' && !correction && field.category
          ? '<small>' + escape(field.category) + '</small>' : '';
        return '<tr><th scope="row"><label for="p0-listen-field-' + index + '">' +
          escape(field.label) + '</label>' + category +
          '</th><td><input id="p0-listen-field-' + index + '" name="' + name +
          '" value="' + escape(entered || '') + '" maxlength="120" type="text" autocomplete="off" ' +
          'spellcheck="false" autocapitalize="off"></td></tr>';
      }).join('') + '</tbody></table>';
    const segmented = !test && phase !== 'text' && !correction;
    const player = phase === 'text' || correction ? '' : '<section class="p0-audio">' +
      '<p id="p0-audio-count"></p>' +
      (!contrast ? '<button type="button" id="p0-play" class="btn btn-secondary">整段播放英文</button>' : '') +
      (segmented ? '<div class="p0-segments" aria-label="逐句播放">' +
        item.sentences.map((sentence, index) => '<button class="btn btn-secondary" type="button" data-p0-segment="' +
          index + '">播放第 ' + (index + 1) + ' 句</button>').join('') + '</div>' : '') +
      '<p id="p0-audio-status" role="status"></p>' +
      '<button type="button" class="btn btn-secondary" id="p0-audio-defer"' +
      (draft.audioError ? '' : ' hidden') + '>暂缓听力，继续其他任务</button></section>';
    const feedback = correction ? listeningResults(item, attempt.firstGrade.listening,
      attempt.first.fieldAnswers || [], '锁定的首次答案', true, oral) :
      '';
    const transcript = correction || phase === 'text' ?
      '<div class="p0-passage" id="p0-listening-transcript" lang="en">' +
        item.sentences.map(escape).join(' ') + '</div>' : '';
    const oralFields = !contrast && !test && !correction ? '<details class="p0-attempt p0-oral"><summary>家长口答记录（选填，仅本机）</summary>' +
      item.fields.map((field, index) => '<label class="p0-field">' + escape(field.label) +
        '<input name="oral-answer" type="text" maxlength="120" value="' + escape(oral[index] || '') + '" autocomplete="off"></label>').join('') +
      '</details>' : '';
    const buttonText = phase === 'oral' ? '进入书面填写' : phase === 'text' ? '提交文本对照' :
      test ? '交卷' : contrast ? '锁定书面答案' : correction ? '完成复盘并继续' : '锁定首次答案';
    page(contrast ? '听力对照' : '听力' , '<article class="card"><p class="p0-step">' +
      (test ? (item.listeningVariant === 'L2-B' ? '微语篇独立验证' : '完整短文独立验证') : contrast ? listeningConditions[phase] : escape(stage || '听力')) +
      ' · ' + position + '</p><h1>' + escape(item.prompt) + '</h1><p>' + instructions + '</p>' +
      (test ? '<p>语速 1.0，预读 ' + playback.preReadSeconds + ' 秒，整段播放 ' + audio.testPlays + ' 次。</p>' : '') +
      player + transcript + feedback + '<form id="p0-answer">' +
      (fieldsOpen ? table : '') + oralFields + (!attempt && phase === 'written' ?
        confidenceField(draft.confidence) : '') + '<button class="btn btn-primary" type="submit">' +
      buttonText + '</button>' + deferControl + '<p id="p0-status" role="status"></p></form></article>');
    const form = app.querySelector('#p0-answer');
    const status = app.querySelector('#p0-status');
    const values = name => Array.from(form.querySelectorAll('[name="' + name + '"]'), input => input.value.trim());
    const saveOral = (key, entries) => {
      if (entries.some(Boolean)) api.saveOral?.(key, entries);
    };
    form.addEventListener('input', event => {
      if (event.target.name === 'oral-answer') {
        api.saveOral?.(oralKey, values('oral-answer'));
        return;
      }
      draft.fieldAnswers = values('field-answer');
      draft.confidence = form.elements.confidence?.value || draft.confidence;
      save();
    });
    let playing = false;
    form.addEventListener('submit', event => {
      event.preventDefault();
      if (playing) {
        status.textContent = '请等播放结束后再提交。';
        return;
      }
      const segments = segmentCount();
      const heardAllSentences = playback.sentences.every(Boolean);
      if (!attempt && (test ? playback.full < audio.testPlays : contrast ? !heardAllSentences :
        !playback.full && !heardAllSentences)) {
        status.textContent = test ? '请按规则完成整段播放后再交卷。' :
          contrast ? '请完成每句播放后再继续。' : '请先完整听一遍，或依次听完各句。';
        return;
      }
      if (phase === 'oral') {
        api.saveOral?.(oralKey, values('oral-answer'));
        draft.phase = 'written';
        draft.oralPlayback = { ...playback, sentences: playback.sentences.slice(), failed: draft.audioFailedCount || 0 };
        save();
        renderAgain();
        return;
      }
      const now = new Date().toISOString();
      const fieldAnswers = values('field-answer');
      const oralSnapshot = form.querySelector('[name="oral-answer"]') ? values('oral-answer') :
        oral;
      playback.failed = draft.audioFailedCount || 0;
      const response = {
        fieldAnswers,
        confidence: attempt?.first.confidence || draft.confidence || 'unknown',
        unsure: ['uncertain', 'guess'].includes(attempt?.first.confidence || draft.confidence),
        elapsedSeconds: Math.max(0, Math.round((Date.now() - draft.shownAt) / 1000)),
        playback,
        condition: phase === 'text' ? 'text' : contrast ? 'written' : segments ? 'segment' : 'whole',
        oralFields: item.fields.map((_, index) => oralSnapshot[index] ? 'recorded' : 'unrecorded')
      };
      if (contrast) {
        if (draft.oralPlayback) response.conditionPlayback = { oral: draft.oralPlayback };
        response.conditionAnswers = phase === 'text' ? { written: attempt.first.fieldAnswers, text: fieldAnswers } :
          { written: fieldAnswers };
      }
      if (attempt) {
        if (correction && !fieldsOpen) Object.assign(response, attempt.first);
        if (correction && fieldsOpen) response.hintLevel = 2;
        advance(engine.correct(item, attempt, response, now));
        return;
      }

      const started = engine.start(item, response, now, api.date);
      saveOral(started.id, oralSnapshot);
      api.saveOral?.(oralKey, []);
      if (test) {
        advance(engine.correct(item, started, response, now));
        return;
      }
      context.lock(started);
      draft.fieldAnswers = [];
      save();
      renderAgain();
    });

    if (!player) return;
    const play = app.querySelector('#p0-play');
    const count = app.querySelector('#p0-audio-count');
    const audioStatus = app.querySelector('#p0-audio-status');
    const postpone = app.querySelector('#p0-audio-defer');
    const controls = Array.from(app.querySelectorAll('#p0-play, [data-p0-segment]'));
    const remainingPreRead = () => Math.max(0, draft.shownAt + playback.preReadSeconds * 1000 - Date.now());
    function updateControls() {
      const remaining = remainingPreRead();
      controls.forEach(control => {
        control.disabled = Boolean(playing || remaining || (test && playback.full >= audio.testPlays));
      });
      count.textContent = '完整播放 ' + playback.full + ' 次' +
        (test ? ' / ' + audio.testPlays + ' 次' : ' · 逐句 ' + segmentCount() + ' 次');
      audioStatus.textContent = playing ? '正在播放…' : remaining ?
        '先读表格，还有 ' + Math.ceil(remaining / 1000) + ' 秒可播放。' :
        draft.audioError || (test && play.disabled ? '已完成本次验证的播放次数。' : '');
      postpone.hidden = !draft.audioError;
      if (remaining) preReadTimer = window.setTimeout(updateControls, Math.min(1000, remaining));
    }

    function playAudio(index) {
      if (playing || remainingPreRead() || (test && playback.full >= audio.testPlays)) return;
      playing = true;
      draft.audioError = '';
      updateControls();
      const failure = message => {
        if (!count.isConnected) return;
        playing = false;
        draft.audioError = (typeof message === 'string' && message) ||
          '英文播放失败。请检查设备语音或换一个浏览器再试。';
        draft.audioFailedCount = (draft.audioFailedCount || 0) + 1;
        save();
        updateControls();
      };
      if (typeof api.playEnglish !== 'function') {
        failure('当前设备没有可用的英文语音。');
        return;
      }
      cancelPlayback = api.playEnglish(index == null ? item.sentences.join(' ') : item.sentences[index], playback.rate, {
        onend() {
          if (!count.isConnected) return;
          playing = false;
          if (index == null) {
            playback.full++;
            if (!test && playback.full > 2) playback.extra++;
          } else {
            playback.sentences[index]++;
          }
          save();
          updateControls();
        },
        onerror: failure
      });
    }
    play?.addEventListener('click', () => playAudio());
    controls.filter(control => control.dataset.p0Segment !== undefined).forEach(control => {
      control.addEventListener('click', () => playAudio(Number(control.dataset.p0Segment)));
    });
    postpone.addEventListener('click', () => {
      api.saveOral?.(oralKey, []);
      defer({ reason: 'audio-unavailable',
        exposed: playback.full > 0 || segmentCount() > 0, playback, at: new Date().toISOString() });
    });
    updateControls();
  }

  window.P0UI = { render, leave: stopPlayback };
})();
