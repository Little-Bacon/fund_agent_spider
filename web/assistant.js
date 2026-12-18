'use strict';

// No prompts or credentials are built in the browser. Loading a page only reads saved results.
const aiNames = {decision:'每日简报', weekly:'每周复盘', morning:'新闻解读', ask:'基金问答'};
const aiTimes = {decision:'北京时间 14:30 阅读 · 周六合入周报', weekly:'北京时间周六 14:30 阅读', morning:'按需手动生成'};
let aiMode, aiRunId, aiDraft='', aiFund='', aiDetail, aiPosting=false;
const usd = (v, places=4) => '$' + Number(v).toFixed(places);
const aiModel = m => m.replace('gpt-', 'GPT-').replace('-sol', ' Sol').replace('-astra', ' Astra');
const aiActive = () => !!(state.sync.generating || state.ai.runs.some(r => r.status==='running'));
const aiDisabled = () => !state.ai.ready || !state.ai.budget.limit || aiActive() || aiPosting;
const aiLatest = () => state.ai.runs.find(r=>r.kind===state.ai.daily_kind && r.day===state.clock.today && sameSlot(r) && !r.slot.endsWith('-preview'));
const missingNews = () => state.news_missing.length
  ? `本次未收录${escape(state.news_missing.join('、'))}的新报道，近期旧报道会保留。 ` : '';

function aiTeaser() {
  const r = aiLatest();
  if (!state.ai.enabled && !r) return '';
  const label = aiNames[state.ai.daily_kind];
  let preview = state.clock.time<'14:30' ? '北京时间 14:30 来看今天的新闻、持仓风险和操作条件' : '今日简报尚未生成，可先查看本地计划';
  if (!state.auto || !state.ai.budget.auto || !state.ai.budget.limit) preview='定时生成已暂停，可查看本地计划';
  if (!state.ai.ready) preview='未连接模型，继续使用本地研判';
  if (r?.status==='done') preview=r.preview.replace(/^[^\n]{1,26}\n/,'').replaceAll('\n',' ');
  if (r?.status==='running') preview='正在生成，离开页面后也会继续';
  if (r?.status==='failed') preview=r.error+'，仍可查看本地计划';
  return `<button class="ai-teaser" data-act="ai-today">
    ${icon('spark',19)}<b>${label}</b><span>${escape(preview)}</span>
    <strong>${r?'查看详情':'去投研'} ${icon('right',15)}</strong></button>`;
}
function selectedRun() {
  return state.ai.runs.find(r=>r.id===aiRunId) ||
    state.ai.runs.find(r=>r.kind===aiMode && (aiMode!==state.ai.daily_kind || sameSlot(r)));
}
function sameSlot(r) {
  return r && r.kind!=='ask' && r.slot===state.ai.slots[r.kind];
}
function aiNotice() {
  if (!state.ai.enabled) return '当前为本地模式。需要启动服务时加上 --ai，并在服务器配置 API 密钥。';
  if (!state.ai.ready) return '服务器未检测到可用密钥，请在服务器配置后刷新。请勿在页面输入密钥。';
  if (!state.ai.budget.limit) return '本月预算设为 0，已暂停模型调用。';
  if (aiActive()) return 'GPT 正在分析，任务会在后台完成。';
  if (!state.auto || !state.ai.budget.auto) return '自动生成已暂停，仍可手动提问或生成。';
  return '';
}
function aiPanel() {
  const r=selectedRun();
  const tabs=Object.entries(aiNames).map(([id,title]) =>
    `<button data-act="ai-tab" data-kind="${id}" aria-pressed="${id===aiMode}">${title}</button>`).join('');
  const preview=state.ai.slots[aiMode].endsWith('-preview');
  const button=aiMode!=='ask' && (!sameSlot(r) || r.status==='failed') ?
    `<button class="primary" data-act="ai-generate" data-kind="${aiMode}" ${aiDisabled()?'disabled':''}>${icon('spark',16)}${sameSlot(r)?'重新生成':preview?'生成预览':'生成本期'}</button>` : '';
  const tag=r && r.status==='done'? `<span class="tag buy">${aiModel(r.model)}</span>` : '';
  const detail= r ? `<div class="ai-doc" id="ai-doc" data-id="${r.id}" aria-live="polite">
    ${r.status==='running'?`<p class="ai-loading">${icon('refresh')} 正在结合新闻与净值进行分析…</p>` :
      r.status==='failed' ? `<div class="hint warn">${escape(r.error)}。${r.uncertain?'用量尚未确认，已保留本次预算。':''}</div>
      <p>可继续查看本地规则生成的计划，行情刷新不受影响。</p>
      <button class="secondary" data-act="plan">查看本地计划 ${icon('arrow',16)}</button>` : '正在打开已保存的分析…'}
    </div>` : `<div class="ai-placeholder">
      ${landscape}<h3>${aiMode==='ask'?'想从哪只基金开始？':'还没有'+aiNames[aiMode]}</h3>
      <p>${({morning:'按需梳理财经新闻和行业影响。每日简报已包含重点新闻。',decision:'一份简报看完当日计划、持仓风险、新闻解读和金融知识。',weekly:'结合今日要闻与持仓风险，回看过去的判断和净值变化，整理下周的观察清单。',ask:'选择一只基金或整个组合，从趋势、行业或金融概念开始提问。'})[aiMode]}</p>
      ${aiMode===state.ai.daily_kind?'<button class="secondary" data-act="plan">查看本地计划</button>':''}
      ${aiMode==='ask'?'<button class="secondary" data-act="ai-focus">写下问题</button>':''}
    </div>`;
  return `<section class="card ai-reader">
    <div class="ai-tabs">${tabs}</div>
    <div class="ai-heading"><div>
      <div class="ai-title"><h2>${aiNames[aiMode]}</h2>${tag}</div>
      <small>${r ? r.stamp.slice(0,16)+' · 北京时间'+(r.slot.endsWith('-preview')?' · 提前预览':'') : aiTimes[aiMode] || '与 GPT 讨论基金和市场'}</small>
    </div>${button}</div>
    ${r && !sameSlot(r) && r.kind!=='ask' ? '<div class="hint">以下是历史记录，请以生成时间和当时的数据为准。</div>':''}
    ${r?.question ? `<div class="question-bubble">${r.code?escape(r.code)+' · ':''}${escape(r.question)}</div>` : ''}
    ${detail}
  </section>`;
}

function aiComposer() {
  if(aiFund && !fundBy(aiFund)) aiFund='';
  const suggestions = aiFund ? ['这只基金的信号为什么会失效？','近期政策如何影响这个行业？'] :
    ['我今天最需要关注什么风险？','用一个例子解释基金回撤'];
  return `<section class="card ai-composer">
    <h2>${icon('spark',21)}问一问 GPT</h2>
    <select aria-label="提问范围" id="ai-fund"><option value="">整个组合与自选</option>
      ${state.funds.map(f=>`<option value="${f.code}" ${aiFund===f.code?'selected':''}>${escape(f.name)} · ${f.code}</option>`).join('')}
    </select>
    <div class="ai-prompt"><textarea maxlength="500" aria-label="问题" id="ai-question" placeholder="想了解哪些政策、趋势或基金知识？">${escape(aiDraft)}</textarea>
      <div class="flex between"><small id="question-count">${aiDraft.length} / 500</small><button class="primary" data-act="ai-ask" ${aiDisabled()?'disabled':''}>发送提问 ${icon('arrow',16)}</button></div>
    </div>
    <div class="suggestions">${suggestions.map(s=>`<button data-act="ai-suggest">${s}${icon('external',14)}</button>`).join('')}</div>
    <small>问题、近期观点和相对指标会发给 OpenAI。请勿输入密钥、账号或个人身份信息。</small>
  </section>`;
}
function aiMeter() {
  const b=state.ai.budget;
  return `<section class="card ai-budget">
    <div class="flex between"><h2>本月用量</h2><button class="link small" data-act="ai-ledger">明细 ${icon('right',14)}</button></div>
    <div class="ai-spent"><b>${usd(b.used)}</b> / ${usd(b.limit,2)}</div>
    <progress max="${b.limit || 1}" value="${Math.min(b.used,b.limit)}"></progress>
    <small>${b.calls} 次请求 · ${num(b.tokens_in+b.tokens_out,0)} tokens · 估算费用</small>
    ${b.reserved?`<small class="warn">已含 ${usd(b.reserved)} 预留</small>`:''}
  </section>`;
}
function aiArchive() {
  return `<section class="card ai-archive"><h2>历史记录</h2>
    <div>${state.ai.runs.map(r=>`<button data-act="ai-read" data-id="${r.id}" class="${r.id===selectedRun()?.id?'active':''}">
      <span>${escape(r.question || aiNames[r.kind])}</span><small>${r.status==='failed'?'失败 · ':''}${r.stamp.slice(5,16)}</small></button>`).join('') || '<p>生成后会在这里保留，重复查看不再调用模型。</p>'}
    </div></section>`;
}
function aiReview() {
  const v=state.ai.review;
  return `<section class="card ai-review">
    <div class="flex between"><h2>信号跟踪</h2><span class="tag neutral">本地计算</span></div>
    <p>交易日 14:20 起，记录首次优先复核的规则信号。以决策日净值为起点，跟踪随后 5 个和 20 个净值日的表现。</p>
    ${v.completed?`<div class="hint">20 日样本共 ${v.completed} 次，方向一致 ${v.aligned} 次。买点后上涨或减仓提醒后下跌计为一致，持平不计一致。结果不代表实际收益。</div>`:''}
    ${v.items.length ? `<div class="track-list">${v.items.map(row=>`<details><summary>
      <span>${shortDate(row.day)}</span><b>${escape(row.name||'组合')} · ${escape(row.action)}</b>${icon('down',15)}
      </summary><p>${row.day}　${escape(row.summary)}</p>
      <p>起始净值　${num(row.nav,4)}　5 日　${pct(row.r5)}　20 日　${pct(row.r20)}</p>
      <small>${escape(row.status)}</small></details>`).join('')}</div>` :
      '<div class="hint">还没有记录。首次复核后开始跟踪，不补填历史信号。</div>'}
    <small>跟踪的是本地规则和基金后续表现，不能作为 GPT 预测胜率。未模拟成交与费用。</small>
  </section>`;
}

function research() {
  if (!aiMode) aiMode=state.ai.daily_kind;
  const note = aiNotice();
  return `${note ? `<div class="hint ai-note">${icon('info',16)} ${note}</div>` : ''}
    <div class="ai-layout">
      <div class="ai-reader-col">${aiPanel()}${aiReview()}</div>
      <aside>${aiComposer()}${aiMeter()}${aiArchive()}</aside>
    </div>`;
}

function aiText(run) {
  // Render text only. Only the server-supplied citation list can generate links.
  return run.body.split('\n').map(raw => {
    const text=raw.trim().replace(/^#{1,4}\s*/, '').replaceAll('**','');
    if (!text) return '';
    const html=escape(text).replace(/\[(\d{1,2})\]|(?<!\d)(\d{6})(?!\d)/g, (whole,v,code)=>{
      if (code) {
        const f=fundBy(code);
        return f ? `<button class="ai-code" data-act="details" data-code="${code}" title="查看${escape(f.name)}的最新研判">${code}</button>` : whole;
      }
      const source=run.sources[Number(v)-1];
      return source ? external(source.url,whole) || whole : '<small>（来源未匹配）</small>';
    });
    return text.length<=24 && !/[。！？；，]/.test(text) ? `<h3>${html}</h3>` : `<p>${html}</p>`;
  }).join('');
}
async function openSelectedRun() {
  const r = selectedRun(), node=$('#ai-doc');
  if (!node || r?.status!=='done') return;
  try {
    const full = aiDetail?.id===r.id ? aiDetail : await request('ai/'+r.id);
    if (!node.isConnected) return;
    aiDetail=full;
    node.innerHTML=`<div class="ai-text">${aiText(full)}</div>
      <div class="ai-foot">
        <small>AI 生成，请核对净值和公告。仅供学习，不自动下单。</small>
        <button class="link small" data-act="ai-export">${icon('download',16)}导出</button>
      </div>
      ${full.sources.length ? `<details class="ai-sources"><summary>参考报道 · ${full.sources.length} 条 ${icon('down',16)}</summary>
        ${full.day===state.clock.today ? `<small>${state.news_error?'当前新闻源未更新，请核对报道日期。':missingNews()}</small>` : ''}
        ${full.sources.map((s,i)=>`<div><small>[${i+1}] ${escape(s.source)} · ${escape(s.date)} · ${s.has_excerpt?'含正文摘录':'仅标题'}</small>${external(s.url,escape(s.title)) || escape(s.title)}</div>`).join('')}</details>` : ''}
      <small>输入 ${num(full.tokens_in,0)} · 输出 ${num(full.tokens_out,0)} tokens · 估算 ${usd(full.cost,5)}</small>`;
  } catch(err) {node.textContent=err.message;}
}

function aiSettings() {
  const b=state.ai.budget;
  const costs=state.ai.costs;
  show('预算与自动化', form('ai-settings',`
    <label>自然月预算（美元）<input name="limit" required type="number" min="0" max="20" step="1" value="${b.limit}"></label>
    <small>0 至 20 美元，设为 0 暂停新调用。按北京时间月初重置，不与 OpenAI 账期或赠额同步。</small>
    <label class="checkbox"><input type="checkbox" name="auto" ${b.auto?'checked':''}>定时生成 GPT 分析</label>
    <div class="hint">每天只需北京时间 14:30 看一次。<br>14:10 更新行情和新闻，14:20 开始生成简报。周六合并周复盘，每天自动生成一份。</div>
    <small>${state.auto?'':'请先在偏好设置中开启自动刷新。'}定时任务需要服务持续运行、开启自动刷新以及可用的 API 密钥。关闭定时生成仍可手动调用。</small>
    <small>简报和问答用 Sol，周报用 Astra。按标准价和单次用量上限估算，26 份简报、5 份周报合计约 ${usd(costs.decision*26+costs.weekly*5,2)}。手动生成、重试和问答另计。</small>
    <small>按上限预留，每次问答预留 ${usd(costs.ask)}。收到实际用量后结算。未收到可靠用量的请求继续占用预留额。</small>
    <small>会发送代码、权重、收益率、新闻、近期判断和你的问题。持仓表中的金额、份额、单位成本和具体确认日留在服务器。</small>`, '保存设置'));
}
function aiLedger() {
  const b=state.ai.budget;
  show('用量明细',`<div class="hint">${b.month}　${b.calls} 次请求，含预留共 ${usd(b.used,5)}，预算 ${usd(b.limit,2)}。<br>
    输入 ${num(b.tokens_in,0)} · 输出 ${num(b.tokens_out,0)} tokens</div>
    <small>以下列出最近 60 条。使用量含推理，按标准价格估算，实际金额以 API 账单为准。</small>
    <div class="ai-bills">${state.ai.runs.map(r=>`<div>
      <div class="flex between"><b>${aiNames[r.kind]} · ${aiModel(r.model)}</b><span>${r.uncertain || r.status==='running'?'预留 ':''}${usd(r.cost,5)}</span></div>
      <small>${r.stamp} · ${r.tokens_in} 输入 / ${r.tokens_out} 输出</small>
      ${r.error?`<small class="warn">${escape(r.error)}</small>`:''}
    </div>`).join('')}</div>`,true);
}
function goResearch(focus=false) {
  modal.close();
  if(page!=='research') location.hash='research';
  else {render();window.scrollTo(0,0);}
  if (focus) setTimeout(()=> {
    const q=$('#ai-question');
    q?.scrollIntoView({block:'center'});
    q?.focus({preventScroll:true});
  },80);
}
async function createAnalysis(kind) {
  if (aiDisabled()) return;
  if (kind==='ask' && !aiDraft.trim()) {$('#ai-question').focus(); notify('请先写下想问的问题'); return;}
  aiPosting=true;
  const data=kind==='ask'?{kind,code:aiFund,question:aiDraft.trim()}:{kind};
  try {
    const r=await request('ai',data);
    aiRunId=kind===state.ai.daily_kind ? null : r.id;
    aiMode=kind;
    if (kind==='ask') aiDraft='';
    aiPosting=false; await load();
    window.scrollTo(0,0);
    if (r.cached) notify('已打开相同请求的记录，无重复扣费');
  } finally {aiPosting=false;}
}
async function aiClick(b) {
  const {act,id,code,kind}=b.dataset;
  switch (act) {
    case 'ai-ask': return createAnalysis('ask');
    case 'ai-generate': return createAnalysis(kind);
    case 'ai-tab':
      aiRunId=null; aiMode=kind;
      goResearch(kind==='ask' && !selectedRun()); break;
    case 'ai-today':
      aiRunId=null; aiMode=state.ai.daily_kind;
      goResearch(); break;
    case 'ai-read':
      aiRunId=Number(id); aiMode=state.ai.runs.find(r=>r.id===aiRunId)?.kind||state.ai.daily_kind;
      goResearch(); break;
    case 'ai-focus': goResearch(true); break;
    case 'ai-suggest': aiDraft=b.textContent; goResearch(true); break;
    case 'ai-fund':
      aiFund=code; aiMode='ask'; aiRunId=null;
      aiDraft='这只基金当前的主要风险是什么？哪些数据会改变判断？';
      goResearch(true); break;
    case 'ai-settings': aiSettings(); break;
    case 'ai-ledger': aiLedger(); break;
    case 'ai-export':
      if (!aiDetail) break;
      const refs=aiDetail.sources.map((s,i)=>`[${i+1}] ${s.date} ${s.title} ${s.url}`);
      download('知基-'+aiNames[aiDetail.kind]+'-'+aiDetail.day+'.txt',
        [aiDetail.stamp,aiModel(aiDetail.model),aiDetail.question,aiDetail.body,'',...refs,'','AI 生成，仅供学习。'].join('\n'));
      break;
  }
}
document.addEventListener('input', e=>{
  if (e.target.id==='ai-question') {
    aiDraft=e.target.value;
    $('#question-count').textContent=aiDraft.length+' / 500';
  }
});
document.addEventListener('change', e=>{
  if (e.target.id==='ai-fund') {aiFund=e.target.value;render();}
});
