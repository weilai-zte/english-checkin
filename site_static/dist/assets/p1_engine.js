(function (root) {
  'use strict';
  const version = 'p1.1';
  const skills = {
    vocab: '词汇辨析与搭配', pos: '词性判断', forms: '词形生成',
    relation: '逻辑识别', connector: '连接词调用', evidence: '多信息提取',
    integration: '多信息整合', reading: '篇章主旨与指代',
    listeningTarget: '听力目标提取', listeningRecord: '听力精确记录',
    listeningPassage: '连续语篇信息提取',
  };

  function config(raw = {}) {
    const limit = (key, fallback, min, max) => Number.isInteger(raw?.[key]) &&
      raw[key] >= min && raw[key] <= max ? raw[key] : fallback;
    return { minFamilies: limit('minFamilies', 2, 2, 20), minAnswers: limit('minAnswers', 5, 2, 50),
      percent: limit('percent', 80, 50, 100), repeat: limit('repeat', 2, 2, 10),
      retestDays: limit('retestDays', 14, 1, 90) };
  }

  function confidence(response = {}) {
    if (response.confidence === 'unsure') return 'uncertain';
    if (['certain', 'uncertain', 'guess', 'unknown'].includes(response.confidence)) return response.confidence;
    return response.unsure ? 'uncertain' : 'unknown';
  }

  function primary(item) {
    if (item.skills?.length === 1 && skills[item.skills[0]]) return item.skills[0];
    if (item.track === 'logic') return item.stage <= 2 ? 'relation' : 'connector';
    if (item.track === 'listening') return item.stage >= 3 ? 'listeningPassage' :
      item.stage === 2 ? 'listeningRecord' : 'listeningTarget';
    return { forms: 'forms', evidence: 'integration', open: 'connector', cloze: 'vocab',
      wordbank: 'forms', discourse: 'reading' }[item.track];
  }

  function conditions(item, first) {
    if (item.track !== 'listening') return [item.difficulty || item.step || '未标定', item.stage ?? '未知'];
    const playback = first?.playback || {};
    const hint = item.chineseHints ?? item.categoryHints ?? item.showCategories ?? item.cue ??
      (item.fields?.length ? (item.mode === 'train' ? '中文类别提示' : '无中文类别提示') : '未知');
    return [item.difficulty || item.step || '未标定', item.stage ?? '未知',
      item.listeningVariant || item.listeningVariant || item.variant || item.profile || hint, first?.condition || '未知', playback.rate ?? '未知',
      playback.full ?? first?.plays ?? '未知', playback.preReadSeconds ?? '未知',
      playback.extra ?? '未知', (playback.sentences || []).some(Boolean) ? '逐句' : ''];
  }

  function independent(item, attempt) {
    return item.mode === 'test' && ['baseline', 'transfer', 'weekly'].includes(attempt.practice) &&
      confidence(attempt.first) !== 'guess' && !attempt.firstGrade?.invalid &&
      (item.track !== 'listening' || (attempt.first?.condition === 'whole' &&
        !attempt.first.playback?.extra && !attempt.first.playback?.sentences?.some(Boolean)));
  }

  function diagnosis(item, attempt) {
    if (!attempt?.firstGrade || attempt.firstGrade.correct) return [];
    const grade = attempt.firstGrade;
    const answers = attempt.final?.diagnosticSteps || attempt.diagnosticSteps || [];
    const answered = answers.filter(row => row.status === 'answered');
    const row = (hypothesis, support, next, type) => ({
      hypothesis, support, next, type, state: '待验证',
      counter: answered.length ? ['已记录追问作答，需与参考答案或新题核对。'] : [],
      steps: answered,
    });
    if (item.track === 'logic') {
      const markers = /^(but|however|yet)$/i.test(item.answers?.[0] || '') &&
        /^(so|therefore)$/i.test(attempt.first?.answer?.trim() || '');
      return [row('句意、关系判断或连接词调用中的环节需要复查',
        [markers ? '转折位置用了因果连接词。' : '首次关系题作答与参考不一致。'],
        '先检查两个分句的句意，再确认句间关系。', markers ? 'contrast-cause' : 'logic')];
    }
    if (item.track === 'evidence') {
      if (grade.evidenceMissing) return [row('可能遗漏符合条件的证据', ['首次选择未覆盖所需证据。'],
        '在另一篇材料中先列出所有条件，再核对证据。', 'evidence-missing')];
      if (grade.evidenceCorrect && !grade.answerCorrect) {
        return [row('计算或推理过程需要复查', ['证据选齐，最终答案不一致。'],
          '用新题复述得出答案的步骤。', 'reasoning')];
      }
    }
    if (item.track === 'forms' && item.pos) return [row('需要区分词性判断与词形生成',
      ['首次词形未命中。'], '先判断空格所需词性，再生成对应词形。', 'word-form')];
    if (item.track === 'listening' && grade.listening) {
      const fields = grade.listening.fields;
      return [row('需要区分听到目标信息和准确书写',
        [fields.some(f => f.extra) ? '有目标词命中但包含多余内容。' :
          grade.listening.blanks ? '首次答案有空白。' : '严格评分存在未命中。'],
        '用相近新材料对照完整播放、口答与书面答案。', fields.some(f => f.extra) ?
          'listening-extra' : grade.listening.blanks ? 'listening-blank' : 'listening-record')];
    }
    return [];
  }

  function rows(bank, attempts) {
    const byId = new Map(bank.map(item => [item.id, item]));
    const history = attempts.filter(a => a.firstGrade && a.finishedAt && a.firstGrade.invalid !== true)
      .sort((a, b) => (a.startedAt || a.finishedAt).localeCompare(b.startedAt || b.finishedAt));
    const seen = new Set();
    return history.flatMap(attempt => {
      const item = byId.get(attempt.itemId);
      if (!item) return [];
      const family = attempt.family || item.family;
      const fresh = Boolean(family && !seen.has(family));
      seen.add(family);
      const first = attempt.firstGrade;
      const g = first.listening;
      const basis = {
        attemptId: attempt.id, source: 'attempt', date: attempt.date || null, family, itemId: item.id,
        practice: attempt.practice, track: item.track, condition: conditions(item, attempt.first),
        difficulty: item.difficulty || item.step || item.stage, independent: fresh && independent(item, attempt),
        confidence: confidence(attempt.first),
        assisted: Boolean(attempt.hintLevel || first.correct === false && attempt.finalGrade?.correct),
        elapsedMs: Math.max(0, (Number.isFinite(attempt.first?.elapsedSeconds) ? attempt.first.elapsedSeconds * 1000 : Number(attempt.elapsedMs)) ||
          (Date.parse(attempt.finishedAt) - Date.parse(attempt.startedAt)) || 0),
        patterns: diagnosis(item, attempt),
        rulesVersion: version, total: g?.total || 1, correct: g?.strict ?? Number(first.correct),
        information: g?.information ?? null, blanks: g?.blanks ?? Number(!String(attempt.first?.answer ?? '').trim()),
      };
      const skill = primary(item);
      const declared = Array.isArray(item.skills) ? item.skills.filter(id => skills[id]) : [];
      const related = declared.filter(id => id !== skill);
      const result = skill ? [{ ...basis, skill, type: 'direct', related }] : [];
      const direct = (id, value, post = false) => {
        if (typeof value === 'boolean') result.push({ ...basis, skill: id, type: 'direct',
          independent: basis.independent && !post, assisted: basis.assisted || post, total: 1,
          correct: Number(value), information: null, blanks: 0, patterns: [] });
      };
      if (item.track === 'forms') direct('pos', first.posCorrect ?? attempt.finalGrade?.posCorrect,
        first.posCorrect == null);
      if (item.track === 'evidence') direct('evidence', first.evidenceCorrect);
      if (item.track === 'listening' && g && skill !== 'listeningTarget') {
        result.push({ ...basis, skill: 'listeningTarget', type: 'direct', correct: g.information, patterns: [] });
      }
      for (const id of related) if (!result.some(entry => entry.skill === id)) {
        result.push({ ...basis, skill: id, type: 'association', independent: false, total: 0, correct: 0, patterns: [] });
      }
      return result;
    });
  }

  function summarize(entries, keyFn) {
    const grouped = new Map();
    for (const entry of entries) {
      const key = keyFn(entry);
      const group = grouped.get(key) || { key, condition: entry.condition, skill: entry.skill,
        track: entry.track, difficulty: entry.difficulty, total: 0, correct: 0, blanks: 0,
        information: 0, informationTotal: 0, assisted: 0, elapsedMs: 0, entries: [], families: [], confidence: {}, patterns: {} };
      group.total += entry.total;
      group.correct += entry.correct;
      group.blanks += entry.blanks;
      group.assisted += Number(entry.assisted);
      group.elapsedMs += entry.elapsedMs;
      if (entry.information != null) {
        group.information += entry.information;
        group.informationTotal += entry.total;
      }
      const bucket = entry.confidence === 'unknown' ? 'unknown' :
        (entry.correct === entry.total ? 'correct' : 'incorrect') +
        (entry.confidence === 'certain' ? 'Certain' : 'Uncertain');
      group.confidence[bucket] = (group.confidence[bucket] || 0) + 1;
      for (const pattern of entry.patterns) group.patterns[pattern.type] = (group.patterns[pattern.type] || 0) + 1;
      group.entries.push(entry);
      if (entry.family && !group.families.includes(entry.family)) group.families.push(entry.family);
      grouped.set(key, group);
    }
    return [...grouped.values()].map(group => ({ ...group,
      label: [skills[group.skill], group.track, ...group.condition].filter(x => x !== '').join(' · '),
      elapsedSeconds: Math.round(group.elapsedMs / 1000),
      information: group.informationTotal ? group.information : null,
    }));
  }

  const today = () => new Date().toISOString().slice(0, 10);
  const shift = (date, delta) => new Date(Date.parse(date + 'T00:00:00Z') + delta * 86400000)
    .toISOString().slice(0, 10);
  function profile(bank, attempts, observations = [], settings = {}, date = today()) {
    const rules = config(settings);
    const evidenceRows = rows(bank, attempts);
    return Object.entries(skills).map(([id, label]) => {
      const evidence = evidenceRows.filter(entry => entry.skill === id);
      const direct = evidence.filter(entry => entry.type === 'direct');
      const external = observations.filter(o => o.skill === id || o.skillId === id)
        .map(o => ({ ...o, source: 'parent', type: 'observation', rulesVersion: version }));
      const groups = summarize(direct.filter(entry => entry.independent), e => JSON.stringify(e.condition));
      const qualifies = group => group.total >= rules.minAnswers && group.families.length >= rules.minFamilies &&
        100 * group.correct >= rules.percent * group.total;
      const group = groups.find(qualifies) || groups.reduce((best, x) => !best || x.total >= best.total ? x : best, null);
      const patterns = direct.slice(-8).flatMap(entry => entry.patterns);
      const counts = new Map();
      patterns.forEach(pattern => counts.set(pattern.type, (counts.get(pattern.type) || 0) + 1));
      const last = group?.entries.slice(-rules.repeat) || [];
      const regression = last.length >= rules.repeat &&
        last.every(row => 100 * row.correct < rules.percent * row.total);
      const repeated = [...counts.values()].some(n => n >= rules.repeat);
      const latest = group?.entries.at(-1)?.date || null;
      const stable = Boolean(group && qualifies(group) && !regression && !repeated);
      const status = regression || repeated ? '待诊断' : stable ? '暂时稳定' :
        groups.length ? '证据不足' :
        direct.length >= rules.minFamilies ? '待迁移验证' : direct.length ? '训练中' :
        external.length ? '待诊断' : '证据不足';
      const due = stable && latest && shift(latest, rules.retestDays) <= date;
      const next = due ? '安排同条件的陌生题间隔复测。' :
        status === '待诊断' ? patterns.at(-1)?.next || '选择少量新材料核对。' :
        stable ? '保持间隔复测。' : status === '训练中' ? '继续练习并保留首次答案。' :
        '用同难度、同条件的陌生材料补足证据。';
      return { id, label, status, valid: group?.total || 0, correct: group?.correct || 0,
        families: group?.families?.length || 0, latest, assisted: direct.filter(e => e.assisted).length,
        patterns, groups, next, evidence: [...evidence, ...external], due: Boolean(due) };
    });
  }

  function report(bank, attempts, observations = [], sessions = {}, date = today(), settings = {}) {
    const from = shift(date, -27);
    const evidence = rows(bank, attempts).filter(e => e.type === 'direct' && e.date);
    const split = (start, end) => summarize(evidence.filter(r => r.date >= start && r.date <= end),
      e => JSON.stringify([e.skill, e.track, e.condition, e.independent ? '独立陌生题' : e.practice || '未知']));
    const inventory = Object.values(sessions || {}).filter(s => s.date >= from && s.date <= date)
      .flatMap(s => s.blocks || []).flatMap(block => block.entries || []);
    const result = profile(bank, attempts, observations, settings, date);
    return { from, to: date, groups: split(from, date), previousGroups: split(shift(from, -28), shift(from, -1)),
      techFailures: inventory.filter(entry => entry.deferred).length,
      missing: inventory.filter(entry => !entry.attemptId && !entry.deferred).length,
      suggestions: result.filter(skill => skill.status === '待诊断' || skill.due)
        .map(skill => ({ skill: skill.id, label: skill.label, next: skill.next, text: skill.label + ' · ' + skill.next })),
      profile: result, observations };
  }

  function rerank(items, result, locked = false) {
    const bySkill = new Map(result.map(row => [row.id, row]));
    const tagged = items.map(item => {
      const skill = primary(item);
      const row = bySkill.get(skill);
      const priority = locked ? 0 : row?.status === '待诊断' ? 4 : row?.due ? 3 :
        ['训练中', '待迁移验证'].includes(row?.status) ? 2 : row?.status === '证据不足' ? 1 : 0;
      const reason = locked ? '家长锁定专项' : [
        '基础维护', '少量补充诊断', '练习当前能力', '同条件间隔复测到期', '核对重复错误或待验证观察',
      ][priority];
      return { ...item, p1: { skill, reason, priority, version } };
    });
    return tagged.sort((a, b) => b.p1.priority - a.p1.priority);
  }

  const engine = { config, profile, report, rerank, skills, version, diagnosis, confidence, primary, conditions };
  if (typeof module !== 'undefined' && module.exports) module.exports = engine;
  else root.P1Engine = engine;
})(typeof window === 'undefined' ? globalThis : window);
