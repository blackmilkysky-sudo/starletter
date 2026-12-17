from __future__ import annotations
from collections import Counter
from pathlib import Path
from urllib.parse import urljoin
from io import BytesIO
from zipfile import ZipFile
import base64, re, html, unicodedata, json
from bs4 import BeautifulSoup, Tag, NavigableString, Comment
from PIL import Image, ImageOps
from .network import fetch, url_http
from .legacy import legacy_word

MAX_FILE=32*1024**2
MAX_CHARS=250_000
MAX_PICS=40
MAX_ASSETS=23*1024**2
FORMATS={'.docx','.doc','.pdf','.htm','.html','.md','.markdown','.txt','.url'}
def clean(s):
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '',str(s)).strip()
def single(s):
    return ' '.join(clean(s).split())
def decode(b):
    if b[:2] in (b'\xfe\xff',b'\xff\xfe'):return b.decode('utf-16')
    for enc in ('utf-8-sig','gb18030','big5'):
        try:return b.decode(enc)
        except UnicodeError:pass
    return b.decode('utf-8','replace')
def span(t):
    return single(t).replace('[','［').replace(']','］')[:160]
def article(name):
    return dict(name=single(name)[:180],title='',source='',media='',body='',intro='',author='',translator='',reviewer='',assets={},warnings=[])
def warn(a,w):
    if w not in a['warnings']:a['warnings'].append(w)
def encode_image(data):
    if len(data)>MAX_FILE:raise ValueError("图片过大")
    with Image.open(BytesIO(data)) as src:
        if src.format not in ('PNG','JPEG','WEBP','GIF','BMP','TIFF') or src.width*src.height>20_000_000:
            raise ValueError("图片格式或尺寸不受支持")
        im=ImageOps.exif_transpose(src)
        im.thumbnail((1600,2100),Image.Resampling.LANCZOS)
        out=BytesIO()
        if 'A' in im.mode or 'transparency' in im.info:
            im.convert('RGBA').save(out,format='PNG')
            mime='png'
        else:
            im.convert('RGB').save(out,format='JPEG',quality=87)
            mime='jpeg'
        return 'data:image/'+mime+';base64,'+base64.b64encode(out.getvalue()).decode('ascii')
def add_image(a,data=None,url=None,alt=''):
    key='i'+str(len(a['assets'])+1)
    if len(a['assets'])>=MAX_PICS:
        warn(a,"超出 40 张配图上限，后续配图请手动补充。");return ''
    try:
        if data is not None:
            val=encode_image(data)
        elif url and url.startswith('data:image/') and ';base64,' in url:
            val=encode_image(base64.b64decode(url.split(',',1)[1],validate=True))
        else:
            val=url_http(url)
            if not val: raise ValueError()
        if len(val)+sum(map(len,a['assets'].values()))>MAX_ASSETS:raise ValueError()
    except (ValueError,OSError,Image.DecompressionBombError):
        warn(a,"有配图未能读取（外部资源、格式或容量限制），请手动补图。");return ''
    a['assets'][key]=val
    return f"![{span(alt)}](asset:{key})"

def download_pictures(a):
    # explicit, separate user action, never automatic while reading a page
    for key,v in list(a['assets'].items()):
        if not url_http(v): continue
        try:
            body,_,_=fetch(v,image=True)
            img=encode_image(body)
            if len(img)+sum(map(len,a['assets'].values()))>MAX_ASSETS:raise ValueError()
            a['assets'][key]=img
        except Exception:warn(a,'部分网络配图无法加载，请检查图片占位或手动上传。')
    return a

def html_content(raw,a,origin=''):
    soup=BeautifulSoup(raw,'html.parser')
    for t in list(soup(['script','style','noscript','iframe','svg','object','form','button','nav','audio','video','template','aside','footer'])):
        if t.parent is not None:t.decompose()
    root=soup.select_one('#js_content, #article-content, .rich_media_content, [itemprop="articleBody"]') or soup.find('article') or soup.find('main') or soup.body or soup
    main=soup.select_one('.left-column .archive-image')
    if main and main.parent and main.parent.find('h1'):root=main.parent
    for pattern,key in [({'property':'og:site_name'},'media'),({'name':'author'},'author')]:
        meta=soup.find('meta',attrs=pattern)
        value=single(meta.get('content','')) if meta else ''
        if value and '@' not in value and len(value)<100:a[key]=value
    for pattern,key in [('#js_name','media'),('.rich_media_meta_text #js_author_name','author')]:
        node=soup.select_one(pattern)
        if node and (value:=single(node.get_text(' ',strip=True))):a[key]=value[:100]
    if root.find('img'):warn(a,'请逐图核对授权与署名；可在图片标记下方单独补充图源。')
    title=soup.select_one('#activity-name') or root.find('h1') or soup.find('h1')
    meta=soup.find('meta',attrs={'property':'og:title'})
    a['title']=single(title.get_text() if title else (meta.get('content','') if meta else (soup.title.get_text() if soup.title else '')))
    def walk(t,depth=0):
        if depth>65:return ''
        if isinstance(t,Comment):return ''
        if isinstance(t,NavigableString):return re.sub(r'\s+',' ',str(t))
        if not isinstance(t,Tag) or t is title or (t.name=='head') or t.has_attr('hidden'):return ''
        if 'credit' in t.get('class',[]):return '\n> '+single(t.get_text(' ',strip=True))+'\n'
        if t.name=='img':
            url=t.get('data-src') or t.get('data-original') or t.get('src','')
            if not url:return ''
            return '\n'+add_image(a,url=urljoin(origin,url),alt=t.get('alt',''))+'\n'
        if t.name=='br': return '\n'
        if t.name=='hr':return '\n---\n'
        if t.name=='pre':return '\n~~~\n'+t.get_text()+'\n~~~\n'
        body=''.join(walk(x,depth+1) for x in t.children)
        s=body.strip()
        if not s:return ''
        if t.name in ('h1','h2','h3','h4','h5','h6'):return '\n## '+s+'\n'
        if t.name in ('strong','b'):return '**'+s+'**'
        if t.name in ('i','em'):return '*'+s+'*'
        if t.name in ('a',):
            href=url_http(urljoin(origin,t.get('href','')))
            if href and 'asset:' not in s:return '['+span(s)+']('+href.replace(")","%29")+')'
        if t.name in ('blockquote','figcaption'):return '\n> '+s.replace('\n',' ')+'\n'
        if t.name=='li':return '\n- '+s.replace('\n',' ')+'\n'
        if t.name in ('td','th'):return s+' | '
        if t.name in ('p','section','div','article','figure','tr','hgroup','address','header','main','summary','ul','ol','table','body','html'):
            return '\n'+s+'\n'
        return body
    a['body']=clean('\n'.join(x.strip() for x in walk(root).splitlines() if x.strip()))
    if origin and (len(a['body'])<20 or any(x in (a['title']+a['body'])[:400] for x in ('环境异常','完成验证后','The page you are looking for','助力安全','请在微信客户端打开','访问过于频繁'))):
        raise ValueError("网站返回验证页或正文为空。请复制可见正文，或另存 HTML 后导入。")
    return a

def docx_content(raw,a):
    from docx import Document
    from docx.text.paragraph import Paragraph
    from docx.table import Table
    from docx.oxml.ns import qn
    with ZipFile(BytesIO(raw)) as z:
        if len(z.infolist())>6000 or sum(e.file_size for e in z.infolist())>130*1024**2:
            raise ValueError("解压内容过大，建议拆分文档。")
        if any('vbaProject' in s for s in z.namelist()):raise ValueError("请先另存为不含宏的 DOCX。")
    doc=Document(BytesIO(raw)); lines=[]
    def para(p):
        chunks=[]
        for part in p.iter_inner_content():
            if hasattr(part,'runs'):
                label=part.text; url=url_http(part.url)
                chunks.append('['+span(label)+']('+url.replace(')','%29')+')' if url else label);continue
            val=part.text
            if val and part.bold:val='**'+val+'**'
            chunks.append(val)
            for img in part._r.xpath('.//a:blip'):
                rel=img.get(qn('r:embed'))
                if rel and rel in doc.part.related_parts:
                    chunks.append('\n'+add_image(a,data=doc.part.related_parts[rel].blob)+'\n')
                else:warn(a,"有一张外部链接图片，未自动访问。")
        return ''.join(chunks).strip()
    for b in doc.iter_inner_content():
        if isinstance(b,Paragraph):
            s=para(b);style=(b.style.name or '').lower() if b.style else ''
            if not s:continue
            if style in ('heading 1','title','标题 1','标题') and not a['title'] and not lines:
                a['title']=s.replace('**','');continue
            prefix='## ' if style.startswith(('heading','标题')) else '> ' if 'quote' in style else '- ' if 'list' in style else ''
            lines.append(prefix+s)
        elif isinstance(b,Table):
            for row in b.rows:
                lines.append(' | '.join(' '.join(para(p) for p in c.paragraphs) for c in row.cells))
    a['body']='\n'.join(lines)
    if any(b'<w:'+tag in rawxml for rawxml in [doc.part.blob] for tag in (b'ins ',b'del ',b'txbxContent')):
        warn(a,'检测到修订或文本框，请检查遗漏；必要时先在 Word 中确认修订并另存。')
    return a

def pdf_content(raw,a):
    import pymupdf as pdf
    with pdf.open(stream=raw,filetype='pdf') as f:
        if f.needs_pass:raise ValueError("PDF 已加密，请解密后导入。")
        if f.page_count>100:raise ValueError("PDF 超过 100 页，请按篇拆分。")
        parts=[];rawcount=0;no_text=[]
        for pi,page in enumerate(f):
            seen=False;blocks=page.get_text('dict',sort=True)['blocks']
            textblocks=[(sum(len(s['text']) for ln in b['lines'] for s in ln['spans']),max((s['size'] for ln in b['lines'] for s in ln['spans']),default=0)) for b in blocks if b['type']==0]
            base=max(textblocks,default=(0,11))[1]
            for b in blocks:
                if b['type']==1:
                    if b['width']>=100 and b['height']>=60:
                        parts.append(add_image(a,data=b['image']))
                    continue
                if b['type']!=0:continue
                ss='';size=0.0
                for ln in b['lines']:
                    t=''.join(s['text'] for s in ln['spans']).strip()
                    if t and ss and re.search(r'[A-Za-z0-9,.;:?!]$',ss) and t[0].isascii():ss+=' '
                    ss+=t
                    size=max([size]+[s['size'] for s in ln['spans']])
                ss=clean(ss)
                if not ss or re.fullmatch(r'[-—\s]*\d{1,3}[-—\s]*',ss):continue
                rawcount+=len(ss);seen=True
                if rawcount>MAX_CHARS: raise ValueError("正文过长，请拆成几篇。")
                if pi==0 and not parts and len(ss)<95 and size>=14:
                    a['title']=single(ss)
                else:
                    parts.append(('## ' if size>base*1.16 and len(ss)<50 else '')+ss)
            if not seen:no_text.append(str(pi+1))
        if not rawcount:raise ValueError("PDF 没有文字层，需先做 OCR；未把扫描图误报为正文。")
        if no_text:warn(a,"部分页面没有可提取的文本（页 "+'、'.join(no_text[:10])+"），请核对。")
        warn(a,'PDF 按原版面位置提取，发布前请检查分栏、页眉和公式。')
        a['body']='\n'.join(parts)
    return a

def finish(a):
    body=clean(a['body'])
    if len(body)>MAX_CHARS:raise ValueError('正文超过 25 万字符，请拆分后导入。')
    first,*rest=body.splitlines() or ['']
    if not a['title']:
        if first.startswith('# ') or (len(first)<=60 and rest and not first.startswith(('![','>','- ','## ')) and not first.endswith(('。','？','！','.'))):
            a['title']=first.removeprefix('# ').replace('**','').strip()
            body='\n'.join(rest).strip()
        if not a['title']:a['title']=Path(a['name']).stem or '未命名稿件'
    if not body:
        if a['title'] and first:body=first
        else: raise ValueError('未找到可用正文，请手动粘贴正文。')
    a['title']=single(a['title'])[:300];a['body']=body
    return a

def from_bytes(name,blob,base=''):
    if not blob:raise ValueError('空文件。')
    if len(blob)>MAX_FILE:raise ValueError('单个文件请控制在 32 MiB 内。')
    ext=Path(name).suffix.lower()
    a=article(name);a['source']=base
    if ext=='.pdf':pdf_content(blob,a)
    elif ext=='.docx':docx_content(blob,a)
    elif ext=='.doc':
        if blob.lstrip()[:1]==b'<':
            html_content(decode(blob),a,base)
        elif blob.lstrip().startswith(b'{\\rtf'):raise ValueError('这是 RTF 文件，请用 Word 另存为 DOCX 后导入。')
        else:
            a['body']=legacy_word(blob)
            warn(a,"旧版 DOC 只取主文文字，请核对修订、图片和格式，推荐另存 DOCX。")
    elif ext in ('.html','.htm'):html_content(decode(blob),a,base)
    elif ext in ('.md','.markdown','.txt'):a['body']=decode(blob)
    elif ext=='.url':
        link=re.search(r'(?im)^URL\s*=(.+)',decode(blob))
        if link: return from_url(link[1].strip())
        raise ValueError('快捷方式内没有有效网址。')
    else:raise ValueError('不支持的格式：'+ext)
    if ext in ('.md','.markdown','.txt'):
        def md_picture(m):
            if not url_http(m.group(2)):return m[0]
            return add_image(a,url=m.group(2),alt=m.group(1)) or m[0]
        a['body']=re.sub(r'!\[([^\]\n]{0,300})\]\((https?://[^)\n]{1,4080})\)',md_picture,a['body'])
    return finish(a)
def page_bytes(url):
    # Distinguish a user's read-only single-URL import from bypassing the
    # platform's explicit crawler restrictions. WeChat sources need the
    # same robots verification as the watch.
    from urllib.parse import urlsplit
    from .watch_sources import Reader
    reader=Reader()
    def check(hop):
        if (urlsplit(hop).hostname or '').lower().rstrip('.')=='mp.weixin.qq.com':
            delay=reader.robots(hop)
            reader.pace(hop,'mp.weixin.qq.com',max(1.2,delay))
    return fetch(url,guard=check)

def from_url(url):
    data,origin,kind=page_bytes(url)
    return from_bytes('网页.txt' if kind=='text/plain' else '网页.html',data,origin)
def from_path(p):
    p=Path(p)
    if not p.is_file() or p.stat().st_size>MAX_FILE:raise ValueError('文件不存在或超过 32 MiB。')
    return from_bytes(p.name,p.read_bytes())
