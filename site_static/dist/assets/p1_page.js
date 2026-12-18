(function () {
  'use strict';

  const version = 'p1.2';
  const dailyTarget = 20;
  const answerUnits = item => item.fields?.length || 1;
  const ruleFields = [
    ['minFamilies', '稳定所需独立题族', 2, 10],
    ['minAnswers', '稳定所需有效答案', 5, 50],
    ['percent', '稳定正确率（%）', 50, 100],
    ['repeat', '触发复查的连续低表现次数', 2, 10],
    ['retestDays', '稳定后间隔复测天数', 1, 90],
  ];

  function plan(base, bank, date, settings, attempts, observations, preferences, sessions = {}) {
    const p1 = window.P1Engine;
    const profiles = p1.profile(bank, attempts, observations, preferences, date);
    const p0 = window.P0Engine;
    const budget = Math.max(5, (preferences.minutes || 25) - 5);
    const cfg = p0.config(settings);
    const requested = Object.values(cfg.minutes).reduce((sum, minutes) => sum + minutes, 0);
    const minutes = { ...cfg.minutes };
    if (requested > budget) {
      const order = ['forms', 'logic', 'combined', 'review', 'listening'];
      const floor = { forms: 0, logic: 0, combined: 1, review: 0, listening: 1 };
      let total = requested;
      for (const key of order) {
        const cut = Math.max(0, Math.min(total - budget, minutes[key] - floor[key]));
        minutes[key] -= cut;
        total -= cut;
      }
    }
    const due = preferences.manual ? [] : p0.due(bank, date, attempts, cfg);
    const scheduled = base(bank, date, { ...cfg, minutes }, attempts);
    const listening = scheduled.find(block => block.key === 'listening');
    const startedBaseline = attempts.some(attempt => attempt.listeningVariant === 'L2-B' && attempt.finishedAt);
    const visited = new Set(attempts.map(attempt => attempt.family));
    const exposed = new Set(Object.values(sessions).flatMap(session => session.blocks.flatMap(block =>
      block.entries.filter(entry => entry.deferred?.exposed).map(entry => entry.itemId))));
    const matchesMicro = item => item.sentences?.length === (preferences.microSentences || 3) &&
      item.fields?.length === (preferences.microTargets || 3);
    const l2b = bank.find(item => item.listeningVariant === 'L2-B' && item.mode === 'test' && matchesMicro(item) &&
      !visited.has(item.family) && !exposed.has(item.id));
    if (listening?.minutes && listening.mode !== 'test' && !startedBaseline &&
        cfg.starts.listening === -1 && preferences.microCue !== 'guided' && l2b) {
      listening.mode = 'test';
      listening.items = [{ ...l2b, practice: 'baseline' }];
      listening.reason = '先做一篇无中文类别提示的陌生微语篇，核对能否独立提取信息。';
    } else if (listening?.minutes && listening.mode !== 'test' && cfg.starts.listening === -1) {
      const support = attempts.filter(a => a.listeningVariant === 'L2-B' && a.finishedAt).at(-1);
      const score = support?.firstGrade?.listening;
      if (preferences.microCue === 'guided' || (score && score.strict / score.total < 0.8)) {
        const item = bank.find(item => item.listeningVariant === 'L2-A' && matchesMicro(item) && !visited.has(item.family));
        if (item) {
          listening.items = [{ ...item, practice: 'training' }, ...listening.items.filter(row => row.id !== item.id)]
            .slice(0, Math.max(1, listening.items.length));
          listening.reason = '先用同长度和同空数的类别提示练习，再用陌生材料复测。';
        } else if (preferences.microCue !== 'guided' && l2b) {
          listening.mode = 'test';
          listening.items = [{ ...l2b, practice: 'transfer' }];
          listening.reason = '用同长度和同空数的陌生微语篇复测独立提取。';
        }
      }
    }
    const urgent = profiles.find(row => row.status === '待诊断' && row.patterns.length >= 2);
    const existing = new Set(scheduled.flatMap(block => block.items.map(item => item.id)));
    const repair = !preferences.manual && urgent && ['forms', 'logic', 'evidence'].map(track =>
      p0.trainingItems(bank, track, date, attempts, cfg, 8)).flat()
      .filter(item => !existing.has(item.id) && !(preferences.locked || []).includes(item.track));
    const priority = repair && p1.rerank(repair, profiles).find(item => item.p1.skill === urgent.id);
    const donor = priority && scheduled.find(block =>
      block.mode === 'train' && block.key !== 'listening' && block.key !== priority.track &&
      !(preferences.locked || []).includes(block.key) && block.items.length >= 2);
    const blocks = scheduled.map(block => {
      const locked = (preferences.locked || []).includes(block.key);
      const adaptive = !preferences.manual && !locked && block.mode === 'train' && block.items.length;
      let items = block.items;
      if (adaptive && !block.reason && block.key !== 'listening') {
        const candidates = p0.trainingItems(bank, block.key, date, attempts, cfg, 16);
        items = p1.rerank(candidates, profiles).slice(0, items.length);
      }
      const next = due.find(item => item.track === block.key);
      const transfer = adaptive && block.key !== 'listening' && next?.track === block.key;
      if (transfer) items = [{ ...next }, ...items.slice(0, -1)];
      if (transfer) block.mode = 'test';
      if (transfer) items = [items[0]];
      if (block === donor && !transfer) items = [...items.slice(0, -1), priority];
      const reason = block.reason || (transfer ? '用陌生题替换一项练习，核对到期迁移。' :
        (block === donor && !transfer ? '替换一项练习，优先复查重复错误。' : items[0]?.p1?.reason) || (items.length ? '保留对应专项的日常训练或验证。' : '暂无符合条件的材料。'));
      return { ...block, items, reason, budget: block.minutes, ruleVersion: version };
    });
    if (preferences.manual) return blocks;
    return fillDailyTarget(blocks, bank, date, attempts, cfg, profiles, preferences);
  }

  function fillDailyTarget(blocks, bank, date, attempts, cfg, profiles, preferences) {
    const p0 = window.P0Engine;
    const p1 = window.P1Engine;
    const occupied = new Set();
    let total = 0;
    // Preserve scheduled diagnostic and verification material ahead of training.
    for (const block of [...blocks].sort((a, b) => Number(b.mode === 'test') - Number(a.mode === 'test'))) {
      block.items = block.items.filter(item => {
        if (occupied.has(item.family)) return false;
        occupied.add(item.family);
        total += answerUnits(item);
        return true;
      });
    }

    // Train only at the current stage; tests remain independently scheduled.
    // Additional tracks can supply weak-skill practice while retaining weekly rotation.
    const tracks = ['forms', 'logic', 'evidence', 'open', 'cloze', 'wordbank', 'discourse', 'listening'];
    const candidates = new Map();
    for (const track of tracks) {
      const block = blocks.find(row => row.key === track);
      const enabled = track === 'forms' || track === 'logic' || track === 'listening'
        ? cfg.minutes[track] > 0 : cfg.minutes.combined > 0;
      if (!enabled || preferences.locked?.includes(track) || block?.mode === 'test' ||
          (track === 'listening' && block?.reason?.startsWith('先用同长度'))) continue;
      candidates.set(track, p1.rerank(p0.trainingItems(bank, track, date, attempts, cfg, bank.length), profiles));
    }

    // Explicit test and review appointments have priority over ordinary practice.
    // Non-manual legacy minute settings may otherwise schedule more than the new target.
    while (total > dailyTarget) {
      const donors = blocks.filter(block => block.mode === 'train' && !preferences.locked?.includes(block.key) &&
        block.items.length > 1 && block.items.some(item => item.practice !== 'spot-check'))
        .sort((a, b) => b.items.length - a.items.length);
      if (!donors.length) break;
      const donor = donors[0];
      const index = donor.items.findLastIndex(item => item.practice !== 'spot-check');
      const item = donor.items.splice(index, 1)[0];
      total -= answerUnits(item);
      occupied.delete(item.family);
    }

    while (total < dailyTarget) {
      const choices = [...candidates].flatMap(([track, pool]) => {
        const item = pool.find(row => !occupied.has(row.family) && answerUnits(row) <= dailyTarget - total);
        if (!item) return [];
        const block = blocks.find(row => row.key === track);
        const assigned = block?.items.reduce((sum, row) => sum + answerUnits(row), 0) || 0;
        // A weaker skill earns additional slots, balanced against existing coverage.
        const weight = 1 + item.p1.priority;
        return [{ track, item, block, score: weight / (1 + assigned) }];
      }).sort((a, b) => b.score - a.score);
      const next = choices[0];
      if (!next) break;
      let block = next.block;
      if (!block) {
        block = { key: next.track, mode: 'train', minutes: 0, budget: 0,
          items: [], reason: next.item.p1.reason, ruleVersion: version };
        blocks.push(block);
      }
      block.items.push(next.item);
      occupied.add(next.item.family);
      total += answerUnits(next.item);
    }
    return blocks.map(block => ({
      ...block, answerUnits: block.items.reduce((sum, item) => sum + answerUnits(item), 0),
      dailyTarget, plannedUnits: total,
    }));
  }

  function render(app, api) {
    const engine = window.P1Engine;
    const { state, bank, date, observations, preferences, escapeHtml: esc } = api;
    const attempts = state.attempts || [];
    const profiles = engine.profile(bank, attempts, observations, preferences, date);
    const report = engine.report(bank, attempts, observations, state.sessions || {}, date, preferences);
    const skills = profiles.map(skill => `<details class="card"><summary>${esc(skill.label)} · ${esc(skill.status)}</summary>
      <p>有效独立验证 ${skill.correct}/${skill.valid} · ${skill.families} 个题族 · 辅助作答 ${skill.assisted || 0}</p>
      <p>最近验证 ${esc(skill.latest || '暂无')} · ${esc(skill.next || '')}</p>
      <p>${esc((skill.patterns || []).map(pattern => typeof pattern === 'string' ? pattern : pattern.hypothesis).join(' · '))}</p>
      <ul>${(skill.evidence || []).slice(-6).map(row => `<li>${esc(row.date || '')} ${esc(row.itemId || row.attemptId || row.ref || row.source || '')} ${esc(row.type || '')}</li>`).join('')}</ul></details>`).join('');
    function groups(rows) {
      return (rows || []).length ? `<ul>${rows.map(group => `<li>${esc(group.label || group.key || group.skill || '')} ·
        严格正确 ${group.correct ?? group.strict ?? 0}/${group.total ?? group.valid ?? 0} · 空白 ${group.blanks ?? 0} · 辅助 ${group.assisted ?? 0}
        ${!group.informationTotal ? '' : ' · 信息命中 ' + group.information + '/' + group.informationTotal}
        ${group.elapsedMs ? ' · ' + Math.round(group.elapsedMs / 1000) + ' 秒' : ''}</li>`).join('')}</ul>` : '<p>缺少可比较的独立验证样本。</p>';
    }
    app.innerHTML = api.topBar('学习成长') + `<main class="container p0">
      <nav class="p0-nav"><a href="#/p0">每日打卡</a><a href="#/p0/history">练习记录</a></nav>
      <section class="card"><h1>能力画像</h1><p>查看独立新题、提示条件与下一步。证据不足时继续收集。</p></section>
      ${skills}
      <section class="card"><h2>四周回顾</h2><p>${esc(report.from || '')} 至 ${esc(report.to || date)}</p>
      <h3>本周期</h3>${groups(report.groups)}
      <h3>上一周期</h3>${groups(report.previousGroups)}
      <p>音频等技术故障 ${report.techFailures || 0} · 未完成或缺测 ${report.missing || 0}</p>
      <ul>${(report.suggestions || []).map(row => '<li>' + esc(typeof row === 'string' ? row : (row.label ? row.label + ' · ' : '') + (row.next || '')) + '</li>').join('')}</ul></section>
      <details class="card"><summary>家长记录与规则</summary>
        <form id="p1-settings"><h2>计划规则</h2>
          <label class="p0-field">初始编排分钟预算<input type="number" name="minutes" min="10" max="60" value="${preferences.minutes || 25}"></label>
          <p>自动编排每日目标为 20 道，听力按空数计。分钟预算用于初始分配，自动补题后实际用时可能不同；开启手动编排后按分钟预算和原有周轮换安排。</p>
          ${ruleFields.map(([key, label, min, max]) =>
            `<label class="p0-field">${label}<input type="number" name="${key}" min="${min}" max="${max}" value="${engine.config(preferences)[key]}"></label>`).join('')}
          <label class="p0-choice"><input name="manual" type="checkbox" ${preferences.manual ? 'checked' : ''}>手动编排，按分钟预算保留周轮换</label>
          ${[['logic','逻辑'],['forms','词形'],['evidence','多信息整合'],['listening','听力']].map(([key,label]) =>
            `<label class="p0-choice"><input name="locked" type="checkbox" value="${key}" ${preferences.locked?.includes(key) ? 'checked' : ''}>锁定${label}的选题顺序</label>`).join('')}
          <label class="p0-field">微语篇句数<input type="number" name="microSentences" min="2" max="6" value="${preferences.microSentences || 3}"></label>
          <label class="p0-field">微语篇目标数<input type="number" name="microTargets" min="1" max="5" value="${preferences.microTargets || 3}"></label>
          <label class="p0-field">微语篇提示<select name="microCue"><option value="auto">先无提示验证</option>
            <option value="guided" ${preferences.microCue === 'guided' ? 'selected' : ''}>优先类别提示训练</option></select></label>
          <p>微语篇无匹配材料时按当天原有听力安排练习。语速和播放次数在训练设置调整。</p>
          <button class="btn btn-primary">保存规则</button><p>从下一次未开始的计划生效。</p></form>
        <form id="p1-observation"><h2>添加观察</h2><p>已确认的考试或诊断证据单独保存，仅本机。</p>
          <label class="p0-field">来源或题型<input name="source" required maxlength="80"></label>
          <label class="p0-field">关联能力<select name="skill"><option value="">不指定</option>
            ${profiles.map(row => '<option value="' + esc(row.id) + '">' + esc(row.label) + '</option>').join('')}</select></label>
          <label class="p0-field">条件（可留空）<input name="condition" maxlength="100"></label>
          <label class="p0-field">日期（可留空）<input type="date" name="date"></label>
          <label class="p0-field">分数或证据<textarea name="note" required maxlength="300"></textarea></label>
          <button class="btn btn-secondary">确认并保存观察</button>
        </form>
        <ul>${observations.map(row => `<li>${esc(row.date || '日期未知')} · ${esc(row.source)} · ${esc(row.condition || '条件未知')} · ${esc(row.note)}</li>`).join('')}</ul>
        <form id="p1-reflection"><label class="p0-field">今天练习的感受（可选）<textarea name="note" maxlength="180">${esc(api.reflection || '')}</textarea></label>
          <button class="btn btn-secondary">保存感受</button></form>
      <p><button type="button" class="btn btn-secondary" id="p1-export">导出本机 P1 记录</button></p>
        <label class="p0-field">恢复本机 P1 记录<input type="file" id="p1-import" accept=".json,application/json"></label>
      </details><p id="p1-status" role="status"></p></main>`;
    function bind(id, handler) {
      app.querySelector(id).addEventListener('submit', event => {
        event.preventDefault();
        handler(new FormData(event.currentTarget));
        app.querySelector('#p1-status').textContent = '已保存到本机。';
      });
    }
    bind('#p1-settings', data => api.savePreferences(Object.fromEntries(
      [['minutes', Number(data.get('minutes'))], ['manual', data.has('manual')], ['locked', data.getAll('locked')], ['microSentences', Number(data.get('microSentences'))],
        ['microTargets', Number(data.get('microTargets'))], ['microCue', data.get('microCue')],
        ...ruleFields.map(([key]) => [key, Number(data.get(key))])])));
    bind('#p1-observation', data => api.addObservation({
      source: data.get('source').trim(), skill: data.get('skill'), condition: data.get('condition').trim(), date: data.get('date'), note: data.get('note').trim()
    }));
    bind('#p1-reflection', data => api.saveReflection(data.get('note').trim()));
    app.querySelector('#p1-export').onclick = () => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(api.backup(), null, 2)], { type: 'application/json' }));
      const link = document.createElement('a');
      link.href = url;
      link.download = 'english-checkin-p1.json';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    };
    app.querySelector('#p1-import').onchange = async event => {
      const file = event.target.files[0];
      if (!file) return;
      try {
        const backup = JSON.parse(await file.text());
        if (backup.version !== 1 || !Array.isArray(backup.observations) || !backup.preferences ||
            !backup.observations.every(row => typeof row?.id === 'string' && typeof row.source === 'string' &&
              typeof row.note === 'string')) throw new Error('invalid backup');
        api.restore(backup);
      } catch (error) {
        app.querySelector('#p1-status').textContent = '无法读取这份 P1 备份。';
      }
    };
  }

  window.P1Page = { plan, render, answerUnits, dailyTarget };
})();
