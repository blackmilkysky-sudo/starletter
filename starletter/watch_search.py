"""Search with an official API or give a reviewed task to an agent/browser."""
from datetime import date, timedelta
from urllib.parse import urlencode, urlsplit, urlunsplit, parse_qsl
import json, re, ipaddress
from . import network, watch_sources as src, watch_policy as policy

WECHAT='mp.weixin.qq.com'
DOMAINS_ACADEMIC=('ihns.cas.cn','www.nao.ac.jp','sciengine.com','iau.org','faculty.ustc.edu.cn','journals.sagepub.com')
CROSSREF='https://api.crossref.org/works'
SEARCH_KIND='starletter-search'

SEARCH_GROUPS=(
    ('公众号文章',(WECHAT,),('天文学史','古代历法','客星')),
    ('中文学术动态',('ihns.cas.cn','faculty.ustc.edu.cn','sciengine.com'),('天文学史','历法','古星图')),
    ('国际学术动态',('iau.org','journals.sagepub.com','nao.ac.jp'),('history of astronomy','lunisolar calendar','暦法')),
)

def query_terms(terms):
    clean=[re.sub(r'["<>{}\r\n]', '', t).strip()[:60] for t in terms]
    return list(dict.fromkeys(x for x in clean if x))[:5]

def plans(config,now,override='',scope='wechat'):
    overrides=[x.strip() for x in re.split(r'[,，\n]+',override) if x.strip()]
    saved=config.get('terms',[])
    if scope=='web':
        words=query_terms(overrides or saved or ['天文学史','古代历法','history of astronomy'])
        domains=config.get('domains',[])
        q=' OR '.join('"'+x+'"' for x in words)
        if domains:q='('+q+') ('+' OR '.join('site:'+x for x in domains)+')'
        return [{'label':'公开网页','domains':domains,'terms':words,'query':q}]
    chosen=[]
    for i,(label,domains,defaults) in enumerate(SEARCH_GROUPS):
        if scope=='wechat' and i!=0 or scope=='cn' and i!=1 or scope=='intl' and i!=2:continue
        allowed=config.get('domains',[])
        if allowed:
            domains=tuple(d for d in domains if src.host_allowed(d,allowed) or any(src.host_allowed(a,[d]) for a in allowed))
        if not domains:continue
        # Use the user's applicable words first, then fill gaps with
        # domain-specific terms. Do not replace the user query with a catchall.
        def fits(t):
            cjk=bool(re.search(r'[\u3400-\u9fff]',t))
            kana=bool(re.search(r'[\u3040-\u30ff]',t))
            return (kana or not cjk) if i==2 else cjk and not kana
        words=query_terms(overrides or [t for t in saved if fits(t)]+list(defaults))
        q=' OR '.join('"'+x+'"' for x in words)
        sites=' OR '.join('site:'+x for x in domains)
        if q and sites:
            chosen.append({'label':label,'domains':list(domains),'terms':words,
                           'query':'('+q+') ('+sites+')'})
    return chosen

def bing_url(params):
    q=params.get('query','')
    return 'https://www.bing.com/search?'+urlencode({'q':q})

def direct_url(url):
    candidate=src.clean_url(url)
    if not candidate:return ''
    p=urlsplit(candidate);host=src.host(candidate)
    try:ipaddress.ip_address(host)
    except ValueError:
        if '.' not in host or re.fullmatch(r'[\d.]+',host):return ''
    else:return ''
    if host in ('bing.com','www.bing.com','google.com','www.google.com','www.sogou.com','weixin.sogou.com') or host.endswith(('.local','.internal','.localhost','.lan','.test')):
        return ''
    if host==WECHAT:
        parts=[(k,v) for k,v in parse_qsl(p.query) if k in ('__biz','mid','idx','sn')]
        if re.fullmatch(r'/s/[A-Za-z0-9_\-]+/?',p.path):
            return 'https://mp.weixin.qq.com'+p.path.rstrip('/')
        if p.path in ('/s','/s/') and {'__biz','mid','idx','sn'}<={k for k,_ in parts}:
            return 'https://mp.weixin.qq.com/s?'+urlencode(sorted(parts))
        return ''
    if any(k.casefold() in ('access_token','signature','auth','password','session','token','key','auth_token') for k,_ in parse_qsl(p.query)):
        return ''
    return urlunsplit(p)

AGENTS={'generic':'已授权的 Agent','workbuddy':'WorkBuddy','codex':'Codex',
        'antigravity':'Antigravity','deepseek':'DeepSeek Harness'}
MODES=('instant','local-daily','cloud-daily')

def task_text(config,now,override='',scope='all',agent='generic',mode='instant'):
    if not isinstance(agent,str) or agent not in AGENTS or mode not in MODES:
        raise ValueError('未知的检索交接选项。')
    if agent!='workbuddy' and mode!='instant':
        raise ValueError('本模板只为 WorkBuddy 提供本地／云端定时选项。')
    selected=plans(config,now,override,scope)
    if not selected:raise ValueError('这个搜索范围与已限域名不重合，请切换范围或检查设置。')
    low,high=policy.criteria(config,now)
    sample={"version":1,"kind":SEARCH_KIND,"articles":[
        {"title":"样例（替换为真实标题）","url":"https://example.org/article",
         "publisher":"刊物／公众号／机构","published":"YYYY-MM-DD",
         "dateEvidence":"https://example.org/article","note":"一句自己的说明，不复制原文。"}]}
    n=config['maxCandidates']; direction='新→旧' if config['order']=='newest' else '旧→新'
    dates=(str(low) if low else '不限起始')+' ～ '+str(high)
    delivery=''
    intro='请用你所在产品已启用的官方公开网页搜索给「天文学史研究」编辑找线索。'
    if agent!='generic':
        intro='请在 '+AGENTS[agent]+' 用当前任务已授权的公开搜索给「天文学史研究」编辑找线索。如果当前任务不能联网检索，请说明并停止。'
    if agent=='workbuddy':
        intro+='若当前版本和此任务可用公众号信源搜索，可优先用来找公开文章；否则用公开网页搜索。'
    if mode!='instant':
        zone={'windows':'已确认的 Windows 系统时区','cn':'UTC+08:00','jp':'UTC+09:00','utc':'UTC'}[config['zone']]
        if mode=='cloud-daily' and config['zone']=='windows':
            zone='编辑在 WorkBuddy 任务中明确指定的时区（例如 UTC+08:00；勿用云端主机时区推测）'
        span='昨天' if config['yesterday'] else '今天' if config['ageDays']==1 else ('近 '+str(config['ageDays'])+' 个自然日（含今天）' if config['ageDays'] else '截至当天，不限起始日')
        dates='每次执行时按 '+zone+' 重新计算「'+span+'」；时区无法确认就先请编辑确认'
        if mode=='local-daily':
            delivery=('\n如果编辑已明确授权把结果写入星笺工作区并运行该工作区的终端：'
                      '可在该工作区的 local/incoming 子目录新存一份 UTF-8 JSON，文件名带日期与时间且不覆盖历史文件；'
                      '然后在已授权的星笺工作区运行 .\\start.cmd --watch-add-results "该 JSON 的路径"。'
                      '这只登记线索，不打开公众号、不修改定时设置。没有权限、执行受阻或导入失败时，直接交付 JSON 供人工导入；不要申请全盘权限。')
        else:
            delivery=('\n云端执行只在对话中交付 JSON。不要读取、写入或上传本机文件，也不要调用本机星笺或终端；'
                      '由编辑回到星笺的「网页搜索 → 导入结果」手动粘贴或选文件。')
    elif agent=='workbuddy':
        delivery='\n只交付 JSON；在星笺「网页搜索 → 导入结果」审核后导入。无需分享本机目录、微信账号或浏览器登录信息。'
    return (intro+'不要登录、模拟微信客户端、'
            '绕过反爬或付费墙，不读任何私聊。按下列检索式分组查找，并打开可读取的来源页核对。禁止页可保留原文链接作为线索。'
            '不要使用检索摘要日期充当发布时间。时间精确到日或附完整 ISO 时间和时区；只找到年份、更新日期或无法核实就留空，'
            '「dateEvidence」只填标注发布日期的公开原始页面。只返回公开文章原始链接，不用搜索跳转链接、短链或会话地址。'
            '学术新闻优先期刊、DOI、研究机构，区分报道、论文、预印本、讲座。公众号文章用公开的 mp.weixin.qq.com/s 链接。'
            '只写自己的简短说明，不搬运全文，不发送或发布任何内容。\n'
            +'\n'.join(x['label']+'：'+x['query'] for x in selected)
            +'\n目标日期（监测时区）：'+dates+'；'
            +'按可核对发布时间'+direction+'，最多 '+str(n)+' 条。'
            +('可以附少量日期未确认的线索，需留空日期。' if config['includeUnverified'] else '日期不能核实的条目不要收录。')
            +delivery+'\n返回下列结构的 JSON，不要 Markdown。不要输出样例、凭据或私人网址：\n'+json.dumps(sample,ensure_ascii=False,indent=2))

def parse_handoff(value):
    if isinstance(value,str):
        if len(value.encode())>400000:raise ValueError('搜索结果文件请控制在 400 KB 内。')
        val=value.strip()
        if val.startswith(chr(96)*3):
            val=re.sub(r'^\x60{3}(?:json)?\s*|\s*\x60{3}$','',val,flags=re.I)
        try:value=json.loads(val)
        except (ValueError,TypeError) as e:raise ValueError('请粘贴 Agent 回传的结果 JSON。') from e
    if not isinstance(value,dict) or value.get('version')!=1 or value.get('kind')!=SEARCH_KIND:
        raise ValueError('只支持 version: 1、kind: starletter-search 的检索结果。')
    rows=value.get('articles')
    if not isinstance(rows,list) or len(rows)>120:raise ValueError('搜索结果最多 120 条。')
    out=[];bad=0
    for x in rows:
        if not isinstance(x,dict):bad+=1;continue
        def txt(k,n):return x[k][:n] if isinstance(x.get(k),str) else ''
        u=direct_url(txt('url',4096))
        if not u or not txt('title',360).strip():
            bad+=1;continue
        d=txt('published',40).strip()
        evidence=direct_url(txt('dateEvidence',4096))
        # Date provenance must point back to this exact original article (or
        # the DOI as canonical URL); no browse is done on import.
        if d and evidence and src.normalized(evidence)==src.normalized(u) and re.fullmatch(
                r'\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2}))?',d):
            d=src.parse_date(d)
        else:d=''
        row=src.link(u,txt('title',360),d,'verified' if d else '',txt('note',500),
                     txt('publisher',120),'手动登记' if value.get('via')=='manual' else 'Agent 公开检索')
        if row:
            row['dateEvidence']=evidence if d else ''
            row['channel']='wechat' if src.host(u)==WECHAT else 'agent'
            out.append(row)
        else:bad+=1
    return out,bad

def crossref(terms,config,now,fetch=None):
    word=' '.join(query_terms(terms)[:1])
    if not word:return []
    lo,hi=policy.criteria(config,now)
    query={'query.bibliographic':word,'rows':20,
           'select':'DOI,title,published,published-online,published-print,container-title,publisher,type'}
    filters=['type:journal-article','until-pub-date:'+str(hi)]
    if lo:filters.append('from-pub-date:'+str(lo))
    query['filter']=','.join(filters)
    raw,_,_=(fetch or network.fetch)(CROSSREF+'?'+urlencode(query),kinds=('application/json',),limit=850000,redirects=False)
    payload=json.loads(raw)
    out=[]
    for x in payload.get('message',{}).get('items',[])[:20]:
        doi=x.get('DOI','')
        if not re.fullmatch(r'10\.\d{4,9}/[!-~]{1,190}',doi,re.I):continue
        loc='https://doi.org/'+doi
        title=(x.get('title') or [''])[0]
        name=(x.get('container-title') or [''])[0] or x.get('publisher','')
        stamp=''
        for label in ('published-online','published','published-print'):
            parts=(x.get(label,{}).get('date-parts') or [[]])[0]
            if len(parts)!=3:continue
            try:stamp=date(*parts).isoformat();break
            except (TypeError,ValueError):continue
        r=src.link(loc,title,stamp,'crossref' if stamp else '',site=name,feed='Crossref 期刊元数据')
        if r and r['title']:
            r.update(doi=doi,channel='scholarly',metadataOnly=True,dateEvidence=loc if stamp else '')
            out.append(r)
    return out
