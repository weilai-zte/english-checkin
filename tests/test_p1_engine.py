"""Regression checks for P1 profile, scheduling and condition comparison."""
from test_p0_engine import run_engine


def test_p1_stability_uses_unique_independent_families_and_ignores_guesses():
    run_engine("""
      const p = require('./site_static/p1_engine');
      const item = (id, family) => ({id,family,track:'logic',stage:2,mode:'test'});
      const bank = [item('a','one'),item('b','two'),item('same','one'),item('guess','three')];
      const attempt = (i, response={}) => {
        const a = p0.start(i,{answer:'ok',...response},'2026-12-15T10:00:00Z','2026-12-15');
        return {...a,finishedAt:a.startedAt,firstGrade:{correct:true}};
      };
      bank.forEach(i => i.answers=['ok']);
      const prefs={minAnswers:2,minFamilies:2};
      const profile = xs => p.profile(bank,xs,[],prefs,'2026-12-29').find(x=>x.id==='relation');
      const a = attempt(bank[0]), b = attempt(bank[1]), same = attempt(bank[2]);
      const guess = attempt(bank[3],{confidence:'guess'});
      assert.equal(profile([a,same,guess]).status,'证据不足');
      assert.equal(profile([a,b,same,guess]).status,'暂时稳定');
      assert.equal(profile([a,b,same,guess]).valid,2);
      assert.equal(profile([a,b]).due,true);
      assert.equal(p.confidence({}), 'unknown');
      assert.equal(p.confidence({unsure:true}), 'uncertain');
    """)


def test_p1_scores_multitag_associations_only_with_direct_evidence():
    run_engine("""
      const p = require('./site_static/p1_engine');
      const q = {id:'a',family:'fa',track:'forms',stage:0,mode:'train',
        skills:['forms','pos','vocab'],answers:['correctly'],pos:'副词'};
      const a = p0.start(q,{answer:'correction'},'2026-12-15T10:00:00Z','2026-12-15');
      const done = p0.correct(q,a,{answer:'correctly',pos:'副词',hintLevel:1});
      const profile = p.profile([q],[done]);
      assert.equal(profile.find(s=>s.id==='forms').evidence[0].correct,0);
      assert.equal(profile.find(s=>s.id==='forms').assisted,1);
      assert.equal(profile.find(s=>s.id==='pos').evidence[0].independent,false);
      assert.equal(profile.find(s=>s.id==='vocab').evidence[0].type,'association');
      assert.equal(profile.find(s=>s.id==='vocab').status,'证据不足');
    """)


def test_p1_listening_conditions_are_separate_and_technical_failures_are_not_errors():
    run_engine("""
      const p = require('./site_static/p1_engine');
      const q = (id, listeningVariant) => ({id,family:id,track:'listening',stage:3,
        listeningVariant, mode:'test',fields:[{answers:['yes']}]});
      const bank = [q('a','L2-A'),q('b','L2-B')];
      const record = (i, rate) => {
        const r = {fieldAnswers:['yes'],condition:'whole',playback:{rate,full:2}};
        const t = '2026-12-15T10:00:00Z';
        return p0.correct(i,p0.start(i,r,t,'2026-12-15'),r,t);
      };
      const attempts = [record(bank[0],1),record(bank[1],0.85)];
      const sessions = {a:{date:'2026-12-15',blocks:[{entries:[{deferred:{reason:'audio'}},{}]}]}};
      const report = p.report(bank,attempts,[],sessions,'2026-12-15',{minAnswers:2});
      assert.equal(report.techFailures,1);
      assert.equal(report.missing,1);
      assert.equal(report.profile.find(s=>s.id==='listeningPassage').status,'证据不足');
      assert.equal(report.groups.filter(g=>g.skill==='listeningPassage').length,2);
      assert.deepEqual(p.rerank(bank, report.profile),p.rerank(bank, report.profile));
    """)


def test_p1_plan_budget_is_deterministic_and_baseline_is_reserved():
    run_engine("""
      global.window = {P0Engine:p0, P1Engine:require('./site_static/p1_engine')};
      require('./site_static/p1_page');
      const bank = require('./data/p0_bank.json');
      const args = [p0.plan,bank,'2026-12-15',{},[],[],{},{}];
      const a = window.P1Page.plan(...args);
      assert.deepEqual(a,window.P1Page.plan(...args));
      assert.equal(a.reduce((sum, b) => sum+b.minutes,0),20);
      const listening = a.find(b => b.key==='listening');
      assert.equal(listening.items[0].listeningVariant,'L2-B');
      assert.equal(listening.mode,'test');
      assert(!p0.verification(bank,'2026-12-19').some(i => i.listeningVariant==='L2-B'));
    """)
