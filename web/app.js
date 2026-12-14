'use strict';
const $ = id => document.getElementById(id);
const paths = {
  spark:'M10 3Q11 12 19 13Q11 14 10 22Q9 14 1 13Q9 12 10 3ZM19 1v7m-3.5-3.5h7',
  book:'M12 6Q7 3 2 5v15q5-2 10 1 5-3 10-1V5q-5-2-10 1v15',
  history:'M3 4v6h6M3 10a9 9 0 1 1 1 7M12 7v5l3 2',
  bookmark:'M5 4a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v17l-7-5-7 5Z',
  moon:'M20.8 14A9 9 0 0 1 10 3.2 9 9 0 1 0 20.8 14Z',
  sun:'M7 12a5 5 0 1 0 10 0 5 5 0 1 0-10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.5 1.5m13 13L20 20M4 20l1.5-1.5m13-13L20 4',
  search:'M3 10a7 7 0 1 0 14 0 7 7 0 1 0-14 0m12 5 6 6',
  arrow:'M4 12h16m-7-7 7 7-7 7', right:'M9 5l7 7-7 7',left:'M15 5l-7 7 7 7',
  down:'M6 9l6 6 6-6',enter:'M20 4v9H4m5-5-5 5 5 5',
  pages:'M8 3h12v14H8zM4 7v14h12',file:'M5 2h9l6 6v14H5zM14 2v6h6M9 13h7m-7 4h5',
  external:'M6 18 18 6M6 6h12v12',close:'M6 6l12 12M6 18 18 6',
  shuffle:'M3 6h3c5 0 7 12 12 12h3m-3-3 3 3-3 3M3 18h3q2 0 4-3M14 9q2-3 4-3h3m-3-3 3 3-3 3',
  pulse:'M2 13h5l3-10 4 18 3-8h5',database:'M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0',
  bell:'M5 10a7 7 0 0 1 14 0q0 5 2 7H3q2-2 2-7M10 21h4',
  trash:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
  download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
  copy:'M9 8h12v13H9zM5 16H3V3h12v2',
};
function el(tag, cls='', text='') {
  const n=document.createElement(tag);
  n.className=cls;
  n.textContent=text;
  return n;
}
function icon(name) {
  const i=el('i');
  i.setAttribute('aria-hidden','true');
  // Only fixed, bundled icon paths are rendered as markup.
  i.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linejoin="round" stroke-linecap="round"><path d="'+paths[name]+'"/></svg>';
  return i;
}
document.querySelectorAll('[data-icon]').forEach(i=>i.replaceWith(icon(i.dataset.icon)));
function button(label, glyph, action, cls='icon') {
  const b=el('button',cls);
  b.type='button';
  b.title=label;
  b.setAttribute('aria-label',label);
  if(glyph) b.append(icon(glyph));
  if(!cls.includes('icon')) b.append(label);
  b.onclick=action;
  return b;
}
const storage={
  get(key,fallback) {
    try {return JSON.parse(localStorage.getItem('tc:'+key)) ?? fallback}
    catch {return fallback}
  },
  set(key,value) {
    try {localStorage.setItem('tc:'+key,JSON.stringify(value))}
    catch {toast('Browser storage unavailable. Changes will last for this session only.')}
  }
};
let info, records, log=[], logKey, mode='ask', scope=null, current=null, controller, toastId;
let view='assistant', page=1, highlight=null;
function toast(message) {
  $('toast').textContent=message;
  $('toast').hidden=false;
  clearTimeout(toastId);
  toastId=setTimeout(()=>$('toast').hidden=true,3000);
}
function theme(dark) {
  document.documentElement.classList.toggle('dark',dark);
  $('theme').replaceChildren(icon(dark?'sun':'moon'));
  $('theme').title=dark?'Use light theme':'Use dark theme';
}
theme(storage.get('dark',false));
$('theme').onclick=()=>{
  const dark=!document.documentElement.classList.contains('dark');
  theme(dark);
  storage.set('dark',dark);
};
function dialog(title,...nodes) {
  $('dialogTitle').textContent=title;
  $('dialogBody').replaceChildren(...nodes);
  $('dialog').showModal();
}
$('close').onclick=()=>$('dialog').close();
$('status').onclick=()=>dialog('System status',
  el('p','',info?info.source+' · '+info.pages+' pages · '+info.chunks+' passages':'Run python ingest.py to create the local index.'),
  el('h3','',info?.ai?'Ask AI · '+info.model:'Ask AI unavailable'),
  el('p','',info?.ai?'Ask AI sends your question and retrieved passages to Gemini. Search and the runbook reader work locally.':'Set GEMINI_API_KEY in .env and restart the server to use Ask AI.'),
  el('small','','History and saved answers stay in this browser.'));
async function request(url,options) {
  const response=await fetch('/api/'+url,options);
  const data=await response.json().catch(()=>null);
  if(!response.ok||!data) throw Error(typeof data?.detail==='string'?data.detail:'Request failed. Check the local server and try again.');
  return data;
}
function setScope(value) {
  scope=value;
  $('scope').querySelector('span').textContent=scope?'Page '+scope:'All pages';
}
$('scope').onclick=()=>{
  const picker=el('select');
  picker.setAttribute('aria-label','Page to search');
  picker.add(new Option('All pages',''));
  for(let p=1;p<=info.pages;p++) picker.add(new Option('Page '+p,p));
  picker.value=scope??'';
  dialog('Limit to a page',el('p','','Only passages from this selection will be used for your next question.'),picker,
    button('Apply',null,()=>{setScope(Number(picker.value)||null);$('dialog').close()},'primary'));
};
function choose(next) {
  mode=next;
  for(const m of ['ask','search']) $(m).setAttribute('aria-pressed',String(m===mode));
  $('question').placeholder=mode==='ask'?'Ask about incidents, SLAs, or error codes…':'Search the runbook for terms or error codes…';
  $('send').setAttribute('aria-label',mode==='ask'?'Send question':'Search runbook');
  $('send').querySelector('span').textContent=mode==='ask'?'Ask':'Search';
  document.querySelector('.writing i').replaceWith(icon(mode==='ask'?'spark':'search'));
}
for(const m of ['ask','search']) $(m).onclick=()=>{choose(m);$('question').focus()};
const prompts=[
  ['pulse','','Uptime & SLA', ['What service credit applies at 99.2% monthly uptime?', 'What uptime does TitanCloud guarantee for production clusters?', 'What credit applies below 99.00% monthly uptime?']],
  ['database','green','Database failover',['When does replication lag trigger automatic failover?', 'What does ERR_PG_REPLICA_LAG mean?', 'How many health probes must exceed the lag threshold?']],
  ['bell','amber','Incident response',['When does a Severity-1 (P0) alert escalate to the VP?', 'When is the L2 Staff SRE Lead paged?', 'How long does L1 have to acknowledge a P0 alert?']]
];
let suggestion=0;
function suggest(){
  $('ideas').replaceChildren();
  for(const [glyph,color,title,questions] of prompts){
    const prompt=questions[suggestion];
    const b=el('button','card'), top=el('div','row'), tile=el('span','tile '+color);
    tile.append(icon(glyph));
    top.append(tile,title,icon('external'));
    b.append(top,el('p','',prompt));
    b.onclick=()=>{$('question').value=prompt;$('question').focus()};
    $('ideas').append(b);
  }
}
$('shuffle').onclick=()=>{suggestion=(suggestion+1)%3;suggest()};
suggest();

function persist() {
  // Retain 30 recently viewed results plus any bookmarked older items.
  log=log.filter((item,i)=>i<30||item.saved);
  storage.set(logKey,log);
}
function bookmark(item) {
  return button(item.saved?'Remove from saved':'Save result','bookmark',()=>{
    item.saved=!item.saved;
    if(!log.includes(item)) log.unshift(item);
    persist();
    if(current===item) renderResult(item);
    if(view==='saved'||view==='history') renderList();
    toast(item.saved?'Saved in this browser':'Removed from saved');
  },'icon'+(item.saved?' pinned':''));
}
function asText(item) {
  const lines=[item.question,'',item.answer??'Local search results'];
  for(const hit of item.hits) {
    if(item.mode==='ask'&&!hit.quotes.length) continue;
    lines.push('',info.source+' · Page '+hit.page+' · '+hit.id,...(hit.quotes.length?hit.quotes:[hit.text]));
  }
  return lines.join('\n');
}
function exportText(item) {
  const a=el('a');
  a.href=URL.createObjectURL(new Blob([asText(item)],{type:'text/plain;charset=utf-8'}));
  a.download='titancloud-'+item.time+'.txt';
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
async function copy(item) {
  try {await navigator.clipboard.writeText(asText(item));toast('Copied with sources')}
  catch {dialog('Copy result',el('p','excerpt',asText(item)))}
}
function readHit(hit) {
  highlight=hit;
  page=hit.page;
  $('find').value='';
  location.hash='runbook';
}
function clearResult() {
  current=null;
  $('question').value='';
  $('results').replaceChildren();
  $('results').hidden=true;
  $('landing').hidden=false;
  setScope(null);
  $('question').focus();
}
function resultBox(title, row) {
  $('landing').hidden=true;
  $('results').hidden=false;
  const header=el('div','answer-top'), actions=el('div','row');
  if(row) actions.append(bookmark(row),button('Copy with sources','copy',()=>copy(row)),button('Download text','download',()=>exportText(row)));
  actions.append(button('New question','close',clearResult));
  header.append(el('h2','',title),actions);
  $('results').replaceChildren(header);
}
function renderResult(item) {
  const ai=item.mode==='ask';
  resultBox(ai?'Answer':'Matching passages',item);
  const cited=item.hits.filter(h=>h.quotes.length);
  if(ai){
    const body=el('article','panel');
    body.append(el('small','',item.question),el('p','answer',item.answer));
    if(!cited.length) body.append(el('small','','No supporting evidence was found in the selected pages.'));
    for(const hit of cited){
      body.append(button('Page '+hit.page,'book',()=>readHit(hit),'chip'));
      for(const quote of hit.quotes) body.append(el('blockquote','',quote));
    }
    $('results').append(body);
  }
  if(!ai&&!item.hits.length) $('results').append(el('div','empty','No exact match for this identifier. Check the code or page filter.'));
  if(item.hits.length){
    const panel=el(ai?'details':'div');
    if(ai) panel.append(el('summary','','Inspect retrieved passages ('+item.hits.length+')'));
    for(const hit of item.hits){
      const article=el('article','panel'), row=el('div','row wrap');
      row.append(button('Page '+hit.page,'book',()=>readHit(hit),'chip'),el('small','',hit.id));
      article.append(row,el('p','excerpt',hit.text));
      panel.append(article);
    }
    $('results').append(panel);
  }
  $('results').append(el('small','',(ai?'Gemini':'Local search')+' · '+(item.page?'Page '+item.page:'All pages')+' · '+item.seconds+' s · '+new Date(item.time).toLocaleString()));
}
function setBusy(busy) {
  for(const id of ['ask','search','scope','send','question']) $(id).disabled=busy||!info||(id==='ask'&&!info.ai);
  $('composer').setAttribute('aria-busy',String(busy));
}
$('question').onkeydown=e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('composer').requestSubmit()}
};
$('composer').onsubmit=async e=>{
  e.preventDefault();
  const question=$('question').value.trim();
  if(!question||!info||controller) return;
  const payload={question,mode,page:scope};
  controller=new AbortController();
  current=null;
  setBusy(true);
  const loading=el('div','feedback space');
  loading.append(el('span','',mode==='ask'?'Retrieving passages and checking evidence…':'Searching the local index…'),
    button('Cancel',null,()=>controller.abort(),'outline'));
  $('landing').hidden=true;
  $('results').hidden=false;
  $('results').replaceChildren(loading);
  try {
    const data=await request('query',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:controller.signal});
    current={...payload,...data,time:Date.now(),saved:false};
    log.unshift(current);
    persist();
    renderResult(current);
  } catch(err) {
    if(err.name==='AbortError'){$('results').hidden=true;$('landing').hidden=false;return}
    resultBox('Request failed');
    const msg=el('div','feedback');
    msg.append(el('p','',err.message),button('Retry',null,()=>$('composer').requestSubmit(),'outline'));
    if(mode==='ask') msg.append(button('Search locally','search',()=>{choose('search');$('composer').requestSubmit()},'outline'));
    $('results').append(msg);
  } finally {
    controller=null;
    setBusy(false);
    if(view==='history') renderList();
  }
};
function confirmAction(title,description,action) {
  dialog(title,el('p','',description),button('Confirm',null,()=>{action();$('dialog').close();renderList()},'primary'));
}
function renderList() {
  const saved=view==='saved',term=$('filter').value.trim().toLowerCase();
  $('listTitle').textContent=saved?'Saved':'History';
  $('clear').hidden=saved||!log.some(x=>!x.saved);
  const items=log.filter(item=>(!saved||item.saved)&&asText(item).toLowerCase().includes(term));
  $('list').replaceChildren();
  if(!items.length) $('list').append(el('div','empty',term?'No matching results.':saved?'Bookmark an answer or search to keep it here.':'Your questions and searches will appear here on this device.'));
  for(const item of items) {
    const row=el('div','panel entry'),open=el('button','',item.question);
    open.append(el('small','',(item.mode==='ask'?'Ask AI':'Search')+' · '+new Date(item.time).toLocaleString()));
    open.onclick=()=>{
      if(controller) return toast('Finish or cancel the active query first.');
      current=item;
      choose(item.mode==='ask'&&!info.ai?'search':item.mode);
      setScope(item.page);
      $('question').value=item.question;
      renderResult(item);
      location.hash='assistant';
    };
    row.append(open,bookmark(item),button('Delete result','trash',()=>confirmAction('Delete result?', 'This removes the result from history and saved items.',()=>{
      log=log.filter(x=>x!==item);
      if(current===item) clearResult();
      persist();
    })));
    $('list').append(row);
  }
}
$('filter').oninput=renderList;
$('clear').onclick=()=>confirmAction('Clear history?','Saved items will be kept.',()=>{
  log=log.filter(item=>item.saved);
  if(current&&!current.saved) clearResult();
  persist();
});

function pageTitle(text){
  const section=text.match(/SECTION [\d.]+: (.*?)(?= TitanCloud | Alert Signature:| When a )/);
  const title=section?.[1]??text.split('\n')[0].split(': ')[1]??'Runbook';
  return title.toLowerCase().replace(/\b[a-z]/g,s=>s.toUpperCase())
    .replace(/\b(Mtls|Ddos|Postgresql|Sla|Slas|Wal|Bgp|Err_pg_replica_lag)\b/gi,
      w=>({Mtls:'mTLS',Ddos:'DDoS',Postgresql:'PostgreSQL',Slas:'SLAs'}[w]||w.toUpperCase()));
}
function drawPages() {
  const term=$('find').value.toLowerCase().trim();
  $('pages').replaceChildren();
  const matches=records.filter(r=>r.text.toLowerCase().includes(term)||String(r.page)===term);
  const numbers=[...new Set(matches.map(r=>r.page))];
  if(!numbers.length) $('pages').append(el('p','empty','No matching pages.'));
  for(const n of numbers){
    const b=el('button',page===n?'selected':'');
    b.append(el('small','','Page '+n),pageTitle(records.find(r=>r.page===n).text));
    b.onclick=()=>{highlight=null;page=n;drawPage();if(matchMedia('(max-width:800px)').matches)$('page').scrollIntoView()};
    $('pages').append(b);
  }
}
function highlighted(node,text,strings) {
  const tokens=strings.filter(Boolean).map(x=>x.replace(/[.*+?^$()|[\]\\]/g,'\\$&').replace(/\s+/g,'\\s+'));
  if(!tokens.length){node.textContent=text;return}
  const matcher=new RegExp(tokens.join('|'),'gi');
  let last=0;
  for(const match of text.matchAll(matcher)){
    node.append(text.slice(last,match.index),el('mark','',match[0]));
    last=match.index+match[0].length;
  }
  node.append(text.slice(last));
}
function drawPage(){
  drawPages();
  const selected=$('pages').querySelector('.selected');
  if(selected) $('pages').scrollTop=selected.offsetTop-$('pages').firstElementChild.offsetTop-40;
  const group=records.filter(r=>r.page===page);
  const head=el('div','space'),controls=el('div','row');
  for(const delta of [-1,1]){
    const b=button(delta<0?'Previous page':'Next page',delta<0?'left':'right',()=>{page+=delta;highlight=null;drawPage()});
    b.disabled=page+delta<1||page+delta>info.pages;
    controls.append(b);
  }
  head.append(el('small','','Page '+page+' of '+info.pages),controls);
  $('pdf').href='/api/pdf#page='+page;
  $('page').replaceChildren(head,el('h2','',pageTitle(group[0].text)));
  for(const r of group){
    const p=el('p');
    const exact=highlight?.id===r.id;
    const text=r.text.replace(/ (TitanCloud guarantees|Alert Signature:|AUTOMATIC FAILOVER THRESHOLD:|When a Severity-1)/g,'\n\n$1');
    highlighted(p,text,exact?highlight.quotes:[$('find').value.trim()]);
    $('page').append(el('small','',r.id),p);
  }
  $('page').append(button('Ask about page '+page,'spark',()=>{
    if(controller)return toast('Finish or cancel the active query first.');
    clearResult();
    setScope(page);
    choose(info.ai?'ask':'search');
    location.hash='assistant';
  },'outline'));
}
$('find').oninput=()=>{
  highlight=null;
  const term=$('find').value.toLowerCase().trim();
  const first=records.find(r=>String(r.page)===term)??records.find(r=>r.text.toLowerCase().includes(term));
  if(first&&term) page=first.page;
  drawPage();
};
async function navigate() {
  const hash=location.hash.slice(1);
  view=['runbook','history','saved'].includes(hash)?hash:'assistant';
  document.querySelectorAll('nav a').forEach(a=>{
    if(a.hash==='#'+view) a.setAttribute('aria-current','page');
    else a.removeAttribute('aria-current');
  });
  for(const id of ['assistant','runbook','library']) $(id).hidden=id!==(['saved','history'].includes(view)?'library':view);
  window.scrollTo(0,0);
  if(!info) return;
  if(view==='runbook'){
    try {
      records??=await request('pages');
      drawPage();
    }catch(err){$('page').textContent=err.message}
  }else if(view!=='assistant'){
    $('filter').value='';
    renderList();
  }
}
async function start(){
  setBusy(false);
  await navigate();
  try {
    info=await request('status');
    logKey='history:'+info.corpus;
    log=storage.get(logKey,[]);
    $('health').textContent=info.ai?'System online':'Local search';
    $('status').classList.add('online');
    $('pdf').hidden=!info.pdf;
    $('sourceInfo').textContent='PDF  ·  '+info.pages+' pages  ·  '+info.chunks+' passages';
    choose(info.ai?'ask':'search');
    if(!info.ai) $('ask').title='Set GEMINI_API_KEY in .env and restart to enable AI';
    setBusy(false);
    await navigate();
  }catch(err){
    $('health').textContent='Offline';
    $('notice').textContent=err.message;
    $('notice').hidden=false;
  }
}
window.addEventListener('hashchange',navigate);
start();
