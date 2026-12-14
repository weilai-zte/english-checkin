"""Exercise the production P0 planning and grading engine in Node."""

import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def run_engine(script):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for the static P0 engine")
    result = subprocess.run(
        [
            node,
            "-e",
            "const assert = require('node:assert/strict'); "
            "const p0 = require('./site_static/p0_engine.js'); " + script,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_weekday_rotation_and_configured_budgets():
    run_engine("""
        const days = [
          'open', 'evidence', 'cloze', 'wordbank', 'discourse', 'verify', 'light'
        ];
        for (const [offset, key] of days.entries()) {
          const plan = p0.plan([], '2026-12-' + (14 + offset), {}, []);
          assert.equal(plan[2].key, key);
          assert.equal(plan.reduce((sum, task) => sum + task.minutes, 0), 25);
        }
        const cfg = p0.config({
          minutes: {forms: 0, combined: 11, logic: -5},
          starts: {logic: 3, listening: 2},
          audio: {rate: 0.9, preReadSeconds: 0, testPlays: 3}
        });
        assert.deepEqual(cfg.minutes, {forms:0,logic:5,combined:11,listening:5,review:2});
        assert.deepEqual(cfg.starts, {logic:3,listening:2});
        assert.deepEqual(cfg.audio, {rate:0.9,preReadSeconds:0,testPlays:3});
    """)


def test_first_answer_survives_hints_and_correction():
    run_engine("""
        const q = {id:'forms1', family:'forms', track:'forms', stage:0,
          mode:'train', answers:['correctly'], pos:'副词'};
        const first = p0.start(q, {answer:'correction', unsure:true}, '2026-12-14T10:00:00Z');
        const done = p0.correct(q, first,
          {answer:' Correctly. ', pos:'副词', hintLevel:2}, '2026-12-14T10:01:00Z');
        assert.equal(first.final, undefined);
        assert.equal(done.first.answer, 'correction');
        assert.equal(done.firstGrade.answerCorrect, false);
        assert.equal(done.firstGrade.posCorrect, null);
        assert.equal(done.finalGrade.answerCorrect, true);
        assert.equal(done.finalGrade.posCorrect, true);
        assert.equal(done.hintLevel, 2);
        assert.equal(p0.correct(q, done, {answer:'bad'}), done);
    """)


def test_separate_evidence_and_answer_grading():
    run_engine("""
        const q = {mode:'train', answers:['65','65 people'], required:[0,2]};
        const omitted = p0.grade(q, {answer:'35', evidence:[0]});
        assert.equal(omitted.evidenceCorrect, false);
        assert.equal(omitted.evidenceMissing, true);
        const inference = p0.grade(q, {answer:'35', evidence:[2,0]});
        assert.equal(inference.evidenceCorrect, true);
        assert.equal(inference.answerCorrect, false);
        assert.equal(p0.grade(q, {answer:'65 people', evidence:[0,2]}).correct, true);
        assert.equal(p0.grade({...q, mode:'test'}, {answer:'65'}).correct, true);
        assert.equal(p0.grade({...q, mode:'test'}, {answer:'65'}).evidenceCorrect, null);
    """)


def test_stage_selection_delay_family_isolation_and_no_reused_test():
    run_engine("""
        const question = (id, family, track, stage, mode) => ({
          id,family,track,stage,mode,answers:['yes']
        });
        const training = question('a','train1','logic',3,'train');
        const available = question('b','verify1','logic',3,'test');
        const bank = [
          training, available,
          question('c','train1','logic',3,'test'),
          question('d','verify1','logic',3,'test'),
          question('e','train2','logic',0,'train')
        ];
        const settings = {starts:{logic:3}};
        const first = p0.start(training, {answer:'no'}, '2026-12-14T10:00:00Z', '2026-12-14');
        const done = p0.correct(training, first, {answer:'yes'}, '2026-12-14T10:02:00Z');
        assert.equal(p0.plan(bank,'2026-12-14',settings,[])[1].items[0].id, 'a');
        assert.deepEqual(p0.due(bank, '2026-12-15', [done], settings), []);
        assert.deepEqual(p0.due(bank, '2026-12-16', [done], settings).map(q => q.id), ['b']);
        const transfer = p0.start({...available, practice:'transfer'}, {answer:'yes', plays:2},
          '2026-12-16T10:00:00Z');
        assert.equal(transfer.first.plays, 2);
        assert.equal(transfer.practice, 'transfer');
        assert.deepEqual(p0.due(bank, '2026-12-17', [done, transfer], settings), []);
        assert.deepEqual(p0.review(bank, [done, transfer]).map(q => q.id), ['a']);
    """)


def test_saturday_balances_tracks_and_reserves_delayed_transfer_material():
    run_engine("""
        const item = (id, track, mode='test', family=id) => ({
          id,family,track,stage:0,mode,answers:['yes']
        });
        const leg = item('trained','logic','train','old-family');
        const bank = [
          leg, item('sibling','logic','train','old-family'),
          item('test1','logic'), item('test2','logic'), item('test3','logic'),
          item('test4','evidence'), item('test5','listening')
        ];
        const time = '2026-12-17T10:00:00Z';
        const training = p0.correct(leg, p0.start(leg,{answer:'yes'},time,'2026-12-17'),
          {answer:'yes'}, '2026-12-17T10:05:00Z');
        const task = p0.plan(bank, '2026-12-19', {}, [training])[2];
        assert.equal(task.key, 'verify');
        assert.equal(task.items[0].practice, 'transfer');
        assert.deepEqual(new Set(task.items.map(q => q.track)), new Set(['logic','evidence','listening']));
        assert.ok(p0.plan(bank,'2026-12-18',{},[training])[1].items.every(q => q.practice === 'review'));
        assert.ok(p0.verification(bank,'2026-12-18',[training]).every(q => q.track !== 'logic'));

        // One qualifying training episode cannot repeatedly issue fresh tests.
        const check = p0.start(task.items[0], {answer:'yes'}, '2026-12-19T10:00:00Z','2026-12-19');
        assert.deepEqual(p0.due(bank,'2026-12-21',[training,check]), []);
    """)


def test_small_stage_can_progress_after_corrections_without_counting_as_correct():
    run_engine("""
        const item = (id, stage) => ({
          id, family:id, track:'listening', stage, mode:'train', answers:['yes']
        });
        const bank = [item('first',0),item('second',0),item('next',1)];
        const time = '2026-12-17T10:00:00Z';
        const attempts = bank.slice(0, 2).map(q => p0.correct(q,
          p0.start(q, {answer:'no'}, time), {answer:'yes', hintLevel:2}, time));
        const items = p0.trainingItems(bank,'listening','2026-12-18',attempts,p0.config(),2);
        assert.deepEqual(items.map(q => q.id), ['next']);
        assert.ok(attempts.every(a => !a.firstGrade.correct && a.finalGrade.correct));
    """)


def test_delayed_logic_verification_matches_the_practiced_relation():
    run_engine("""
        const item = (id, tag, mode) => ({
          id, family:id, track:'logic', stage:3, mode, tags:[tag], answers:['yes']
        });
        const training = item('trained','转折','train');
        const bank = [training, item('causal','因果','test'), item('contrast','转折','test')];
        const time = '2026-12-17T10:00:00Z';
        const attempt = p0.correct(training, p0.start(training,{answer:'yes'},time,'2026-12-17'),
          {answer:'yes'}, time);
        assert.deepEqual(p0.due(bank,'2026-12-19',[attempt]).map(q => q.id), ['contrast']);
    """)
