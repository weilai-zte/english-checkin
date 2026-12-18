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
          assert.equal(plan.reduce((sum, task) => sum + task.minutes, 0), 20);
        }
        const cfg = p0.config({
          minutes: {forms: 0, combined: 11, logic: -5},
          starts: {logic: 3, listening: 2},
          audio: {rate: 0.9, preReadSeconds: 0, testPlays: 3}
        });
        assert.deepEqual(cfg.minutes, {forms:0,logic:4,combined:11,listening:5,review:2});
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
          item('test4','evidence'), {...item('test5','listening'),stage:2}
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


def test_listening_separates_strict_information_blank_and_spelling():
    run_engine("""
        const item = {id:'test', family:'new', track:'listening', stage:5, mode:'test',
          fields:[
            {category:'时间', answers:['6:30'], time:true},
            {category:'物品', answers:['potatoes']},
            {category:'活动', answers:['fruit salad']},
            {category:'行动', answers:['wash your hands']},
            {category:'数量', answers:['twenty-three']}
          ]};
        const response = {fieldAnswers:[' 06.30。 ', 'potatoes for dinner', 'salats', ' ', 'twenty three'],
          playback:{full:2,extra:0,sentences:[],rate:1,preReadSeconds:5}, condition:'whole',
          conditionPlayback:{oral:{sentences:[1,1,2],rate:1,failed:1}},
          oralFields:['recorded','any other text']};
        const first = p0.start(item,response);
        const g = first.firstGrade.listening;
        assert.equal(g.strict, 2);
        assert.equal(g.information, 3);
        assert.equal(g.blanks, 1);
        assert.equal(g.fields[1].extra, true);
        assert.equal(g.fields[2].strict, false);
        assert.equal(g.fields[2].information, false);
        assert.equal(g.fields[2].spelling, true);
        assert.equal(g.fields[3].blank, true);
        assert.equal(p0.grade(item,{fieldAnswers:['6:50','potatoe','fruit salat','',23]}).listening.fields[2].spelling, true);
        assert.deepEqual(first.first.oralFields, ['recorded','unrecorded']);
        assert.equal(first.first.playback.full, 2);
        assert.deepEqual(first.first.conditionPlayback.oral.sentences, [1,1,2]);
        assert.equal(first.first.conditionPlayback.oral.failed, 1);
        const final = p0.correct(item,first,{fields:['6:30','potatoes','fruit salad','wash your hands','twenty-three'],
          conditionAnswers:{written:['6:30','','','',''],text:['6:30','potatoes','','','']}});
        assert.equal(final.firstGrade.listening.strict, 2);
        assert.equal(final.finalGrade.listening.strict, 5);
        assert.equal(final.finalGrade.conditions.written.strict, 1);
        assert.equal(final.finalGrade.conditions.text.strict, 2);
    """)


def test_listening_alternates_promotes_by_independent_families_and_rolls_back():
    run_engine("""
        const item = (id, stage, step) => ({
          id, family:id, track:'listening', stage, step, mode:'train',
          fields:Array.from({length:stage === 2 ? 1 : 2}, () => ({answers:['yes']}))
        });
        const one = item('one',2), microOne = item('m1',3), microTwo = item('m2',3);
        const longOne = item('l1',4,'length'), longTwo = item('l2',4,'length');
        const moreFields = item('f1',4,'fields'), fullLength = item('f2',4,'fullLength');
        const bank = [one,microOne,microTwo,longOne,longTwo,moreFields,fullLength,item('full',5)];
        const fit = (q, day, answer, condition='whole') => {
          const date = '2026-12-' + day;
          const time = date + 'T10:00:00Z';
          const response = {fieldAnswers:q.fields.map(() => answer),condition};
          return p0.correct(q, p0.start(q,response,time,date),response,time);
        };
        const stage = (day, attempts) => p0.trainingItems(bank,'listening','2026-12-' + day,
          attempts,p0.config(),1)[0];
        assert.equal(stage(14,[]).stage,2);
        const base = [fit(one,14,'yes')];
        assert.equal(stage(15,base).stage,3);
        const firstMicro = fit(microOne,15,'yes');
        assert.equal(stage(16,[...base,firstMicro]).stage,2);
        assert.notEqual(stage(19,[...base,firstMicro,fit(microTwo,17,'yes','segment')]).stage,4);
        assert.notEqual(stage(19,[...base,firstMicro,fit(microOne,17,'yes')]).stage,4);
        const promoted = [...base,firstMicro,fit(microTwo,17,'yes')];
        assert.equal(stage(19,promoted).step,'length');
        assert.equal(stage(22,[...promoted,fit(longOne,19,'yes'),fit(longTwo,20,'yes')]).step,'fields');
        assert.ok([2,3].includes(stage(22,[...promoted,fit(longOne,19,'no'),fit(longTwo,20,'')]).stage));
    """)


def test_weekly_listening_is_independent_and_contrast_pairs_stay_outside_verification():
    run_engine("""
        const fields = Array.from({length:5}, () => ({answers:['yes']}));
        const item = (id, mode, contrastFor) => ({
          id,family:id,track:'listening',stage:5,mode,fields,contrastFor
        });
        const bank = [item('exam1','test'),item('exam2','test'),item('pair1','contrast','exam1')];
        const task = p0.plan(bank,'2026-12-19',{minutes:{listening:0,combined:0}},[])[3];
        assert.equal(task.mode,'test');
        assert.equal(task.items[0].practice,'weekly');
        assert.equal(task.items[0].id,'exam1');
        assert.deepEqual(p0.verification(bank,'2026-12-19',[],{}),[]);
        assert.deepEqual(p0.contrast(bank,[]),[]);
        const response={fieldAnswers:['yes','yes','yes','yes','yes'],condition:'whole'};
        const time='2026-12-19T10:00:00Z';
        const taken = p0.correct(task.items[0],p0.start(task.items[0],response,time,'2026-12-19'),response,time);
        assert.deepEqual(p0.weeklyListening(bank,'2026-12-20',[taken]),[]);
        assert.equal(p0.weeklyListening(bank,'2026-12-21',[taken])[0].id,'exam2');
        assert.equal(p0.contrast(bank,[taken])[0].id,'pair1');
    """)


def test_listening_short_checks_are_spaced_and_do_not_replace_the_main_work():
    run_engine("""
        const primary = (id, stage) => ({
          id,family:id,track:'listening',stage,mode:'train',fields:[{answers:['yes']}]
        });
        const legacy = (id, stage) => ({id,family:id,track:'listening',stage,mode:'train',answers:['yes']});
        const spelling = legacy('word',0), choice = legacy('choice',1);
        const single = primary('single',2), micro = primary('micro',3);
        const bank = [spelling,choice,single,micro];
        const response = {fieldAnswers:['yes'],condition:'whole'};
        const firstDate = '2026-12-01';
        const firstTime = firstDate + 'T10:00:00Z';
        const start = p0.correct(single,p0.start(single,response,firstTime,firstDate),response,firstTime);
        const training = (date, attempts) => p0.trainingItems(bank,'listening',date,attempts,p0.config(),1);
        assert.equal(training('2026-12-14',[start]).some(q => q.practice==='spot-check'),false);
        const due = training('2026-12-15',[start]);
        assert.deepEqual(due.map(q => q.stage),[3,0]);
        const spotTime = '2026-12-15T10:00:00Z';
        const done = p0.correct(due[1],p0.start(due[1],{answer:'yes'},spotTime,'2026-12-15'),{answer:'yes'},spotTime);
        assert.deepEqual(training('2026-12-29',[start,done]).map(q => q.stage),[3,1]);
    """)

def test_expanded_specialty_bank_has_valid_canonical_answers():
    run_engine("""
      const bank = require('./data/p0_bank.json');
      assert(bank.length >= 500 && bank.length <= 600);
      assert.equal(new Set(bank.map(item=>item.id)).size,bank.length);
      assert.equal(new Set(bank.map(item=>item.family)).size,bank.length);
      for(const item of bank) {
        assert(item.answers?.length || item.fields?.length, item.id);
        if(item.options) assert(item.answers.every(answer=>item.options.includes(answer)),item.id);
        const response={answer:item.answers?.[0],evidence:item.required||[],pos:item.pos,
          fieldAnswers:item.fields?.map(field=>field.answers[0])};
        assert.equal(p0.grade(item,response).correct,true,item.id);
      }
    """)
