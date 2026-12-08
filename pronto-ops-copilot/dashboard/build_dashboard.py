"""Builds dashboard/index.html (self-contained, no external libraries) from results/*.json."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
m = json.loads((ROOT / "results" / "metrics.json").read_text())
x = json.loads((ROOT / "results" / "roster_experiment.json").read_text())
data = {"metrics": m, "exp": x}

HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pronto Ops Copilot: Bengaluru operations (simulated)</title>
<style>
:root{--ink:#1d2433;--mute:#5b6474;--line:#e3e6ec;--bg:#f7f8fa;--a:#9aa3b2;--b:#e08a2e;--c:#1f7a5a;--bad:#c2412d}
*{box-sizing:border-box}body{margin:0;font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:var(--ink);background:var(--bg)}
.wrap{max-width:1120px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:17px;margin:34px 0 4px}.sub{color:var(--mute);margin:0 0 14px}
.note{background:#fff7e8;border:1px solid #f1d9ad;border-radius:8px;padding:8px 12px;font-size:13px;color:#7a5414;margin:10px 0 0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-top:18px}
.tile{background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px}
.tile .k{font-size:12px;color:var(--mute);text-transform:uppercase;letter-spacing:.04em}.tile .v{font-size:26px;font-weight:650;margin-top:2px}
.tile .d{font-size:13px;margin-top:2px}.up{color:var(--c)}.down{color:var(--bad)}
.card{background:#fff;border:1px solid var(--line);border-radius:10px;padding:16px;margin-top:12px}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:12px}
.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:13px;color:var(--mute);margin:4px 0 6px}.legend i{display:inline-block;width:12px;height:3px;margin-right:6px;vertical-align:middle;border-radius:2px}
table{width:100%;border-collapse:collapse;font-size:13.5px}th,td{text-align:right;padding:7px 8px;border-bottom:1px solid var(--line)}th:first-child,td:first-child{text-align:left}
th{color:var(--mute);font-weight:600;font-size:12px}td.bad{color:var(--bad);font-weight:600}td.good{color:var(--c);font-weight:600}
svg text{font-size:11px;fill:var(--mute)}.tip{position:fixed;pointer-events:none;background:#1d2433;color:#fff;font-size:12px;padding:6px 8px;border-radius:6px;opacity:0;transition:opacity .1s}
footer{margin-top:36px;font-size:12.5px;color:var(--mute)}
</style></head><body><div class="wrap">
<h1>Pronto Ops Copilot: Bengaluru house-help operations</h1>
<p class="sub">10 zones · 12 weeks (7 Sep to 29 Nov 2026) · <span id="tot"></span></p>
<p class="note">All data is <b>simulated</b> to resemble a 10-minute house-help service. It is not Pronto's data. Built by Kunta Sai Charan.</p>

<div class="tiles" id="tiles"></div>

<h2>Finding: the roster, not headcount, breaks the 10-minute promise at peaks</h2>
<p class="sub">Share of requests with a worker at the door within 10 minutes, by hour (weeks 9 to 12, same bookings replayed through each roster).</p>
<div class="card"><div class="legend"><span><i style="background:var(--a)"></i>Today: fixed 07–15 / 14–22 shifts</span><span><i style="background:var(--b)"></i>Demand-aware 8-h shifts</span><span><i style="background:var(--c)"></i>8-h + 4-h peak shifts (same budget)</span></div><div id="hourChart"></div></div>

<h2>Roster experiment: same rupee budget, three rosters</h2>
<div class="card"><table id="expTable"></table>
<p class="sub" style="margin-top:10px">Trade-off: midday (12–16 h) on-time falls from about 90% to about 70% as capacity moves to the peaks. Worker cost per 4-h shift includes a 13% hourly premium.</p></div>

<div class="grid2">
<div><h2>Weekly growth and on-time rate</h2><div class="card"><div class="legend"><span><i style="background:var(--a)"></i>Requests per week</span><span><i style="background:var(--c)"></i>On-time % (right axis)</span></div><div id="weekChart"></div></div></div>
<div><h2>A late first visit costs repeat customers</h2><div class="card"><div id="retChart"></div><p class="sub">Rebooked within 30 days, by first-visit outcome. Modelled behaviour: churn rises after late visits.</p></div></div>
</div>

<h2>Zones, weeks 9 to 12 (worst on-time first)</h2>
<div class="card"><table id="zoneTable"></table></div>

<h2>Ratings fall with arrival time</h2>
<div class="card"><table id="ratingTable"></table></div>

<footer>Data: <code>sim/simulate.py</code> (seed 7) → SQLite → <code>analysis/queries.sql</code>, <code>analysis/roster_experiment.py</code>. Rebuild: <code>python dashboard/build_dashboard.py</code>.</footer>
</div><div class="tip" id="tip"></div>
<script>
const D = __DATA__;
const M = D.metrics, X = D.exp;
const fmt = n => n.toLocaleString('en-IN');
const tip = document.getElementById('tip');
function showTip(e, html){tip.innerHTML=html;tip.style.opacity=1;const w=tip.offsetWidth;tip.style.left=Math.min(e.clientX+12, innerWidth-w-8)+'px';tip.style.top=(e.clientY+12)+'px'}
function hideTip(){tip.style.opacity=0}
function el(tag, attrs, parent){const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const k in attrs)n.setAttribute(k,attrs[k]);parent&&parent.appendChild(n);return n}

document.getElementById('tot').textContent = `${fmt(M.totals.bookings)} requests · ${fmt(M.totals.customers)} customers · ${M.totals.workers} workers`;

// ---- tiles (weeks 9-12 baseline vs mixed roster)
const b = X.baseline, mx = X.mixed_peak_shifts, dm = X.delta_mixed;
const tiles = [
  ['On-time within 10 min', b.sla_10min_pct_of_requests+'%', `→ ${mx.sla_10min_pct_of_requests}% with peak shifts (+${dm.sla_requests_pp} pts)`, 'up'],
  ['Fill rate', b.fill_rate_pct+'%', `→ ${mx.fill_rate_pct}% (+${dm.fill_rate_pp} pts)`, 'up'],
  ['Cancelled after ETA', b.cancelled_pct+'%', `→ ${mx.cancelled_pct}%`, 'up'],
  ['Contribution margin', b.contribution_margin_pct+'%', `→ ${mx.contribution_margin_pct}% (+${dm.margin_pp} pts)`, 'up'],
  ['Worker utilisation', b.utilisation_pct+'%', `→ ${mx.utilisation_pct}%`, 'up'],
];
const T = document.getElementById('tiles');
tiles.forEach(([k,v,d,c])=>{const t=document.createElement('div');t.className='tile';t.innerHTML=`<div class="k"></div><div class="v"></div><div class="d ${c}"></div>`;t.children[0].textContent=k;t.children[1].textContent=v;t.children[2].textContent=d;T.appendChild(t)});

// ---- generic line chart
function lineChart(host, xs, series, opts){
  const W = host.clientWidth || 600, H = opts.h || 260, m = {l:44, r: opts.right?44:12, t:10, b:28};
  const svg = el('svg', {width:W, height:H, viewBox:`0 0 ${W} ${H}`}); host.innerHTML=''; host.appendChild(svg);
  const xmin=Math.min(...xs), xmax=Math.max(...xs);
  const X = v => m.l + (v-xmin)/(xmax-xmin)*(W-m.l-m.r);
  const ymax = opts.ymax, Y = v => H-m.b - v/ymax*(H-m.t-m.b);
  for(let i=0;i<=4;i++){const v=ymax*i/4;el('line',{x1:m.l,x2:W-m.r,y1:Y(v),y2:Y(v),stroke:'#eef0f3'},svg);el('text',{x:m.l-6,y:Y(v)+4,'text-anchor':'end'},svg).textContent=opts.yfmt?opts.yfmt(v):Math.round(v)}
  xs.forEach((v,i)=>{if(i%(opts.every||1)===0) el('text',{x:X(v),y:H-8,'text-anchor':'middle'},svg).textContent=opts.xfmt?opts.xfmt(v):v});
  if(opts.right){const r=opts.right;for(let i=0;i<=4;i++){const v=r.max*i/4;el('text',{x:W-m.r+6,y:H-m.b-(v/r.max)*(H-m.t-m.b)+4},svg).textContent=Math.round(v)+'%'}}
  series.forEach(s=>{
    const sc = s.axis==='right' ? (v=>H-m.b - v/opts.right.max*(H-m.t-m.b)) : Y;
    const d = s.vals.map((v,i)=>`${i?'L':'M'}${X(xs[i])},${sc(v)}`).join('');
    el('path',{d, fill:'none', stroke:s.color, 'stroke-width':s.w||2.5},svg);
    s.vals.forEach((v,i)=>{const c=el('circle',{cx:X(xs[i]),cy:sc(v),r:3.2,fill:s.color},svg);
      c.addEventListener('mousemove',e=>showTip(e,`${opts.xfmt?opts.xfmt(xs[i]):xs[i]}<br>${s.name}: <b>${opts.tfmt?opts.tfmt(v,s):v}</b>`));c.addEventListener('mouseleave',hideTip)});
  });
}

function drawAll(){
  // hour chart
  const hrs = Object.keys(X.by_hour).map(Number).filter(h=>h<=21);
  lineChart(document.getElementById('hourChart'), hrs, [
    {name:'Today', color:'#9aa3b2', vals:hrs.map(h=>X.by_hour[h].baseline.sla_10min_pct_of_requests)},
    {name:'Demand-aware 8-h', color:'#e08a2e', vals:hrs.map(h=>X.by_hour[h].optimised.sla_10min_pct_of_requests)},
    {name:'8-h + 4-h peak', color:'#1f7a5a', w:3, vals:hrs.map(h=>X.by_hour[h].mixed_peak_shifts.sla_10min_pct_of_requests)},
  ], {ymax:100, yfmt:v=>v+'%', xfmt:h=>(h<10?'0':'')+h+':00', every:2, tfmt:v=>v+'%', h:280});

  // weekly chart
  const wk = M.weekly.map(r=>r.week);
  const maxReq = Math.ceil(Math.max(...M.weekly.map(r=>r.requests))/2000)*2000;
  lineChart(document.getElementById('weekChart'), wk, [
    {name:'Requests', color:'#9aa3b2', vals:M.weekly.map(r=>r.requests)},
    {name:'On-time', color:'#1f7a5a', axis:'right', vals:M.weekly.map(r=>r.on_time_pct)},
  ], {ymax:maxReq, yfmt:v=>v>=1000?(v/1000)+'k':v, xfmt:w=>'W'+w, right:{max:100}, tfmt:(v,s)=>s.axis?v+'%':fmt(v), h:240});

  // retention bars
  const host = document.getElementById('retChart'); const W = host.clientWidth||500, rows=M.first_visit_retention, H=40*rows.length+10;
  const svg = el('svg',{width:W,height:H}); host.innerHTML=''; host.appendChild(svg);
  const lab = 150, cols=['#1f7a5a','#e08a2e','#c2412d'];
  rows.forEach((r,i)=>{const y=8+i*40, w=(W-lab-60)*r.rebooked_within_30d_pct/100;
    el('text',{x:0,y:y+17},svg).textContent=r.first_experience.slice(2);
    const rect=el('rect',{x:lab,y:y,width:w,height:24,rx:4,fill:cols[i]},svg);
    el('text',{x:lab+w+6,y:y+17,style:'fill:#1d2433;font-weight:600;font-size:12px'},svg).textContent=r.rebooked_within_30d_pct+'%';
    rect.addEventListener('mousemove',e=>showTip(e,`${fmt(r.customers)} customers`));rect.addEventListener('mouseleave',hideTip)});
}

// ---- experiment table
const arms=[['Today (fixed 2-shift)','baseline'],['Demand-aware 8-h shifts','optimised'],['8-h + 4-h peak shifts','mixed_peak_shifts']];
const rowsDef=[['On-time within 10 min (% of requests)','sla_10min_pct_of_requests','%'],['Fill rate','fill_rate_pct','%'],['Cancelled after seeing ETA','cancelled_pct','%'],
 ['Avg arrival (min)','avg_arrival_min',''],['Worker utilisation','utilisation_pct','%'],['Revenue (₹ lakh)','revenue_rs','L'],['Worker cost (₹ lakh)','worker_cost_rs','L'],['Contribution margin','contribution_margin_pct','%']];
const et=document.getElementById('expTable');
et.innerHTML='<tr><th>Weeks 9–12, '+fmt(X.baseline.bookings)+' requests</th>'+arms.map(a=>'<th>'+a[0]+'</th>').join('')+'</tr>'+
 rowsDef.map(([lab,k,u])=>'<tr><td>'+lab+'</td>'+arms.map((a,i)=>{let v=X[a[1]][k];v=u==='L'?(v/1e5).toFixed(1):v+(u==='%'?'%':'');return '<td'+(i===2?' class="good"':'')+'>'+v+'</td>'}).join('')+'</tr>').join('');

// ---- zone table
const zt=document.getElementById('zoneTable');
zt.innerHTML='<tr><th>Zone</th><th>Requests</th><th>On-time</th><th>Lost</th><th>Avg arrival</th><th>Utilisation</th><th>Margin</th><th>On-time with peak shifts</th></tr>'+
 M.by_zone.map(z=>{const e=X.by_zone[z.zone_name].mixed_peak_shifts;return `<tr><td>${z.zone_name}</td><td>${fmt(z.requests)}</td><td class="${z.on_time_pct<55?'bad':''}">${z.on_time_pct}%</td><td>${z.lost_pct}%</td><td>${z.avg_arrival_min} min</td><td>${z.utilisation_pct}%</td><td class="${z.contribution_margin_pct<-15?'bad':''}">${z.contribution_margin_pct}%</td><td class="good">${e.sla_10min_pct_of_requests}%</td></tr>`}).join('');

const rt=document.getElementById('ratingTable');
rt.innerHTML='<tr><th>Arrival time</th><th>Rated visits</th><th>Avg rating</th></tr>'+M.rating_vs_arrival.map(r=>`<tr><td>${r.arrival_bucket}</td><td>${fmt(r.rated)}</td><td>${r.avg_rating}</td></tr>`).join('');

drawAll(); let rz; addEventListener('resize',()=>{clearTimeout(rz);rz=setTimeout(drawAll,150)});
</script></body></html>"""

out = ROOT / "dashboard" / "index.html"
out.write_text(HTML.replace("__DATA__", json.dumps(data)))
print("wrote", out, out.stat().st_size // 1024, "KB")
