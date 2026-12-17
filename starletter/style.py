from collections import Counter
from pathlib import Path
from html import escape
import io,re,json,base64,sys,os,zipfile,unicodedata,secrets,threading
from bs4 import BeautifulSoup
from .network import url_http
from .ingest import clean,single,MAX_CHARS,MAX_PICS,MAX_ASSETS

ROOT=Path(__file__).resolve().parent.parent
LOCAL=ROOT/'local'
THEMES={
    'orbit': dict(name='银河蓝',accent='#275BA4',muted='#EDF4FF',ink='#28374A',titleSize=24,bodySize=16,headingSize=19,leading=1.95,spacing=15,tracking=0.5,align='left',ornament='line',serif=False,showTitle=True,showSource=True,author='',translator='',reviewer='',footer='',label=''),
    'nebula': dict(name='星云紫',accent='#734E9A',muted='#F5F1FB',ink='#3F3749',titleSize=25,bodySize=16,headingSize=19,leading=2.0,spacing=16,tracking=0.6,align='center',ornament='star',serif=True),
    'dawn': dict(name='新月金',accent='#96612D',muted='#FCF5EA',ink='#453829',titleSize=25,bodySize=17,headingSize=20,leading=1.9,spacing=17,tracking=0.3,align='left',ornament='number',serif=True),
    'aurora': dict(name='极光青',accent='#167568',muted='#E9F6F3',ink='#283B3C',titleSize=24,bodySize=16,headingSize=19,leading=1.9,spacing=14,tracking=0.5,align='left',ornament='pill',serif=False),
}
RANGES={'titleSize':(18,36),'bodySize':(12,23),'headingSize':(15,28),'leading':(1.3,2.6),'spacing':(0,40),'tracking':(0,3)}
def pick_theme(a):
    text=a.get('title','')+' '+a.get('body','')[:320]
    for pat,name in [('星云|恒星|深空|银河|诗歌|随笔','nebula'),('讲座|日食|月食|活动|征集|招募|报名|通知','dawn'),('观测|指南|科普|极光|课堂|入门','aurora')]:
        if re.search(pat,text):return name
    return 'orbit'

def theme(src=None,article=None):
    if src is None or src=='auto':src=pick_theme(article or {})
    if isinstance(src,str):
        if src not in THEMES:raise ValueError("未知预设："+src)
        src=THEMES[src]
    if not isinstance(src,dict):raise ValueError('模板格式错误。')
    out=dict(THEMES['orbit'])
    for key,val in src.items():
        if key in RANGES:
            low,high=RANGES[key]
            if isinstance(val,(int,float)) and low<=val<=high:out[key]=round(val,2)
        elif key in ('accent','ink','muted') and isinstance(val,str) and re.fullmatch('#[a-fA-F0-9]{6}',val):out[key]=val.upper()
        elif key=='align' and val in ('left','center'):out[key]=val
        elif key=='ornament' and val in ('line','star','number','pill','none'):out[key]=val
        elif key in ('showTitle','showSource','serif') and type(val)==bool:out[key]=val
        elif key in ['name','author','translator','reviewer','footer','label'] and isinstance(val,str):
            out[key]=clean(val)[:500 if key=='footer' else 100]
    return out
def _color(value):
    v=value.strip()
    m=re.fullmatch(r'#([a-f0-9]{3}|[a-f0-9]{6})',v,re.I)
    if m:
        h=m[1].upper()
        if len(h)==3:h=''.join(x+x for x in h)
        return '#'+h
    m=re.fullmatch(r'rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,[\d. ]+)?\s*\)',v,re.I)
    if m and max(map(int,m.groups()))<256:return '#%02X%02X%02X'%tuple(map(int,m.groups()))
    return ''
def inspect_style(raw):
    # Only count literal, supported visual tokens; never execute CSS or keep the source.
    if len(raw)>6*1024**2:raise ValueError('参考稿太大，请控制在 6 MiB 内。')
    soup=BeautifulSoup(raw,'html.parser')
    group={k:Counter() for k in ['titleSize','headingSize','bodySize','accent','ink','leading','tracking','spacing','align','serif']}
    def find(tag,style,weight=1):
        kind='titleSize' if re.search(r'(^|[ .#])(?:h1|title|rich_media_title)\b',tag) else 'headingSize' if re.search(r'(^|[ .#])(?:h[2-6]|subtitle)\b',tag) else 'bodySize'
        rules={}
        for decl in style[:6000].split(';'):
            k,_,v=decl.partition(':');rules[k.strip().lower()]=v.replace('!important','').strip()
        def px(prop):
            m=re.fullmatch(r'(\d{1,3}(?:\.\d+)?)\s*(px|pt)?',rules.get(prop,''))
            return round(float(m[1])*(4/3 if m[2]=='pt' else 1),2) if m else None
        size=px('font-size')
        if size and RANGES[kind][0]<=size<=RANGES[kind][1]:group[kind][round(size)]+=weight
        for key in ('color','border-color','border-left-color','background-color'):
            c=_color(rules.get(key,''))
            if not c: continue
            rgb=[int(c[i:i+2],16) for i in [1,3,5]]
            if max(rgb)-min(rgb)>36 and sum(rgb)<610:group['accent'][c]+=weight
            elif key=='color' and sum(rgb)<420 and kind=='bodySize':group['ink'][c]+=weight
        if kind=='bodySize':
            height=px('line-height')
            if height:
                height=height/(size or 16) if height>4 else height
                if 1.3<=height<=2.6:group['leading'][round(height,2)]+=weight
            for k,prop in [('tracking','letter-spacing'),('spacing','margin-bottom')]:
                x=px(prop)
                if x is not None and RANGES[k][0]<=x<=RANGES[k][1]:group[k][x]+=weight
            if 'font-family' in rules:group['serif'][bool(re.search('song|宋|明朝|(?<!sans-)serif',rules['font-family'],re.I))]+=1
        if kind=='titleSize' and rules.get('text-align') in ('center','left'):group['align'][rules['text-align']]+=1
    for node in soup.find_all(style=True,limit=6000):
        find(node.name+' '+' '.join(node.get('class',[])),node.get('style',''),min(7,1+len(node.get_text(strip=True)[:120])//20))
    for tag in soup.find_all('style',limit=25):
        for css,content in re.findall(r'([^{}]+)\{([^{}]+)\}',tag.get_text()[:100000]):
            find(css.strip(),content)
    out={k:c.most_common(1)[0][0] for k,c in group.items() if c}
    if not out:raise ValueError('未识别到可用的颜色或字号。请导入含行内样式的 HTML，或手动选择。')
    if 'accent' in out:
        c=out['accent'];out['muted']='#'+''.join('%02X'%round(255*.93+int(c[i:i+2],16)*.07) for i in (1,3,5))
    return out

def _str(src,k,n=100):
    if not isinstance(src.get(k,''),str):raise ValueError("字段无效："+k)
    return clean(src.get(k,''))[:n]
def valid_article(src):
    if not isinstance(src,dict):raise ValueError('稿件无效。')
    a={k:_str(src,k,n) for k,n in [('name',200),('title',300),('author',100),('translator',100),('media',100),('reviewer',100),('source',4096),('intro',3000),('body',MAX_CHARS+1)]}
    if len(a['body'])>MAX_CHARS:raise ValueError("文章过长，请拆分。")
    a['assets']={}
    assets=src.get('assets',{})
    if not isinstance(assets,dict) or len(assets)>MAX_PICS or sum(len(v) for v in assets.values())>MAX_ASSETS:raise ValueError("配图超过上限。")
    for k,v in assets.items():
        if re.fullmatch('i[0-9]{1,4}',k) and (url_http(v) or re.fullmatch('data:image/(?:png|jpeg);base64,[a-zA-Z0-9+/=]+',v)):a['assets'][k]=v
    return a
def inline(text,col):
    def encode(m):
        bold,caption,loc,italic=m.groups()
        if bold:return '<strong style="color:'+col+';font-weight:bold;">'+escape(bold)+'</strong>'
        if italic:return '<em>'+escape(italic)+'</em>'
        href=url_http(loc)
        return ('<a style="color:'+col+';text-decoration:underline;" href="'+escape(href)+'">'+escape(caption)+'</a>') if href else escape(caption)
    reg=re.compile(r'\*\*([^*\n]{1,600})\*\*|\[([^\]\n]{1,300})\]\(([^)\n]{1,4096})\)|\*([^*\n]{1,500})\*')
    chunks=[];p=0
    for m in reg.finditer(text):
        chunks.append(escape(text[p:m.start()]));chunks.append(encode(m));p=m.end()
    chunks.append(escape(text[p:]))
    return ''.join(chunks)
def render(src,sty):
    a=valid_article(src); t=theme(sty,a)
    accent,light,ink=t['accent'],t['muted'],t['ink']
    align=t['align'];size=t['bodySize'];leading=t['leading'];gap=t['spacing']
    font='Georgia,SimSun,serif' if t['serif'] else 'system-ui,-apple-system,BlinkMacSystemFont,Arial,Microsoft YaHei,sans-serif'
    textcss=f'font-family:{font};font-size:{size}px;line-height:{leading};letter-spacing:{t["tracking"]}px;color:{ink};overflow-wrap:anywhere;'
    pcss=textcss+f'margin:0 0 {gap}px;text-align:justify;'
    out=[f'<section style="box-sizing:border-box;padding:16px 12px 8px;background-color:#ffffff;{textcss}">']
    plain=[];warnings=[];used=[]
    if t['label']:
        out.append(f'<p style="text-align:{align};margin:0 0 12px;font-size:12px;letter-spacing:2px;font-weight:bold;color:{accent};">{escape(t["label"])}</p>');plain.append(t['label'])
    if t['showTitle'] and a['title']:
        out.append(f'<h1 style="text-align:{align};color:{ink};font-size:{t["titleSize"]}px;letter-spacing:0.4px;font-family:{font};font-weight:700;line-height:1.5;margin:0 0 20px;">{escape(a["title"])}</h1>');plain.append(a['title'])
    if a['intro']:
        out.append(f'<section style="background-color:{light};border-left:3px solid {accent};padding:14px 16px;margin:0 0 24px;"><p style="margin:0 0 6px;font-size:13px;color:{accent};font-weight:bold;letter-spacing:2px;">导读</p><p style="{textcss}margin:0;font-size:{max(13,size-1)}px;">'+escape(a['intro']).replace('\n','<br>')+'</p></section>')
        plain+=['导读',a['intro']]
    n=0;code=False
    def addpic(alt,loc):
        data=a['assets'].get(loc[6:],'') if loc.startswith('asset:') else url_http(loc)
        if data.startswith('data:'):
            if loc in used: # duplicating megabytes repeatedly can exhaust memory
                warnings.append("同一配图重复引用，已标记后续位置。")
                out.append(f'<p style="{pcss}">〔重复配图：{escape(alt or loc)}〕</p>');return
            used.append(loc)
            out.append(f'<p style="text-align:center;margin:14px 0 8px;"><img style="max-width:100%;height:auto;vertical-align:middle;" src="{data}" alt="{escape(alt)}"></p>')
            if alt:out.append(f'<p style="font-size:12px;color:#728093;text-align:center;margin:0 0 18px;">{escape(alt)}</p>')
            warnings.append("含本地配图；粘贴后请核对，若平台过滤请用导出的图片补传。")
        else:
            val=escape(alt or '需补图')
            out.append(f'<p style="text-align:center;padding:18px;background-color:{light};color:{accent};font-size:13px;">〔配图：{val}〕</p>')
            warnings.append('存在未载入配图。可先载入网页配图，或手动补图。')
        plain.append('〔配图：'+(alt or loc)+'〕')
    for raw in a['body'].splitlines():
        for bit in re.split(r'(!\[[^\]\n]{0,300}\]\([^\)\n]{1,4096}\))',raw):
            s=bit.strip()
            if not s:continue
            if s.startswith(('~~~',chr(96)*3)):code=not code;continue
            m=re.fullmatch(r'!\[([^\]]*)\]\(([^)]+)\)',s)
            if m and not code:addpic(*m.groups());continue
            if code:
                out.append(f'<p style="font-size:14px;line-height:1.8;font-family:monospace;white-space:pre-wrap;overflow-wrap:anywhere;padding:2px 8px;margin:0;background-color:{light};">{escape(bit)}</p>')
                plain.append(bit);continue
            if s in ('---','***'):
                out.append(f'<p style="text-align:center;color:{accent};font-size:14px;margin:24px 0;">·　✦　·</p>');plain.append('——');continue
            if re.match(r'^#{1,6}\s+',s):
                depth=len(s)-len(s.lstrip('#'));s=s.lstrip('# ').strip()
                sub=depth>=3;n+=int(not sub)
                tag='h3' if sub else 'h2'
                deco='none' if sub else t['ornament']
                numbered=bool(re.match(r'^(?:第|[一二三四五六七八九十\d]+[.．、]|[(（][一二三四五六七八九十\d]+[)）])',s))
                prefix={'number':'' if numbered else f'{n:02d}　','star':'✦　'}.get(deco,'')
                extra={'line':f'border-left:3px solid {accent};padding-left:11px;','pill':f'background-color:{light};padding:7px 12px;border-radius:5px;'}.get(deco,'')
                hx=max(size,t['headingSize']-2) if sub else t['headingSize']
                out.append(f'<{tag} style="font-size:{hx}px;color:{accent};font-weight:bold;line-height:1.6;margin:{18 if sub else 26}px 0 14px;{extra}">{prefix}{inline(s,accent)}</{tag}>')
            elif s.startswith('>'):
                s=s.lstrip('> ')
                out.append(f'<section style="padding:12px 15px;margin:15px 0 16px;background-color:{light};border-left:2px solid {accent};"><p style="{textcss}margin:0;font-size:{max(13,size-1)}px;">{inline(s,accent)}</p></section>')
            else:
                s=re.sub(r'^[-+*]\s+','•　',s)
                out.append(f'<p style="{pcss}">{inline(s,accent)}</p>')
            plain.append(re.sub(r'\[([^\]]{1,300})\]\([^)]{1,4096}\)',r'\1',s.replace('**','')))
    foot=[]
    if t['showSource'] and a['media']:foot.append('原文媒体：'+a['media'])
    for ident,label in [('author','作者'),('translator','编译'),('reviewer','审核')]:
        val=a[ident] or t[ident]
        if val:foot.append(label+'：'+val)
    if t['showSource'] and a['source']:foot.append(('原文链接：' if url_http(a['source']) else '来源：')+a['source'])
    if t['footer']:foot.extend(t['footer'].splitlines())
    if foot:
        out.append(f'<section style="margin:30px 0 0;padding:14px 0 6px;border-top:1px solid {light};">')
        for line in foot:
            out.append(f'<p style="margin:3px 0;color:#637085;font-size:13px;line-height:1.8;word-break:break-all;">{escape(line)}</p>')
        out.append('</section>');plain+=foot
    out.append('</section>')
    return dict(html=''.join(out),plain='\n\n'.join(plain),warnings=list(dict.fromkeys(warnings)),used=used)
def html_page(title,fragment):
    return '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+escape(title)+'</title></head><body style="background:#fff;margin:0 auto;max-width:677px;">'+fragment+'</body></html>'
def filename(title):
    s=re.sub(r'[^\w\- \u3000-\u9fff]', '_',single(title))[:65].strip(' .')
    if not s or re.fullmatch(r'(?i)(aux|con|nul|prn|com\d|lpt\d)',s):return '稿件'
    return s
def files_for(a,t):
    if not a.get('body','').strip():raise ValueError('正文为空。')
    res=render(a,t);name=filename(a.get('title',''))
    yield name+'.html',html_page(a.get('title',''),res['html']).encode()
    yield name+'.txt',res['plain'].encode('utf-8-sig')
    for item in res['used']:
        key=item.split(':',1)[1]; val=a['assets'][key]
        yield 'images/'+key+('.png' if val.startswith('data:image/png') else '.jpg'),base64.b64decode(val.split(',',1)[1])
    if res['warnings']:yield '核对提示.txt','\n'.join(res['warnings']).encode('utf-8-sig')

lock=threading.Lock()
def templates():
    path=LOCAL/'templates.json'
    if not path.exists():return {}
    obj=json.loads(path.read_text('utf-8-sig'))
    if not isinstance(obj,dict):raise ValueError('本机模板文件异常，先备份后修复 local/templates.json。')
    return {k:theme(v) for k,v in obj.items()}
def change_template(name,style=None):
    name=single(name)[:48]
    if not name or name in ('__proto__','constructor','prototype'):raise ValueError('请填写有效模板名。')
    with lock:
        items=templates()
        if style is None:items.pop(name,None)
        else:items[name]={**theme(style),'name':name}
        if len(items)>100:raise ValueError('本机模板数量最多 100，请先删除不再使用的模板。')
        LOCAL.mkdir(exist_ok=True)
        tmp=LOCAL/('templates.'+secrets.token_hex(3)+'.tmp')
        tmp.write_text(json.dumps(items,ensure_ascii=False,indent=2),'utf-8')
        tmp.replace(LOCAL/'templates.json')
        return items
