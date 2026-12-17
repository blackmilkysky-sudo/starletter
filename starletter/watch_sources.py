"""Public discovery. Network requests never inherit browser cookies or credentials."""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit, urljoin, urlencode, unquote, quote
from xml.etree import ElementTree as ET
import json, os, re, time, unicodedata

from bs4 import BeautifulSoup
from . import network, ingest

BOT = 'starletter'
XML = ('application/rss+xml','application/atom+xml','application/xml','text/xml','text/plain')
HTML = ('text/html','application/xhtml+xml')
TYPES = {'feed':'订阅源','sitemap':'站点地图','index':'最新列表'}
FALLBACK = '仅保留线索；可打开原页核对。'
SOURCES = {
    'cas-science-history': {'kind':'index','name':'中科院自然科学史所','url':'https://ihns.cas.cn/'},
    'naoj-ephemerides': {'kind':'index','name':'国立天文台暦計算室','url':'https://eco.mtk.nao.ac.jp/koyomi/topics/'},
    'nasa-photo': {'kind':'feed','name':'NASA 科学影像','url':'https://science.nasa.gov/feed/photojournal/latest-content/'},
    'naoj-update': {'kind':'index','name':'日本国立天文台新着','url':'https://www.nao.ac.jp/update/'},
}
PRESETS = {
    'history': {'name':'天文学史','terms':['中国古代天文','古代天文观测','天文史','客星','星占','历象',
               '天文学史','古天文','客星記録','古天文記録','history of astronomy','historical astronomy','archaeoastronomy',
               'historical supernova','ancient astronomical records','astronomical manuscripts']},
    'calendar': {'name':'天文历法','terms':['历法','曆法','授时历','授時曆','朔闰','朔閏','二十四节气',
                 '暦法','暦学','旧暦','暦象年表','授時暦','貞享暦','lunisolar calendar','astronomical calendar',
                 'calendar reform','intercalation','eclipse canon','solar terms']},
}

def plain(value,maximum=800):
    return ingest.single(BeautifulSoup(str(value or '')[:16000],'html.parser').get_text(' ',strip=True))[:maximum]

def clean_url(url):
    u = network.url_http(url)
    if not u:
        return ''
    p = urlsplit(u)
    if p.port not in (None,80,443):
        return ''
    return urlunsplit((p.scheme,p.netloc,p.path or '/',p.query,''))

def normalized(url):
    # Preserve meaningful URL query values and normalize common marketing-only parameters.
    p=urlsplit(url)
    discard={'gclid','fbclid','mc_cid','mc_eid','msclkid','igshid'}
    kept=[x for x in p.query.split('&') if x and (k:=unquote(x.split('=',1)[0]).casefold()) not in discard and not k.startswith('utm_')]
    return urlunsplit(('',p.hostname.casefold().rstrip('.'),p.path.rstrip('/') or '/','&'.join(kept),''))

def host(url):
    return (urlsplit(url).hostname or '').casefold().rstrip('.')

def host_allowed(domain,items):
    return bool(domain and any(domain==x or domain.endswith('.'+x) for x in items))

def link(result,title,date='',date_type='',description='',site='',feed=''):
    if not clean_url(result):
        return None
    return {'url':clean_url(result),'title':plain(title,360),'sourceDate':date,'dateKind':date_type,
            'snippet':plain(description,680),'site':plain(site,150) or host(result),'origin':feed}

def norm_text(s):
    return ' '.join(unicodedata.normalize('NFKC',s).casefold().split())

def match(terms,text):
    hay=norm_text(text); found=[]
    for term in terms:
        needle=norm_text(term)
        if not needle:continue
        if (needle.isascii() and needle[:1].isalnum() and needle[-1:].isalnum()):
            ok=re.search(r'(?<![a-z0-9])'+re.escape(needle)+r'(?![a-z0-9])',hay)
        else:ok=needle in hay
        if ok:found.append(term)
    return found

def parse_date(val):
    val=ingest.single(val)[:130]
    if not val:return ''
    m=re.fullmatch(r'(\d{4})[年./-]\s*(\d{1,2})[月./-]\s*(\d{1,2})\s*[日]?',val)
    if m:
        try:return datetime(*map(int,m.groups())).date().isoformat()
        except ValueError:return ''
    try: t = datetime.fromisoformat(val.replace('Z','+00:00'))
    except ValueError:
        try:t=parsedate_to_datetime(val)
        except (ValueError,TypeError,OverflowError):return ''
    return t.isoformat(timespec='seconds') if 'T' in val or ':' in val else t.date().isoformat()

def xml_candidates(raw,url,kind,name):
    if re.search(br'<!\s*(?:DOCTYPE|ENTITY)',raw,re.I):raise ValueError('拒绝带 DTD 或实体声明的 XML。')
    try:root=ET.fromstring(raw)
    except ET.ParseError:
        # A few official feeds contain raw '&' in attribute values, for example
        # a syndication URL. Repair only bare ampersands outside CDATA.
        chunks=re.split(br'(<!\[CDATA\[.*?\]\]>)',raw,flags=re.S)
        for i in range(0,len(chunks),2):
            chunks[i]=re.sub(br'&(?!amp;|lt;|gt;|apos;|quot;|#\d+;|#x[a-fA-F0-9]+;)',b'&amp;',chunks[i])
        try:root=ET.fromstring(b''.join(chunks))
        except ET.ParseError as exc:raise ValueError('不是受支持的 RSS / Atom / 站点地图。') from exc
    for node in root.iter():
        node.tag=node.tag.rsplit('}',1)[-1]
    if kind=='sitemap' and root.tag!='urlset':
        raise ValueError('请输入具体子站点地图；不会递归遍历 sitemapindex。')
    if kind=='feed' and root.tag.lower() not in ('rss','feed','rdf'):
        raise ValueError('未识别到 RSS 或 Atom。')
    out=[]
    nodes=[(x,parse_date(x.findtext('lastmod',''))) for x in root.findall('url')] if kind=='sitemap' else [
           (x,'') for x in root.iter() if x.tag in ('entry','item')]
    if kind=='sitemap':nodes=sorted(nodes,key=lambda pair:pair[1],reverse=True)
    for node,forced_date in nodes[:80]:
        if kind=='sitemap':
            loc=urljoin(url,node.findtext('loc',''))
            title=re.sub(r'[-_]+',' ',unquote(urlsplit(loc).path.rstrip('/').split('/')[-1]))
            r=link(loc,title,forced_date,'modified' if forced_date else '',site=name,feed=url)
        else:
            entry=node.find('link')
            for x in node.findall('link'):
                if x.get('rel','alternate')=='alternate' and x.get('href'):
                    entry=x;break
            href=(entry.get('href') or entry.text or '') if entry is not None else ''
            if not href:continue
            pub=node.findtext('pubDate') or node.findtext('published')
            upd=node.findtext('updated')
            date=parse_date(pub or upd or node.findtext('date') or '')
            summary=node.findtext('description') or node.findtext('summary') or node.findtext('encoded')
            r=link(urljoin(url,href),node.findtext('title',''),date,('published' if pub else 'modified' if upd else 'listed') if date else '',
                   summary,name,url)
        if r and r['title'] and r['url']!=url:out.append(r)
    return out

def index_candidates(raw,url,name):
    soup=BeautifulSoup(ingest.decode(raw),'html.parser')
    for x in list(soup(['nav','header','footer','aside','script','style','form'])):
        if x.parent is not None:x.decompose()
    root=soup.select_one('main, [role=main], article, #main, #content') or soup.body or soup
    out=[]
    for a in root.select('a[href]',limit=650):
        target = clean_url(urljoin(url,a['href']))
        if not target or host(target)!=host(url) or normalized(target)==normalized(url):continue
        heading=a.select_one('[class*="__heading"], [class*="__title"], h2, h3, h4')
        title=plain((heading or a).get_text(' ',strip=True),260)
        if len(title)<5 or len(title)>244:continue
        up=a.find_parent(['li','article','tr'])
        if up is not None and len(up.select('a[href]',limit=2))!=1:up=None
        note=up.get_text(' ',strip=True)[:640] if up else ''
        dt=a.find('time') or (up.find('time') if up else None)
        dated=(dt.get('datetime') or dt.get_text(' ',strip=True)) if dt else ''
        if not dated:
            text=a.get_text(' ',strip=True) if heading else ''
            find=re.search(r'\d{4}[年./-]\s*\d{1,2}[月./-]\s*\d{1,2}\s*[日]?',text+' '+note)
            dated=find[0] if find else ''
        val=parse_date(dated)
        date_kind='published' if dt and 'datePublished' in dt.get('itemprop','').split() else 'listed'
        r=link(target,title,val,date_kind if val else '',note,name,url)
        out.append(r)
        if len(out)>=80:break
    return out

def robots_rules(body):
    groups=[];agents=[];rules=[];delay=0;started=False
    def flush():
        if agents:groups.append((tuple(agents),tuple(rules),delay))
    for entry in body.decode('utf-8-sig','replace').splitlines():
        key,sep,value=entry.split('#',1)[0].partition(':')
        if not sep:continue
        k=key.strip().lower();val=value.strip()
        if k=='user-agent':
            if started:flush();agents=[];rules=[];delay=0;started=False
            if val:agents.append(val.lower())
        elif agents and k in ('allow','disallow','crawl-delay'):
            started=True
            if k=='crawl-delay':
                try:delay=max(0,min(float(val),86400))
                except ValueError:pass
            elif val.startswith('/'):rules.append((k=='allow',val[:2048]))
    flush()
    chosen=[(r,d) for a,r,d in groups if BOT in a] or [(r,d) for a,r,d in groups if '*' in a]
    return ([i for r,_ in chosen for i in r], max((d for _,d in chosen),default=0))

def escaped(s,pattern=False):
    # Decode percent-escaped unreserved octets only; keep escaped separators distinct.
    s=re.sub('%([a-fA-F0-9]{2})',lambda m: chr(int(m[1],16)) if int(m[1],16)<128 and re.fullmatch(r'[a-zA-Z0-9._~-]',chr(int(m[1],16))) else m[0].upper(),s)
    return quote(s,safe="/%?=&:~._!+$'()[];,-"+('*' if pattern else ''))

def allowed(rules,url):
    p=urlsplit(url);target=escaped((p.path or '/')+('?' +p.query if p.query else ''))
    matches=[]
    for allow,raw in rules:
        pattern=escaped(raw[:-1] if raw.endswith('$') else raw,True)
        # Glob-match with non-overlapping literal pieces instead of backtracking regexes.
        parts=pattern.split('*');anchor=raw.endswith('$')
        if not target.startswith(parts[0]):continue
        pos=len(parts[0])
        if len(parts)==1:
            if not anchor or len(target)==pos:matches.append((len(pattern),allow))
            continue
        last=parts[-1]
        end=len(target)-len(last) if anchor else len(target)
        if end<pos or (anchor and not target.endswith(last)):continue
        for piece in (parts[1:-1] if anchor else parts[1:]):
            idx=target.find(piece,pos,end)
            if idx<0:break
            pos=idx+len(piece)
        else:matches.append((len(pattern.replace('*','')),allow))
    return max(matches,default=(0,True))[1]

class Reader:
    def __init__(self,fetch=None,clock=None,sleep=None):
        self.fetch=fetch or network.fetch
        self.clock=clock or time.monotonic
        self.sleep=sleep or time.sleep
        self.rules={};self.last={};self.count=0

    def robots(self,url):
        p=urlsplit(url)
        origin=f'{p.scheme}://{p.netloc}'
        if origin not in self.rules:
            try:
                raw,_,_=self.fetch(origin+'/robots.txt',kinds=('text/plain',),limit=520000,
                    guard=lambda x:self.pace(x,host(url),1))
                self.rules[origin]=robots_rules(raw)
            except network.HttpStatus as e:
                if e.status in (404,410):self.rules[origin]=([],0)
                else:self.rules[origin]=None
            except Exception:
                self.rules[origin]=None
        data=self.rules[origin]
        if data is None:raise ValueError('无法确认站点 robots 允许访问。'+FALLBACK)
        if data[1]>12:raise ValueError('站点要求更长的抓取间隔，已跳过。'+FALLBACK)
        if not allowed(data[0],url):raise ValueError('robots 不允许访问此页。'+FALLBACK)
        return data[1]

    def pace(self,url,original,delay):
        if host(url)!=original:raise ValueError('未跟随跨站跳转。')
        self.count+=1
        if self.count>42:raise ValueError('已达本轮访问上限。')
        left=delay-(self.clock()-self.last.get(original,-1e9))
        if left>0:self.sleep(left)
        self.last[original]=self.clock()

    def get(self,url,kinds,limit):
        original=host(url)
        def guard(u):
            if host(u)!=original:raise ValueError('未跟随跨站跳转。')
            delay=self.robots(u)
            self.pace(u,original,max(delay,1.2))
        return self.fetch(url,kinds=kinds,limit=limit,guard=guard)

    def discover(self,s):
        kind=s['kind'];url=s['url']
        raw,origin,_=self.get(url,HTML if kind=='index' else XML,2*1024*1024)
        return index_candidates(raw,origin,s['name']) if kind=='index' else xml_candidates(raw,origin,kind,s['name'])

    def full(self,url):
        raw,origin,_=self.get(url,HTML,2*1024*1024)
        html=ingest.decode(raw); soup=BeautifulSoup(html,'html.parser')
        for script in soup.select('script[type="application/ld+json"]',limit=15):
            value=script.get_text()[:250000]
            if re.search(r'"(?:isAccessibleForFree|requiresSubscription)"\s*:\s*(?:"?false"?|"?true"?)',value,re.I):
                if re.search(r'"isAccessibleForFree"\s*:\s*"?false\b|"requiresSubscription"\s*:\s*"?true\b',value,re.I):
                    raise ValueError('来源标为付费或订阅内容。'+FALLBACK)
        candidates=soup.select('[class*="paywall" i], [id*="paywall" i], [data-paywall]')
        if any(n.get_text(' ',strip=True) or n.get('data-paywall') not in (None,'false','0') for n in candidates[:20]):
            raise ValueError('检测到付费墙标记。'+FALLBACK)
        # Omit metadata that can contain hidden or privileged text.
        for n in soup.select('[style*="display:none" i], [style*="display: none" i], [aria-hidden=true], [hidden]'):
            if n.parent:n.decompose()
        article=ingest.from_bytes('网页.html',str(soup).encode(),origin)
        body=article['body']
        if re.search(r'订阅.{0,16}阅读全文|登录.{0,12}阅读全文|仅限会员|subscribe.{0,24}to (?:continue|read)|sign in to (?:continue|read)|\baccess denied\b|verify you are human|enable javascript to continue',body[-2400:],re.I):
            raise ValueError('检测到付费、登录或站点验证。'+FALLBACK)
        if len(body.strip())<85:raise ValueError('可读取正文太短。'+FALLBACK)
        # A bounded text-only copy. Images and styling are not downloaded or cached.
        article['body']=body[:45000]
        article['assets']={}
        if len(body)>45000:ingest.warn(article,'监测缓存为前 45,000 字，余文请打开原页。')
        return article

def brave_key():
    return os.environ.get('STARLETTER_BRAVE_KEY','').strip()

def search(terms,domains=(),fetch=None,freshness='pm'):
    key=brave_key()
    if not key:raise ValueError('未配置 STARLETTER_BRAVE_KEY。')
    trusted=tuple(domains)
    if len(trusted)>4:raise ValueError('Brave 限定范围最多 4 个域名。')
    tokens=['"'+re.sub(r'[^ \w./()’·-]','',t,flags=re.UNICODE).strip()+'"' for t in terms]
    q=' OR '.join(x for x in tokens if x!='""')
    if not q:return []
    scope=' OR '.join('site:'+x for x in trusted)
    if scope:q='('+q+') ('+scope+')'
    params={'q':q[:390],'count':18,'result_filter':'web','safesearch':'moderate','text_decorations':'false'}
    if freshness:params['freshness']=freshness
    url='https://api.search.brave.com/res/v1/web/search?'+urlencode(params)
    raw,_,_=(fetch or network.fetch)(url,kinds=('application/json',),limit=900000,extra_headers={'X-Subscription-Token':key},redirects=False)
    response=json.loads(raw)
    output=[]
    for x in response.get('web',{}).get('results',[])[:18]:
        href=clean_url(x.get('url',''))
        if not href or (trusted and not host_allowed(host(href),trusted)):continue
        dt=parse_date(x.get('page_age',''))
        r=link(href,x.get('title'),dt,'indexed' if dt else '',x.get('description',''),
               host(href),'Brave Search')
        if r and r['title']:output.append(r)
    return output
