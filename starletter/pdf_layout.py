"""Conservative PDF layout reconstruction for the local import workflow.

PDF paint order is not reading order. This module uses text geometry, line
spacing and page-level repetition, not remote services or OCR. Graphics and
tables are kept as cropped copies rather than guessed editable data.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import ceil
from statistics import median
from inspect import signature
from threading import Lock
import re
import unicodedata

from . import ingest as common

_NUM=r'[〇零一二三四五六七八九十百千壹貳參肆伍陸柒捌玖拾\d]+'
_PAGENUM=re.compile(r'^\s*(?:[—–－-]\s*)?(?:第\s*)?\d{1,4}(?:\s*頁|\s*页|\s*[—–－-])?\s*$')
_CAPTION=re.compile(r'^\s*(?:表\s*(?:[一二三四五六七八九十\d０-９]+)|Table\s+\d+)(?:\s|[：:.．、\-–—]|$)',re.I)
_BOOKTOP=re.compile(r'ISSN|DOI\b|第\s*'+_NUM+r'\s*(?:卷|期)|Vol\.?\s*\d+|(?:學刊|学刊|Journal|Proceedings)\s*(?:$|[（(\d])',re.I)
_HEADING_WORD=re.compile(r'^(?:摘要|提要|關鍵詞|关键词|參考文獻|参考文献|附錄|附录|結語|结语|緒論|绪论|致謝|致谢|Abstract|Key\s*words|References|Bibliography)$',re.I)
_META_LABEL=re.compile(r'^(?:摘要|提要|關鍵詞|关键词|Abstract|Key\s*words|作者單位|作者单位|Author|作者|基金[項项]目)\s*[:：]',re.I)
_NOTE=re.compile(r'^\s*(?:[〔［\[(（【]\s*\d{1,3}\s*[〕］\])）】]|[①-⑳㉑-㉟]|(?:註|注)\s*\d{1,3}\s*[:：.]|\d{1,3}(?:\s*[\u3001．.]|\s(?=\D)))')
_QUOTES=re.compile(r'kaiti|kai[-_ ]?(?:sc|tc|ti|shu)|dfkai|biau|楷|楷体|楷書',re.I)
_END=re.compile(r'[。！？!?；;：:][”’」』】）)]*$|[.。][”’」』】）)]*$')
_NO_SPACE_BEFORE=set(',.;:!?%)]}，。；：！？、》」』】）')
_NO_SPACE_AFTER=set('([{《「『【（—–-/')
_PDF_LOCK=Lock()  # PyMuPDF does not support concurrent calls in one process.
_CJK=re.compile(r'[\u2e80-\u9fff\uac00-\ud7ff]')

@dataclass
class Line:
    text:str
    box:tuple
    base:float
    size:float
    font:str
    bold:bool
    blk:int
    vertical:bool=False
    kind:str='text'

    @property
    def x0(self):return self.box[0]
    @property
    def y0(self):return self.box[1]
    @property
    def x1(self):return self.box[2]
    @property
    def y1(self):return self.box[3]
    @property
    def width(self):return self.x1-self.x0
    @property
    def cx(self):return (self.x0+self.x1)/2

def clean_pdf(s):
    # Do not NFKC document text: full-width forms, old characters, and note
    # numerals can have editorial meaning. Only drop invisible soft hyphens.
    return common.clean(s.replace('\u00ad','').replace('\u200b',''))

def join(a,b):
    if not a:return b
    if not b:return a
    if a[-1] in _NO_SPACE_AFTER or b[0] in _NO_SPACE_BEFORE:return a+b
    if _CJK.match(a[-1]) and bool(_CJK.match(b[0])):return a+b
    if a[-1] in '，。；：！？、；」』】）' or b[0] in '《「『【（':return a+b
    if (a[-1].isascii() or b[0].isascii()) and a[-1:].isalnum() and b[:1].isalnum():
        return a+' '+b
    if a[-1].isascii() and a[-1] in '.!?,;:' and b[0].isascii():return a+' '+b
    return a+b

def collect(page,pdf):
    result=[]
    blocks=page.get_text('dict',flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES)['blocks']
    for i,block in enumerate(blocks):
        if block['type']!=0:continue
        for row in block.get('lines',[]):
            spans=[s for s in row['spans'] if s.get('text','').strip()]
            if not spans:continue
            # Use original span geometry; don't insert whitespace into a math sign
            # or turn a superscript footnote into a separate heading.
            text='';last=None
            for s in spans:
                val=s['text']
                if last and not text.endswith((' ','\u3000')) and not val.startswith((' ','\u3000')):
                    if s['bbox'][0]-last['bbox'][2]>max(1.8,s['size']*.21):text+=' '
                text+=val;last=s
            body=clean_pdf(text)
            if not body:continue
            best=max(spans,key=lambda s:(len(s['text'].strip()),s['size']))
            result.append(Line(body,tuple(row['bbox']),best.get('origin',(0,row['bbox'][3]))[1],
                float(best['size']),best.get('font',''),bool(best.get('flags',0)&16),
                i,bool(row.get('wmode')) or abs(row.get('dir',(1,0))[1])>.45))
    return result

def marks(line):
    norm=unicodedata.normalize('NFKC',line.text).lower()
    norm=re.sub(r'\d{1,4}','#',norm)
    return re.sub(r'[\s\W_]+','',norm)

def page_bands(pages,sizes):
    hits=defaultdict(list)
    for n,rows in enumerate(pages):
        _,height=sizes[n]
        for r in rows:
            kind='top' if r.y0<=max(52,height*.12) else 'tail' if r.y1>=height*.91 else ''
            key=marks(r)
            if kind and len(key)>=3 and len(r.text)<=135 and not _NOTE.match(r.text) and not _CAPTION.match(r.text):
                hits[kind,key].append((n,r))
    limit=max(2,ceil(len(pages)*.22))
    return {k:median(x.size for _,x in ls) for k,ls in hits.items()
            if len({n for n,_ in ls})>=limit}

def without_margin(rows,rep,width,height,first,section_seen):
    kept=[];num=0;front_masthead=0
    for r in rows:
        band='top' if r.y0<=max(52,height*.12) else 'tail' if r.y1>=height*.91 else ''
        key=(band,marks(r))
        # A centered, markedly bigger first title can recur later as a running title.
        title_exception=first and band=='top' and key in rep and r.size>=rep[key]*1.21 and abs(r.cx-width/2)<width*.19
        explicit_section=(bool(re.match(r'^(?:第\s*'+_NUM+r'\s*[章節节篇]|'+_NUM+r'[、．]\s*\D|(?:\d+\.)+\d+\s*\D)',r.text))
                          or bool(_HEADING_WORD.fullmatch(r.text)))
        # Continued sections of a journal can repeat at the very top of each
        # page. Preserve the first genuine section occurrence above the text.
        section_exception=bool(key in rep and explicit_section and r.y0>height*.07 and key not in section_seen)
        if section_exception:section_seen.add(key)
        discard=bool(band and (_PAGENUM.match(r.text) or (key in rep and not title_exception and not section_exception)))
        if not discard and r.y0<height*.105 and _BOOKTOP.search(r.text) and len(r.text)<=135:
            if not title_exception:
                discard=True
                if first:front_masthead+=1
        if discard:num+=1
        else:kept.append(r)
    return kept,num,front_masthead

def nominal(rows,fallback=11):
    fs=Counter(); fonts=Counter()
    for r in rows:
        if r.vertical or r.kind!='text' or len(r.text)<6:continue
        weight=min(110,len(r.text))
        fs[round(r.size*2)/2]+=weight
        fonts[r.font]+=weight
    return (fs.most_common(1)[0][0] if fs else fallback,fonts.most_common(1)[0][0] if fonts else '')

def front_title(rows,width,height,body,metadata):
    seq=sorted((r for r in rows if not r.vertical and r.y0<height*.44),key=lambda r:(r.base,r.x0))
    if not seq:return [],''
    abstracts=[r.y0 for r in seq if _META_LABEL.match(r.text) or _HEADING_WORD.fullmatch(r.text)]
    boundary=min(abstracts,default=height*.39)
    entries=[]
    for i,r in enumerate(seq):
        if r.y0>=boundary or not 3<=len(r.text)<=132 or _BOOKTOP.search(r.text) and r.y0<height*.145:continue
        if _PAGENUM.match(r.text) or _META_LABEL.match(r.text) or _NOTE.match(r.text):continue
        if re.match(r'^(摘要|導讀|导读)\s*',r.text):continue
        center=abs(r.cx-width/2)/width
        match_pdfmeta=bool(metadata and marks(r)==marks(Line(metadata,r.box,r.base,r.size,'',False,0)))
        ahead=r.size>=max(body+2,body*1.17)
        isolated= center<.15 and not _END.search(r.text) and any(_META_LABEL.match(t.text) for t in seq[i+1:i+4])
        if not (ahead or match_pdfmeta or isolated and r.size>=body):continue
        score=(r.size/body)*4 + (1.2 if center<.16 else .1) + (1 if r.bold else 0) + (4 if match_pdfmeta else 0)
        if _END.search(r.text):score-=2
        entries.append((score,-i,i,r))
    if not entries:return [],''
    _,_,i,r=max(entries)
    chosen=[r]
    for nxt in seq[i+1:i+4]:
        before=chosen[-1]
        if (nxt.y0>=boundary or nxt.base-before.base>r.size*1.85 or nxt.base<=before.base or
                abs(nxt.size-r.size)>max(1,r.size*.09) or abs(nxt.cx-r.cx)>width*.18 or
                len(join(''.join(t.text for t in chosen),nxt.text))>170 or _META_LABEL.match(nxt.text)):
            break
        chosen.append(nxt)
    value=''
    for s in chosen:value=join(value,s.text)
    return chosen,common.single(value)

def size(box):
    return max(0,box[2]-box[0])*max(0,box[3]-box[1])

def overlap_fraction(a,b):
    joinbox=max(a[0],b[0]),max(a[1],b[1]),min(a[2],b[2]),min(a[3],b[3])
    return size(joinbox)/max(1,size(a))

def coords(obj):
    return tuple(float(x) for x in obj)

def rules(page):
    horizontal=[];vertical=[]
    drawings=page.get_drawings()
    if len(drawings)>2400:return [],[],None
    for segment in drawings:
        for item in segment.get('items',[]):
            if item[0]=='l':
                v,w=item[1:]
                if abs(v.y-w.y)<=.8 and abs(v.x-w.x)>=18:
                    horizontal.append((min(v.x,w.x),max(v.x,w.x),(v.y+w.y)/2))
                if abs(v.x-w.x)<=.8 and abs(v.y-w.y)>=13:
                    vertical.append((min(v.y,w.y),max(v.y,w.y),(v.x+w.x)/2))
            if item[0]=='re' and segment.get('type') in ('s','fs'):
                rr=item[1]
                if rr.width>=18 and rr.height>=13:
                    horizontal.extend(((rr.x0,rr.x1,rr.y0),(rr.x0,rr.x1,rr.y1)))
                    vertical.extend(((rr.y0,rr.y1,rr.x0),(rr.y0,rr.y1,rr.x1)))
    return horizontal,vertical,drawings

def table_boxes(page,rows,h,v,paths):
    confirmed=[]
    wi=page.rect.width
    labels=[r for r in rows if _CAPTION.match(r.text)]
    if paths is None:return [],len(labels)
    if len(h)>=2 and len(v)>=2:
        try:
            kw={'strategy':'lines_strict','edge_min_length':11}
            args=signature(page.find_tables).parameters
            if 'paths' in args:kw['paths']=paths
            if 'use_layout' in args:kw['use_layout']=False
            finder=page.find_tables(**kw)
            for t in finder.tables[:24]:
                b=coords(t.bbox)
                if t.row_count>=2 and t.col_count>=2 and b[2]-b[0]>=wi*.18 and b[3]-b[1]>=22 and b[3]-b[1]<page.rect.height*.85:
                    if sum(overlap_fraction(r.box,b)>.67 for r in rows)>=3:
                        confirmed.append(b)
        except (AttributeError,TypeError,ValueError,RuntimeError):
            # Backends without the 'paths' kw or malformed tables still get the
            # caption/three-line path below; never discard prose on failure.
            pass
    missing=0
    # Three-line academic tables need not contain any vertical rules. Require
    # a labeled region, matching rules and enough independent row cells before
    # snapping a region; avoid treating three paragraph rules as a grid.
    for caption in labels:
        if any((b[1]-caption.y1>=-6 and b[1]-caption.y1<=52) or (caption.y0-b[3]>=-6 and caption.y0-b[3]<=39) for b in confirmed):
            continue
        ideas=[]
        for x0,x1,y in sorted(h,key=lambda x:x[2]):
            if x1-x0<wi*.21 or not -7<=y-caption.y1<=63:continue
            aligned=[q for q in h if abs(q[0]-x0)<=8 and abs(q[1]-x1)<=8 and y-1<=q[2]<=y+page.rect.height*.54]
            ys=sorted({round(q[2],1) for q in aligned})
            if len(ys)<3:continue
            for end in ys[2:7]:
                if end-y<24:continue
                # Do not include the next caption or section if two tables are close.
                if any(y+8<o.base<end for o in labels if o is not caption):break
                rect=(x0,y,x1,end)
                vals=[r for r in rows if y+2<r.base<end and overlap_fraction(r.box,rect)>.62]
                lanes=defaultdict(list); anchors=Counter()
                for r in vals:
                    lanes[round(r.base/3)].append(r)
                    anchors[round(r.x0/6)]+=1
                rowcells=sum(any(abs(a.x0-b.x0)>13 for a in group for b in group)
                             for group in lanes.values())
                if len(lanes)<2 or rowcells<2 or sum(n>=2 for n in anchors.values())<2:continue
                ideas.append((rect,len(lanes)))
        if ideas:
            confirmed.append(max(ideas,key=lambda it:(it[1],-size(it[0])))[0])
        else:missing+=1
    return confirmed[:24],missing

def figure_bounds(page):
    try:
        bits=page.get_image_info()
    except (AttributeError,ValueError,RuntimeError):
        return []
    out=[]
    for x in bits[:100]:
        b=x.get('bbox')
        if not b or x.get('width',0)<100 or x.get('height',0)<60:continue
        b=coords(b)
        if b[2]-b[0]<45 or b[3]-b[1]<35:continue
        if any(overlap_fraction(b,u)>=.85 and overlap_fraction(u,b)>=.85 for u in out):continue
        out.append(b)
    return out

def snapshots(pdf,page,num,rows,a,h,v,drawings):
    boxes,missing=table_boxes(page,rows,h,v,drawings)
    clobber=[];graphic=[];tables=0
    for b,kind in [(x,'表格') for x in boxes]+[(x,'图片') for x in figure_bounds(page)]:
        if kind=='图片' and any(overlap_fraction(b,earlier)>=.70 for earlier in boxes):continue
        bb=pdf.Rect(b)
        pad=2.8 if kind=='表格' else .8
        bb=pdf.Rect(bb.x0-pad,bb.y0-pad,bb.x1+pad,bb.y1+pad) & page.rect
        if bb.width<=0 or bb.height<=0:continue
        if len(a['assets'])>=common.MAX_PICS:
            common.warn(a,'PDF 图表达到 40 张上限；未能裁图的表格保留可取文字，请核对。')
            continue
        scale=min(2.5,1600/max(1,bb.width),2000/max(1,bb.height))
        try:
            image=page.get_pixmap(matrix=pdf.Matrix(scale,scale),clip=bb,alpha=kind=='表格',annots=False).tobytes('png')
            tag=common.add_image(a,data=image,alt=f'PDF 第 {num} 页 · {kind}'+('原版裁图' if kind=='表格' else ''))
        except (RuntimeError,ValueError,OSError):
            tag=''
        if not tag:
            common.warn(a,'部分 PDF 图表无法裁图；表内可取文字未删除。')
            continue
        graphic.append(Line(tag,coords(bb),bb.y0,0,'',False,-1,kind='image'))
        if kind=='表格':
            clobber.append(b);tables+=1
    retained=[r for r in rows if not any(overlap_fraction(r.box,b)>.68 and b[1]<=r.base<=b[3]+2 for b in clobber)]
    return retained+graphic,tables,missing

def heading(r,nom):
    text=r.text.strip()
    if _HEADING_WORD.fullmatch(text):return 2
    if _META_LABEL.match(text) or _CAPTION.match(text) or len(text)>68 or _END.search(text):return 0
    if re.match(r'^第\s*'+_NUM+r'\s*[章節节篇部]\s*',text):return 2
    if re.match(r'^'+_NUM+r'[、．]\s*\D',text) and (r.bold or r.size>=nom or len(text)<30):return 2
    if re.match(r'^\d+[.．]\s*\D',text) and (r.bold or r.size>=nom+1):return 2
    if re.match(r'^(?:\d+[.．])+\d+[ \u3000　]*\D|^[（(]'+_NUM+r'[）)]',text) and (r.bold or r.size>=nom+.4):return 3
    if r.size>=max(nom*1.23,nom+2.6) and len(text)<=49:return 2
    if r.bold and r.size>=nom and len(text)<=36 and re.search(r'[A-Za-z\u3000-\u9fff]',text):return 2
    return 0

def extract_notes(rows,h,height,width,nom):
    sep=column_split(rows,width,nom)
    if sep is not None:
        lanes=[[],[],[]]
        for r in rows:
            zone=2 if r.x0<sep-5 and r.x1>sep+5 else int(r.cx>=sep)
            lanes[zone].append(r)
    else:lanes=[rows]
    seq=[r for lane in lanes for r in sorted(lane,key=lambda r:(r.base,r.x0))]
    remain=[];found=[];pending=None;prev=None
    for r in seq:
        if r.kind=='image' or r.vertical:
            remain.append(r);pending=None;continue
        bottom=r.y0>=height*.59
        separated=any(15<=b-a<=295 and r.y0-107<y<r.base-9 and abs(r.x0-a)<38 for a,b,y in h)
        is_note=bool(_NOTE.match(r.text) and bottom and ((r.size<=nom*.88) or (separated and r.size<=nom*.98)))
        if is_note:
            found.append(r.text);pending=len(found)-1;prev=r;continue
        if pending is not None and bottom and prev and 1<r.base-prev.base<=max(12,prev.size*2.05) and abs(r.x0-prev.x0)<39 and r.size<=nom*.89:
            found[pending]=join(found[pending],r.text)
            prev=r;continue
        remain.append(r);pending=None
    return remain,found

def column_split(rows,width,nom):
    active=[r for r in rows if r.kind=='text' and not r.vertical and len(r.text)>=7 and nom*.84<=r.size<=nom*1.17
            and not heading(r,nom)]
    best=None
    for sep in (width*.46,width*.5,width*.54):
        left=[r for r in active if r.x1<=sep+2]
        right=[r for r in active if r.x0>=sep-2]
        if min(len(left),len(right))<4:continue
        # Both columns share a substantial vertical interval; don't pair a
        # centered title on top with an indented quote at the bottom.
        lower=max(min(s.base for s in left),min(s.base for s in right))
        upper=min(max(s.base for s in left),max(s.base for s in right))
        gap=median(r.x0 for r in right)-median(r.x1 for r in left)
        if upper-lower<40 or gap<12 or median(r.x0 for r in right)-median(r.x0 for r in left)<width*.30:continue
        if median(r.width for r in left)<width*.14 or median(r.width for r in right)<width*.14:continue
        score=min(len(left),len(right))
        if not best or score>best[0]:best=(score,sep)
    return best[1] if best else None

def flow(rows,width,nom):
    """Yield runs of one likely column. Spanning headings and tables separate runs."""
    sep=column_split(rows,width,nom)
    order=sorted(rows,key=lambda x:(x.base,x.x0))
    if sep is None:return [order]
    out=[];lanes=[[],[]]
    def cut():
        for lane in lanes:
            if lane:out.append(list(lane));lane.clear()
    for r in order:
        if r.x0<sep-6 and sep+6<r.x1:
            cut();out.append([r])
        else:lanes[int(r.cx>=sep)].append(r)
    cut()
    return out

def reconstruct(runs,width,nom,bodyfont,prior=None):
    results=[];carry=None
    for idx,rows in enumerate(runs):
        rr=[r for r in rows if r.kind=='text' and not r.vertical and not heading(r,nom) and r.size>=nom*.89]
        mode=Counter(round(r.x0/4)*4 for r in rr)
        anchor=mode.most_common(1)[0][0] if mode else (rows[0].x0 if rows else 0)
        maxright=max((r.x1 for r in rr),default=width-42)
        ds=[b.base-a.base for a,b in zip(rr,rr[1:]) if nom*.89<=b.base-a.base<=nom*1.86]
        regular=median(ds) if ds else nom*1.39
        pp='';prev=None;quote=False
        def flush():
            nonlocal pp
            if pp:results.append(('> ' if quote else '')+pp)
            pp=''
        for r in rows:
            if r.kind=='image':
                flush();results.append(r.text);prev=None;continue
            if r.vertical:
                flush();results.append(r.text);prev=None;continue
            level=heading(r,nom)
            if level:
                flush();results.append('#'*level+' '+r.text);prev=None;continue
            if _META_LABEL.match(r.text) or _CAPTION.match(r.text) or re.match(r'^表[註注]\s*[:：]',r.text):
                flush();results.append(r.text);prev=None;continue
            is_quote=(bool(_QUOTES.search(r.font) and r.font!=bodyfont and r.x0>=anchor+nom*.5) or
                      (r.size<=nom*.91 and r.x0>=anchor+nom*2.25 and len(r.text)>12))
            if not prev and prior and not results and not pp and idx==0 and not is_quote:
                # Omit a paragraph break across pages only with strong clues.
                old, text, right=prior
                if abs(r.size-old.size)<=.6 and old.x1>=right-3 and old.width>=width*.57 and (
                     abs(r.x0-anchor)<7 and not _END.search(text) and len(text)>28):
                    pp=join(text,r.text); prior=None
                    prev=r;quote=False;continue
            new=(not prev or r.base-prev.base<2 or r.base-prev.base>max(regular*1.42,nom*1.92) or
                 is_quote!=quote or abs(prev.size-r.size)>2.7)
            if not new and not is_quote:
                if r.x0>=anchor+nom*1.2 and r.x0>=prev.x0+nom*.85:new=True
                if _END.search(prev.text) and prev.x1<maxright-nom*4.2 and r.blk!=prev.blk:new=True
            if new:flush();quote=is_quote
            pp=join(pp,r.text)
            prev=r
        if idx==len(runs)-1 and prev and pp and not quote:
            carry=(prev,pp,maxright)
        flush()
    return results,carry,prior is None

def import_pdf(raw,a):
    import pymupdf as pdf
    with _PDF_LOCK,pdf.open(stream=raw,filetype='pdf') as f:
        if f.needs_pass:raise ValueError('PDF 已加密，请解密后导入。')
        if f.page_count>100:raise ValueError('PDF 超过 100 页，请按篇拆分。')
        pages=[];bounds=[];count=0
        for page in f:
            rows=collect(page,pdf)
            count+=sum(len(r.text) for r in rows)
            if count>common.MAX_CHARS+25_000:raise ValueError('PDF 正文过长，请按篇拆分。')
            pages.append(rows);bounds.append((page.rect.width,page.rect.height))
        if not count:raise ValueError('PDF 没有文字层，需先做 OCR；未把扫描图误报为正文。')
        rep=page_bands(pages,bounds)
        stripped=[];discarded=0;section_seen=set()
        for i,rows in enumerate(pages):
            kept,n,_=without_margin(rows,rep,*bounds[i],i==0,section_seen)
            discarded+=n;stripped.append(kept)
        if not any(stripped):
            stripped=pages;discarded=0
            common.warn(a,'页眉页脚不能可靠区分，原有文字全部保留。')
        bodyfont,face=nominal(r for rows in stripped for r in rows)
        sl,title=front_title(stripped[0],*bounds[0],bodyfont,(f.metadata or {}).get('title','') or '')
        if title:
            a['title']=title
            stripped[0]=[r for r in stripped[0] if all(r is not s for s in sl)]
        else:a['title']=common.single(a['name'].rsplit('.',1)[0]) or '未命名 PDF'
        notes=[];out=[];prior=None;missing=[];tabcount=0;unclear=0;rotated=False
        for i,page in enumerate(f,1):
            rows=stripped[i-1];w,hgt=bounds[i-1]
            if not pages[i-1]:missing.append(str(i))
            if page.rotation:
                rotated=True
                # Rotated coordinate systems differ from the paint clip; don't crop.
                hx=[];vx=[];paths=None
            else:
                try:hx,vx,paths=rules(page)
                except (RuntimeError,ValueError):
                    hx=[];vx=[];paths=None
                    common.warn(a,'部分 PDF 图形无法定位，保留可提取文字。')
            vertical=any(r.vertical for r in rows);rotated|=vertical
            localnotes=[]
            if not page.rotation and not vertical:
                rows,t,m=snapshots(pdf,page,i,rows,a,hx,vx,paths);tabcount+=t;unclear+=m
                rows,localnotes=extract_notes(rows,hx,hgt,w,bodyfont)
            notes.extend(localnotes)
            runs=flow(rows,w,bodyfont)
            chunk,carry,merged=reconstruct(runs,w,bodyfont,face,prior)
            if prior and merged and chunk and out:out.pop()
            out+=chunk;prior=carry
        if not any(out) and not notes:raise ValueError('未识别可导入的 PDF 正文，请核对文字层或另存为 Word。')
        if notes:
            out+=['## 注释',*notes]
            common.warn(a,'识别到 '+str(len(notes))+' 条页脚注，已保留原编号并移到文末；请对照原稿核对对应关系。')
        if discarded:common.warn(a,'已略去 '+str(discarded)+' 条疑似页眉、页脚或页码，建议与原稿核对。')
        if tabcount:common.warn(a,'已将 '+str(tabcount)+' 个可定位表格保留为原版裁图；微信粘贴后请核对，必要时用导出图片补传。')
        if unclear:common.warn(a,'有 '+str(unclear)+' 个疑似表题未定位到表界，未静默删除其文字。')
        if missing:common.warn(a,'部分页面没有可提取的文本（页 '+'、'.join(missing[:10])+'），请核对 OCR。')
        if rotated:common.warn(a,'包含竖排或旋转文字；保留可提取文字，不保证读序，建议手动校对。')
        common.warn(a,'PDF 已按版面重组，分栏、公式、注释和跨页表请对照原稿。')
        a['body']='\n'.join(out)
    return a
