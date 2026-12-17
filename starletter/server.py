from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import unquote
import datetime,io,json,mimetypes,os,subprocess,sys,secrets,threading,time,webbrowser
from . import style,network,ingest,intro,workflow,watch

STATIC=style.ROOT/'ui'
HOME='https://mp.weixin.qq.com/'
def open_mp():return webbrowser.open_new_tab(HOME)
def launch(url):
    for root,name in [('ProgramFiles(x86)',r'Microsoft\Edge\Application\msedge.exe'),('ProgramFiles',r'Google\Chrome\Application\chrome.exe'),('LOCALAPPDATA',r'Google\Chrome\Application\chrome.exe')]:
        app=Path(os.environ.get(root,''))/name
        if app.is_file():
            try:
                subprocess.Popen([str(app),'--app='+url,'--window-size=1440,940'],close_fds=True)
                return
            except OSError:pass
    webbrowser.open_new(url)

class State:
    def __init__(self,rows=(),destination=None):
        self.destination=Path(destination or style.ROOT/'out').resolve()
        self.jobs=rows;self.token=secrets.token_urlsafe(26)
        self.last=time.monotonic();self.has_client=False
        self.requests=set();self.exports={};self.lock=threading.Lock()
        self.watch=watch.Engine()
    def api(self,path,j,raw=None,filename=''):
        if path=='ready':
            try:ai=intro.model_details()
            except ValueError as exc:ai={'error':str(exc)}
            with self.watch.db() as c:look=self.watch.get(c,'theme','system')
            return dict(theme=look,version=watch.VERSION,templates=style.templates(),themes={k:style.theme(k) for k in style.THEMES},jobs=len(self.jobs),sample=workflow.demo(),ai=ai,destination=str(self.destination))
        if path=='job':
            i=int(j['index'])
            if not 0<=i<len(self.jobs):raise ValueError("任务编号无效。")
            return workflow.load_item(*self.jobs[i])
        if path=='ping':return {'ok':True}
        if path=='preference':
            v=j.get('theme')
            if v not in ('dark','light','system'):raise ValueError('无效外观。')
            with self.watch.db(True) as c:self.watch.set(c,'theme',v)
            return {'theme':v}
        if path=='watch-status':return self.watch.snapshot(j.get('all') is True)
        if path=='watch-settings':return self.watch.configure(j['config'],j.get('revision'))
        if path=='watch-suggest':return self.watch.suggest(j['terms'],'本机建议')
        if path=='watch-review-terms':return self.watch.decide(j.get('yes',[]),j.get('no',[]))
        if path=='watch-search-task':
            return {'task':self.watch.handoff(j.get('keywords',''),j.get('scope','all'),j.get('agent','generic'),j.get('mode','instant'))}
        if path=='watch-bing':
            url=self.watch.bing(j.get('keywords',''),j.get('scope','wechat'),j.get('index',0))
            if not webbrowser.open_new_tab(url):raise ValueError('无法打开默认浏览器。')
            return {'ok':True}
        if path=='watch-add-results':return self.watch.add_search_results(j.get('results'))
        if path=='watch-open-date':
            item,_,_=self.watch.row(j['id'])
            url=item.get('dateEvidence')
            if not url or not network.url_http(url) or not webbrowser.open_new_tab(url):
                raise ValueError('没有可用的发布日期原始来源。')
            return {'ok':True}
        if path=='watch-run':
            self.watch.start()
            return {'ok':True}
        if path=='watch-mark':
            self.watch.mark(j['id'],j['status'])
            return {'ok':True}
        if path=='watch-import':return self.watch.import_item(j['id'],j.get('confirmed') is True)
        if path=='watch-open':
            hit,_,_=self.watch.row(j['id'])
            if not webbrowser.open_new_tab(hit['url']):raise ValueError('无法打开原页。')
            return {'ok':True}
        if path=='template':return style.change_template(j['name'],j.get('style'))
        if path=='restore':
            a=style.valid_article(j['article']);a['warnings']=[str(x)[:240] for x in j['article'].get('warnings',[])[:25]]
            return {'article':a,'style':style.theme(j['style'],a)}
        if path=='render':return style.render(j['article'],j['style'])
        if path=='auto':return style.theme('auto',j['article'])
        if path=='reference':
            if raw is not None:
                if Path(filename).suffix.lower() not in ('.html','.htm'):raise ValueError('请拖入 HTML 文件，或粘贴参考链接。')
                src=ingest.decode(raw)
            elif j.get('url'):src=ingest.decode(ingest.page_bytes(j['url'])[0])
            else:src=j['html']
            return style.inspect_style(src)
        if path=='picture':return {'data':ingest.encode_image(raw)}
        if path=='ingest':
            if raw is not None:
                if Path(filename).suffix.lower()=='.url':raise ValueError('直接粘贴网址可避免快捷方式访问未确认的网页。')
                a=ingest.from_bytes(filename,raw)
            elif 'url' in j:a=ingest.from_url(j['url'])
            else:a=ingest.from_bytes('粘贴.'+('html' if j.get('html') else 'md'),(j.get('html') or j['text']).encode())
            return dict(article=a,style=style.theme('auto',a))
        if path=='pictures':
            a=style.valid_article(j['article']);a['warnings']=[]
            ingest.download_pictures(a)
            return dict(assets=a['assets'],warnings=a['warnings'])
        if path=='ai':
            if j.get('consent') is not True:raise ValueError('尚未确认调用模型。')
            return {'text':intro.generate(j['article'],j.get('model'))}
        if path=='request':
            k=intro.request_task(j['article']);self.requests.add(k);return {'id':k}
        if path=='reply':
            if j['id'] not in self.requests:raise ValueError('无效请求。')
            return {'text':intro.get_reply(j['id'])}
        if path=='extract':
            import re
            body=ingest.clean(j['article']['body'])
            paragraphs=[s.strip() for s in body.splitlines() if not s.startswith(('#','!','>')) and len(s.strip())>12]
            introtext=''.join(paragraphs or [body])
            out=re.split(r'(?<=[。！？!?])',introtext)
            s=out[0]
            if len(s)<50 and len(out)>1 and len(s+out[1])<=145:s+=out[1]
            return {'text':s[:145]+('…' if len(s)>145 else '')}
        if path=='export-start':
            key=secrets.token_hex(8)
            folder=workflow.new_dir(self.destination)
            with self.lock:self.exports[key]=dict(folder=folder,rows=[])
            return {'id':key,'folder':str(folder)}
        if path in ('export-one','export-skip'):
            with self.lock:
                task=self.exports[j['id']]
                idx=len(task['rows'])+1
                if path=='export-skip':
                    phase='import' if j.get('stage')=='import' else 'export'
                    name=ingest.clean(j.get('name') or '未命名稿件')[:200]
                    error=ingest.clean(j.get('error') or '此稿未导出。')[:250]
                    r={'index':idx,'ok':False,'stage':phase,'title':name,'error':error}
                else:
                    raw=j.get('article')
                    title=ingest.clean(raw.get('title',''))[:200] if isinstance(raw,dict) else ''
                    try:
                        a=style.valid_article(raw)
                        a['warnings']=[str(x)[:240] for x in raw.get('warnings',[])[:25]]
                        r=workflow.output(dict(article=a,style=j.get('style')),task['folder'],idx)
                    except (ValueError,TypeError,KeyError,OSError) as ex:
                        r={'index':idx,'ok':False,'stage':'export','title':title or '未命名稿件','error':str(ex)[:250]}
                task['rows'].append(r)
                data={'version':1,'out':str(task['folder']),'results':task['rows']}
                draft=task['folder']/'.manifest.tmp'
                draft.write_text(json.dumps(data,ensure_ascii=False,indent=2),'utf-8')
                draft.replace(task['folder']/'manifest.json')
                return {'result':r,'folder':data['out']}
        if path=='open-folder':
            os.startfile(str(self.exports[j['id']]['folder']))
            return {'ok':True}
        if path=='wechat':
            if not open_mp():raise ValueError('未能打开系统浏览器，请访问 https://mp.weixin.qq.com/')
            return {'ok':True}
        raise ValueError("不存在的操作。")

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,status,data=b'',mime='application/json; charset=utf-8'):
        self.send_response(status);self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")
        self.end_headers()
        if data:
            try:self.wfile.write(data)
            except OSError:pass
    def allowed(self,api=False):
        h=self.headers.get('Host','')
        if h!=self.server.authority:return False
        if not api:return True
        return self.headers.get('Origin')=='http://'+h and secrets.compare_digest(self.headers.get('X-Starletter',''),self.server.state.token)
    def do_GET(self):
        if not self.allowed():self.send(403);return
        key=self.path.split('?',1)[0]
        static={'/':('index.html','text/html'),'/app.js':('app.js','application/javascript'),'/app.css':('app.css','text/css'),'/watch.js':('watch.js','application/javascript'),'/watch.css':('watch.css','text/css'),'/orbit.svg':('orbit.svg','image/svg+xml')}
        if key not in static:self.send(404);return
        name,mime=static[key]
        self.send(200,(STATIC/name).read_bytes(),mime+'; charset=utf-8')
    def do_POST(self):
        if not self.allowed(True) or not self.path.startswith('/api/'):self.send(403);return
        obj=self.server.state
        obj.last=time.monotonic();obj.has_client=True
        network.PROXY_REQUEST.set(self.headers.get('X-Proxy-DNS')=='1')
        try:
            n=int(self.headers.get('Content-Length','0'))
            if n<0 or n>ingest.MAX_FILE:raise ValueError('本次数据超过 32 MiB，请拆分。')
            raw=self.rfile.read(n); path=self.path.split('/')[-1]
            if self.headers.get('Content-Type')=='application/octet-stream':
                name=Path(unquote(self.headers.get('X-Name',''))).name
                result=obj.api(path,{},raw,name)
            else:result=obj.api(path,json.loads(raw))
            self.send(200,json.dumps(result,ensure_ascii=False).encode('utf-8','replace'))
        except network.ProxyConsent as e:
            self.send(409,json.dumps({'error':str(e),'retryProxy':True}).encode())
        except Exception as e:
            msg=(str(e) if isinstance(e,(ValueError,FileNotFoundError)) else '本项未完成，请检查格式、编码或网络：'+type(e).__name__)
            self.send(400,json.dumps({'error':msg[:320]}).encode())

def make_server(rows=(),dest=None):
    httpd=ThreadingHTTPServer(('127.0.0.1',0), Handler)
    httpd.authority='127.0.0.1:'+str(httpd.server_port)
    httpd.state=State(rows,dest)
    httpd.entry='http://'+httpd.authority+'/#'+httpd.state.token
    return httpd
def run(rows=(),dest=None,manual=False):
    s=make_server(rows,dest)
    stopping=threading.Event()
    threading.Thread(target=s.state.watch.serve,args=(stopping,),daemon=True,name="starletter-watch").start()
    def idle():
        while True:
            time.sleep(20)
            if time.monotonic()-s.state.last> (540 if s.state.has_client else 180):
                s.shutdown();break
    threading.Thread(target=idle,daemon=True).start()
    if manual:print(s.entry,flush=True)
    else:launch(s.entry)
    try:s.serve_forever()
    except KeyboardInterrupt:pass
    finally:stopping.set();s.server_close()
