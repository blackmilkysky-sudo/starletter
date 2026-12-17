'use strict';
const mediaDark=window.matchMedia('(prefers-color-scheme: dark)');
let themeChoice='system', watchData=null, sourceEdits=[], watchOpen=false, watchChanged=false, lastPoll=0;
const lite=()=>document.documentElement.dataset.theme=(themeChoice==='dark'||(themeChoice==='system'&&mediaDark.matches))?'dark':'light';
window.starletterTheme=value=>{themeChoice=['system','light','dark'].includes(value)?value:'system';lite()};
mediaDark.addEventListener('change',lite);lite();
const pieces=(value,delim=/[\n,，；;]+/)=>[...new Set(value.split(delim).map(x=>x.trim()).filter(Boolean))];
const ranges={'15':'15 分钟','30':'30 分钟','60':'1 小时','180':'3 小时','360':'6 小时','720':'12 小时','1440':'1 天','10080':'7 天'};
const dates={published:'来源标注发布',modified:'来源标注更新',listed:'列表标注',indexed:'搜索索引标注',verified:'原页标注发布（录入）',crossref:'Crossref 出版日期'};
const zones={windows:'Windows 本地',cn:'UTC+08:00',jp:'UTC+09:00',utc:'UTC'};
const ageText={0:'不限',1:'今天',3:'近 3 天',7:'近 7 天',14:'近 14 天',30:'近 30 天',90:'近 90 天',365:'近 365 天',yesterday:'仅昨天'};
const sourceTypes={feed:'RSS / Atom',sitemap:'站点地图',index:'最新列表'};
const ico='<svg aria-hidden="true"><use href="#radar"/></svg>';
let newsSig='';
function make(tag,txt,cls){
 const node=document.createElement(tag);if(txt!==undefined)node.textContent=txt;if(cls)node.className=cls;return node
}
function choice(label,fn,cls=''){
 const b=make('button',label,cls);b.type='button';b.onclick=run(fn);return b
}
function fmtTime(d,zone='windows'){
 if(!d)return '';const dt=new Date(d);
 const timeZone={cn:'Etc/GMT-8',jp:'Etc/GMT-9',utc:'UTC'}[zone];
 return Number.isNaN(+dt)?d:new Intl.DateTimeFormat('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZone}).format(dt)
}
function sourceLine(){
 const list=$('sourceList');list.replaceChildren();
 if(!sourceEdits.length)list.append(make('small','未添加来源','hint'));
 sourceEdits.forEach((item,i)=>{
  const row=make('div',undefined,'sourceItem');
  const ed=choice('',()=>editSource(i),'sourceLabel linkBtn');
  ed.append(make('span',item.name+' · '+sourceTypes[item.kind]));ed.title=item.url;row.append(ed);
  const rm=choice('×',()=>{sourceEdits.splice(i,1);sourceLine();markEdited()},'dropSource textBtn');
  rm.title='移除此来源';rm.setAttribute('aria-label','移除 '+item.name);row.append(rm);list.append(row)
 })
}
function editSource(i){
 const old=sourceEdits[i]||{kind:'feed',name:'',url:''};
 dialog(i===undefined?'添加监测来源':'编辑监测来源','<label>类型<select id="sourceKind"><option value="feed">RSS / Atom</option><option value="sitemap">站点地图</option><option value="index">最新列表</option></select></label><label>备注名称<input id="sourceName" maxlength="60" placeholder="例如某天文机构"></label><label>公开网址<input id="sourceUrl" type="url" placeholder="https://…"></label><p class="hint">选择明确的订阅地址或最新文章页。仅在保存并检查后才会访问。</p><div class="buttons"><button id="sourceConfirm" class="primary">加入设置</button></div>');
 $('sourceKind').value=old.kind;$('sourceName').value=old.name;$('sourceUrl').value=old.url;
 click('sourceConfirm',()=>{
  let item={kind:$('sourceKind').value,name:$('sourceName').value.trim(),url:$('sourceUrl').value.trim()},parsed;
  try{parsed=new URL(item.url)}catch{throw Error('请填写完整网址。')}
  if(!/^https?:$/.test(parsed.protocol)||parsed.username||parsed.password)throw Error('只接受不含登录信息的公开 HTTP(S) 网址。');
  item.name||=parsed.hostname;
  if(i===undefined&&sourceEdits.length>=12)throw Error('最多添加 12 个来源。');
  if(sourceEdits.some((s,j)=>j!==i&&s.url===item.url))throw Error('此网址已在列表中。');
  if(i===undefined)sourceEdits.push(item);else sourceEdits[i]=item;
  sourceLine();markEdited();closeModal()
 })
}
function pushWords(values){
 const old=pieces($('watchTerms').value,/[\n]+/);
 $('watchTerms').value=[...new Set([...old,...values])].join('\n');markEdited()
}
function markEdited(){
 watchChanged=true;
 $('watchSave').disabled=false;
 $('watchReset').disabled=false;
 $('watchRun').disabled=true
}
function scheduleFields(){
 const daily=$('watchCadence').value==='daily';
 $('intervalField').hidden=daily;$('dailyFields').hidden=!daily;
 $('watchFullN').disabled=!$('autoFull').checked;
 $('fullHosts').disabled=!$('autoFull').checked
}
function populate(d){
 const c=d.config;
 $('wake').checked=c.enabled;$('watchInterval').replaceChildren(...d.intervals.map(n=>new Option(ranges[n],n)));
 $('watchCadence').value=c.cadence;$('watchDaily').value=c.dailyAt;$('watchZone').value=c.zone;
 $('watchOrder').value=c.order;
 $('watchAge').replaceChildren(...[...d.ageWindows,'yesterday'].map(n=>new Option(ageText[n],n)));
 $('watchAge').value=c.yesterday?'yesterday':c.ageDays;
 $('watchTop').max=d.maxCandidates;$('watchTop').value=c.maxCandidates;
 $('watchFullN').max=d.maxFull;$('watchFullN').value=c.fullLimit;
 $('watchUndated').checked=c.includeUnverified;$('papers').checked=c.crossref;
 $('watchInterval').value=c.interval;$('watchTerms').value=c.terms.join('\n');
 $('onlyHosts').value=c.domains.join(', ');$('fullHosts').value=c.fullHosts.join(', ');
 $('autoFull').checked=c.cacheFull;$('fullHosts').disabled=!c.cacheFull;
 if(c.search||c.crossref||c.cacheFull||c.proxy||c.domains.length)$('watchAdvanced').open=true;
 $('webSearch').checked=c.search;$('proxyMode').checked=c.proxy;
 setText('keyStatus',d.searchConfigured?'搜索只在启用后向 Brave 发送关键词及限定域名。':'未配置 Brave 密钥。RSS、站点地图与列表不受影响。');
 $('presetWords').replaceChildren(...Object.values(d.presets).map(p=>choice('+ '+p.name,()=>pushWords(p.terms))));
 $('presetSites').replaceChildren(...Object.values(d.exampleSources).map(p=>choice('+ '+p.name,()=>{
  if(sourceEdits.some(x=>x.url===p.url))return;
  if(sourceEdits.length>=12)throw Error('最多添加 12 个来源。');
  sourceEdits.push(clone(p));sourceLine();markEdited()
 })));
 sourceEdits=clone(c.sources);sourceLine();scheduleFields();watchChanged=false;$('watchSave').disabled=true;$('watchReset').disabled=true
}
function renderStatus(d){
 setText('suggestCount',d.suggestions.length);
 setText('lastWatch','上次：'+(fmtTime(d.lastRun,d.config.zone)||'未检查'));
 setText('nextWatch','下次：'+(fmtTime(d.nextRun,d.config.zone)||'未开启')+(d.nextRun?' · '+zones[d.config.zone]:''));
 $('watchRun').disabled=d.busy||watchChanged;
 setText('watchState',d.busy?'检查中…':watchChanged?'先保存设置':d.lastReport.new!==undefined?'本轮收录 '+d.lastReport.new+' 条 · 取正文 '+(d.lastReport.cached||0)+'/'+(d.lastReport.fullTried||0)+' 篇':'');
 const report=[...(d.lastReport.sources||[]).map(s=>s.name+'：'+(s.error||s.count+' 项')),...(d.lastReport.notes||[])];
 $('watchReport').hidden=!report.length;
 $('reportRows').replaceChildren(...report.map(text=>make('li',text)));
 $('navDot').hidden=!d.results.some(r=>r.status==='new');
 const channel=$('watchChannel').value;
 const isAcademic=r=>r.channel==='scholarly'||/(^|\.)(cas\.cn|ustc\.edu\.cn|iau\.org|nao\.ac\.jp|sciengine\.com|sagepub\.com|doi\.org)$/i.test(new URL(r.url).hostname);
 const hits=d.results.filter(r=>channel==='all'||(channel==='wechat'?r.channel==='wechat'||r.url.startsWith('https://mp.weixin.qq.com/'):isAcademic(r)));
 setText('watchCount',hits.length+' 条');
 const sig=d.config.zone+'|'+JSON.stringify(hits);
 if(sig===newsSig)return;
 newsSig=sig;
 const root=$('watchResults');root.replaceChildren();
 if(!hits.length){
  const placeholder=make('div',undefined,'watchEmpty');placeholder.innerHTML=ico;
  placeholder.append(make('h3','暂无可显示的线索'),make('p','添加关键词和来源后，点「立即检查」。'));root.append(placeholder);return
 }
 for(const r of hits){
  const card=make('article',undefined,'watchCard'),top=make('div',undefined,'line'),text=make('div');
  text.append(make('h3',r.title));
  const dt=r.sourceDate?(dates[r.dateKind]||'日期待核对')+' '+r.sourceDate.split('T')[0]:'发布日期未确认';
  const tag=r.channel==='wechat'?'公众号 · ':r.channel==='scholarly'?'期刊 · ':'';
  const meta=make('p',tag+r.site+' · '+dt+' · 本机收录 '+fmtTime(r.foundAt,d.config.zone),'watchMeta');
  if(r.sourceDate)meta.title='来源记录：'+r.sourceDate;
  text.append(meta);
  let state=r.status==='imported'?'已导入':r.status==='reviewed'?'已看':r.cached?'有正文':r.fetchStatus==='blocked'?'正文未取到':r.fetchStatus==='pending'?'待取正文':'仅线索';
  const badge=make('span',state,'state '+(r.status!=='new'?'taken':r.cached?'cached':r.fetchStatus==='blocked'?'blocked':''));
  if(r.fetchError)badge.title=r.fetchError;
  top.append(text,badge);card.append(top);
  if(r.snippet&&r.snippet!==r.title)card.append(make('p',r.snippet,'excerpt'));
  if(r.fetchError)card.append(make('p',r.fetchError,'excerpt'));
  else if(r.channel==='wechat'&&!r.cached)card.append(make('p','公开原链接。遇到站点限制请在微信打开；获授权的本地文件可在排版页导入。','excerpt'));
  const foot=make('footer'),tags=make('div',undefined,'badges'),ops=make('div',undefined,'actions');
  for(const term of r.terms.slice(0,9))tags.append(make('span',term));
  ops.append(choice(r.doi?'打开 DOI':'打开原文',()=>api('watch-open',{id:r.id})));
  if(r.dateEvidence&&r.dateEvidence!==r.url)ops.append(choice('核对日期',()=>api('watch-open-date',{id:r.id})));
  ops.append(choice(r.status==='new'?'标为已看':'移回待处理',async()=>{await api('watch-mark',{id:r.id,status:r.status==='new'?'reviewed':'new'});await refreshWatch()}));
  if(!r.metadataOnly)ops.append(choice(r.cached?'导入正文':'读取并导入',async()=>{
   if(!r.cached&&!confirmAction('仅查询这个公开原页，遵守站点访问限制。取到正文后加入排版队列，不会发送或发布。继续？'))return;
   const data=await api('watch-import',{id:r.id,confirmed:!r.cached});
   addRows([data]);await api('watch-mark',{id:r.id,status:'imported'});activate(false);toast('已加入排版队列，请按原文校对。')
  },'primary'));
  foot.append(tags,ops);card.append(foot);root.append(card)
 }
}
async function refreshWatch(initialize=false){
 const ticket=++lastPoll;
 const d=await api('watch-status',{all:$('watchScope').value==='all'});
 if(ticket!==lastPoll)return;
 if(initialize||(!watchChanged&&d.revision!==watchData?.revision))populate(d);
 if(watchChanged&&watchData&&d.revision!==watchData.revision){
  setText('watchSubtitle','设置在另一窗口有修改，请撤销未保存的内容后重新编辑。');
 }else setText('watchSubtitle','公众号查新推荐 WorkBuddy；先收线索，再决定是否做成稿。');
 if(!watchChanged)watchData=d;else watchData={...d,revision:watchData.revision};
 renderStatus(d)
}
function activate(isWatch){
 watchOpen=isWatch;document.body.classList.toggle('watching',isWatch);
 $('watchPage').hidden=!isWatch;$('composition').hidden=isWatch;
 for(const [name,on] of [['navWatch',isWatch],['navCompose',!isWatch]]){
  const b=$(name);b.classList.toggle('on',on);b.setAttribute('aria-pressed',on)
 }
 if(isWatch)refreshWatch(!watchData).catch(e=>toast(e.message))
}
click('navWatch',()=>activate(true));click('navCompose',()=>activate(false));
click('sourceAdd',()=>editSource());click('watchRun',async()=>{await api('watch-run');await refreshWatch();toast('已开始检查。')});
for(const field of ['wake','watchCadence','watchInterval','watchDaily','watchZone','watchOrder','watchTop','watchAge','watchFullN','watchUndated','watchTerms','onlyHosts','webSearch','papers','autoFull','fullHosts','proxyMode']){
 $(field).oninput=()=>{scheduleFields();markEdited()}
}
$('watchScope').onchange=run(()=>refreshWatch());$('watchChannel').onchange=run(()=>refreshWatch());
click('morningPreset',()=>{
 $('watchCadence').value='daily';$('watchDaily').value='08:30';$('watchZone').value='windows';
 $('watchOrder').value='newest';$('watchTop').value=6;$('watchAge').value='7';$('watchFullN').value=3;
 pushWords(Object.values(watchData.presets).flatMap(p=>p.terms));scheduleFields();toast('已填 08:30、近 7 天、最新 6 条及中日英词组。请选来源后保存。')
});
click('watchReset',()=>refreshWatch(true));
click('watchSave',async()=>{
 const c={enabled:$('wake').checked,interval:Number($('watchInterval').value),terms:pieces($('watchTerms').value,/[\n]+/),
          cadence:$('watchCadence').value,dailyAt:$('watchDaily').value,zone:$('watchZone').value,
          order:$('watchOrder').value,maxCandidates:$('watchTop').valueAsNumber,fullLimit:$('watchFullN').valueAsNumber,
          ageDays:$('watchAge').value==='yesterday'?0:Number($('watchAge').value),yesterday:$('watchAge').value==='yesterday',
          includeUnverified:$('watchUndated').checked,crossref:$('papers').checked,
          sources:sourceEdits,domains:pieces($('onlyHosts').value),fullHosts:pieces($('fullHosts').value),
          cacheFull:$('autoFull').checked,search:$('webSearch').checked,proxy:$('proxyMode').checked};
 if(c.crossref&&!watchData.config.crossref&&!confirmAction('Crossref 查新会按轮次发送一个关键词和日期范围，只取期刊元数据，不取论文全文，无需密钥。确认启用？'))return;
 if(c.search&&!watchData.config.search&&!confirmAction('将关键词和限定域名发送给 Brave 搜索 API，按该服务条款使用并可能计费。确认启用？'))return;
 if(c.cacheFull&&(!watchData.config.cacheFull||c.fullHosts.join(',')!==watchData.config.fullHosts.join(','))&&!confirmAction('允许自动读取名单内匹配线索的公开正文。按「每轮最多取正文」设置，遵守 robots、站点访问限制，不尝试登录或绕过付费；资料存本机。确认启用？'))return;
 if(c.proxy&&!watchData.config.proxy&&!confirmAction('允许本机已有回环代理为指定来源访问 HTTPS，不继承登录信息。确认启用？'))return;
 const checked=await api('watch-settings',{config:c,revision:watchData.revision});
 watchChanged=false;watchData=checked;await refreshWatch(true);toast('监测设置已保存。')
});
click('suggestWords',async()=>{
 if(watchChanged)throw Error('请先保存设置，再审核建议。');
 const d=await api('watch-status');
 dialog('待审关键词','<p class="hint">Agent 提议不会直接启用。勾选需加入关键词的项目，其余保留待审。</p><div id="suggestItems"></div><label>增加建议<textarea id="suggestNew" placeholder="每行一个词，只进入待审列表"></textarea></label><div class="buttons"><button id="queueSuggest">加入待审</button><button id="skipSuggest">忽略所选</button><button id="acceptSuggest" class="primary">采纳所选</button></div>');
 const area=$('suggestItems');
 for(const s of d.suggestions){
  const label=make('label',undefined,'check'),ck=make('input');ck.type='checkbox';ck.value=s.term;
  label.append(ck,make('span',s.term+' · '+s.origin));area.append(label)
 }
 if(!d.suggestions.length)area.append(make('small','暂无建议。','hint'));
 click('queueSuggest',async()=>{const vals=pieces($('suggestNew').value);if(!vals.length)throw Error('请填入建议词。');await api('watch-suggest',{terms:vals});closeModal();await refreshWatch();toast('建议已加入待审。')});
 for(const [id,k] of [['skipSuggest','no'],['acceptSuggest','yes']])click(id,async()=>{
  const vals=all('input:checked',area).map(n=>n.value);
  if(!vals.length)throw Error('先勾选需要处理的词。');
  await api('watch-review-terms',{[k]:vals});closeModal();await refreshWatch(true);toast(k==='yes'?'所选词已加入监测。':'已移除所选建议。')
 });
});
window.starletterHelp=()=>dialog('使用帮助','<details open><summary>排版与交付</summary><ul><li>拖入文件，或粘贴链接。扫描版 PDF 请先 OCR。</li><li>检查断行和图源，选样式或从参考稿提取。保存模板或工作稿，可继续编辑。</li><li>复制排版后到公众号正文粘贴，校对手机预览。星笺不登录、不保存线上草稿、不发布。</li></ul></details><details '+(watchOpen?'open':'')+'><summary>关键词监测</summary><ul><li>每行一个关键词。天文学史、天文历法有中日英词组，按需删改。Agent 的建议需手动采纳。</li><li>「网页搜索」默认推荐 WorkBuddy，仍可切换其他 Agent。复制只是交接：云端回 JSON、本地仅按授权写入，不能读取受限微信全文。</li><li>优先添加 RSS / Atom。站点地图只读取指定子地图，最新列表只查同站单页。定时与立即检查使用同一组已保存设置。</li><li>默认保存线索。按名单选择自动取公开正文，遵守 robots、访问限制和每轮预算。原页、署名和转发许可须人工核对。</li><li>每日时间按所选时区。关闭窗口后，只有仍运行的「监测值守.cmd」会继续检查。电脑休眠或关机时不执行，恢复后至多补一轮。</li></ul></details><details><summary>导读、模型与网页限制</summary><ul><li>AI 建议需确认采用。确认调用远端模型时才发送本篇前 12,000 字。</li><li>无内容、验证页或版权受限时，请打开原页。只有你确认，才把允许读取的正文纳入排版。</li></ul></details>');
click('preferences',()=>{
 dialog('设置','<h3>外观</h3><div class="settingsRows"><label><input type="radio" name="starAppearance" value="system">跟随系统</label><label><input type="radio" name="starAppearance" value="light">浅色</label><label><input type="radio" name="starAppearance" value="dark">深色</label></div><hr><h3>关于</h3><p>星笺 · '+esc(config.version||watchData?.version||'')+'</p><p class="msg">如使用此工作流请注明「星笺」</p><p class="hint">源代码许可证：AGPL-3.0-only</p>');
 for(const r of all('[name=starAppearance]')){
  r.checked=r.value===themeChoice;
  r.onchange=run(async()=>{const saved=await api('preference',{theme:r.value});window.starletterTheme(saved.theme)})
 }
});
setInterval(()=>{if(watchOpen)refreshWatch().catch(()=>{})},4000);

async function webSearchDialog(){
 dialog('网页搜索','<div class="segments"><button id="searchFind" class="on">搜索</button><button id="searchImport">导入结果</button><button id="searchOne">手动记一条</button></div><div id="webSearchPanel"></div>');
 const load=mode=>{
  const p=$('webSearchPanel');
  for(const [k,i] of [['searchFind',0],['searchImport',1],['searchOne',2]])$(k).classList.toggle('on',mode===i)
  if(mode===0){
   p.innerHTML='<div class="fieldPair"><label>范围<select id="queryScope"><option value="wechat">公众号公开文章</option><option value="cn">中文学术站点</option><option value="intl">国际学术站点</option><option value="web">全网公开网页</option><option value="all">公众号与学术（交给 Agent）</option></select></label><label>交给<select id="queryAgent"><option value="workbuddy">WorkBuddy（推荐）</option><option value="codex">Codex</option><option value="antigravity">Antigravity</option><option value="deepseek">DeepSeek Harness</option><option value="generic">其他 Agent</option></select></label></div><label>检索词（可选）<input id="queryWords" placeholder="例如 客星，授时历"></label><label id="buddyModeLabel">用途<select id="buddyMode"><option value="instant">查一次</option><option value="local-daily">本地定时提示词</option><option value="cloud-daily">云端定时提示词</option></select></label><p class="msg" id="agentHandoffHint" aria-live="polite"></p><details id="workBuddyHelp"><summary>WorkBuddy 怎么用</summary><p class="hint">查一次就粘贴到普通对话。每天查则在 WorkBuddy 的「定时任务」里自己新建，选择本地或云端、设置时刻，先按「立即运行」试一次。云端只回 JSON、不能直接访问星笺电脑。</p><p class="hint"><a href="https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Automation-Guide" target="_blank" rel="noopener noreferrer">查看 WorkBuddy 官方定时说明 ↗</a></p></details><div class="buttons"><button id="toBing">在 Bing 搜索</button><button id="searchCopy" class="primary">复制给 WorkBuddy</button></div><textarea id="webTaskText" readonly aria-label="Agent 检索任务" hidden></textarea>';
   const names={workbuddy:'WorkBuddy',codex:'Codex',antigravity:'Antigravity',deepseek:'DeepSeek Harness',generic:'Agent'};
   const args=()=>({scope:$('queryScope').value,keywords:$('queryWords').value.trim(),
                         agent:$('queryAgent').value,mode:$('queryAgent').value==='workbuddy'?$('buddyMode').value:'instant'});
   function update(){
    const {agent,mode,scope}=args(),buddy=agent==='workbuddy',t=$('webTaskText');
    $('buddyModeLabel').hidden=!buddy;$('workBuddyHelp').hidden=!buddy;
    $('toBing').disabled=scope==='all';
    setText('searchCopy','复制给 '+names[agent]);
    const note=mode==='cloud-daily'?'云端只能交付 JSON；回星笺手动导入。复制不会创建任务。':
               mode==='local-daily'?'本地客户端须运行。仅在你授权工作目录及终端时才可直接回写线索；复制不会创建任务。':
               buddy?'推荐用 WorkBuddy 找公众号公开线索。是否可用取决于客户端和任务权限，不代表能读取受限全文。':
               '也可使用此 Agent 已启用的公开搜索；把 JSON 带回，星笺只导入线索。';
    setText('agentHandoffHint',note);t.hidden=true;t.value='';setText('modalMsg','')
   }
   for(const id of ['queryScope','queryAgent','buddyMode'])$(id).onchange=update;
   $('queryWords').oninput=update;update();
   click('toBing',async()=>{await api('watch-bing',args());setText('modalMsg','已打开默认浏览器。')});
   click('searchCopy',async()=>{
    const picked=args(),r=await api('watch-search-task',picked);const t=$('webTaskText');t.hidden=false;t.value=r.task;
    try{await navigator.clipboard.writeText(r.task);setText('modalMsg','已复制。请粘贴到 '+names[picked.agent]+'，星笺不会启动或配置它。')}
    catch{t.select();setText('modalMsg','请按 Ctrl+C 复制已选中的检索任务。')}
   });
  }else if(mode===1){
   p.innerHTML='<label>Agent 返回的线索 JSON<textarea id="webResultsText" placeholder="粘贴搜索结果，或选一个 JSON 文件"></textarea></label><p class="hint">只导入公开原始链接和元数据，再按当前日期、排序和篇数设置去重收录。导入当下不读取正文。</p><input id="webJsonFile" type="file" accept=".json" hidden><div class="buttons"><button id="webJsonPick">选择 JSON</button><button id="webJsonImport" class="primary">导入线索</button></div>';
   click('webJsonPick',()=>$('webJsonFile').click());
   $('webJsonFile').onchange=run(async()=>{const f=$('webJsonFile').files[0];if(!f)return;if(f.size>400000)throw Error('文件超过 400 KB。');$('webResultsText').value=await f.text()});
   click('webJsonImport',()=>pushWebData($('webResultsText').value));
  }else{
   p.innerHTML='<p class="hint">可从微信「搜一搜」找到文章后复制公开链接，只记录线索。发布日期写原文标注的日期，不确定则留空。</p><label>文章标题<input id="sourceOneTitle" maxlength="280"></label><label>公开原文链接<input id="sourceOneUrl" type="url" maxlength="4096"></label><div class="fieldPair"><label>公众号 / 机构<input id="sourceOnePublisher" maxlength="100"></label><label>发布日期（可空）<input id="sourceOneDate" type="date"></label></div><div class="buttons"><button id="sourceOneSave" class="primary">收录线索</button></div>';
   click('sourceOneSave',()=>{const u=$('sourceOneUrl').value.trim(),p=$('sourceOneDate').value;
      return pushWebData({version:1,kind:'starletter-search',via:'manual',articles:[{url:u,title:$('sourceOneTitle').value.trim(),publisher:$('sourceOnePublisher').value.trim(),published:p,dateEvidence:p?u:''}]})});
  }
 };
 for(const [k,i] of [['searchFind',0],['searchImport',1],['searchOne',2]])click(k,()=>load(i));load(0);
}
async function pushWebData(results){
 const r=await api('watch-add-results',{results});
 if(!r.new){setText('modalMsg',r.matched?'没有选中新的线索。请检查是否重复、日期是否已确认或符合筛选。':'没有符合限定域名和公开原链接规则的线索。');return}
 closeModal();await refreshWatch();toast('已收录 '+r.new+' 条线索'+(r.skipped?'；跳过 '+r.skipped+' 条无效或范围外链接':'')+'。')
}
click('webDiscover',webSearchDialog);
