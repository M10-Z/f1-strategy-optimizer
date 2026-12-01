/* Local research tools. Heavy work runs through the workbench job queue. */
(() => {
  'use strict';
  const groups = {
    '策略建模': ['single', 'backtest', 'driver', 'race', 'explore'],
    '预测与评估': ['action', 'audit', 'evidence', 'pace', 'replay', 'event'],
    '记录与重放': ['record', 'capture', 'log', 'observation']
  };
  const tools = {
    single: ['单车策略优化', '拟合轮胎曲线，计算进站圈与配方。支持 CSV、合成数据和 FastF1。'],
    backtest: ['年份留出回测', '只用留出年份之前的数据训练，并对指定年份评分。'],
    driver: ['车手与车队分析', '按赛事、车队与车手分析策略。赛前预测需要填写计划圈数。'],
    race: ['多车名次规划', '从示例开始或导入情景，比较对手响应、轮胎库存、队友排队和滚动决策。'],
    explore: ['导入策略快照', '使用自己的冻结决策与假设文件探索策略。批量决策文件可按截止时间选取。'],
    action: ['动作条件预测 · v2', '在冻结快照上估计留场、计划进站与出站后分支。进站时点未知，缺少先验时部分分支不可用。'],
    audit: ['巴林开发集审计', '重建三个已观察时点的预测，对照保存的真实圈时，核对目标、覆盖与误差。'],
    evidence: ['模型验证报告', '查看已保存的整场留出结果。各版本使用不同赛事和比较基线。'],
    pace: ['v1 / v3 配对回测', '在相同赛事、时点和车手上复算平均绝对误差与覆盖，保留逐目标评分和预测收据。'],
    replay: ['行动匹配回放', '冻结决策，按全场行动是否匹配来计算名次与间距误差。'],
    event: ['赛事时间回放', '读取已校验的巴林 OpenF1 与 Jolpica 归档，在指定 UTC 时点冻结、评分。'],
    record: ['工作台导出重放', '导入工作台的策略结果或目标时域 JSON，校验摘要并复现。'],
    capture: ['本地消息接收', '读取文件中的原始消息，记录本次导入的接收时间，生成日志、收据与观测包。'],
    log: ['日志校验与转换', '使用原始日志和配套收据重放、检查完整性并生成观测包。'],
    observation: ['观测包检查', '按截止时间选择可用修订，检查延迟、数据缺失及目标圈边界。']
  };
  const choices = {
    demo: '合成示例', csv: '上传 CSV', cache: '只读 FastF1 缓存', online: '联网获取 FastF1',
    review: '赛后复盘', predict: '赛前预测', none: '仅目标车手', team: '允许车队数据', field: '允许全场数据',
    'competition': '多车对手响应', 'competition-resources': '有限库存与滚动规划',
    'competition-joint': '双车联合规划', guarded_last: '最近合格圈', shrunk_local_trend: '收缩局部趋势',
    recorded_receipts: '记录的接收时间', historical_approximation: '历史延迟假设',
    baseline: '原始观测基线', v1: 'v1 · 赛段中位数', v2: 'v2 · 动作条件', v3: 'v3 · 车阵趋势'
  };
  let catalog, loading, active = 'single', input, snapshot, template, job, busy = false;
  let view = 0, fileReads = 0, dirty = false;
  const el = id => document.getElementById('tool-' + id);
  const copy = value => JSON.parse(JSON.stringify(value));
  const sample = key => copy(catalog.samples[key]);
  const message = text => { el('error').hidden = !text; el('error').textContent = text; };
  const status = text => { el('status').textContent = text; };
  const json = value => JSON.stringify(value, null, 2);
  function defaults(tool) {
    switch (tool) {
      case 'single': case 'backtest':
        return {source:'demo', seed:42, laps:57, pit_loss:24, temp:35, max_tyre_age:50,
          track:'Bahrain', start:2022, end:2025, compare:tool==='single',
          ...(tool==='backtest' ? {holdout_year:2025} : {}), rules:{}, scenario:{}, model_parameters:{}};
      case 'driver': return {source:'cache', track:'Bahrain', team:'Ferrari', driver:'LEC', year:2023,
        mode:'review', history_years:3, fallback:'none', pit_loss:24, total_laps:57, max_tyre_age:50};
      case 'race': return sample(template);
      case 'replay': return sample('replay-synthetic');
      case 'observation': return {envelope:sample('observation-envelope'), cutoff:'2024-01-01T00:00:20Z',
        options:{mode:'recorded_receipts'}};
      case 'pace': return {partition:'holdout'};
      case 'event': return {cutoffs:sample('bahrain-event-cutoffs'), policy:{}};
      case 'action': return {candidate:'guarded_last',prior:null};
      case 'capture': return {messages:sample('local-messages'),source:'local-file',session_id:'local-demo',
        collector_id:'workbench', stream:'laps',required_streams:['laps']};
      case 'log': return {required_streams:['laps']};
      case 'evidence': return {model:'v3'};
      default: return {};
    }
  }
  function sync() {
    el('json').value = json(input);
    dirty = false;
  }
  function changed() {
    ++view;
    el('output').hidden = true;
    status('');
    message('');
    sync();
  }
  function makeField(title, control) {
    const label = node('label', title);
    control.setAttribute('aria-label', title);
    label.append(control);
    el('fields').append(label);
    return control;
  }
  function pick(title, values, current, change) {
    const control = makeField(title, node('select'));
    for (const [key, label] of values) control.add(new Option(label, key));
    control.value = current;
    control.onchange = () => { change(control.value); changed(); };
  }
  function field(key, title, type='text', target=input) {
    const control = makeField(title, node('input'));
    control.type = type;
    control.value = target[key] ?? '';
    if (type==='number') control.step = 'any';
    control.oninput = () => {
      if (control.value==='') delete target[key];
      else target[key] = type==='number' ? control.valueAsNumber : control.value;
      changed();
    };
  }
  function select(key, title, values, redraw=false, target=input) {
    pick(title, values.map(v=>[v,choices[v] || v]), target[key], value=>{
      target[key] = value;
      if (redraw) renderFields();
    });
  }
  async function encoded(file) {
    const bytes=new Uint8Array(await file.arrayBuffer()), chunks=[];
    for(let i=0;i<bytes.length;i+=16384) chunks.push(String.fromCharCode(...bytes.subarray(i,i+16384)));
    return btoa(chunks.join(''));
  }
  function directoryUpload(){
    const control=makeField('从本机导入归档父目录（可选）',node('input'));
    control.type='file';control.webkitdirectory=true;
    control.onchange=async()=>{
      const files=Array.from(control.files).filter(f=>/\.(?:json|body)$/.test(f.name));
      if(!files.length) return;
      ++fileReads;const owner=input;
      try{
        if(files.reduce((n,f)=>n+f.size,0)>22_000_000) throw Error('归档超过网页上传容量，请使用服务端归档目录。');
        const contents={};
        for(const file of files) contents[file.webkitRelativePath.split('/').slice(1).join('/')]=await encoded(file);
        if(input!==owner || !control.isConnected) return;
        input.files=contents;changed();status('已载入 '+files.length+' 个归档文件');
      }catch(e){message(e.message);}
      finally{--fileReads;}
    };
  }
  function upload(title, accept, apply, parse=false, binary=false) {
    const control = makeField(title, node('input'));
    control.type = 'file'; control.accept = accept;
    control.onchange = async () => {
      const file = control.files[0];
      if (!file) return;
      ++fileReads;
      const selected = active, owner = input;
      try {
        if (file.size > 30_000_000) throw Error('文件超过 30 MB');
        const text = binary ? await encoded(file) : await file.text();
        if (selected!==active || owner!==input || !control.isConnected) return;
        apply(parse ? JSON.parse(text) : text);
        changed();
        status('已载入 '+file.name);
      } catch(e) { message(e.message); }
      finally { --fileReads; }
    };
  }
  function importDocument(title) {
    upload(title, '.json', value=>{
      if (!value || Array.isArray(value) || typeof value!=='object') throw Error('请选择 JSON 对象');
      input = value; renderFields();
    },true);
  }
  function renderFields() {
    el('fields').replaceChildren();
    const tool = active;
    if (tool==='single' || tool==='backtest') {
      select('source','输入数据',['demo','csv','cache','online'],true);
      if (input.source==='csv') upload('规范化圈时 CSV','.csv',s=>{input.csv=s;});
      if (input.source==='demo') field('seed','合成数据种子','number');
      if (['cache','online'].includes(input.source)) {
        field('track','赛道'); field('start','起始赛季','number'); field('end','结束赛季','number');
      }
      if (tool==='backtest') field('holdout_year','留出赛季','number');
      else {
        field('laps','比赛圈数','number'); field('pit_loss','进站损失（秒）','number');
        field('temp','赛道温度（℃）','number'); field('max_tyre_age','最长胎龄（圈）','number');
        pick('敏感性比较',[['yes','计算并导出'],['no','关闭']],input.compare?'yes':'no',v=>{input.compare=v==='yes';});
      }
    } else if (tool==='driver') {
      select('source','输入数据',['cache','online']); select('mode','研究模式',['review','predict']);
      field('track','赛道'); field('team','车队'); field('driver','车手');
      field('year','目标赛季','number'); field('history_years','历史赛季数','number');
      field('total_laps','计划圈数','number'); select('fallback','样本不足时',['none','team','field']);
      field('pit_loss','进站损失（秒）','number');
    } else if (tool==='race') {
      pick('情景模板',Object.entries(choices).filter(([k])=>k.startsWith('competition')),
        template,v=>{template=v; input=sample(v); renderFields();});
      importDocument('导入规划情景 JSON');
      if (input.physics) field('pit_loss','进站损失（秒）','number',input.physics);
      if (input.state) field('total_laps','模型结束圈','number',input.state);
    } else if (tool==='explore') {
      upload('冻结决策 JSON','.json',v=>{input.decisions_text=v;});
      upload('策略假设 JSON','.json',v=>{input.assumptions_text=v;});
      field('cutoff','截止时间（单条决策可留空）');
    } else if(tool==='record'){
      upload('工作台导出记录 JSON','.json',text=>{input={record_text:text};});
    } else if(tool==='replay'){
      importDocument('导入行动回放 JSON');
    } else if (tool==='action') {
      const cases = state.catalog.races.flatMap(r=>r.cases.map(c=>[c.id,r.name+' · '+c.cutoff]));
      pick('比赛与截止时间',cases,snapshot,v=>{snapshot=v;});
      pick('进站残差先验',[['prefix','仅用本场已完成进站'],['dev','开发集先验（含巴林赛后数据）']],
        input.prior?'dev':'prefix',v=>{input.prior=v==='dev'?sample('development-prior'):null;});
      select('candidate','动作条件模型',['guarded_last','shrunk_local_trend']);
    } else if (tool==='evidence') {
      select('model','验证报告',['baseline','v1','v2','v3']);
    } else if(tool==='pace'){
      pick('评估赛事',[['holdout','已评分留出集 · 三站'],['development','开发集 · 四站']],input.partition,v=>{input.partition=v;});
      directoryUpload();
    } else if (tool==='event') {
      directoryUpload();
      upload('截止时间列表 JSON','.json',v=>{input.cutoffs=v;},true);
      if (!catalog.archive_configured) status('请选择包含巴林 OpenF1 和 Jolpica 子目录的归档父目录。');
    } else if (tool==='observation') {
      upload('观测包 JSON','.json',v=>{input.envelope=v;},true);
      field('cutoff','观察截止时间（UTC）');
      input.options ??= {};
      select('mode','时钟模式',['recorded_receipts','historical_approximation'],true,input.options);
      if (input.options.mode==='historical_approximation') field('assumed_delay_seconds','假设延迟（秒）','number',input.options);
    } else if (tool==='capture' || tool==='log') {
      upload(tool==='log'?'原始接收日志 JSONL':'导入原始消息 JSONL','.jsonl,.ndjson,.txt',v=>{delete input.messages;input.messages_base64=v;},false,true);
      if (tool==='capture') {
        field('source','消息来源'); field('session_id','会话标识');
        field('collector_id','采集器标识'); field('stream','消息流');
      } else upload('配套收据 JSON','.json',v=>{input.receipt=v;},true);
      const streams = makeField('所需消息流（逗号分隔）',node('input'));
      streams.value = (input.required_streams || []).join(',');
      streams.oninput = ()=>{input.required_streams=streams.value.split(',').map(v=>v.trim()).filter(Boolean); changed();};
    }
  }
  function choose(tool) {
    if (busy) return;
    active=tool; template='competition'; snapshot=state.case || state.catalog.races[0].cases[0].id;
    input=defaults(tool); changed(); renderFields(); sync();
    el('title').textContent=tools[tool][0]; el('description').textContent=tools[tool][1];
    el('advanced').hidden=tool==='audit';
    el('advanced').open=false;
    for (const button of el('menu').querySelectorAll('button')) button.setAttribute('aria-pressed',String(button.value===tool));
    el('run').disabled=false;
  }
  const fileUrl=(id,name)=>'/api/tools/file?'+new URLSearchParams({id,name});
  function history(runs) {
    const parent=el('history');
    parent.replaceChildren();
    if (!runs.length) parent.append(node('p','还没有运行记录。','muted'));
    for (const run of runs) {
      const caption=(tools[run.tool]?.[0] || run.tool)+' · '+new Date(run.created_at).toLocaleString();
      const button=node('button',caption,'secondary');
      button.type='button';
      button.onclick=()=>{if(!busy) showResult(run).catch(e=>message(e.message));};
      parent.append(button);
    }
  }
  function resultTable(parent, titles, rows) {
    if (!rows.length) return;
    const wrap = node('div',null,'table-wrap'), table = node('table');
    const head = table.createTHead().insertRow();
    for (const title of titles) head.append(node('th',title));
    const body = table.createTBody();
    for (const cells of rows) {
      const row = body.insertRow();
      for (const value of cells) row.insertCell().textContent = value ?? '不可用';
    }
    wrap.append(table); parent.append(wrap);
  }
  function summary(tool, report) {
    const parent=el('summary');
    parent.replaceChildren();
    const line=(label,value)=>{if(value!=null) parent.append(node('p',label+'　'+value));};
    const strategy=tool==='single'?report:report.strategy;
    if (strategy) {
      line('模型用时',strategy.total_time?.toFixed(3)+' 秒');
      line('进站圈',strategy.pit_laps?.join('、') || '留场');
      line('配方顺序',strategy.compounds_used?.join(' → '));
    }
    if (tool==='backtest') {
      line('留出赛季', report.holdout_year); line('可评分圈数',report.coverage?.evaluated_samples);
      resultTable(parent,['配方','样本','MAE（秒）','基线 MAE（秒）','RMSE（秒）'],
        Object.entries(report.compounds).map(([name,v])=>[name,v.samples,v.mae_seconds?.toFixed(3),
          v.baseline?.mae_seconds?.toFixed(3),v.rmse_seconds?.toFixed(3)]));
    }
    if (tool==='race') {
      line('排序第一的方案',report.ranking?.[0]?.label || '无可行方案');
      line('模型加权名次',report.ranking?.[0]?.expected_finish_position?.toFixed(2));
      line('评估方案数',report.ranking?.length);
      resultTable(parent,['前三方案','加权名次','最差名次'],report.ranking.slice(0,3).map(v=>
        [v.label,v.expected_finish_position.toFixed(2),v.worst_finish_position]));
      if(report.recommended_per_driver) resultTable(parent,['车手','加权名次','平均排队（秒）'],
        Object.entries(report.recommended_per_driver).map(([id,v])=>
          [id,v.expected_finish_position.toFixed(2),v.expected_queue_seconds.toFixed(2)]));
      if(report.rolling_simulation) line('滚动决策次数',report.rolling_simulation.decisions.length);
    }
    if (tool==='audit') {
      line('评分 / 固定时点',report.scored_slots+' / '+report.fixed_slots);
      line('平均绝对误差',report.candidate?.mae_seconds?.toFixed(3)+' 秒');
    }
    if (tool==='action') {
      resultTable(parent,['车手','目标圈','留场（秒）','计划进站两圈（秒）'],report.drivers.map(driver=>
        [driver.driver_id,driver.target_lap,driver.stay_seconds?.toFixed(3),
          driver.planned_pit.prediction?.two_lap_seconds?.toFixed(3)]));
    }
    if (tool==='evidence' || tool==='pace') {
      const pooled=report.pooled;
      if (pooled) {
        line('共同评分目标',pooled.v3.n); line('v1 / v3 平均绝对误差',
          pooled.v1.mae_seconds.toFixed(4)+' / '+pooled.v3.mae_seconds.toFixed(4)+' 秒');
      } else if(report.candidate_summary){
        line('配对目标数',report.candidate_summary.paired_scored);
        line('候选 MAE',report.candidate_summary.candidate_mae_seconds.toFixed(4)+' 秒');
      } else if(report.final_evaluation){
        line('各站等权 MAE 比值',report.final_evaluation.macro_paired_mae_ratio?.toFixed(4));
        line('适用时点覆盖',(100*report.final_evaluation.pooled_coverage).toFixed(2)+'%');
      } else line('评估结论',report.primary_result_interpretation || report.qualification);
    }
    if(tool==='explore') line('首选方案',report.top3?.[0]?.label || report.status);
    if (tool==='replay') {
      line('回放样本',report.cases.length);
      resultTable(parent,['分组','方法','评分样本','名次 MAE','间距 MAE（秒）'],
        Object.entries(report.coverage).flatMap(([partition,group])=>
          Object.entries(group.methods).map(([method,v])=>[partition,method,v.evaluated_cases,
            v.position_mae?.toFixed(2),v.gap_mae_seconds?.toFixed(3)])));
    }
    if (tool==='record') line('重放校验',report.status);
    if (tool==='observation') line('快照检查',report.snapshot_checks_passed?'通过':'未通过');
    if (tool==='log' || tool==='capture') line('完整性检查','日志及配套收据已校验');
    if (tool==='event') line('冻结时点',report.cases);
  }
  async function showResult(run) {
    const ticket=++view;
    const report=await api(fileUrl(run.id,'result.json'));
    if(ticket!==view) return;
    el('result-title').textContent=tools[run.tool][0]+' · 运行结果';
    summary(run.tool,report);
    const files=el('artifacts');files.replaceChildren();
    for(const file of run.files){
      const a=node('a',file,'secondary'); a.href=fileUrl(run.id,file);a.download=file;files.append(a);
    }
    const plot=run.files.find(f=>f.endsWith('model.png'));
    if(plot){const img=node('img');img.src=fileUrl(run.id,plot);img.alt='按配方拟合的圈时曲线';el('summary').append(img);}
    const raw=json(report);
    el('result-json').textContent=raw.length>50_000?raw.slice(0,50_000)+'\n… 完整报告见 result.json':raw;
    el('output').hidden=false;
  }
  function lock(on){
    busy=on;el('run').disabled=on;el('inputs').disabled=on;el('cancel').hidden=!on;
    for(const b of el('menu').querySelectorAll('button')) b.disabled=on;
  }
  async function run(event){
    event.preventDefault();
    if(busy || !catalog) return;
    message('');
    if(fileReads || dirty){message(fileReads?'文件正在读取。':'请先应用完整输入 JSON。');return;}
    if(active==='record' && !input.record_sha256 && !input.record_text){message('请选择工作台导出的记录。');return;}
    if(active==='single' || active==='backtest'){
      if(input.source==='csv'&&!input.csv){message('请选择圈时 CSV。');return;}
    }
    ++view;lock(true);el('cancel').disabled=true;status('正在提交…');el('output').hidden=true;
    try{
      const started=await api('/api/tools/run',{tool:active,input,case:snapshot});
      job=started.id;el('cancel').disabled=false;
      let current;
      do{
        await new Promise(resolve=>setTimeout(resolve,350));
        current=await api('/api/jobs/'+job);
        if(current.status==='running') status('正在运行 · '+Math.floor(current.elapsed_seconds)+' 秒');
      }while(current.status==='running');
      if(current.status!=='succeeded') throw Error(current.error || current.status);
      status('已完成');await showResult(current.run);
      history(await api('/api/tools/runs'));
    }catch(e){message(e.message);status('');}
    finally{job=null;lock(false);}
  }
  el('form').addEventListener('submit',run);
  el('json').oninput=()=>{dirty=true;el('output').hidden=true;};
  el('apply').onclick=()=>{
    try{
      const value=JSON.parse(el('json').value);
      if(!value || typeof value!=='object' || Array.isArray(value)) throw Error('完整输入必须是 JSON 对象。');
      input=value;renderFields();changed();status('已应用输入');
    }catch(e){message(e.message);}
  };
  el('cancel').onclick=async()=>{
    if(!job) return;
    try{await api('/api/cancel',{job_id:job});status('正在取消…');}catch(e){message(e.message);}
  };
  el('refresh').onclick=()=>api('/api/tools/runs').then(history).catch(e=>message(e.message));
  async function init(){
    if(loading||catalog) return;
    loading=true;
    try{
      const data=await api('/api/tools');
      if(!state.catalog) state.catalog=await api('/api/catalog');
      catalog=data;
      for(const [group,ids] of Object.entries(groups)){
        el('menu').append(node('h3',group));
        for(const id of ids){
          const button=node('button',tools[id][0]);button.value=id;button.type='button';
          button.onclick=()=>choose(id);el('menu').append(button);
        }
      }
      choose('single');history(data.runs);
    }catch(e){message(e.message);}
    finally{loading=false;}
  }
  window.addEventListener('f1:route',event=>{if(event.detail.page==='tools') init();});
})();
