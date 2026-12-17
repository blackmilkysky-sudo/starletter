"""Persisted, opt-in public article watch and a shared GUI/CLI scheduler."""
from __future__ import annotations
from pathlib import Path
from contextlib import contextmanager
from hashlib import sha256
from datetime import datetime,timezone
import time,sqlite3,threading,json,re,secrets
from . import style, ingest, network, watch_sources as src, watch_policy as policy, watch_search as query

VERSION='1.5.0'
INTERVALS=(15,30,60,180,360,720,1440,10080)
MAX_RESULTS=400
MAX_CACHED=120
MAX_SOURCES=12
MIN_MANUAL_GAP=60
LEASE_SECONDS=1800
DEFAULT={'enabled':False,'interval':360,'terms':[],'sources':[],'domains':[],'fullHosts':[],
         'cacheFull':False,'search':False,'crossref':False,'proxy':False,**policy.DEFAULTS}

def dumps(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def iso(t):return datetime.fromtimestamp(t,timezone.utc).isoformat(timespec='seconds') if t else None
def string(v,n):return ingest.single(v)[:n] if isinstance(v,str) else ''
def terms(v,cap=65):
    if not isinstance(v,list):raise ValueError('关键词需要是字符串列表。')
    out=[];seen=set()
    for raw in v:
        t=string(raw,65); norm=src.norm_text(t)
        if len(t)<2 or norm in seen:continue
        seen.add(norm);out.append(t)
        if len(out)>cap:raise ValueError(f'关键词最多 {cap} 个，请先精简。')
    return out
def domains(v,cap=20):
    result=[]
    if not isinstance(v,list):raise ValueError('域名设置无效。')
    for x in v:
        if not isinstance(x,str):raise ValueError('域名格式无效。')
        d=x.strip().lower().strip('.')
        if not d:continue
        try:d=d.encode('idna').decode('ascii')
        except UnicodeError:raise ValueError('域名格式无效。')
        if len(d)>253 or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}',d):
            raise ValueError('只填域名，不含协议、路径、IP 地址或通配符。')
        if d.endswith(('.local','.localhost','.test','.internal','.lan')):raise ValueError('不支持内网域名。')
        if d not in result:result.append(d)
    if len(result)>cap:raise ValueError(f'最多填写 {cap} 个域名。')
    return result

def validate(v):
    if not isinstance(v,dict):raise ValueError('监测设置格式无效。')
    cfg={**DEFAULT,**policy.checked(v)}
    for k in ('enabled','search','crossref','cacheFull','proxy'):cfg[k] = v.get(k) is True
    interval=v.get('interval',360)
    if type(interval)!=int or interval not in INTERVALS:raise ValueError('请选择可用的巡检间隔。')
    cfg['interval']=interval
    cfg['terms']=terms(v.get('terms',[]))
    cfg['domains']=domains(v.get('domains',[]),4 if cfg['search'] else 20)
    cfg['fullHosts']=domains(v.get('fullHosts',[]),12)
    if cfg['cacheFull'] and not cfg['fullHosts']:raise ValueError('开启自动取正文前，请填写允许的域名。')
    rows=v.get('sources',[])
    if not isinstance(rows,list) or len(rows)>MAX_SOURCES:raise ValueError('每组最多 12 个来源。')
    cfg['sources']=[]; seen=set()
    for x in rows:
        if not isinstance(x,dict) or x.get('kind') not in src.TYPES:raise ValueError('来源类型无效。')
        u=src.clean_url(x.get('url'))
        if not u:raise ValueError('来源需填写不含凭据的完整公开 HTTP(S) 网址。')
        if u in seen:continue
        seen.add(u)
        if cfg['domains'] and not src.host_allowed(src.host(u),cfg['domains']):raise ValueError('来源与限定域名不一致：'+src.host(u))
        cfg['sources'].append({'kind':x['kind'],'url':u,'name':string(x.get('name'),60) or src.host(u)})
    if cfg['enabled'] and (not cfg['terms'] or not(cfg['sources'] or cfg['search'] or cfg['crossref'])):
        raise ValueError('开启定时前，至少需要一个关键词和一个来源。')
    return cfg

class Engine:
    def __init__(self,path=None,clock=None,reader_factory=src.Reader,search=None,scholarly=query.crossref):
        self.path=Path(path) if path else None
        self.clock=clock or time.time
        self.reader=reader_factory
        self.search=search
        self.crossref=scholarly

    @contextmanager
    def db(self,immediate=False):
        p=self.path or style.LOCAL/'watch.sqlite3'
        p.parent.mkdir(parents=True,exist_ok=True)
        c=sqlite3.connect(p,timeout=12)
        try:
            c.row_factory=sqlite3.Row
            c.execute('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,value TEXT NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS results (id TEXT PRIMARY KEY,first REAL NOT NULL,status TEXT NOT NULL,data TEXT NOT NULL,cached TEXT)')
            if immediate:c.execute('BEGIN IMMEDIATE')
            yield c
            if c.in_transaction:c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    @staticmethod
    def get(c,key,default=None):
        row=c.execute('SELECT value FROM meta WHERE key=?',(key,)).fetchone()
        return json.loads(row['value']) if row else default

    @staticmethod
    def set(c,key,value):
        c.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',(key,dumps(value)))

    def config(self,c):
        return {**DEFAULT,**self.get(c,'cfg',{})}

    def snapshot(self,archive=False):
        with self.db() as c:
            cfg=self.config(c); lease=self.get(c,'lease',{})
            last=self.get(c,'last',0); now=self.clock();due=self.get(c,'next',0)
            if cfg['cadence']=='daily':
                slot,next_slot=policy.daily_slot(now,cfg)
                due=now if slot>self.get(c,'lastDaily','') else next_slot
            sql='SELECT id,first,status,data,cached IS NOT NULL AS has FROM results'
            if not archive:sql+=" WHERE status='new'"
            hits=[]
            for x in c.execute(sql+' ORDER BY first DESC,rowid DESC LIMIT 400'):
                hits.append({**json.loads(x['data']),'id':x['id'],'foundAt':iso(x['first']),
                            'status':x['status'],'cached':bool(x['has'])})
            return dict(config=cfg,version=VERSION,revision=self.get(c,'rev',0),
                        busy=lease.get('end',0)>self.clock(),lastRun=iso(last),
                        nextRun=iso(due) if cfg['enabled'] else None,
                        lastReport=self.get(c,'report',{}),suggestions=self.get(c,'suggestions',[]),
                        results=policy.choose(hits,cfg,now,filter_age=False),presets=src.PRESETS,exampleSources=src.SOURCES,
                        searchConfigured=bool(src.brave_key()),intervals=INTERVALS,ageWindows=policy.WINDOWS,
                        maxCandidates=policy.MAX_SELECT,maxFull=policy.MAX_FULL,lastDaily=self.get(c,'lastDaily',''),
                        searchPlan=query.plans(cfg,now,scope='all'))

    def configure(self,conf,rev=None):
        config=validate(conf)
        with self.db(True) as c:
            oldrev=self.get(c,'rev',0)
            if rev is not None and oldrev!=rev:raise ValueError('设置已在另一个窗口修改；请刷新后重试。')
            old=self.config(c); due=self.get(c,'next',0)
            self.set(c,'cfg',config);self.set(c,'rev',oldrev+1)
            if config['enabled']:
                if config['cadence']=='daily':
                    if not old['enabled'] or old['cadence']!='daily' or any(old[k]!=config[k] for k in ('dailyAt','zone')):
                        # Turning daily monitoring on does not backfill an earlier elapsed slot.
                        self.set(c,'lastDaily',policy.daily_slot(self.clock(),config)[0])
                elif not old['enabled'] or old['cadence']!='interval':due=self.clock()
                elif old['interval']!=config['interval']:due=self.clock()+config['interval']*60
                self.set(c,'next',due)
            if not config['cacheFull'] or any(d not in config['fullHosts'] for d in old['fullHosts']):
                if not config['cacheFull']:
                    c.execute('UPDATE results SET cached=NULL WHERE cached IS NOT NULL')
                else:
                    for hit in c.execute('SELECT id,data FROM results WHERE cached IS NOT NULL').fetchall():
                        if not src.host_allowed(src.host(json.loads(hit['data'])['url']),config['fullHosts']):
                            c.execute('UPDATE results SET cached=NULL WHERE id=?',(hit['id'],))
        return self.snapshot()

    def suggest(self,values,origin):
        pool=terms(values,35)
        with self.db(True) as c:
            old=self.get(c,'suggestions',[]);cfg=self.config(c)
            have={src.norm_text(x) for x in cfg['terms']+[t['term'] for t in old]}
            for t in pool:
                if src.norm_text(t) not in have:old.append({'term':t,'origin':string(origin,40) or 'Agent'})
            self.set(c,'suggestions',old[:65])
        return self.snapshot()

    def decide(self,accepted,rejected):
        yes={src.norm_text(t) for t in terms(accepted)}
        no={src.norm_text(t) for t in terms(rejected)}
        with self.db(True) as c:
            cfg=self.config(c); pool=self.get(c,'suggestions',[])
            cfg['terms']=terms(cfg['terms']+[x['term'] for x in pool if src.norm_text(x['term']) in yes])
            self.set(c,'cfg',cfg)
            self.set(c,'rev',self.get(c,'rev',0)+1)
            self.set(c,'suggestions',[x for x in pool if src.norm_text(x['term']) not in yes|no])
        return self.snapshot()

    def claim(self,force):
        now=self.clock(); token=secrets.token_hex(8)
        with self.db(True) as c:
            cfg=self.config(c)
            slot=''
            if not force:
                if not cfg['enabled']:return None
                if cfg['cadence']=='daily':
                    slot,_=policy.daily_slot(now,cfg)
                    if slot<=self.get(c,'lastDaily',''):return None
                elif self.get(c,'next',0)>now:return None
            if self.get(c,'lease',{}).get('end',0)>now:
                if force:raise ValueError('已有一次巡检在运行。')
                return None
            last=self.get(c,'last',0)
            if last and now-last<MIN_MANUAL_GAP:
                if force:raise ValueError('上次巡检刚启动，请至少间隔 60 秒。')
                return None
            if not cfg['terms'] or not(cfg['sources'] or cfg['search'] or cfg['crossref']):
                if force:raise ValueError('请先保存至少一个关键词和一个来源。')
                return None
            self.set(c,'lease',{'token':token,'end':now+LEASE_SECONDS})
            self.set(c,'last',now)
            if slot:self.set(c,'lastDaily',slot)
            elif not force:self.set(c,'next',now+cfg['interval']*60)
            pointer=self.get(c,'cursor',0)
            if cfg['search'] or cfg['crossref']:self.set(c,'cursor',pointer+1)
        return token,cfg,pointer

    def execute(self,ticket):
        token,cfg,pointer=ticket;reader=self.reader()
        report={'new':0,'cached':0,'read':0,'matched':0,'eligible':0,'fullTried':0,'sources':[], 'notes':[]}
        choice=network.PROXY_REQUEST.set(cfg['proxy'])
        combined={}
        start=time.monotonic()
        def within():return time.monotonic()-start<145
        def add(rows):
            for r in rows:
                u=query.direct_url(r['url'])
                if not u:continue
                r['url']=u; domain=src.host(u)
                if domain==query.WECHAT:r['channel']='wechat'
                if cfg['domains'] and r.get('channel')!='scholarly' and not src.host_allowed(domain,cfg['domains']):continue
                hits=src.match(cfg['terms'],r['title']+' '+r['snippet'])
                if not hits:continue
                r['terms']=hits
                key=sha256(src.normalized(r['url']).encode()).hexdigest()[:24]
                last=combined.get(key)
                if not last or (r['dateKind'] in policy.PUBLISHED and last['dateKind'] not in policy.PUBLISHED):combined[key]=r
        try:
            for s in cfg['sources']:
                if not within():report['notes'].append('已到单轮时间预算，余下来源留待下轮。');break
                try:
                    rows=reader.discover(s);add(rows)
                    report['read']+=len(rows);report['sources'].append({'name':s['name'],'count':len(rows)})
                except Exception as e:
                    report['sources'].append({'name':s['name'],'error':string(str(e),160)})
            if cfg['search'] and within():
                # One request each cycle, up to five literal terms; rotate to limit API usage.
                groups=[cfg['terms'][i:i+5] for i in range(0,len(cfg['terms']),5)]
                try:
                    active=groups[pointer%len(groups)]
                    lo,hi=policy.criteria(cfg,self.clock())
                    rows=self.search(active,cfg['domains']) if self.search else src.search(
                        active,cfg['domains'],freshness=f'{lo}to{hi}' if lo else None)
                    add(rows)
                    report['read']+=len(rows);report['sources'].append({'name':'Brave Search','count':len(rows)})
                except Exception as e:
                    report['sources'].append({'name':'Brave Search','error':string(str(e),160)})
            if cfg['crossref'] and within():
                try:
                    rows=self.crossref([cfg['terms'][pointer%len(cfg['terms'])]],cfg,self.clock());add(rows)
                    report['read']+=len(rows);report['sources'].append({'name':'Crossref 学术论文','count':len(rows)})
                except Exception as e:
                    report['sources'].append({'name':'Crossref 学术论文','error':string(str(e),160)})
            with self.db(True) as c:
                report.update(self.store_hits(c,list(combined.values()),cfg))
                budget=[]
                if cfg['cacheFull']:
                    pending=[]
                    for x in c.execute("SELECT id,data FROM results WHERE status='new' AND cached IS NULL ORDER BY first DESC,rowid DESC"):
                        r=json.loads(x['data'])
                        if r.get('fetchStatus') in ('pending','metadata') and not r.get('metadataOnly') and src.host_allowed(src.host(r['url']),cfg['fullHosts']):
                            pending.append({**r,'temporaryId':x['id']})
                    for r in policy.choose(pending,cfg,self.clock())[:cfg['fullLimit']]:
                        budget.append((r.pop('temporaryId'),r))
            for key,r in budget:
                if not within():break
                # Pause/scope edits during discovery also govern this subsequent download.
                with self.db() as c:
                    latest=self.config(c)
                if not latest['cacheFull'] or not src.host_allowed(src.host(r['url']),latest['fullHosts']):continue
                cached=None
                report['fullTried']+=1
                try:
                    article=reader.full(r['url'])
                    r['fetchStatus']='cached';r['fetchError']='';cached=dumps(article)
                except Exception as e:
                    r['fetchStatus']='blocked';r['fetchError']=string(str(e),180)
                with self.db(True) as c:
                    latest=self.config(c)
                    if latest['cacheFull'] and src.host_allowed(src.host(r['url']),latest['fullHosts']):
                        c.execute('UPDATE results SET data=?,cached=? WHERE id=?',(dumps(r),cached,key))
                        report['cached']+=int(cached is not None)
            with self.db(True) as c:
                c.execute('UPDATE results SET cached=NULL WHERE id IN (SELECT id FROM results WHERE cached IS NOT NULL ORDER BY first DESC,rowid DESC LIMIT -1 OFFSET ?)',(MAX_CACHED,))
        except Exception as e:
            report['notes'].append(string(str(e),200) or '本轮巡检遇到问题。')
        finally:
            network.PROXY_REQUEST.reset(choice)
            with self.db(True) as c:
                if self.get(c,'lease',{}).get('token')==token:
                    self.set(c,'lease',{});self.set(c,'report',report)
        return report

    def key(self,r):
        return sha256(src.normalized(r['url']).encode()).hexdigest()[:24]

    def store_hits(self,c,rows,cfg):
        known={x['id'] for x in c.execute('SELECT id FROM results')}
        fresh={}
        for r in rows:
            k=self.key(r)
            if k in known:
                # Refresh confirmed date metadata when it becomes available;
                # preserve cached正文 and the user's triage state.
                row=c.execute('SELECT data FROM results WHERE id=?',(k,)).fetchone()
                old=json.loads(row['data'])
                if (r.get('dateKind') in policy.PUBLISHED and old.get('dateKind') not in policy.PUBLISHED):
                    for field in ('sourceDate','dateKind','dateEvidence'):
                        old[field]=r.get(field,'')
                    c.execute('UPDATE results SET data=? WHERE id=?',(dumps(old),k))
                continue
            old=fresh.get(k)
            if old is None or (r.get('dateKind') in policy.PUBLISHED and old.get('dateKind') not in policy.PUBLISHED):
                fresh[k]=r
        eligible=policy.choose(fresh.values(),cfg,self.clock())
        picked=eligible[:cfg['maxCandidates']]
        for r in reversed(picked):
            r['fetchStatus']='pending' if (not r.get('metadataOnly') and cfg['cacheFull'] and src.host_allowed(src.host(r['url']),cfg['fullHosts'])) else 'metadata'
            c.execute('INSERT OR IGNORE INTO results VALUES (?,?,?,?,NULL)',(self.key(r),self.clock(),'new',dumps(r)))
        c.execute('DELETE FROM results WHERE id IN (SELECT id FROM results ORDER BY first DESC,rowid DESC LIMIT -1 OFFSET ?)',(MAX_RESULTS,))
        return {'new':len(picked),'eligible':len(eligible),'matched':len(rows)}

    def handoff(self,override='',scope='all',agent='generic',mode='instant'):
        with self.db() as c: cfg=self.config(c)
        return query.task_text(cfg,self.clock(),str(override)[:300],scope,agent,mode)

    def bing(self,override='',scope='wechat',index=0):
        with self.db() as c: cfg=self.config(c)
        options=query.plans(cfg,self.clock(),str(override)[:300],scope)
        if not options or not 0<=int(index)<len(options):
            raise ValueError('这个搜索范围与限定域名不重合。')
        return query.bing_url(options[int(index)])

    def add_search_results(self,val):
        rows,bad=query.parse_handoff(val)
        if not rows and bad:raise ValueError('无可导入的公开文章原始链接。')
        with self.db(True) as c:
            cfg=self.config(c); results=[]
            for r in rows:
                if cfg['domains'] and not src.host_allowed(src.host(r['url']),cfg['domains']):
                    bad+=1;continue
                r['terms']=src.match(cfg['terms'],r['title']+' '+r['snippet'])
                results.append(r)
            return {**self.store_hits(c,results,cfg),'skipped':bad}

    def tick(self):
        ticket=self.claim(False)
        return self.execute(ticket) if ticket else None

    def start(self):
        ticket=self.claim(True)
        threading.Thread(target=self.execute,args=(ticket,),daemon=True,name='starletter-watch-manual').start()

    def serve(self,stop,interval=5):
        while not stop.is_set():
            try:self.tick()
            except sqlite3.Error:pass
            stop.wait(interval)

    def row(self,id):
        if not isinstance(id,str) or not re.fullmatch('[0-9a-f]{24}',id):raise ValueError('线索编号无效。')
        with self.db() as c:rec=c.execute('SELECT data,cached,status FROM results WHERE id=?',(id,)).fetchone()
        if not rec:raise ValueError('该线索已不存在。')
        return json.loads(rec['data']), json.loads(rec['cached']) if rec['cached'] else None,rec['status']

    def mark(self,id,status):
        if status not in ('new','reviewed','imported'):raise ValueError('线索状态无效。')
        self.row(id)
        with self.db(True) as c:c.execute('UPDATE results SET status=? WHERE id=?',(status,id))

    def import_item(self,id,refetch=False):
        r,a,_=self.row(id)
        if not a:
            if r.get('metadataOnly'):raise ValueError('Crossref 仅提供论文元数据，请打开 DOI 原页核对并手动导入获准正文。')
            if not refetch:raise ValueError('本机无可用的正文副本。请确认读取公开原页。')
            with self.db() as c: cfg=self.config(c)
            tok=network.PROXY_REQUEST.set(cfg['proxy'])
            try:a=self.reader().full(r['url'])
            finally:network.PROXY_REQUEST.reset(tok)
        a['media']=a.get('media') or r['site'];a['source']=a.get('source') or r['url']
        ingest.warn(a,'稿件来自线索库的文字快照，请打开原页核对日期、署名、插图与转发权限。')
        return {'article':a,'style':style.theme('auto',a)}
