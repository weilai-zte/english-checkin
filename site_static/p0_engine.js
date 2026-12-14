(function (root) {
  'use strict';

  const DAY_MS = 86400000;
  const WEEK = ['light', 'open', 'evidence', 'cloze', 'wordbank', 'discourse', 'verify'];
  const MINUTES = { forms: 5, logic: 5, combined: 8, listening: 5, review: 2 };
  const MAX_STAGE = { logic: 4, listening: 3 };
  const VERIFY_TRACKS = ['evidence', 'logic', 'listening', 'open', 'forms', 'cloze', 'wordbank', 'discourse'];

  function setting(value, fallback, min, max, integer = true) {
    return Number.isFinite(value) && value >= min && value <= max &&
      (!integer || Number.isInteger(value)) ? value : fallback;
  }

  function config(raw = {}) {
    const { minutes, starts, audio, delayDays } = raw || {};
    return {
      minutes: Object.fromEntries(Object.entries(MINUTES).map(([key, fallback]) =>
        [key, setting(minutes?.[key], fallback, 0, 60)])),
      starts: {
        logic: setting(starts?.logic, 0, 0, MAX_STAGE.logic),
        listening: setting(starts?.listening, 0, 0, MAX_STAGE.listening),
      },
      audio: {
        rate: setting(audio?.rate, 1, 0.6, 1.25, false),
        preReadSeconds: setting(audio?.preReadSeconds, 5, 0, 60),
        testPlays: setting(audio?.testPlays, 2, 1, 5),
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

  function grade(item, response) {
    const answer = normalize(response.answer);
    const answerCorrect = Boolean(answer) && item.answers.some(expected => normalize(expected) === answer);
    const candidates = evidenceIndices(response.evidence);
    const required = item.mode === 'test' ? [] : evidenceIndices(item.required);
    const evidenceMissing = required.length ? required.some(index => !candidates.includes(index)) : null;
    const evidenceExtra = required.length ? candidates.some(index => !required.includes(index)) : null;
    const evidenceCorrect = required.length ? !evidenceMissing && !evidenceExtra : null;
    const posCorrect = item.pos && response.pos ? normalize(response.pos) === normalize(item.pos) : null;
    return {
      correct: answerCorrect && evidenceCorrect !== false,
      answerCorrect, evidenceCorrect, evidenceMissing, evidenceExtra, posCorrect,
    };
  }

  function snapshot(response) {
    return {
      answer: String(response.answer ?? ''),
      evidence: evidenceIndices(response.evidence),
      pos: String(response.pos ?? ''),
      unsure: Boolean(response.unsure),
      plays: setting(response.plays, 0, 0, Number.MAX_SAFE_INTEGER),
      oral: String(response.oral ?? ''),
    };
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
      tags: Array.isArray(item.tags) ? item.tags.slice() : [item.track],
      mode: item.mode,
      practice: item.practice || (item.mode === 'test' ? 'baseline' : 'training'),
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
    const fresh = uniqueFamilies(validTestItems(bank, attempts).filter(item => eligible.has(skillKey(item))));
    const bySkill = fresh.filter((item, index) => fresh.findIndex(other => skillKey(other) === skillKey(item)) === index);
    return acrossTracks(bySkill, date)
      .map(item => ({ ...item, practice: 'transfer' }));
  }

  function verification(bank, date, attempts = [], settings = {}) {
    const delayed = due(bank, date, attempts, settings);
    const { starts } = config(settings);
    const trained = new Set(attempts.filter(attempt => attempt.mode === 'train').map(skillKey));
    const candidates = validTestItems(bank, attempts)
      .filter(item => item.stage >= (starts[item.track] ?? 0) && !trained.has(skillKey(item)));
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

  function trainingItems(bank, key, date, attempts, cfg, count) {
    const pool = bank.filter(item => item.track === key && item.mode === 'train');
    const completed = new Set();
    const seen = new Map();
    for (const attempt of attempts) {
      if (attempt.mode !== 'train') continue;
      seen.set(attempt.family, (seen.get(attempt.family) || 0) + 1);
      if (attempt.track !== key || !attempt.finishedAt) continue;
      completed.add(attempt.family);
    }
    let stage = cfg.starts[key] || 0;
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
    const tasks = [
      ['forms', cfg.minutes.forms, 'train'],
      ['logic', cfg.minutes.logic, 'train'],
      [combined, cfg.minutes.combined, combined === 'verify' ? 'test' : 'train'],
      ['listening', cfg.minutes.listening, 'train'],
      ['review', cfg.minutes.review, 'review'],
    ];
    return tasks.map(([key, minutes, mode]) => {
      const count = Math.ceil(minutes / 3);
      let items = [];
      if (count && key === 'verify') items = verification(bank, date, attempts, cfg).slice(0, count);
      if (count && key === 'review') items = review(bank, attempts).slice(0, count);
      if (count && key !== 'verify' && key !== 'review' && key !== 'light') {
        items = trainingItems(bank, key, date, attempts, cfg, count);
      }
      return { key, minutes, mode, items };
    });
  }

  const engine = { config, grade, start, correct, due, verification, review, plan, trainingItems };
  if (typeof module !== 'undefined' && module.exports) module.exports = engine;
  else root.P0Engine = engine;
})(typeof window === 'undefined' ? globalThis : window);
