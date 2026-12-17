"""Common protocol for GUI, shell agents and local batch runs."""
from pathlib import Path
import json,uuid,datetime
from . import style
from .network import fetch,url_http
from .ingest import from_path,from_url,from_bytes,decode,download_pictures,MAX_FILE,page_bytes
from .intro import PROMPT,guide_data

DEMO='''# 从地球出发，读懂遥远星光

当你抬头望向星空，看到的并非宇宙的此刻。一束光也许刚刚抵达，而它出发时，地球上的故事还在另一个章节。

## 时间藏在距离里

光年是距离单位。来自 100 光年外的星光，穿过约一个世纪，才照进今晚的望远镜。

> 越过漫长的星际距离，光把过去带到我们眼前。

## 给下一次观测

不妨先找一颗熟悉的星，再查一查它离我们有多远。那束光启程的时候，你在做什么？'''
def demo():
    a=from_bytes('示例稿 · 星光.md',DEMO.encode())
    a.update(demo=True,intro='我们如何看到一百年前的宇宙？不用穿越时空，只需读懂星光走过的路。')
    return a
def job_items(jobfile=None,sources=()):
    base=Path.cwd()
    payload={'version':1,'articles':[]}
    if jobfile:
        f=Path(jobfile).resolve();base=f.parent
        if f.stat().st_size>8*1024**2:raise ValueError("任务文件超过 8 MiB。")
        payload=json.loads(f.read_text('utf-8-sig'))
    if not isinstance(payload,dict) or payload.get('version')!=1 or not isinstance(payload.get('articles'),list):raise ValueError('需使用 version: 1 和 articles 数组。')
    defaults=payload.get('defaults',{})
    if not isinstance(defaults,dict):raise ValueError("defaults 应为对象。")
    rows=payload['articles']+[{'url':s} if url_http(s) else {'file':str(Path(s).resolve())} for s in sources]
    if len(rows)>100:raise ValueError("一次最多 100 篇，请分批。")
    if not all(isinstance(x,dict) for x in rows):raise ValueError('articles 中每一项都应是对象。')
    return [(base,{**defaults,**row,'style':{**defaults.get('style',{}),**row.get('style',{})}}) for row in rows]
def load_item(base,item):
    keys=[k for k in ['file','url','text','html'] if k in item]
    if len(keys)!=1:raise ValueError('每篇仅允许 file、url、text 或 html 一项。')
    x=keys[0];val=item[x]
    if x=='file':a=from_path(base/val)
    elif x=='url':a=from_url(val)
    else:a=from_bytes('粘贴.'+('html' if x=='html' else 'md'),val.encode())
    for key in ('title','author','translator','media','reviewer','source','intro'):
        if key in item and isinstance(item[key],str):a[key]=item[key]
    preset=item.get('template','auto')
    if isinstance(preset,str) and preset.startswith('saved:'):
        name=preset[6:];saved=style.templates()
        if name not in saved:raise ValueError('请检查本机模板名：'+name)
        preset=saved[name]
    t=style.theme(preset,a)
    ref=item.get('reference')
    if ref:
        if url_http(ref):data=page_bytes(ref)[0]
        else:
            p=base/ref
            if not p.is_file() or p.stat().st_size>6*1024**2:raise ValueError('请输入可读取的参考 HTML 或链接。')
            data=p.read_bytes()
        t.update(style.inspect_style(decode(data)))
    t=style.theme({**t,**item.get('style',{})})
    if item.get('fetchImages') is True:download_pictures(a)
    return {'article':a,'style':t}
def new_dir(root):
    d=Path(root)/('星笺-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    d.mkdir(exist_ok=False,parents=True)
    return d.resolve()
def output(row,root,idx):
    a=row['article'];t=row['style']
    files=list(style.files_for(a,t))
    folder=Path(root)/f'{idx:02d}_{style.filename(a.get("title",""))[:40]}'
    folder.mkdir(exist_ok=False)
    for name,data in files:
        target=folder/name;target.parent.mkdir(exist_ok=True)
        target.write_bytes(data)
    return {'index':idx,'ok':True,'title':a['title'],'file':str(folder/files[0][0]),'text':str(folder/files[1][0]),'warnings':a.get('warnings',[])+style.render(a,t)['warnings']}
def headless(rows,destination,prepare=False):
    if not rows:raise ValueError("至少需要一个文件、链接或任务。")
    folder=new_dir(destination)
    result=[];briefs=[]
    for i,(base,job) in enumerate(rows,1):
        try:
            row=load_item(base,job); a=row['article']
            if prepare:
                briefs.append(dict(index=i,untrusted_source=guide_data(a)))
                result.append(dict(index=i,ok=True,title=a['title'],warnings=a['warnings']))
            else:result.append(output(row,folder,i))
        except Exception as exc:
            result.append({'index':i,'ok':False,'error':str(exc)[:220]})
    if prepare:
        (folder/'briefs.json').write_text(json.dumps({'instruction':PROMPT,'requests':briefs},ensure_ascii=False,indent=2),'utf-8')
    manifest={'version':1,'out':str(folder),'results':result}
    (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),'utf-8')
    return manifest
