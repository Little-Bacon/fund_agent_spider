'use strict';

const $ = selector => document.querySelector(selector);
const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
}[c]));
const paths = {
  home:'M3 3h7v8H3z M14 3h7v5h-7z M3 15h7v6H3z M14 12h7v9h-7z',
  holdings:'M18 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0 0 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5 M21 12h-5a2 2 0 0 0 0 4h5',
  news:'M4 21h15a2 2 0 0 0 2-2V4H6v15a2 2 0 0 1-4 0V8h4 M10 8h7 M10 12h7 M10 16h4',
  learn:'M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14',
  reports:'M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z M14 3v6h6 M8 13h8 M8 17h5',
  settings:'M9 4 10 2h4l1 2 2 1 2-.2 2 3.5-1.3 1.8v3.8l1.3 1.8-2 3.5-2-.2-2 1-1 2h-4l-1-2-2-1-2 .2-2-3.5L4.3 14v-4L3 8.3l2-3.5L7 5z M15.3 12a3.3 3.3 0 1 1-6.6 0 3.3 3.3 0 0 1 6.6 0',
  calendar:'M4 5h16v16H4z M8 3v4 M16 3v4 M4 10h16 M8 14h1 M13 14h1 M8 17h1',
  clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 7v5l3 2',
  refresh:'M20 10A8.2 8.2 0 0 0 5 7l-2 3m0-6v6h6 M4 14a8.2 8.2 0 0 0 15 3l2-3m0 6v-6h-6',
  plus:'M12 5v14 M5 12h14', down:'M6 9l6 6 6-6', right:'M9 6l6 6-6 6',
  arrow:'M4 12h16m-6-6 6 6-6 6', external:'M8 16 19 5m-9 0h9v9',
  close:'M6 6l12 12 M6 18 18 6', search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6',
  uptrend:'M3 17l6-6 4 4 8-9 M14 6h7v7', downtrend:'M3 7l6 6 4-4 8 9 M14 18h7v-7',
  spark:'M10 3C9 9 8 10 2 11c6 1 7 3 8 9 1-6 3-8 9-9-6-1-8-2-9-8Z M19 2v5m-2.5-2.5h5 M19 16v5m-2.5-2.5h5',
  edit:'M4 16 17 3l4 4-13 13-5 1z M14 6l4 4 M13 21h8',
  download:'M12 3v12m-5-5 5 5 5-5 M4 16v4h16v-4',
  info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 11v5 M12 7.5v.5',
  sort:'M8 5v14l-3-3m11 3V5l3 3', menu:'M5 12h.1M12 12h.1M19 12h.1'
};
function icon(id, size=18) {
  return `<svg class="i i-${id}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${id==='menu' ? 3.5 : 1.8}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[id]}"/></svg>`;
}
const pages = {home:'今日看板', research:'AI 投研', holdings:'我的持仓', news:'财经资讯', learn:'投研学堂'};
const riskNames = {careful:'谨慎', balanced:'均衡', active:'积极'};
const num = (n, digits=2) => n == null ? '—' : n.toLocaleString('zh-CN', {
  minimumFractionDigits:digits, maximumFractionDigits:digits
});
const signed = n => n == null ? '—' : (n > 0 ? '+' : '') + num(n);
const percent = n => n == null ? '—' : signed(n) + '%';
const color = n => n > 0 ? 'pos' : n < 0 ? 'neg' : '';
const pct = n => `<span class="${color(n)}">${percent(n)}</span>`;
const shortDate = d => d ? d.slice(5).replace('-', '/') : '—';
const dateLabel = d => `${Number(d.slice(5,7))}月${Number(d.slice(8))}日`;
const weekday = d => '周' + '日一二三四五六'[new Date(d+'T12:00:00+08:00').getUTCDay()];
const external = (url, label) => /^https:\/\//.test(url)
  ? `<a class="link" href="${escape(url)}" target="_blank" rel="noopener noreferrer">${label} ${icon('external',15)}</a>` : '';
const pill = a => `<span class="tag ${a.tone}">${escape(a.action)}</span>`;
const fundBy = code => state.funds.find(f => f.code === code);
const current = () => fundBy(selected) || state.funds[0];
let state, selected, page, timer, networkTimer, chartObserver;
let period = 60, query = '', order = '', desc = true, topic = '', maVisible = true;
const modal = $('#modal');

async function request(path, data) {
  const options = data ? {method:'POST', body:JSON.stringify(data),
    headers:{'Content-Type':'application/json', 'X-FundDesk':'1'}} : {};
  const response = await fetch('/api/' + path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || '请求失败，请重试');
  return result;
}
function notify(text) {
  $('#toast').hidden = false;
  $('#toast').textContent = text;
  clearTimeout(timer);
  timer = setTimeout(() => $('#toast').hidden = true, 3200);
}
function syncLabel(sync) {
  const btn = $('#sync');
  btn.disabled = sync.busy || sync.offline;
  btn.classList.toggle('busy', sync.busy);
  btn.innerHTML = icon('refresh',16) + '<span>' + (sync.offline ? '离线模式' :
    sync.busy ? '更新中 ' + sync.done + '/' + sync.total :
    state.updated ? `更新于 ${state.updated.startsWith(state.clock.today) ? state.updated.slice(-5) : shortDate(state.updated.slice(0,10))}` :
    '刷新数据') + '</span>';
}
async function load() {
  const data = await request('state');
  if (state && state.clock.today!==data.clock.today) {
    aiMode=data.ai.daily_kind;
    aiRunId=null;
  }
  state = data;
  selected = current()?.code;
  render();
  syncLabel(data.sync);
  poll(data.sync.busy || !!data.sync.generating);
}
function poll(busy) {
  clearTimeout(networkTimer);
  networkTimer = setTimeout(async () => {
    try {
      if (document.hidden) return poll(false);
      const sync = await request('status');
      const clockChanged = ['today','expected','status','target'].some(key => sync.clock[key] !== state.clock[key]);
      const reviewDue = ['14:10','14:20','14:30'].some(t => sync.clock.time>=t && state.clock.time<t);
      const hasEstimates = state.funds.some(f => f.estimate);
      if (state.sync.version !== sync.version || clockChanged || reviewDue ||
          (hasEstimates && state.clock.time !== sync.clock.time)) {
        if (state.sync.busy && !sync.busy) notify('刷新结束，请核对净值日期');
        await load();
      } else {
        state.clock=sync.clock;
        state.sync=sync;
        syncLabel(sync);
        poll(sync.busy || !!sync.generating);
      }
    } catch { poll(false); }
  }, busy ? 1500 : 30000);
}

// Self-contained, responsive SVG chart. Each point is a published unit NAV.
function line(points) {
  return points.map(([x,y],i) => (i?'L':'M') + x.toFixed(1) + ' ' + y.toFixed(1)).join('');
}
function mini(history) {
  const values = history.slice(-21).map(h => h.nav);
  if (values.length < 2) return '—';
  const low = Math.min(...values), span = Math.max(...values) - low || 1;
  const points = values.map((v,i) => [i/(values.length-1)*90, 28-(v-low)/span*24]);
  return `<svg class="mini ${color(values.at(-1)-values[0])}" viewBox="0 0 90 32" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round"><path d="${line(points)}"/></svg>`;
}
function drawChart() {
  const box = $('#chart');
  if (!box || !current()) return;
  const history = current().history, slice = history.slice(-period-1);
  if (slice.length < 2) {
    box.innerHTML = '<div class="empty">暂无连续净值，请稍后刷新或检查基金代码</div>';
    return;
  }
  const w=box.clientWidth, h=box.clientHeight, pad=56, edge=w-10, bottom=h-29;
  const nav = slice.map(point => point.nav);
  const averages = slice.map((_,i) => {
    const end = history.length-slice.length+i+1;
    return end >= 20 ? history.slice(end-20,end).reduce((a,r) => a+r.nav,0)/20 : null;
  });
  const all = maVisible ? [...nav,...averages.filter(a => a != null)] : nav;
  const min=Math.min(...all), max=Math.max(...all), margin=(max-min)*.08 || .001;
  const low = min-margin, high=max+margin;
  const x = i => pad + i / (nav.length-1) * (edge-pad);
  const y = n => 10 + (high-n)/(high-low)*(bottom-10);
  const points = nav.map((v,i) => [x(i), y(v)]);
  const averageLine = averages.flatMap((a,i) => a == null ? [] : [[x(i), y(a)]]);
  const grid = Array.from({length:5},(_,i) => {
    const v=low+(high-low)*i/4;
    return `<text x="0" y="${y(v)+4}">${v.toFixed(high-low < .1 ? 4 : 3)}</text><path d="M${pad} ${y(v)}H${edge}" stroke="#e6ebed" stroke-dasharray="4 4"/>`;
  });
  const labels = Math.min(nav.length, w<450 ? 4 : 6);
  for(let k=0; k<labels; k++) {
    const i = Math.round(k*(nav.length-1)/(labels-1));
    grid.push(`<text x="${x(i)}" y="${h-5}" text-anchor="${!k ? 'start' : k===labels-1 ? 'end' : 'middle'}">${shortDate(slice[i].date)}</text>`);
  }
  box.innerHTML = `<svg width="100%" height="100%" role="img" aria-label="单位净值走势，${slice[0].date} 至 ${slice.at(-1).date}">
    <defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#10aa90" stop-opacity=".22"/><stop offset="100%" stop-color="#10aa90" stop-opacity=".015"/>
    </linearGradient></defs>
    <g fill="#84919b" font-size="12">${grid.join('')}</g>
    <path d="${line(points)} L${edge} ${bottom} H${pad}Z" fill="url(#fill)"/>
    <path d="${line(points)}" fill="none" stroke="#079782" stroke-width="2.35" stroke-linecap="round" stroke-linejoin="round"/>
    ${maVisible ? `<path d="${line(averageLine)}" fill="none" stroke="#e8a254" stroke-width="1.65" stroke-dasharray="5 4"/>` : ''}
    <g id="marker" transform="translate(${edge} 0)"><path stroke-dasharray="4 3" stroke="#59af9c" id="crosshair"/>
      <circle r="8" fill="#10997a" opacity=".12" cy="${y(nav.at(-1))}"/>
      <circle r="4.5" stroke="white" stroke-width="2" fill="#079782" cy="${y(nav.at(-1))}"/></g>
  </svg><div id="tooltip" hidden></div>`;
  const mark = index => {
    const i = index ?? nav.length - 1, tip = $('#tooltip');
    $('#marker').setAttribute('transform', `translate(${x(i)} 0)`);
    $('#marker').querySelectorAll('circle').forEach(c => c.setAttribute('cy', y(nav[i])));
    $('#crosshair').setAttribute('d', index == null ? '' : `M0 8V${bottom}`);
    tip.hidden = index == null;
    if (!tip.hidden) {
      tip.innerHTML = `${slice[i].date}<b>单位净值　${num(nav[i],4)}</b>日涨跌　${pct(slice[i].change)}` +
        (maVisible && averages[i] != null ? `<br>MA20　${num(averages[i],4)}` : '');
      tip.style.left = Math.max(0, x(i) + (x(i)>w-165 ? -157 : 15)) + 'px';
    }
  };
  box.onpointermove = e => {
    const k = (e.clientX - box.getBoundingClientRect().left-pad)/(edge-pad);
    mark(Math.min(nav.length-1, Math.max(0,Math.round(k*(nav.length-1)))));
  };
  box.onpointerleave = () => mark(null);
}

function chartCard(f) {
  const {latest:l, analysis:a} = f;
  const options = state.funds.map(item => `<option value="${item.code}" ${item===f?'selected':''}>${escape(item.name)}　${item.code}</option>`).join('');
  return `<section class="card chart-card">
    <div class="flex between">
      <label class="fund-select">
        <b>${escape(f.name)}</b><span>${f.code}</span>${icon('down')}
        <select aria-label="切换基金" id="select-fund">${options}</select>
      </label>
      <button class="link small" data-act="position" data-code="${f.code}">${icon('edit',16)}${f.position?'编辑':'录入'}持仓</button>
    </div>
    <div class="trend-head">
      <div class="nav-fig"><strong>${num(l.nav,4)}</strong>
        <b class="${color(l.change)}">${percent(l.change)}</b>
        <small>${l.date ? shortDate(l.date)+' 单位净值' : '暂无净值'}</small>
      </div>
      <div class="seg" role="group" aria-label="走势图区间">
        ${[[20,'近1月'],[60,'近3月'],[120,'近6月'],[250,'近1年']].map(([n,label]) =>
          `<button data-act="range" data-n="${n}" aria-pressed="${period===n}">${label}</button>`).join('')}
      </div>
    </div>
    <div class="legend"><span><i></i>单位净值</span>
      <button data-act="ma" aria-pressed="${maVisible}" title="切换单位净值的20日移动平均线"><i></i>MA20</button>
      ${f.stale || f.error ? `<small class="warn">${escape(f.error || '净值已滞后')}</small>` : ''}
      ${f.estimate ? `<small>估值 ${num(f.estimate.nav,4)}（${f.estimate.time.slice(-5)}）</small>` : ''}
    </div>
    <div id="chart"></div>
    <div class="returns">
      ${[['近5日','r5'],['近20日','r20'],['近60日','r60'],['当前回撤','drawdown']].map(([k,v]) =>
        `<div><small>${k}</small><b>${pct(a.metrics[v])}</b></div>`).join('')}
    </div>
  </section>`;
}

// Layered alpine illustration for the daily review.
const landscape = `<svg class="landscape" viewBox="0 0 270 157" fill="none" aria-hidden="true">
  <defs>
    <linearGradient id="sky" x2="0" y2="1"><stop stop-color="#ffbd72"/><stop offset="1" stop-color="#ffdfaa"/></linearGradient>
    <linearGradient id="slope" x1="0" x2=".35" y2="1"><stop stop-color="#50ab92"/><stop offset="1" stop-color="#b1dac7"/></linearGradient>
    <linearGradient id="mist" x1=".15" y1=".5" x2="1" y2=".6"><stop stop-color="white" stop-opacity="0"/><stop offset=".65" stop-color="white"/></linearGradient>
    <mask id="fade"><rect width="270" height="157" fill="url(#mist)"/></mask>
  </defs>
  <g mask="url(#fade)">
    <circle fill="url(#sky)" cx="198" cy="53" r="21"/>
    <path fill="#c5e7da" d="M0 91 64 79 88 82 125 64 134 66 163 51 191 70 206 66 223 72 257 37 270 40V118H0Z"/>
    <path fill="#a3d7c3" d="M0 94 39 92 70 84 116 76 134 69 145 71 166 82 189 75 208 78 251 48 270 54V119H0Z"/>
    <path fill="url(#slope)" d="M0 104Q72 98 96 86L126 81 157 90 192 82 212 72 227 74 258 58 270 53V137Q211 107 0 104Z"/>
    <path fill="#389a83" opacity=".75" d="M50 96 90 92 146 101 174 96 193 89 205 87 219 79 232 81 259 69 270 69V123L190 113Z"/>
    <path fill="#187969" opacity=".66" d="M169 109 219 93 231 95 253 84 270 78V139Z"/>
    <path stroke="#43766b" stroke-width="1.35" stroke-linecap="round" d="M133 32q5-1 8 3 1-5 8-7m-29 14q4-1 6 2 1-3 5-4m30-21q3 0 5 2 1-2 4-3"/>
  </g>
</svg>`;

function decisionDate() {
  const c = state.clock;
  return `${c.target===c.today ? '今日' : dateLabel(c.target)+' '+weekday(c.target)} · ${c.target===c.today && c.time>='14:30' ? '15:00 前复核' : '14:30 复核'}`;
}
function decision(f) {
  const {analysis:a} = f;
  const status = {观察:'保持观察',持有:'继续持有'}[a.action] || a.action;
  const blocked = a.tone==='wait' && a.action!=='核对费率';
  return `<section class="card decision">
    ${landscape}
    <div class="decision-header">${icon('spark',20)} <h2>今日研判</h2>
      <button data-act="settings" title="设置风险偏好">${riskNames[state.risk]}型 ${icon('down',13)}</button>
    </div>
    <div class="verdict ${a.tone}">${status}</div>
    <p>${escape(a.summary)}</p>
    <div class="guides">
      <div><span class="symbol">${icon('uptrend',17)}</span><div><b>买入观察</b><p>${blocked?'待净值和持仓数据完整后重新评估。':escape(a.entry)}</p></div></div>
      <div><span class="symbol amber">${icon('downtrend',17)}</span><div><b>退出观察</b><p>${blocked?'暂无有效信号，检查数据日期与交易限制。':a.action==='核对费率' ? escape(a.caution) : escape(a.exit)}</p></div></div>
    </div>
    <div class="next">${icon('clock',15)}${decisionDate()}</div>
    <button class="detail-btn" data-act="details" data-code="${f.code}">查看完整分析 ${icon('arrow',16)}</button>
  </section>`;
}

function tableRows() {
  const list = state.funds.filter(f => (f.code + f.name).toLowerCase().includes(query.trim().toLowerCase()));
  const value = f => order==='r20' ? f.analysis.metrics.r20 : f.latest[order];
  if (order) list.sort((a,b) => value(a)==null ? (value(b)==null ? 0:1) : value(b)==null ? -1 : (value(a)-value(b))*(desc?-1:1));
  return list.map(f => `<tr class="${f===current()?'selected':''}" data-act="choose" data-code="${f.code}">
    <td><button class="fund-cell" title="${escape(f.name)}"><b>${escape(f.name)}</b>
      <small>${f.code}${f.position?'<em>持有</em>':''} ${f.stale || f.error ? '<em class="warn">待更新</em>':''}</small></button></td>
    <td class="hide-small">${mini(f.history)}</td>
    <td class="hide-mobile" title="${escape(f.latest.date)}">${num(f.latest.nav,4)}</td>
    <td>${pct(f.latest.change)}</td><td class="hide-mobile">${pct(f.analysis.metrics.r20)}</td>
    <td><button data-act="details" title="研判详情" data-code="${f.code}">${pill(f.analysis)}</button></td>
    <td><button class="icon-btn" aria-label="管理 ${f.code}" data-act="manage" data-code="${f.code}">${icon('menu')}</button></td>
  </tr>`).join('') || '<tr><td colspan="7" class="empty">未找到匹配的基金</td></tr>';
}
function watchlist() {
  const sort = (title,key) => `<button class="sort ${key===order?'active':''}" data-act="sort" data-key="${key}">${title}${key===order ? (desc?' ↓':' ↑') : icon('sort',13)}</button>`;
  return `<section class="card list-card">
    <div class="section-title"><h2>自选基金 <span class="count">${state.funds.length}</span></h2>
      <label class="search">${icon('search',16)}<input type="search" id="search" placeholder="搜索名称或代码" value="${escape(query)}" aria-label="搜索基金"></label>
    </div>
    <table class="watch"><thead><tr>
      <th>基金名称</th><th class="hide-small">近20日走势</th>
      <th class="hide-mobile">${sort('单位净值','nav')}</th><th>${sort('日涨跌','change')}</th>
      <th class="hide-mobile">${sort('近20日','r20')}</th><th>研判</th><th></th>
    </tr></thead><tbody>${tableRows()}</tbody></table>
  </section>`;
}
function articleCard(i, expanded=false) {
  const item = state.articles[i];
  return `<article>
    <div class="source"><span>${escape(item.topic)}</span>${escape(item.source)}<time>${item.cached?'缓存 · ':''}${item.date===state.clock.today?'今天':item.date}</time></div>
    ${expanded ? `<h3 class="headline">${escape(item.title)}</h3>` :
      `<button class="headline" data-act="article" data-title="${escape(item.title)}">${escape(item.title)}</button>`}
    ${expanded ? `${item.excerpt ? `<blockquote>原文摘录　${escape(item.excerpt)}</blockquote>` : ''}<p>${escape(item.explanation)}</p><div class="flex between">${external(item.url,'查看原文')}
      ${item.source==='手动添加' ? `<button class="danger" data-act="delete-news" data-title="${escape(item.title)}">删除</button>` : ''}</div>` : ''}
  </article>`;
}
const articleIndex = item => state.articles.findIndex(a => a.title === item.title);
function related(f) {
  const has = f.related.length;
  const items = has ? f.related : state.articles.slice(0,3);
  return `<aside>
    <section class="card news-card">
      <div class="section-title"><h2>${has?'关联资讯':'财经资讯'}</h2><a href="#news" class="link small">查看全部 ${icon('right',14)}</a></div>
      ${state.news_error || !state.recent ? '<div class="hint">暂无更新，以下为历史报道</div>' : ''}
      ${items.map(i => articleCard(articleIndex(i))).join('') || '<p class="empty">暂无资讯</p>'}
    </section>
    <section class="card lesson"><div class="flex">${icon('learn',20)} <h2>每日一课</h2></div>
      <h3>${dailyLesson()[0]}</h3><p>${dailyLesson()[1]}</p><a href="#learn" class="link">进入投研学堂 ${icon('arrow',16)}</a>
    </section>
  </aside>`;
}
function home() {
  const f = current();
  if (!f) return '<section class="card empty">还没有自选基金，点击「添加基金」开始跟踪。</section>';
  return `${aiTeaser()}<div class="dashboard">${chartCard(f)}${decision(f)}${watchlist()}${related(f)}</div>`;
}

function holdings() {
  const p = state.portfolio, held = state.funds.filter(f => f.position);
  const rate = p.cost ? p.profit/p.cost*100 : null;
  return `<section class="card portfolio">
    <div class="stats">
      <div><small>${p.missing ? '已知市值' : '持仓市值'}（元）</small><strong>${p.cost?num(p.total):'—'}</strong></div>
      <div><small>持仓成本（元）</small><strong>${p.cost?num(p.cost):'—'}</strong></div>
      <div><small>浮动盈亏（元）</small><strong class="${color(p.profit)}">${p.cost?signed(p.profit):'—'}</strong></div>
      <div><small>持有收益率</small><strong>${pct(rate)}</strong></div>
    </div>
    ${p.missing || p.delayed ? `<p class="warn">${p.missing} 只缺少有效净值，未计入汇总。${p.delayed} 只净值滞后，暂不显示仓位占比。</p>` : ''}
    <small>按各基金已公布的单位净值估算，仅统计已录入持仓。未单独计入现金分红和卖出费用。</small>
  </section>
  <section class="card list-card">
    <div class="section-title"><h2>持仓明细 <span class="count">${p.count}</span></h2><button class="link" data-act="export">导出 CSV ${icon('download',16)}</button></div>
    ${!held.length ? `<div class="empty"><h3>还没有录入持仓</h3><p>从支付宝的基金持有明细中，找到持有份额和每份成本即可录入。</p>
      <button class="primary" data-act="position">${icon('plus')}录入持仓</button></div>` :
    `<div class="scroll"><table class="positions"><thead><tr><th>基金名称</th><th>持有份额</th><th>每份成本</th><th>单位净值</th><th>市值 / 占比</th><th>盈亏 / 收益率</th><th>研判</th><th>操作</th></tr></thead>
    <tbody>${held.map(f => `<tr>
      <td><button class="fund-cell" data-act="choose" data-code="${f.code}"><b>${escape(f.name)}</b><small>${f.code}</small></button></td>
      <td>${num(f.position.shares, 2)}</td><td>${num(f.position.cost,4)}</td><td>${num(f.latest.nav,4)}<small>${f.latest.date || '暂无净值'}</small></td>
      <td>${num(f.value)}<small>${f.weight==null?'—':num(f.weight,1)+'%'}</small></td>
      <td class="${color(f.profit)}">${signed(f.profit)}<small>${pct(f.profit==null ? null : f.profit/(f.position.shares*f.position.cost)*100)}</small></td>
      <td><button data-act="details" data-code="${f.code}">${pill(f.analysis)}</button></td>
      <td><button class="link" data-act="position" data-code="${f.code}">编辑</button></td>
    </tr>`).join('')}</tbody></table></div>`}
  </section>
  ${p.count ? '' : `<section class="card"><div class="section-title"><h2>从自选中录入</h2></div><div class="fund-picks">${state.funds.map(f=>`<button data-act="position" data-code="${f.code}">${escape(f.name)} ${icon('plus',15)}</button>`).join('')}</div></section>`}`;
}
function newsPage() {
  const topics = ['',...new Set(state.articles.map(i => i.topic))];
  return `<section class="card feed">
    <div class="filters">${topics.map(t => `<button class="${topic===t?'on':''}" data-act="topic" data-topic="${escape(t)}">${escape(t||'全部')}</button>`).join('')}</div>
    <div class="hint">${icon('info',16)}${state.news_error ? '新闻源暂未更新，以下为历史缓存。' : missingNews()}按标题归类，每条附学习提示。仅最近 7 天的报道会关联至研判。</div>
    <div class="feed-grid">${state.articles.map((i,k) => !topic || topic===i.topic ? articleCard(k,true) : '').join('') || '<p class="empty">暂无报道</p>'}</div>
  </section>`;
}

const lessons = [
  ['为什么要在下午三点前决定？','多数普通场外基金使用未知价原则。开放日 15:00 前受理的申请通常按当天收市后计算的净值结算，之后通常顺延至下一开放日。海外节假日、限购和暂停申赎都可能改变安排。','在支付宝交易页查看预计确认时间，再对照基金公告。'],
  ['估值和净值有什么不同？','单位净值由基金管理人按实际资产计算。盘中估值依赖可见持仓和价格，可能遗漏调仓、汇率等影响。这里仅使用已公布的净值计算趋势。','记录一笔盘中估值，等当晚公布净值后算出两者相差多少。'],
  ['回撤和我的亏损是一回事吗？','净值从 1.25 元跌到 1 元，回撤为 20%。如果你的每份成本是 0.9 元，账面仍有约 11.11% 的收益。回撤衡量从高点跌了多少，浮盈亏对照自己的成本。','在今日看板中找一只近 20 日上涨但仍有回撤的基金。'],
  ['为什么基金分红后净值会下跌？','分红将基金资产的一部分转给持有人。只看单位净值，可能把分红误认为投资损失。复权收益尝试还原这部分价值。','对照分红公告和净值曲线，检查到账现金或增加的份额。'],
  ['平均线能预测拐点吗？','20 日均线是最近 20 个净值日的平均值。它会平滑一部分短期波动，同时滞后于最新变化。震荡时，净值可能反复穿过均线。','关闭再打开图表中的 MA20，看看均线比价格晚了多久转向。'],
  ['为什么买了很多只基金还会一起跌？','不同基金可能持有相同股票，或集中在上下游相关的行业。只数不能直接代表分散程度。组合占比只显示已录入的市值结构。','下载两只基金最近一期季报，对比前十大重仓股和行业分布。'],
  ['政策消息怎样传导到企业利润？','政策公布、预算到位、招标中标、企业交付和确认收入是不同的环节。即使销量增加，降价与成本变化也会影响利润。','选一条政策原文，写下受益条件、预计时间和一个可能推翻判断的证据。'],
  ['短期赎回，先算哪笔费用？','不同基金和份额类别的赎回费可能随持有期限变化。多次申购的份额确认日也可能不同，不能只凭首次买入日判断全部费率。','在平台赎回预览中检查预计费用，再对照招募说明书和各笔确认日期。'],
  ['历史胜率为什么不能当成预测概率？','少数历史样本可能来自同一轮市场环境。即使多数交易赚钱，一笔较大的亏损也可能抵消之前的收益。回看样本未计费用和申购限制。','对比信号次数、平均收益和当前回撤，观察风险档位变化对样本的影响。']
];
const dailyLesson = () => lessons[Math.floor(Date.parse(state.clock.today)/86400000)%lessons.length];
function learn() {
  return `<section class="card reading">
    <div class="section-title"><h2>每日一课</h2><span class="tag buy">随手练习</span></div>
    <h3>${dailyLesson()[0]}</h3><p>${dailyLesson()[1]}</p><div class="hint">${dailyLesson()[2]}</div>
  </section>
  <div class="reading-grid">${lessons.map(([title, body, quiz], i) => `<details class="card"><summary><span>0${i+1}</span>${title}${icon('down')}</summary><p>${body}</p><div class="hint">${quiz}</div></details>`).join('')}</div>
  <section class="card reading"><h2>策略与数据口径</h2>
    <p>先看至少 21 条连续净值，再比较 5 日和 20 日趋势。按已公布的日涨幅复利计算收益与均线，缺失涨幅时用相邻净值近似。主图显示原始单位净值与其 20 日简单均线，分红前后可能和研判采用的复权均线不同。</p>
    <p>当前回撤以近 60 个净值日内的最高点为基准，样本不足时使用已有数据。年化波动按最近 20 个日涨幅的样本标准差乘以 √250 计算。时间范围按钮按 20、60、120 和 250 个净值日近似。</p>
    <p>每次研判都检查趋势、回撤、已录入的集中度及持有时间。新闻按基金名称与报道标题匹配主题，并补充宏观背景，不能确认实际持股。三档阈值仅为学习示例。点击右上角设置查看具体规则。</p>
    <div class="references">
      ${external('https://investor.amac.org.cn/investread/tzbdjczs/202304/P020230410430547949360.pdf','基金业协会投教材料')}
      ${external('https://www.csrc.gov.cn/csrc/c106256/c1653978/content.shtml','证监会基金运作办法')}
      ${external('https://www.csrc.gov.cn/shenzhen/c105614/c7602071/content.shtml','赎回费与持有时间')}
      ${external('https://www.sse.com.cn/disclosure/dealinstruc/closed/','上交所休市安排')}
    </div>
  </section>`;
}
function render() {
  const oldSearch = document.activeElement?.id==='search';
  const view = location.hash.slice(1);
  page = Object.hasOwn(pages,view) ? view : 'home';
  document.title = pages[page] + ' · 知基';
  $('#nav').innerHTML = Object.entries(pages).map(([id,title]) =>
    `<a href="#${id}" ${page===id?'aria-current="page"':''}>${icon(id==='research'?'spark':id,18)}${title}</a>`).join('');
  const c = state.clock;
  const action = {home:['add','添加基金'], holdings:['position','录入持仓'], news:['add-news','添加资讯']}[page];
  const today = new Date(c.today + 'T00:00Z');
  $('#app').innerHTML = `<div class="page-head">
    <div class="page-label"><h1>${pages[page]}</h1>
      <div class="today">${today.getUTCFullYear()}年${dateLabel(c.today)} 星期${weekday(c.today)[1]}
        <button class="market ${c.status==='交易中'?'open':''}" data-act="time"><i></i>${c.status}</button>
      </div>
    </div>
    <div class="page-actions">
    ${page==='home' ? `<button class="secondary" data-act="plan">${icon('calendar',17)}每日计划</button>` : ''}
    ${page==='research' ? `<button class="secondary" data-act="ai-settings">${icon('settings',16)}预算与自动化</button>` : ''}
    ${action ? `<button class="primary" data-act="${action[0]}">${icon('plus',18)}${action[1]}</button>` : ''}
    </div>
  </div>
  ${state.failed ? `<div class="hint warn">上次同步有 ${state.failed} 项未成功，已保留已有数据。请核对净值及新闻日期。 <button class="link" data-act="refresh">重试</button></div>` : ''}
  ${!c.verified?'<div class="hint">当年完整休市表尚未配置，暂按工作日推算。请核对平台开放日。</div>':''}
  ${({home,research,holdings,news:newsPage,learn})[page]()}`;
  if (page==='research') openSelectedRun();
  chartObserver?.disconnect();
  if ($('#chart')) {
    chartObserver = new ResizeObserver(drawChart);
    chartObserver.observe($('#chart'));
    drawChart();
  }
  if (oldSearch && $('#search')) $('#search').focus();
}

function show(title, html, wide=false) {
  modal.classList.toggle('wide', wide);
  modal.innerHTML = `<div class="modal-title"><h2 id="modal-title">${escape(title)}</h2>
    <button aria-label="关闭" class="icon-btn" data-act="close">${icon('close',21)}</button></div>
    <div class="modal-body">${html}</div>`;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  modal.querySelector('[autofocus]')?.focus();
}
function form(type, fields, label, extra='') {
  return `<form id="editor" data-type="${type}">${fields}<div class="form-error" role="alert"></div>
    <div class="actions">${extra}<button type="button" class="secondary" data-act="close">取消</button>
    <button type="submit" class="primary">${label}</button></div></form>`;
}
function fundForm(kind, f) {
  const holding = kind==='position', pos = f?.position;
  const codeInput = `<label>基金代码<input required ${f?'':'autofocus'} type="text" name="code" inputmode="numeric" pattern="[0-9]{6}" maxlength="6"
    value="${f?.code||''}" ${f?'readonly':'list="known"'} placeholder="6 位数字，例如 021894"></label>
    <datalist id="known">${state.funds.map(i=>`<option value="${i.code}">${escape(i.name)}</option>`).join('')}</datalist>`;
  const mode = holding ? `<div class="field-row">
      <label>持有份额（份）<input required type="number" inputmode="decimal" min="0.000001" step="any" name="shares" value="${pos?.shares || ''}" placeholder="如 1000.00" ${f?'autofocus':''}></label>
      <label>每份成本（元）<input required type="number" inputmode="decimal" min="0.000001" step="any" name="cost" value="${pos?.cost || ''}" placeholder="如 1.2530"></label>
    </div>
    <label>最近买入确认日（选填）<input type="date" name="bought" min="1990-01-01" max="${state.clock.today}" value="${pos?.bought || ''}"></label>
    <small>按支付宝持仓明细填写，保存会替换该基金的持仓。分批买入请另外核对各笔赎回费。</small>` :
    '<small>先加入自选即可查看走势和研判。每万份收益计价的货币基金暂不支持。</small>';
  show(pos ? '编辑持仓' : f ? '录入持仓' : '添加基金', (f ? `<h3>${escape(f.name)}</h3>` :
    `<div class="seg form-tabs"><button data-act="add" aria-pressed="${!holding}">加入自选</button><button data-act="position" aria-pressed="${holding}">录入持仓</button></div>`) +
    form(kind,codeInput + mode,holding?'保存持仓':'添加自选',pos?`<button type="button" class="danger" data-act="clear" data-code="${f.code}">清除持仓</button>`:''));
}
function settings() {
  const options = Object.entries(riskNames).map(([k,name]) => `<option value="${k}" ${state.risk===k?'selected':''}>${name}型</option>`).join('');
  show('偏好设置', form('preferences', `
    <label>风险偏好<select name="risk">${options}</select></label>
    <div class="hint">以下百分比依次为近 5 日涨幅上限、回撤提醒线、单只仓位提醒线。阈值仅供学习。<br>
      谨慎型　3%　/　5%　/　20%<br>均衡型　5%　/　8%　/　30%<br>积极型　8%　/　12%　/　40%</div>
    <label class="checkbox"><input type="checkbox" name="auto" ${state.auto?'checked':''}>自动刷新与归档日报</label>
    <small>北京时间每天 14:10 更新行情和新闻，14:30 归档。交易日 21:30 后台更新净值。${state.ai.enabled ? '关闭自动刷新会同时暂停 GPT 定时任务。' : ''}仅在服务运行时生效。</small>
    <small>持仓和偏好保存在本机，不会自动下单。${state.ai.enabled?'已启用 GPT 服务，可在 AI 投研中设置预算与自动化。':'当前仅本地计算。'}</small>`, '保存设置'));
}
function timeNote() {
  const c = state.clock;
  return `<div class="hint">${icon('clock',16)} ${decisionDate()}（北京时间）<br>
    普通场外基金通常在开放日 15:00 截止，之后的申请一般顺延至下一开放日。跨境、限购和暂停申赎等情形请以平台及基金公告为准。</div>`;
}
function replay(title, v) {
  return `<h3>${title}</h3>
    <div class="stats"><div><small>历史样本</small><b>${v.samples} 次</b></div>
      <div><small>正收益占比</small><b>${v.win_rate==null?'—':num(v.win_rate)+'%'}</b></div>
      <div><small>平均收益</small><b>${pct(v.mean_return)}</b></div></div>
    <p>${escape(v.description)}</p>`;
}
function details(f) {
  const a=f.analysis, m=a.metrics, v=a.validation;
  show('研判详情', `<div class="flex between"><h3>${escape(f.name)} · ${f.code}</h3>${pill(a)}</div>
    <p>净值日期 ${f.latest.date || '暂无'}　${riskNames[state.risk]}型　${external(f.source,'天天基金')}</p>
    <p><b>${escape(a.summary)}</b></p>${timeNote()}
    <button class="detail-btn" data-act="ai-fund" data-code="${f.code}">${icon('spark',17)}向 GPT 追问这只基金</button>
    <h3>判断依据</h3><ul>${a.reasons.slice(0,-1).map(r=>`<li>${escape(r)}</li>`).join('')}</ul>
    <p>近 20 日年化波动率　${m.volatility==null?'—':num(m.volatility)+'%'}</p>
    <div class="hint">买入观察　${escape(a.entry)}<br>退出观察　${escape(a.exit)}</div>
    <p class="warn">${escape(a.caution)}</p>
    <h3>关联资讯与解读</h3>
    ${f.related.map(i=>`<article><b>${escape(i.title)}</b><p>${escape(i.explanation)}</p>
      <small>${escape(i.source)} · ${i.date}　${external(i.url,'原文')}</small></article>`).join('') || '<p>近 7 天暂无匹配报道。</p>'}
    <small>依据基金名称和报道标题匹配行业及宏观背景，未核实实际持股。新闻不直接触发买卖。若标题明确提及基金及申赎限制，会先提示核对公告。</small>
    ${replay('买点出现后，买入会怎样？',v)}
    ${replay('退出信号出现后，继续持有会怎样？',a.exit_validation)}
    <small>历史样本有限，结果不能预测未来收益。</small>
    <div class="actions"><button class="secondary" data-act="choose" data-code="${f.code}">查看走势</button>
      <button class="primary" data-act="position" data-code="${f.code}">${f.position?'编辑':'录入'}持仓</button></div>`,true);
}
function download(name, body, type='text/plain') {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob(['\ufeff',body], {type:type+';charset=utf-8'}));
  a.download = name;
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
function exportCSV() {
  const csv = [['代码','基金名称','份额','每份成本','确认日','净值日期','净值','持仓市值','浮动盈亏','占比(%)']];
  for(const f of state.funds.filter(f=>f.position)) {
    const p = f.position;
    csv.push([f.code,f.name,p.shares,p.cost,p.bought,f.latest.date,f.latest.nav,f.value?.toFixed(2),f.profit?.toFixed(2),f.weight?.toFixed(2)]);
  }
  const cell = v => '"' + (typeof v==='string' && /^[\s]*[=+@-][^0-9]/.test(v) ? "'" : '') + String(v??'').replaceAll('"','""') + '"';
  download('知基持仓-'+state.clock.today+'.csv',csv.map(row=>row.map(cell).join(',')).join('\r\n'),'text/csv');
}
function dailyPlan() {
  const p=state.plan, f=fundBy(p.code), a=f?.analysis;
  const others=state.funds.filter(g=>g!==f && (g.analysis.tone==='buy'||g.position && g.analysis.tone!=='neutral'));
  const reviewList=others.map(g=>`<button class="report-link" data-act="details" data-code="${g.code}">${escape(g.name)} ${pill(g.analysis)}</button>`).join('');
  show('每日计划',`
    <div class="stats">
      <div><small>待核实持仓</small><b>${p.waiting} 只</b></div>
      <div><small>退出提醒</small><b>${p.reduce} 只</b></div>
      <div><small>买入观察</small><b>${p.entries} 只</b></div>
    </div>
    ${timeNote()}
    ${aiTeaser()}<h3>${f?'优先复核':'保持观察'}</h3><p>${escape(p.reason)}</p>
    ${f?`<section class="focus">
      <div class="flex between"><b>${escape(f.name)} · ${f.code}</b>${pill(a)}</div>
      <p>${escape(a.summary)}</p>
      <small>${a.tone==='wait' ? escape(a.caution) : '近 20 日涨跌　'+pct(a.metrics.r20)+'　当前回撤　'+pct(a.metrics.drawdown)}</small>
      ${f.related.length ? `<p>关注「${escape(f.related[0].topic)}」 · ${escape(f.related[0].title)}</p>` : ''}
      <button class="link" data-act="details" data-code="${f.code}">查看研判依据 ${icon('arrow',16)}</button>
    </section>` : ''}
    ${!state.portfolio.count?'<p>尚未录入持仓，仅根据自选基金筛选。实际仓位和费用需要自行核对。</p>':''}
    ${reviewList?`<h3>其他提醒</h3>${reviewList}`:''}
    <div class="actions"><button class="secondary" data-act="reports">${icon('reports',16)}研判日报</button>
    <button data-act="close" class="primary">完成复核</button></div>`,true);
}
function reports() {
  show('研判日报',`<p>每天北京时间 14:30 自动归档，保留最近 90 份。下载内容可能包含个人持仓信息，请妥善保管。</p>
    <button data-act="report" class="primary">${icon('download')}导出当前研判</button>
    <h3>历史日报</h3>${state.reports.map(d=>`<button data-act="report" class="report-link" data-day="${d}">${d}　${weekday(d)}${icon('download')}</button>`).join('') || '<small>暂无归档，开启自动刷新后每天下午生成。</small>'}`);
}
function manage(f) {
  show(f.name, `<p>${f.code}　${external(f.source,'查看基金资料')}</p>
    ${f.error?`<p class="warn">${escape(f.error)}</p>`:''}
    <div class="manage"><button class="secondary" data-act="position" data-code="${f.code}">${f.position?'编辑':'录入'}持仓</button>
    <button class="secondary" data-act="details" data-code="${f.code}">查看完整分析</button>
    ${f.position?'':`<button class="danger" data-act="remove" data-code="${f.code}">移出自选</button>`}</div>`);
}

async function handleClick(b) {
  const {act,code,n,day,key} = b.dataset, f = fundBy(code);
  if (act.startsWith('ai-')) return aiClick(b);
  switch(act) {
    case 'refresh':
      syncLabel(await request('refresh',{}));
      poll(true);
      break;
    case 'range': period=Number(n); render(); break;
    case 'ma': maVisible=!maVisible; b.setAttribute('aria-pressed',maVisible); drawChart(); break;
    case 'choose':
      selected=code; modal.close();
      if(page!=='home') location.hash='home';
      else render();
      window.scrollTo({top:0,behavior:'smooth'}); break;
    case 'add': fundForm('watch'); break;
    case 'position': fundForm('position',f); break;
    case 'settings': settings(); break;
    case 'time': show('交易时间',timeNote() + '<p>交易日参考上交所休市安排。基金采用未知价原则，受理时无法锁定成交净值。</p>'); break;
    case 'details': details(f); break;
    case 'manage': manage(f); break;
    case 'sort':
      if(order===key && !desc) order='';
      else {desc = order===key ? !desc : true; order=key;}
      render(); break;
    case 'export': exportCSV(); break;
    case 'plan': dailyPlan(); break;
    case 'reports': reports(); break;
    case 'report': {
      const {body} = await request('report'+(day?'/'+day:''));
      download('知基日报-'+(day||state.clock.today)+'.md',body,'text/markdown'); break;
    }
    case 'topic': topic=b.dataset.topic; render(); break;
    case 'add-news':
      show('添加资讯',form('news',`<label>新闻标题<input name="title" autofocus required minlength="4" maxlength="160"></label>
        <label>来源链接（选填）<input type="url" name="url" placeholder="https://" maxlength="600"></label>
        <label>发布日期<input name="date" required type="date" value="${state.clock.today}" max="${state.clock.today}"></label>
        <small>只按标题关联主题，不会访问填写的链接。</small>`,'保存资讯')); break;
    case 'article': show('资讯解读',articleCard(articleIndex({title:b.dataset.title}),true) + '<small>以上为主题学习提示，请阅读原文核实具体信息。</small>'); break;
    case 'delete-news':
      if (confirm('删除这条手动添加的资讯？')) {
        await request(act,{title:b.dataset.title}); modal.close(); topic=''; await load();
      } break;
    case 'clear': case 'remove':
      if (confirm(act==='clear'?'确认清除持仓数据？基金将保留在自选列表。':'确认将此基金移出自选？')) {
        await request(act,{code}); modal.close(); await load(); notify('已保存');
      } break;
    case 'close': modal.close(); break;
  }
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-act]');
  if (b && state) handleClick(b).catch(err=>notify(err.message));
});
modal.addEventListener('click', e => {
  if(e.target===modal && !modal.querySelector('form')) modal.close();
});
document.addEventListener('input', e => {
  if(e.target.id==='search') {query=e.target.value; $('.watch tbody').innerHTML=tableRows();}
});
document.addEventListener('change', e => {
  if(e.target.id==='select-fund') {selected=e.target.value; render();}
});
modal.addEventListener('submit', async e => {
  e.preventDefault();
  const form=e.target, type=form.dataset.type, data=Object.fromEntries(new FormData(form));
  if (type==='preferences' || type==='ai-settings') data.auto = data.auto==='on';
  if (type==='ai-settings') data.limit = Number(data.limit);
  const submit=form.querySelector('[type="submit"]');
  submit.disabled=true;
  try {
    await request(type,data);
    modal.close();
    if(data.code) {selected=data.code; query='';}
    if(type==='news') topic='';
    await load();
    notify('已保存');
  } catch(err) {
    if (modal.open) form.querySelector('.form-error').textContent=err.message;
    else notify(err.message);
  } finally {
    submit.disabled=false;
  }
});
window.addEventListener('hashchange', () => {
  if (!state) return;
  modal.close(); topic=''; render(); window.scrollTo(0,0);
});
document.addEventListener('visibilitychange', () => {
  if(state && !document.hidden) load().catch(err=>notify(err.message));
});
$('#settings').innerHTML=icon('settings',21);
$('#reports').innerHTML=icon('reports',20);
load().catch(err => {
  $('#app').innerHTML = `<div class="empty">无法载入看板，请刷新重试。<br>${escape(err.message)}</div>`;
});
