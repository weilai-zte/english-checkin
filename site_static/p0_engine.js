(function (root) {
  'use strict';

  const DAY_MS = 86400000;
  const WEEK = ['light', 'open', 'evidence', 'cloze', 'wordbank', 'discourse', 'verify'];
  const MINUTES = { forms: 2, logic: 4, combined: 7, listening: 5, review: 2 };
  const MAX_STAGE = { logic: 4, listening: 5 };
  const LISTENING_STEPS = ['length', 'fields', 'fullLength'];
  const VERIFY_TRACKS = ['evidence', 'logic', 'listening', 'open', 'forms', 'cloze', 'wordbank', 'discourse'];

  function setting(value, fallback, min, max, integer = true) {
    return Number.isFinite(value) && value >= min && value <= max &&
      (!integer || Number.isInteger(value)) ? value : fallback;
  }

  function config(raw = {}) {
    const { minutes, starts, audio, delayDays, listening } = raw || {};
    return {
      minutes: Object.fromEntries(Object.entries(MINUTES).map(([key, fallback]) =>
        [key, setting(minutes?.[key], fallback, 0, 60)])),
      starts: {
        logic: setting(starts?.logic, 0, 0, MAX_STAGE.logic),
        listening: setting(starts?.listening, -1, -1, MAX_STAGE.listening),
      },
      audio: {
        rate: setting(audio?.rate, 1, 0.6, 1.25, false),
        preReadSeconds: setting(audio?.preReadSeconds, 5, 0, 60),
        testPlays: setting(audio?.testPlays, 2, 1, 5),
      },
      listening: {
        promotionCount: setting(listening?.promotionCount, 2, 2, 5),
        promotionPercent: setting(listening?.promotionPercent, 80, 50, 100),
        regressionCount: setting(listening?.regressionCount, 2, 1, 5),
        spotCheckDays: setting(listening?.spotCheckDays, 14, 7, 60),
      },
      delayDays: setting(delayDays, 2, 2, 30),
    };
  }

  function normalize(answer) {
    return String(answer ?? '').normalize('NFKC').toLowerCase()
      .replace(/[‘’]/g, "'").trim().replace(/[.!?。！？]+$/, '').trim().replace(/\s+/g, ' ');
  }

  function evidenceIndices(indices) {
    return Array.isArray(indices) ? [...new Set(indices.filter(index => Number.isInteger(index) && index >= 0))] : [];
  }

  function timeValue(value) {
    const match = /^(\d{1,2})[:.](\d{2})\s*(a\.?m\.?|p\.?m\.?)?$/.exec(value);
    if (!match || Number(match[1]) > 23 || Number(match[2]) > 59) return null;
    return `${Number(match[1])}:${match[2]}${(match[3] || '').replace(/\./g, '')}`;
  }

  function tokens(value) {
    return value.match(/[\p{L}\p{N}]+(?:[':.][\p{L}\p{N}]+)*/gu) || [];
  }

  function nearSpelling(a, b) {
    if (a === b) return true;
    if (a.length < 3 || Math.abs(a.length - b.length) > 1 ||
        !/^[a-z]+$/.test(a) || !/^[a-z]+$/.test(b)) return false;
    let index = 0;
    while (index < a.length && a[index] === b[index]) index += 1;
    if (a.length > b.length) return a.slice(index + 1) === b.slice(index);
    if (a.length < b.length) return a.slice(index) === b.slice(index + 1);
    return a.slice(index + 1) === b.slice(index + 1) ||
      (a[index] === b[index + 1] && a[index + 1] === b[index] && a.slice(index + 2) === b.slice(index + 2));
  }

  function listeningGrade(fields, values = []) {
    const results = fields.map((field, index) => {
      const answer = normalize(values[index]);
      const accepted = field.answers.map(normalize);
      const unhyphenate = value => value.replace(/([a-z])[-‐‑]([a-z])/g, '$1 $2');
      const equivalent = (a, b) => a === b ||
        Boolean(field.time && timeValue(a) && timeValue(a) === timeValue(b)) ||
        (field.category === '数量' && unhyphenate(a) === unhyphenate(b));
      const strict = Boolean(answer && accepted.some(expected => equivalent(answer, expected)));
      const parts = tokens(answer);
      const extra = !strict && accepted.some(expected => {
        const width = tokens(expected).length;
        return parts.length > width &&
          parts.some((_, i) => equivalent(parts.slice(i, i + width).join(' '), expected));
      });
      const spelling = Boolean(answer && !strict && !extra && accepted.some(expected => {
        const words = tokens(expected);
        if (words.length === parts.length) {
          return parts.some((part, i) => part !== words[i]) && parts.every((part, i) => nearSpelling(part, words[i]));
        }
        // A malformed target word without its qualifier can be worth a spelling check, with zero credit.
        const part = parts[0] || '';
        const target = words.at(-1) || '';
        return words.length > 1 && parts.length === 1 && part.length >= 5 && part !== target &&
          part.slice(0, 4) === target.slice(0, 4) && (nearSpelling(part, target) ||
            (part.length === target.length + 1 && nearSpelling(part.slice(0, -1), target)));
      }));
      return { strict, information: strict || extra, blank: !answer, extra, spelling };
    });
    return {
      total: results.length,
      strict: results.filter(result => result.strict).length,
      information: results.filter(result => result.information).length,
      blanks: results.filter(result => result.blank).length,
      fields: results,
    };
  }

  function listeningValues(response) {
    return Array.isArray(response.fieldAnswers) ? response.fieldAnswers :
      Array.isArray(response.fields) ? response.fields : [response.answer];
  }

  function grade(item, response) {
    const answer = normalize(response.answer);
    const listening = item.fields?.length ? listeningGrade(item.fields, listeningValues(response)) : null;
    const answerCorrect = listening ? listening.strict === listening.total :
      Boolean(answer) && item.answers.some(expected => normalize(expected) === answer);
    const candidates = evidenceIndices(response.evidence);
    const required = item.mode === 'test' ? [] : evidenceIndices(item.required);
    const evidenceMissing = required.length ? required.some(index => !candidates.includes(index)) : null;
    const evidenceExtra = required.length ? candidates.some(index => !required.includes(index)) : null;
    const evidenceCorrect = required.length ? !evidenceMissing && !evidenceExtra : null;
    const posCorrect = item.pos && response.pos ? normalize(response.pos) === normalize(item.pos) : null;
    const result = {
      correct: answerCorrect && evidenceCorrect !== false,
      answerCorrect, evidenceCorrect, evidenceMissing, evidenceExtra, posCorrect,
    };
    if (listening) {
      result.listening = listening;
      result.conditions = Object.fromEntries(Object.entries(response.conditionAnswers || {})
        .filter(([key, values]) => ['written', 'text'].includes(key) && Array.isArray(values))
        .map(([key, values]) => [key, listeningGrade(item.fields, values)]));
    }
    return result;
  }

  function playbackSnapshot(response) {
    const raw = response.playback || {};
    const count = value => setting(value, 0, 0, Number.MAX_SAFE_INTEGER);
    const sentenceCounts = raw.sentences || raw.segments;
    return {
      full: count(raw.full ?? raw.whole ?? response.plays),
      extra: count(raw.extra),
      failed: count(raw.failed),
      sentences: Array.isArray(sentenceCounts) ? sentenceCounts.map(count) : [],
      rate: setting(raw.rate, null, 0.6, 1.25, false),
      preReadSeconds: setting(raw.preReadSeconds, null, 0, 60),
    };
  }

  function snapshot(response) {
    const saved = {
      answer: String(response.answer ?? ''),
      evidence: evidenceIndices(response.evidence),
      pos: String(response.pos ?? ''),
      unsure: Boolean(response.unsure),
      plays: setting(response.plays, 0, 0, Number.MAX_SAFE_INTEGER),
      oral: String(response.oral ?? ''),
    };
    saved.confidence = ['certain', 'uncertain', 'guess'].includes(response.confidence) ? response.confidence : 'unknown';
    if (Number.isFinite(response.elapsedSeconds)) saved.elapsedSeconds = Math.max(0, Math.min(3600, response.elapsedSeconds));
    if (Array.isArray(response.diagnosticSteps)) saved.diagnosticSteps = response.diagnosticSteps.slice(0, 2)
      .filter(step => typeof step?.kind === 'string')
      .map(step => ({ kind: step.kind.slice(0, 30), answer: String(step.answer ?? '').slice(0, 200),
        status: step.status === 'answered' ? 'answered' : 'skipped' }));
    if (response.fieldAnswers || response.fields) saved.fieldAnswers = listeningValues(response).map(value => String(value ?? ''));
    if (response.playback) saved.playback = playbackSnapshot(response);
    if (response.conditionPlayback) saved.conditionPlayback = Object.fromEntries(Object.entries(response.conditionPlayback)
      .filter(([key, playback]) => ['oral', 'written', 'text'].includes(key) && playback)
      .map(([key, playback]) => [key, playbackSnapshot({ playback })]));
    if (['whole', 'segment', 'oral', 'written', 'text'].includes(response.condition)) saved.condition = response.condition;
    if (response.oralFields) saved.oralFields = Array.isArray(response.oralFields)
      ? response.oralFields.map(value => value === 'recorded' ? value : 'unrecorded') : [];
    if (response.conditionAnswers) saved.conditionAnswers = Object.fromEntries(Object.entries(response.conditionAnswers)
      .filter(([key, values]) => ['written', 'text'].includes(key) && Array.isArray(values))
      .map(([key, values]) => [key, values.map(value => String(value ?? ''))]));
    return saved;
  }

  function localDate(time) {
    const local = new Date(time);
    const two = number => String(number).padStart(2, '0');
    return [local.getFullYear(), two(local.getMonth() + 1), two(local.getDate())].join('-');
  }

  function start(item, response, now = new Date().toISOString(), date = localDate(now)) {
    const first = snapshot(response);
    const unique = root.crypto?.randomUUID?.() || Math.random().toString(36).slice(2);
    return {
      id: item.id + ':' + now + ':' + unique,
      itemId: item.id,
      family: item.family,
      track: item.track,
      stage: item.stage,
      ...(item.listeningVariant ? { listeningVariant: item.listeningVariant } : {}),
      ...(item.step ? { step: item.step } : {}),
      tags: Array.isArray(item.tags) ? item.tags.slice() : [item.track],
      mode: item.mode,
      practice: item.practice || (item.mode === 'test' ? 'baseline' : item.mode === 'contrast' ? 'contrast' : 'training'),
      date,
      startedAt: now,
      first,
      firstGrade: grade(item, first),
    };
  }

  function correct(item, attempt, response, now = new Date().toISOString()) {
    if (item.id !== attempt.itemId || attempt.finishedAt) return attempt;
    const final = snapshot(response);
    return {
      ...attempt,
      finishedAt: now,
      final,
      finalGrade: grade(item, final),
      hintLevel: setting(response.hintLevel, 0, 0, 3),
    };
  }

  function dayNumber(date) {
    return Date.parse(date + 'T00:00:00Z') / DAY_MS;
  }

  function validTestItems(bank, attempts) {
    const usedFamilies = new Set(attempts.map(attempt => attempt.family));
    const trainingFamilies = new Set(bank.filter(item => item.mode === 'train').map(item => item.family));
    return bank.filter(item => item.mode === 'test' && item.family &&
      !usedFamilies.has(item.family) && !trainingFamilies.has(item.family));
  }

  function fullListening(item) {
    return item.track === 'listening' && item.stage === 5 && item.fields?.length === 5;
  }

  function monday(date) {
    const day = dayNumber(date);
    return day - ((new Date(day * DAY_MS).getUTCDay() + 6) % 7);
  }

  function weeklyListening(bank, date, attempts = []) {
    if (attempts.some(attempt => attempt.practice === 'weekly' &&
        monday(attempt.date) === monday(date))) return [];
    return validTestItems(bank, attempts).filter(fullListening).slice(0, 1)
      .map(item => ({ ...item, practice: 'weekly' }));
  }

  function contrast(bank, attempts = []) {
    const exposed = new Set(attempts.map(attempt => attempt.family));
    const testOrder = [...attempts].filter(attempt => attempt.track === 'listening' &&
      attempt.mode === 'test' && attempt.finishedAt &&
      (!attempt.first?.condition || attempt.first.condition === 'whole'))
      .sort((a, b) => b.finishedAt.localeCompare(a.finishedAt)).map(attempt => attempt.itemId);
    const pair = testOrder.map(id => bank.find(item => item.mode === 'contrast' &&
      item.contrastFor === id && !exposed.has(item.family))).find(Boolean);
    return pair ? [{ ...pair, practice: 'contrast' }] : [];
  }

  function uniqueFamilies(items) {
    const selected = new Set();
    return items.filter(item => {
      if (selected.has(item.family)) return false;
      selected.add(item.family);
      return true;
    });
  }

  function acrossTracks(items, date) {
    const offset = Math.max(0, Math.floor(dayNumber(date) / 7)) % VERIFY_TRACKS.length || 0;
    const tracks = VERIFY_TRACKS.slice(offset).concat(VERIFY_TRACKS.slice(0, offset));
    const byTrack = tracks.map(track => items.filter(item => item.track === track));
    const mixed = [];
    for (let index = 0; byTrack.some(group => index < group.length); index += 1) {
      for (const group of byTrack) {
        if (group[index]) mixed.push(group[index]);
      }
    }
    return mixed;
  }

  function skillKey(item) {
    const skill = ['logic', 'evidence'].includes(item.track) ? item.tags?.[0] || item.track : '';
    return [item.track, item.stage, skill].join(':');
  }

  function due(bank, date, attempts = [], settings = {}) {
    const { delayDays } = config(settings);
    const cutoff = dayNumber(date) - delayDays;
    const latestTransfer = new Map();
    for (const attempt of attempts) {
      if (attempt.practice !== 'transfer') continue;
      const key = skillKey(attempt);
      const last = latestTransfer.get(key) || '';
      if (attempt.startedAt > last) latestTransfer.set(key, attempt.startedAt);
    }
    const eligible = new Set(attempts.filter(attempt => attempt.mode === 'train' &&
      attempt.practice !== 'review' && attempt.finishedAt && dayNumber(attempt.date) <= cutoff &&
      attempt.finishedAt > (latestTransfer.get(skillKey(attempt)) || '')).map(skillKey));
    const fresh = uniqueFamilies(validTestItems(bank, attempts)
      .filter(item => !fullListening(item) && item.listeningVariant !== 'L2-B' && eligible.has(skillKey(item))));
    const bySkill = fresh.filter((item, index) => fresh.findIndex(other => skillKey(other) === skillKey(item)) === index);
    return acrossTracks(bySkill, date)
      .map(item => ({ ...item, practice: 'transfer' }));
  }

  function verification(bank, date, attempts = [], settings = {}) {
    const delayed = due(bank, date, attempts, settings);
    const { starts } = config(settings);
    const trained = new Set(attempts.filter(attempt => attempt.mode === 'train').map(skillKey));
    const candidates = validTestItems(bank, attempts).filter(item => {
      const start = item.track === 'listening' && starts.listening === -1 ? 2 : starts[item.track] ?? 0;
      return !fullListening(item) && item.listeningVariant !== 'L2-B' && item.stage >= start && !trained.has(skillKey(item));
    });
    const baseline = acrossTracks(uniqueFamilies(candidates), date)
      .map(item => ({ ...item, practice: 'baseline' }));
    // Prefer delayed checks in each track, with one track per round.
    const tracks = acrossTracks([...delayed, ...baseline], date);
    const delayedTracks = new Set(delayed.map(item => item.track));
    const firstRound = tracks.filter((item, index) =>
      tracks.findIndex(candidate => candidate.track === item.track) === index);
    const preferred = firstRound.filter(item => delayedTracks.has(item.track));
    const other = firstRound.filter(item => !delayedTracks.has(item.track));
    return uniqueFamilies([...preferred, ...other, ...tracks]);
  }

  function review(bank, attempts = []) {
    const trained = new Map(bank.filter(item => item.mode === 'train').map(item => [item.id, item]));
    const latest = new Map();
    for (const attempt of attempts) {
      if (!attempt.finishedAt || !trained.has(attempt.itemId)) continue;
      const other = latest.get(attempt.itemId);
      if (!other || attempt.finishedAt > other.finishedAt) latest.set(attempt.itemId, attempt);
    }
    return [...latest.values()]
      .filter(attempt => !attempt.firstGrade?.correct || attempt.first?.unsure)
      .sort((a, b) => a.finishedAt.localeCompare(b.finishedAt))
      .map(attempt => ({ ...trained.get(attempt.itemId), practice: 'review' }));
  }

  function independentListening(attempt) {
    return attempt.mode === 'train' && attempt.practice === 'training' && attempt.finishedAt &&
      attempt.firstGrade?.listening && (!attempt.first.condition || attempt.first.condition === 'whole') &&
      !attempt.first.playback?.extra && !attempt.first.playback?.sentences?.some(Boolean);
  }

  function listeningTier(item) {
    if (item.stage < 4) return item.stage;
    if (item.stage > 4) return 7;
    return 4 + LISTENING_STEPS.indexOf(item.step || 'fields');
  }

  function listeningStage(attempts, date, cfg, tiers) {
    const start = cfg.starts.listening;
    const auto = start === -1;
    const requested = auto ? 3 : listeningTier({ stage: start, step: 'length' });
    let level = tiers.findIndex(tier => tier >= requested);
    if (level < 0) level = tiers.length - 1;
    let alternate = auto;
    let passed = 0;
    let missed = 0;
    const training = attempts.filter(attempt => attempt.track === 'listening' && attempt.date < date)
      .sort((a, b) => (a.finishedAt || '').localeCompare(b.finishedAt || ''));
    const families = new Set();
    for (const attempt of training) {
      if (listeningTier(attempt) !== tiers[level] || !independentListening(attempt) || families.has(attempt.family)) continue;
      families.add(attempt.family);
      const { total, strict, blanks } = attempt.firstGrade.listening;
      if (total && !blanks && 100 * strict / total >= cfg.listening.promotionPercent) {
        passed += 1;
        missed = 0;
      } else {
        passed = 0;
        missed += 1;
      }
      if (passed >= cfg.listening.promotionCount && level < tiers.length - 1) {
        level += 1;
        alternate = false;
        passed = 0;
      } else if (missed >= cfg.listening.regressionCount && level > 0 && tiers[level] > (auto ? 3 : 2)) {
        level -= 1;
        alternate = auto && tiers[level] === 3;
        missed = 0;
      }
    }
    if (!alternate) return tiers[level];
    const latest = [...training].reverse().find(attempt => attempt.mode === 'train' && attempt.finishedAt &&
      attempt.firstGrade?.listening && [2, 3].includes(attempt.stage));
    return latest?.stage === 2 ? 3 : 2;
  }

  function listeningTraining(pool, date, attempts, cfg, count) {
    const exposure = new Map();
    const history = attempts.filter(attempt => attempt.track === 'listening' && attempt.mode === 'train');
    for (const attempt of history) exposure.set(attempt.family, (exposure.get(attempt.family) || 0) + 1);
    const tiers = [...new Set(pool.map(listeningTier))].sort((a, b) => a - b);
    const tier = listeningStage(history, date, cfg, tiers);
    const level = pool.filter(item => listeningTier(item) === tier);
    const eligible = level.filter(item => item.fields?.length || tier < 2);
    const items = eligible.length ? eligible : level;
    const offset = items.length ? dayNumber(date) % items.length : 0;
    const rotated = items.slice(offset).concat(items.slice(0, offset));
    const ordered = uniqueFamilies(rotated).sort((a, b) => (exposure.get(a.family) || 0) - (exposure.get(b.family) || 0));
    let spotCheck;
    if (count && tier >= 2) {
      const checks = history.filter(attempt => attempt.practice === 'spot-check' && attempt.finishedAt)
        .sort((a, b) => a.date.localeCompare(b.date));
      const first = history.filter(attempt => attempt.firstGrade?.listening && attempt.finishedAt)
        .map(attempt => attempt.date).sort()[0];
      const reference = checks.at(-1)?.date || first;
      if (reference && dayNumber(date) - dayNumber(reference) >= cfg.listening.spotCheckDays) {
        spotCheck = pool.filter(item => item.stage === checks.length % 2)
          .sort((a, b) => (exposure.get(a.family) || 0) - (exposure.get(b.family) || 0))[0];
      }
    }
    const selected = ordered.slice(0, count - Number(Boolean(spotCheck && count > 1)));
    if (spotCheck) selected.push({ ...spotCheck, practice: 'spot-check' });
    return selected
      .map(item => ({ ...item, practice: item.practice || (exposure.has(item.family) ? 'review' : 'training') }));
  }

  function trainingItems(bank, key, date, attempts, cfg, count) {
    const pool = bank.filter(item => item.track === key && item.mode === 'train');
    if (key === 'listening' && pool.some(item => item.fields?.length)) {
      return listeningTraining(pool, date, attempts, cfg, count);
    }
    const completed = new Set();
    const seen = new Map();
    for (const attempt of attempts) {
      if (attempt.mode !== 'train') continue;
      seen.set(attempt.family, (seen.get(attempt.family) || 0) + 1);
      if (attempt.track !== key || !attempt.finishedAt) continue;
      completed.add(attempt.family);
    }
    let stage = Math.max(0, cfg.starts[key] || 0);
    let level = pool.filter(item => item.stage === stage);
    // Stage progression follows coverage; mastery uses only unfamiliar verification attempts.
    while (stage < MAX_STAGE[key] && level.length && level.every(item => completed.has(item.family))) {
      const next = pool.filter(item => item.stage === stage + 1);
      if (!next.length) break;
      stage += 1;
      level = next;
    }
    if (!level.length) return [];
    // Rotate equal-exposure candidates deterministically so refresh reconstructs the same initial plan.
    const offset = dayNumber(date) % level.length || 0;
    const rotated = level.slice(offset).concat(level.slice(0, offset));
    return uniqueFamilies(rotated).sort((a, b) => (seen.get(a.family) || 0) - (seen.get(b.family) || 0))
      .slice(0, count).map(item => ({ ...item, practice: seen.has(item.family) ? 'review' : 'training' }));
  }

  function plan(bank, date, settings = {}, attempts = []) {
    const cfg = config(settings);
    const combined = WEEK[new Date(date + 'T00:00:00Z').getUTCDay()];
    const weekly = combined === 'verify' ? weeklyListening(bank, date, attempts) : [];
    const tasks = [
      ['forms', cfg.minutes.forms, 'train'],
      ['logic', cfg.minutes.logic, 'train'],
      [combined, cfg.minutes.combined, combined === 'verify' ? 'test' : 'train'],
      ['listening', cfg.minutes.listening, weekly.length ? 'test' : 'train'],
      ['review', cfg.minutes.review, 'review'],
    ];
    return tasks.map(([key, minutes, mode]) => {
      const count = Math.ceil(minutes / 3);
      let items = [];
      if (count && key === 'verify') items = verification(bank, date, attempts, cfg).slice(0, count);
      if (count && key === 'review') items = review(bank, attempts).slice(0, count);
      if (weekly.length && key === 'listening') return { key, minutes, mode, items: weekly };
      if (count && key !== 'verify' && key !== 'review' && key !== 'light') {
        items = trainingItems(bank, key, date, attempts, cfg, count);
      }
      return { key, minutes, mode, items };
    });
  }

  const engine = { config, grade, start, correct, due, verification, review, plan, trainingItems, weeklyListening, contrast };
  if (typeof module !== 'undefined' && module.exports) module.exports = engine;
  else root.P0Engine = engine;
})(typeof window === 'undefined' ? globalThis : window);
