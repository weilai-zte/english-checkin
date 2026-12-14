(function () {
  'use strict';

  const labels = {
    forms: '词汇与词形', logic: '逻辑专项', evidence: '多信息整合', listening: '听力',
    open: '开放式语篇填空', cloze: '完形填空', wordbank: '选词变形', discourse: '篇章逻辑',
    verify: '陌生题验证', light: '轻量复习', review: '错题复盘'
  };
  const logicStages = ['中文关系诊断', '英文句意', '英文关系识别', '连接词生成', '完整语篇迁移'];
  const listeningStages = ['单词听写', '句子选择', '单句信息填空', '短文信息填空'];
  const practiceLabels = {
    training: '训练独立作答', review: '原题或同题族复习', baseline: '陌生题基线', transfer: '延迟新题验证'
  };
  const sessionTypes = Object.keys(labels);
  const posChoices = ['名词', '动词', '形容词', '副词'];
  let cancelPlayback;
  let preReadTimer;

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
    const route = (Array.isArray(params) ? params[0] : params) || 'daily';
    const attempts = state.attempts || (state.attempts = []);
    const sessions = state.sessions || (state.sessions = {});
    const itemsById = new Map(api.bank.map(item => [item.id, item]));
    const attemptById = new Map(attempts.map(item => [item.id, item]));
    const subnav = '<nav class="p0-nav" aria-label="专项导航">' +
      '<a href="#/p0">今日任务</a><a href="#/p0/history">练习记录</a>' +
      '<a href="#/p0/settings">训练设置</a><a href="#/learn">原有练习</a></nav>';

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
      return '<div class="p0-links">' + ['forms', 'logic', 'evidence', 'listening', 'review', 'verify']
        .map(key => '<a class="btn btn-secondary" href="#/p0/' + key + '">' + labels[key] + '</a>').join('') +
        '<a class="btn btn-secondary" href="#/checkin-config">原有打卡入口</a></div>';
    }

    function scoreText(correct) {
      return correct ? '正确' : '待复盘';
    }

    function recordsSummary(values) {
      const groups = new Map();
      for (const attempt of values) {
        const key = attempt.track;
        const group = groups.get(key) || { training: [0, 0], review: [0, 0],
          baseline: [0, 0], transfer: [0, 0], revised: 0 };
        const tally = group[attempt.practice] || group.training;
        tally[0] += Number(attempt.firstGrade.correct);
        tally[1]++;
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

    function attemptDetail(attempt) {
      const item = itemsById.get(attempt.itemId);
      if (!item) return '';
      const grade = attempt.firstGrade;
      const final = attempt.finalGrade;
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
        escape(attempt.first.answer) + (attempt.first.unsure ? '（不确定）' : '') +
        '</p><p>最后作答 ' + escape(attempt.final.answer) + ' · ' + scoreText(final.correct) +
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
      page('专项练习记录', '<div class="card"><h1>练习记录</h1>' +
        (complete.length
          ? '<ul class="p0-summary">' + recordsSummary(complete) + '</ul>' + recent.map(attemptDetail).join('')
          : '<p>完成一次专项练习后，这里会显示作答记录。</p>') + '</div>');
      return;
    }

    if (route === 'settings') {
      function numberField(name, label, value, min, max, step = 1) {
        return '<label class="p0-field">' + label + '<input type="number" required name="' + name +
          '" value="' + value + '" min="' + min + '" max="' + max + '" step="' + step + '"></label>';
      }
      function startField(name, label, value, stages) {
        return '<label class="p0-field">' + label + '<select name="' + name + '">' +
          stages.map((stage, index) => '<option value="' + index + '"' + (index === value ? ' selected' : '') +
            '>' + stage + '</option>').join('') + '</select></label>';
      }
      page('专项训练设置', '<div class="card"><form id="p0-settings"><h1>训练设置</h1>' +
        '<p>时间预算用于分配题量。已开始的任务保留原编排。</p><fieldset><legend>每日时间预算（分钟）</legend>' +
        Object.entries(settings.minutes).map(([key, value]) =>
          numberField(key, labels[key] || '当天综合', value, 0, 60)).join('') +
        '</fieldset><fieldset><legend>训练起点</legend>' +
        startField('logicStart', '逻辑', settings.starts.logic, logicStages) +
        startField('listeningStart', '听力', settings.starts.listening, listeningStages) +
        '</fieldset><fieldset><legend>听力与延迟验证</legend>' +
        numberField('rate', '播放语速（正常为 1）', settings.audio.rate, 0.6, 1.25, 0.05) +
        numberField('preReadSeconds', '预读秒数', settings.audio.preReadSeconds, 0, 60) +
        numberField('testPlays', '验证播放上限', settings.audio.testPlays, 1, 5) +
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
      const available = api.bank.filter(item => item.mode !== 'test' || !reserved.has(item.family));
      if (route === 'daily') return engine.plan(available, api.date, settings, attempts);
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

    function createSession(blocks) {
      const session = {
        date: api.date, index: 0, audio: settings.audio,
        blocks: blocks.map(block => ({
          key: block.key, minutes: block.minutes, mode: block.mode,
          entries: block.items.map(item => ({ itemId: item.id, practice: item.practice }))
        }))
      };
      sessions[sessionKey] = session;
      saveSession(session);
      renderAgain();
    }

    const sessionKey = api.date + ':' + route;
    const session = sessions[sessionKey];
    if (!session) {
      const blocks = prepareBlocks();
      const label = route === 'daily' ? '今日专项打卡' : labels[route] || '专项练习';
      const totalMinutes = blocks.reduce((total, block) => total + block.minutes, 0);
      const hasItems = blocks.some(block => block.items.length);
      page(label, '<section class="card"><h1>' + label + '</h1>' +
        (route === 'daily' ? '<p>预计 ' + totalMinutes + ' 分钟 · ' +
          (api.checkedIn ? '今日已打卡，可继续练习。' : '作答并完成复盘即可打卡。') + '</p>' : '') +
        '<ul class="p0-plan">' + blocks.map(block =>
          '<li><strong>' + labels[block.key] + '</strong>' +
          (block.minutes ? ' · ' + block.minutes + ' 分钟' : '') +
          ' · ' + (block.items.length ? block.items.length + ' 题' :
            block.key === 'light' ? '可选自主阅读' : '暂无可做题目') + '</li>').join('') + '</ul>' +
        (blocks.some(block => block.key === 'light' && block.minutes) ?
          '<p>周日可以自主阅读英语材料，或从错题复盘中挑题复习。</p>' : '') +
        (hasItems ? '<button id="p0-start" class="btn btn-primary">开始练习</button>' :
          '<p>' + (route === 'verify' ? '达到延迟间隔且有未见题族时，验证题会出现在这里。' :
            route === 'review' ? '有需要复盘的作答后，这里会提供原题重练。' : '当前暂无可用题目。') + '</p>') +
        '</section>' + (route === 'daily' ? trackLinks() : ''));
      app.querySelector('#p0-start')?.addEventListener('click', () => createSession(blocks));
      return;
    }

    const queue = session.blocks.flatMap((block, blockIndex) => block.entries.map(entry => ({ block, blockIndex, entry })));
    const current = queue[session.index];
    if (!current) {
      const completed = queue.map(({ entry }) => attemptById.get(entry.attemptId)).filter(attempt => attempt?.finalGrade);
      const total = completed.length;
      const correct = completed.filter(attempt => attempt.firstGrade.correct).length;
      const isDaily = route === 'daily';
      const nextBlocks = isDaily ? [] : prepareBlocks();
      const canRepeat = nextBlocks.some(block => block.items.length);
      page(isDaily ? '今日专项任务' : '练习完成', '<div class="card"><h1>练习完成</h1>' +
        '<p>已完成 ' + total + '/' + queue.length + ' 题 · 首次答对 ' + correct + ' 题</p>' +
        '<ul class="p0-summary">' + recordsSummary(completed) + '</ul>' +
        (isDaily && !api.checkedIn && total && total === queue.length ?
          '<button class="btn btn-primary" id="p0-finish">完成今日打卡</button>' : '') +
        '<p id="p0-finish-status" role="status">' +
        (isDaily && api.checkedIn ? '今日已完成打卡。' : '') + '</p>' +
        '</div><div class="card"><h2>逐题复盘</h2>' + completed.map(attemptDetail).join('') + '</div>' +
        (canRepeat ? '<button class="btn btn-primary" id="p0-repeat">再练一组</button>' : '') +
        '<a class="btn btn-secondary" href="#/home">返回首页</a>' + trackLinks());
      app.querySelector('#p0-repeat')?.addEventListener('click', () => createSession(nextBlocks));
      app.querySelector('#p0-finish')?.addEventListener('click', event => {
        if (api.finish({ correct, total, types: session.blocks.filter(block => block.entries.length).map(block => block.key) })) {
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
      page('专项练习', '<div class="card"><p>这项任务引用的题目暂不可用。</p>' +
        '<a class="btn btn-secondary" href="#/home">返回首页</a></div>');
      return;
    }
    const item = { ...bankItem, practice: entry.practice };
    const test = block.mode === 'test';
    const attempt = attemptById.get(entry.attemptId);
    const draft = session.draft || (session.draft = { itemId: item.id, shownAt: Date.now() });
    const locked = Boolean(attempt);
    const needsReview = locked && !attempt.firstGrade.correct && !test;
    const hintLevel = draft.hintLevel || 0;
    const showPos = needsReview && Boolean(item.pos);
    const needsCorrection = needsReview;
    const showExplanation = needsReview && hintLevel >= 2;
    const showFeedback = locked && !test;
    const limit = (session.audio || settings.audio).testPlays;
    const stage = (item.track === 'logic' ? logicStages : item.track === 'listening' ? listeningStages : [])[item.stage];
    const progress = (session.index + 1) + ' / ' + queue.length;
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
      '<a id="p0-audio-defer" href="#/home" hidden>稍后回来继续听力</a></section>' : '';
    const optional = !locked ? '<label class="p0-choice"><input type="checkbox" name="unsure"' +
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
      answerField() + optional + '<div class="p0-actions"><button class="btn btn-primary" type="submit">' +
      submitLabel + '</button>' +
      (needsCorrection && !showExplanation && item.hint && !hintLevel ?
        '<button class="btn btn-secondary" id="p0-hint" type="button">看提示</button>' : '') +
      (needsCorrection && !showExplanation ?
        '<button class="btn btn-secondary" id="p0-explain" type="button">查看解析</button>' : '') +
      '</div><p id="p0-status" role="status"></p></form></article>');

    const form = app.querySelector('#p0-answer');
    const status = form.querySelector('#p0-status');
    function readFields() {
      const fields = new FormData(form);
      draft.answer = String(fields.get('answer') || '').trim();
      draft.evidence = fields.getAll('evidence').map(Number);
      draft.pos = String(fields.get('pos') || '');
      if (!locked) {
        draft.unsure = fields.has('unsure');
        draft.oral = String(fields.get('oral') || '');
      }
    }
    function snapshot() {
      return { answer: draft.answer || '', evidence: draft.evidence, pos: draft.pos, unsure: draft.unsure,
        oral: draft.oral, plays: draft.plays || 0, hintLevel: draft.hintLevel || 0 };
    }

    function advance(updated) {
      const i = attempts.findIndex(value => value.id === updated.id);
      if (i >= 0) attempts[i] = updated;
      else attempts.push(updated);
      entry.attemptId = updated.id;
      session.index++;
      delete session.draft;
      if (queue[session.index]?.blockIndex !== blockIndex) block.submittedAt = new Date().toISOString();
      if (session.index === queue.length) session.completedAt = new Date().toISOString();
      saveSession(session);
      renderAgain();
      const heading = app.querySelector('main h1');
      heading?.setAttribute('tabindex', '-1');
      heading?.focus();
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

  window.P0UI = { render, leave: stopPlayback };
})();
