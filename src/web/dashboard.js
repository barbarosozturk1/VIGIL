'use strict';
const $ = id => document.getElementById(id);
const levels = ['CRITICAL','HIGH','MEDIUM','LOW','UNSCORED'];
const colors = ['#ff7785','#ffac65','#7dafff','#54e2b1','#667587'];
const pretty = s => s[0]+s.slice(1).toLowerCase();
const num = x => x.toLocaleString('en-US');
const timeOf = ms => new Date(ms).toLocaleTimeString('en-GB',{hour12:false});
const dateOf = ms => new Date(ms).toLocaleDateString('en-GB',{day:'2-digit',month:'short'});
const fmt = ms => Number.isFinite(ms) ? dateOf(ms)+' · '+timeOf(ms) : 'Unknown';
const size = 10;
let events=[], data=[], range=0, page=0, exact='', paused=false, busy=false;
let lastSync=0, problem='', notes=[], bins=[], chartLeft=0, step=1;
for (const level of levels) $('risk').add(new Option(pretty(level),level));

function statusLine(){
  const label = problem ? 'Read failed' : paused ? 'Paused' : lastSync ? 'Auto-refresh · 3s' : 'Connecting';
  $('status').textContent=label;
  $('status').title=label;
  $('status').style.color=problem ? colors[0] : paused ? colors[1] : colors[3];
  $('pause').textContent=paused ? 'Resume' : 'Pause';
  $('stamp').textContent=lastSync ? 'Database read at '+ timeOf(lastSync) +
    '  ·  '+ (events.length ? 'Last event '+fmt(events[0].ms) : 'No events yet') : 'Waiting for database';
  const messages=[problem,...notes].filter(Boolean);
  $('notice').hidden=!messages.length;
  $('notice').textContent=messages.join('  ');
}


let behaviorData;
const metricNames={modified:'Modified',deleted:'Removed',renamed:'Modified + new extension'};
function element(tag,text,cls){
  const node=document.createElement(tag);
  if(text!==undefined)node.textContent=text;
  if(cls)node.className=cls;
  return node;
}
function showBehavior(info){
  behaviorData=info;
  const meters=$('meters');
  meters.replaceChildren();
  for(const [key,label] of Object.entries(metricNames)){
    const count=info.counts[key], [limit,level]=info.rules[key];
    const item=element('div'), top=element('div',undefined,'metric');
    top.append(element('span',label),element('b',count+' / '+limit,level));
    const bar=element('div',undefined,'track'), fill=element('div',undefined,level);
    fill.style.width=Math.min(100,100*count/limit)+'%';
    bar.append(fill);item.append(top,bar);meters.append(item);
  }
  const last=info.history[0];
  $('last').textContent=last
    ? 'Latest alert · '+fmt(last.seen*1000)+' · '+last.level+' · '+last.name+' · '+last.count+' paths'
    : 'No saved behavior alerts. Run the demo to compare five examples.';
  $('last').style.color=last?colors[levels.indexOf(last.level)]:'';
  $('window').textContent='Distinct paths · Last 10 s at '+timeOf(Date.now())+' · All monitored folders';
}
function evidence(items){
  $('evidence').replaceChildren();
  items.forEach((a,i)=>{
    const details=element('details'), caption=element('summary'), paths=element('ul');
    const when=a.seen?"#"+a.id+" · "+fmt(a.seen*1000)+' · ':'';
    caption.append(element('strong',(a.previous?'MEDIUM → ':'')+a.level+'  ',a.level),when+a.name+' · '+a.count+' paths');
    for(const path of a.paths) paths.append(element('li',path));
    const reason=a.rule==='renamed'?'Each original path was modified before its extension changed.':
      a.rule==='deleted'?'A missing path may also have moved outside the watched folder.':
      'Repeated writes to one path count once. Check for expected batch edits.';
    const trail=a.previous?'Same alert upgraded after '+a.previous.paths.length+' matching paths changed extension. ':'';
    details.append(caption,element('p',trail+'Threshold crossed in '+a.span+' s. '+reason),paths);
    details.open=i===0;
    $('evidence').append(details);
  });
}
function preview(index){
  const sample=behaviorData.examples[index];
  Array.from($('examples').children).forEach((button,i)=>button.setAttribute('aria-pressed',String(index===i)));
  const c=sample.counts, n=sample.alerts.length;
  $('outcome').textContent=(n===0?'No alerts':n+' alert'+(n===1?'':'s'))+
    ' · '+c.modified+' modified · '+c.deleted+' removed · '+c.renamed+' extension changes in the final 10 s';
  evidence(sample.alerts);
}
$('closeCases').onclick=()=>$('cases').close();
$('history').onclick=()=>{
  if(!behaviorData)return;
  $('caseTitle').textContent='Behavior alert history';
  $('examples').replaceChildren();
  $('caseNote').textContent='Latest 20 behavior alerts across all sessions, independent of the event filters. Expand an alert to see the paths at the moment it triggered.';
  $('outcome').textContent=behaviorData.history.length?'Check the activity against expected changes before escalating.':'No saved behavior alerts yet.';
  evidence(behaviorData.history);
  $('cases').showModal();
};
$('demo').onclick=()=>{
  if(!behaviorData)return;
  $('caseTitle').textContent='Behavior demo';
  $('caseNote').textContent='Simulated events only · Same detection rules · No changes to files or alert history. Choose an example to see why it triggered.';
  $('examples').replaceChildren();
  behaviorData.examples.forEach((sample,index)=>{
    const button=element('button',sample.title);
    button.onclick=()=>preview(index);
    $('examples').append(button);
  });
  preview(1);
  $('cases').showModal();
};

async function refresh(){
  if(busy) return;
  busy=true;
  try {
    const response=await fetch('/api/events',{headers:{'X-Vigil':'dashboard'},cache:'no-store'});
    const result=await response.json();
    if(!response.ok) throw new Error(result.error || 'Unable to read the event log.');

    showBehavior(result.behavior);
    $('demo').disabled=$('history').disabled=false;
    $('watch').textContent=result.watch.label;
    $('watch').style.color=result.watch.ok ? colors[3] : colors[0];
    events=result.events.map(row=>({
      id:row.id,path:String(row.file_path),kind:String(row.event_type),
      ms:Date.parse(String(row.timestamp).replace(/(\.\d{3})\d+/,'$1')),
      level:levels.includes(row.risk_level) ? row.risk_level : 'UNSCORED',
      score:row.risk_score
    }));
    const types=[...new Set(events.map(e=>e.kind))].sort();
    const selected=$('type').value;
    if(selected && !types.includes(selected)) types.push(selected);
    if(JSON.stringify(types)!==$('type').dataset.types){
      $('type').replaceChildren(new Option('All events',''),...types.map(t=>new Option(t,t)));
      $('type').value=selected;
      $('type').dataset.types=JSON.stringify(types);
    }
    notes=[];
    $('all').textContent=result.limited ? 'Latest 5k':'All time';
    if(result.limited) notes.push('Showing only the latest 5,000 records. Filters apply within this window.');
    if(result.legacy) notes.push('Legacy schema. Some earlier events may be unscored.');
    if(events.some(e=>!Number.isFinite(e.ms))) notes.push('Unrecognized dates are excluded from the chart and time filters.');
    lastSync=Date.now();
    problem='';
    draw();
  } catch(error) {

    $('window').textContent='Data unavailable · Last snapshot shown';
    $('watch').textContent='Monitor status unavailable · Check Terminal';
    $('watch').style.color=colors[0];
    problem=error.message + (lastSync ? ' Showing last successful read.' : ' Check the dashboard terminal.');
  } finally { busy=false; statusLine(); }
}

function draw(){
  const q=$('search').value.trim().toLowerCase(), kind=$('type').value, level=$('risk').value;
  const from=Date.now()-range*60000;
  data=events.filter(e=>(!range || e.ms>=from) &&
    (!kind || kind===e.kind) && (!level || level===e.level) &&
    (exact ? exact===e.path : e.path.toLowerCase().includes(q)));
  $('clear').hidden=!(range||q||exact||kind||level);
  $('total').textContent=num(data.length);
  $('critical').textContent=num(data.filter(e=>e.level==='CRITICAL').length);
  $('alerts').textContent=num(data.filter(e=>e.kind==='ALERT').length);
  $('verified').textContent=num(data.filter(e=>e.kind==='VERIFIED').length);
  $('ringTotal').textContent=num(data.length);
  $('legend').replaceChildren();
  let parts=[],start=0;
  levels.forEach((level,i)=>{
    const n=data.filter(e=>e.level===level).length;
    const end=start+100*n/(data.length||1);
    if(n) parts.push(colors[i]+' '+start+'% '+end+'%');
    start=end;
    const line=document.createElement('div'), label=document.createElement('span');
    const dot=document.createElement('i'), value=document.createElement('b');
    line.className='legendline'; dot.className='dot'; dot.style.color=colors[i];
    label.append(dot,pretty(level)); value.textContent=num(n);
    line.append(label,value); $('legend').append(line);
  });
  $('ring').style.background=parts.length ? 'conic-gradient('+parts.join(',')+')':'#243039';
  drawGraph(); drawRows();
}

function drawGraph(){
  const canvas=$('chart'),ctx=canvas.getContext('2d');
  const w=canvas.clientWidth,h=canvas.clientHeight,dpr=window.devicePixelRatio||1;
  if(w<20||h<20) return;
  canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);ctx.scale(dpr,dpr);
  $('tip').hidden=true;
  const valid=data.filter(e=>Number.isFinite(e.ms));
  const times=valid.map(e=>e.ms);
  const end=range || !times.length ? lastSync || Date.now() : Math.max(...times);
  const duration=range ? range*60000 : Math.max(60000,times.length ? end-Math.min(...times) : 0);
  const start=end-duration;
  const count=w<480 ? 16 : 32;
  bins=Array.from({length:count},()=>({total:0,critical:0}));
  valid.forEach(e=>{
    const index=Math.min(count-1,Math.max(0,Math.floor(count*(e.ms-start)/duration)));
    bins[index].total++;
    if(e.level==='CRITICAL') bins[index].critical++;
  });
  const tick=Math.max(1,Math.ceil(Math.max(...bins.map(b=>b.total))/4));
  const left=10+String(4*tick).length*8,bottom=h-28,top=9;
  const width=w-left-3;
  chartLeft=left;step=width/count;
  ctx.font='11px Menlo,monospace';ctx.fillStyle='#96a6b3';ctx.textAlign='right';
  for(let i=0;i<=4;i++){
    const y=bottom-i*(bottom-top)/4;
    ctx.fillText(String(i*tick),left-9,y+4);
    ctx.fillStyle='#25323a';ctx.fillRect(left,y,width,1);ctx.fillStyle='#96a6b3';
  }
  const label=t=>duration>=172800000 ? dateOf(t)+' '+timeOf(t).slice(0,5) :
    duration>=7200000 ? timeOf(t).slice(0,5) : timeOf(t);
  const ticks=w<430 || duration>=172800000 ? 2 : 4;
  for(let j=0;j<=ticks;j++){
    ctx.textAlign=j===0?'left':j===ticks?'right':'center';
    ctx.fillText(label(start+duration*j/ticks),left+j*width/ticks,h-6);
  }
  const scale=(bottom-top)/(4*tick);
  bins.forEach((b,i)=>{
    const x=left+(i+.15)*step;
    b.caption=fmt(start+duration*i/count)+' – '+timeOf(start+duration*(i+1)/count);
    if(!b.total) return;
    ctx.fillStyle=colors[3];ctx.fillRect(x,bottom-scale*(b.total-b.critical),step*.7,scale*(b.total-b.critical));
    ctx.fillStyle=colors[0];ctx.fillRect(x,bottom-scale*b.total,step*.7,scale*b.critical);
  });
  if(!times.length){
    ctx.fillStyle='#a5b5c2';ctx.textAlign='center';ctx.fillText('No activity',w/2,h/2-7);
  }
}

$('chart').onmousemove=event=>{
  const i=Math.floor((event.offsetX-chartLeft)/step),b=bins[i],tip=$('tip');
  tip.hidden=!b;
  if(!b) return;
  tip.textContent=b.caption+'\n'+b.total+' events · '+b.critical+' critical';
  tip.style.left=Math.max(0,Math.min(event.offsetX+12,$('chart').clientWidth-tip.offsetWidth))+'px';
};
$('chart').onmouseleave=()=>{$('tip').hidden=true;};

function drawRows(){
  const maxPage=Math.max(0,Math.ceil(data.length/size)-1);
  page=Math.max(0,Math.min(page,maxPage));
  const offset=page*size;
  const results=data.slice(offset,offset+size);
  const fingerprint=JSON.stringify(results);
  if($('rows').dataset.signature!==fingerprint){
    $('rows').dataset.signature=fingerprint;
    $('rows').replaceChildren();
    for(const e of results){
      const row=$('rows').insertRow();
      row.tabIndex=0;
      row.addEventListener('click',()=>showEvent(e));
      row.onkeydown=event=>{if(event.key==='Enter') showEvent(e);};
      row.insertCell().textContent=fmt(e.ms);
      const path=row.insertCell();
      path.textContent=e.path;path.title=e.path;
      const kind=row.insertCell();kind.textContent=e.kind;
      if(e.kind==='ALERT')kind.className='red';
      if(e.kind==='VERIFIED')kind.className='green';
      const pill=document.createElement('span');pill.className='label '+e.level;
      pill.textContent=pretty(e.level);row.insertCell().append(pill);
      row.insertCell().textContent=e.score===null?'—':e.score+' / 100';
      row.insertCell().textContent='›';
    }
  }
  $('count').textContent=data.length ? num(offset+1)+'–'+num(offset+results.length)+' of '+num(data.length)+' events':'0 events';
  $('prev').disabled=page===0;$('next').disabled=page===maxPage;
  $('empty').hidden=!!data.length;
  $('empty').textContent=events.length ? 'No matches. Try a different filter.' : 'No recorded events. Change a file in monitored/ to see the result.';
}

function showEvent(e){
  const descriptions={
    ALERT:'The content hash differed from the saved baseline at this check. Confirm whether the edit was expected.',
    VERIFIED:'The content hash matched the baseline at this check.',
    MODIFIED:'The file content changed between scans. Look for the associated check in the event log.',
    CREATED:'A new path appeared in the monitored directory.',
    DELETED:'The path disappeared from the monitored directory. The file may have been moved outside it.',
    MOVED:'The log stores the old and new paths together. Search either name in the event log to trace it.',
    UNTRACKED:'The baseline did not contain this path at the time of the check.',
    TEST:'A test entry written by the database module.',
    ERROR:'The monitor reported an error. Inspect the terminal for the reason.'
  };
  $('fields').replaceChildren();
  for(const [key,val] of Object.entries({'Event ID':e.id,'Local time':Number.isFinite(e.ms)?new Date(e.ms).toLocaleString('en-GB'):'Unknown',
    'File path':e.path,'Event':e.kind,'Risk level':pretty(e.level),'Score':e.score===null?'Not scored':e.score+' / 100'})){
    const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=key;dd.textContent=val;
    $('fields').append(dt,dd);
  }
  $('meaning').textContent=Object.prototype.hasOwnProperty.call(descriptions,e.kind) ? descriptions[e.kind] : 'Recorded by the local monitor.';
  $('inspect').hidden=e.kind==='MOVED';
  $('inspect').onclick=()=>{reset();exact=e.path;$('search').value=exact;$('detail').close();draw();};
  $('detail').showModal();
}
function reset(){
  $('risk').value='';$('type').value='';$('search').value='';exact='';page=0;
  setRange(0);
}
function setRange(n){
  range=n;page=0;
  document.querySelectorAll('[data-range]').forEach(b=>b.setAttribute('aria-pressed',String(Number(b.dataset.range)===n)));
}
document.querySelectorAll('[data-range]').forEach(b=>b.onclick=()=>{setRange(Number(b.dataset.range));draw();});
$('close').onclick=()=>$('detail').close();
$('clear').onclick=()=>{reset();draw();};
$('search').oninput=()=>{exact='';page=0;draw();};
$('type').onchange=$('risk').onchange=()=>{page=0;draw();};
$('prev').onclick=()=>{page--;drawRows();};
$('next').onclick=()=>{page++;drawRows();};
$('pause').onclick=()=>{paused=!paused;statusLine();if(!paused)refresh();};
$('refresh').onclick=refresh;
window.addEventListener('resize',drawGraph);
refresh();
setInterval(()=>{if(!paused && !document.hidden) refresh();},3000);
document.addEventListener('visibilitychange',()=>{if(!paused && !document.hidden) refresh();});
