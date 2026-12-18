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


def test_p1_twenty_answer_units_every_day_and_manual_compatibility():
    run_engine("""
      global.window = {P0Engine:p0, P1Engine:require('./site_static/p1_engine')};
      require('./site_static/p1_page');
      const bank = require('./data/p0_bank.json');
      const p = window.P1Page;
      const args = day => [p0.plan,bank,'2026-12-'+day,{},[],[],{},{}];
      const units = blocks => blocks.flatMap(b=>b.items).reduce((sum,item)=>sum+p.answerUnits(item),0);
      for(let day=14;day<=20;day++){
        const blocks=p.plan(...args(day)), items=blocks.flatMap(b=>b.items);
        assert.equal(units(blocks),20);
        assert.equal(new Set(items.map(i=>i.family)).size,items.length);
        assert.equal(new Set(blocks.map(b=>b.key)).size,blocks.length);
        assert.equal(blocks[0].dailyTarget,20);
      }
      const manualArgs=args(15); manualArgs[6]={manual:true};
      assert(units(p.plan(...manualArgs))<20);
      const smallArgs=args(15); smallArgs[1]=bank.slice(0,1);
      const small=p.plan(...smallArgs);
      assert.equal(small[0].plannedUnits,units(small));
      assert(small[0].plannedUnits<20);
    """)


def test_p1_dynamic_daily_allocation_responds_to_evidence_and_respects_locks():
    run_engine("""
      global.window = {P0Engine:p0, P1Engine:require('./site_static/p1_engine')};
      require('./site_static/p1_page');
      const bank = require('./data/p0_bank.json'), p=window.P1Page;
      const plan = (observations,prefs={}) => p.plan(p0.plan,bank,'2026-12-15',{},[],observations,prefs,{});
      const units = (blocks,key) => blocks.find(b=>b.key===key)?.items.reduce((sum,i)=>sum+p.answerUnits(i),0)||0;
      const normal=plan([]);
      const weak=plan([{skill:'forms',source:'exam',note:'多次词形转换错误'}]);
      assert(units(weak,'forms')>units(normal,'forms'));
      assert.equal(weak[0].plannedUnits,20);
      const locked=plan([{skill:'forms',source:'exam',note:'多次词形转换错误'}],{locked:['forms']});
      assert.equal(units(locked,'forms'),1);
      assert.equal(locked[0].plannedUnits,20);
    """)


def test_p1_daily_allocation_adapts_after_completed_wrong_answers():
    run_engine("""
      global.window = {P0Engine:p0, P1Engine:require('./site_static/p1_engine')};
      require('./site_static/p1_page');
      const bank = require('./data/p0_bank.json'), p=window.P1Page;
      const date='2026-12-15';
      const examples=bank.filter(i=>i.track==='forms'&&i.mode==='train'&&i.pos).slice(0,2);
      const attempts=examples.map((item,index)=>{
        const time='2026-12-14T10:0'+index+':00Z';
        const first=p0.start(item,{answer:'not-the-target-word',pos:'错误词性'},time,'2026-12-14');
        return p0.correct(item,first,{answer:item.answers[0],pos:item.pos,hintLevel:1},time);
      });
      assert.equal(attempts.length,2);
      assert(attempts.every(a=>a.finishedAt && !a.firstGrade.correct && a.finalGrade.correct));
      const forms=window.P1Engine.profile(bank,attempts,[],{},date).find(s=>s.id==='forms');
      assert.equal(forms.status,'待诊断');
      const plan = xs => p.plan(p0.plan,bank,date,{},xs,[],{}, {});
      const normal = plan([]), adaptive = plan(attempts);
      const units = (blocks,key) => blocks.find(b=>b.key===key)?.answerUnits||0;
      assert(units(adaptive,'forms')>units(normal,'forms'));
      assert.equal(adaptive[0].plannedUnits,20);
      const items=adaptive.flatMap(b=>b.items);
      assert.equal(new Set(items.map(i=>i.family)).size,items.length);
      assert(adaptive.some(b=>b.key==='review' && b.items.some(i=>examples.some(q=>q.id===i.id))));
    """)


def test_p1_overallocated_automatic_plan_counts_actual_units():
    run_engine("""
      global.window = {P0Engine:p0, P1Engine:require('./site_static/p1_engine')};
      require('./site_static/p1_page');
      const bank=require('./data/p0_bank.json'), p=window.P1Page;
      const date='2026-12-15';
      const settings={minutes:{forms:25,logic:25,combined:25,listening:25,review:25}};
      const result=p.plan(p0.plan,bank,date,settings,[],[],{minutes:60},{});
      assert.equal(result[0].plannedUnits,20);
      const listening=result.find(b=>b.key==='listening');
      assert.equal(listening.items[0].listeningVariant,'L2-B');
      assert.equal(listening.answerUnits,3);
      const locked=p.plan(p0.plan,bank,date,settings,[],[],{minutes:60,manual:true},{});
      assert(locked.every(b=>b.dailyTarget===undefined));
      const units=blocks=>blocks.flatMap(b=>b.items).reduce((sum,item)=>sum+p.answerUnits(item),0);
      assert.equal(result[0].plannedUnits,units(result));
    """)
