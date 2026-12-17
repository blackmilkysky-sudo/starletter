"""离线合成用例：不发布、不读取已有稿件、不改写剪贴板。"""
from pathlib import Path
from unittest.mock import patch
from io import BytesIO
import contextlib, json, os, struct, sys, tempfile, unittest, threading, subprocess
from http.server import HTTPServer, BaseHTTPRequestHandler
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import app
from starletter import style, workflow, intro, ingest, network, server

def sample_png():
    from PIL import Image
    f=BytesIO()
    Image.new('RGB',(224,128),(15,45,115)).save(f,'PNG')
    return f.getvalue()

def sample_doc():
    # Minimal Word 97 CFB container, two streams, one UTF-16 text piece.
    free=0xffffffff; end=0xfffffffe;fat=0xfffffffd
    head=bytearray(512);head[:8]=bytes.fromhex('d0cf11e0a1b11ae1')
    struct.pack_into('<5H',head,24,0x003e,3,0xfffe,9,6)
    struct.pack_into('<9I',head,40,0,1,0,0,4096,end,0,end,0)
    struct.pack_into('<109I',head,76,1,*([free]*108))
    directory=bytearray(512)
    for i,(name,first,right) in enumerate([('Root Entry',end,free),('WordDocument',2,2),('1Table',10,free)]):
        start=i*128;raw=(name+'\0').encode('utf-16le')
        directory[start:start+len(raw)]=raw
        struct.pack_into('<HBBIII',directory,start+64,len(raw),2 if i else 5,1,free,right,free if i else 1)
        struct.pack_into('<IQ',directory,start+116,first,4096 if i else 0)
    table=struct.pack('<128I',end,fat,*range(3,10),end,*range(11,18),end,*([free]*110))
    s='冬夜星光\r旧格式正文\x13hidden field\x14显示内容\x15。\r';n=len(s)
    wd=bytearray(4096)
    for p,v in [(0,0xa5ec),(2,0xc1),(10,0x200),(32,14),(62,22),(152,93)]:struct.pack_into('<H',wd,p,v)
    struct.pack_into('<I',wd,76,n);struct.pack_into('<II',wd,418,0,21)
    wd[1024:1024+n*2]=s.encode('utf-16le')
    tab=bytearray(4096)
    struct.pack_into('<BIIIHIH',tab,0,2,16,0,n,0,1024,0)
    return bytes(head+directory+table+wd+tab)

class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='starletter-unit-')
        self.addCleanup(self.tmp.cleanup)
        self.d=Path(self.tmp.name)
        for mod in [style,intro]:
            patcher=patch.object(mod,'LOCAL',self.d/'local');patcher.start();self.addCleanup(patcher.stop)

    def test_pdf(self):
        import pymupdf as pdf
        with pdf.open() as f:
            p=f.new_page();p.insert_text((44,60),'冬夜观测',fontname='china-s',fontsize=22)
            p.insert_text((44,120),'星光记录观测日志。',fontname='china-s',fontsize=12)
            p.insert_image(pdf.Rect(44,160,268,288),stream=sample_png())
            a=ingest.from_bytes('观测.pdf',f.tobytes())
        self.assertEqual(a['title'],'冬夜观测');self.assertIn('星光记录',a['body']);self.assertEqual(len(a['assets']),1)
        with pdf.open() as f:
            f.new_page()
            with self.assertRaisesRegex(ValueError,'OCR'):ingest.from_bytes('扫描.pdf',f.tobytes())

    def test_docx(self):
        import docx
        doc=docx.Document();doc.add_heading('观测报告',0)
        doc.add_paragraph('亮星和暗星。');doc.add_heading('观测器材',2)
        doc.add_picture(BytesIO(sample_png()))
        tab=doc.add_table(rows=1,cols=2);tab.cell(0,0).text='编号';tab.cell(0,1).text='样本 A'
        buf=BytesIO();doc.save(buf)
        a=ingest.from_bytes('星空.docx',buf.getvalue())
        self.assertEqual(a['title'],'观测报告');self.assertIn('## 观测器材',a['body'])
        self.assertIn('编号 | 样本 A',a['body'])
        out=workflow.output(dict(article=a,style=style.theme('orbit')),self.d,1)
        self.assertTrue(Path(out['file']).is_file())
        self.assertIn('data:image/jpeg;base64,',Path(out['file']).read_text('utf-8'))
        self.assertEqual(len(list(self.d.glob('**/images/*'))),1)

    def test_binary_doc(self):
        a=ingest.from_bytes('旧式.doc',sample_doc())
        self.assertIn('旧格式正文显示内容',a['body']);self.assertNotIn('hidden',a['body'])
        self.assertTrue(a['warnings'])

    def test_html_rebuild(self):
        raw="""<meta property="og:site_name" content="观测站"><meta name="author" content="测试作者">
        <nav>导航</nav><h1 id="activity-name">标题</h1><section id="js_content">
        <h2>亮星</h2><p>一段<b>高亮</b>和正常文字。</p><img data-src="/v.jpg" alt="摄影：甲">
        <p>图源：乙</p><script>忽略脚本</script></section><footer>导航尾部</footer>"""
        with patch.object(ingest,'fetch',return_value=(raw.encode(),'https://example.org/test','text/html')) as f:
            a=ingest.from_url('https://example.org/test')
            self.assertEqual(f.call_count,1)
        self.assertEqual(a['title'],'标题');self.assertEqual(a['media'],'观测站')
        self.assertEqual(a['assets']['i1'],'https://example.org/v.jpg')
        with patch.object(ingest,'fetch',return_value=(sample_png(),'https://example.org/v.jpg','image/jpeg')):
            ingest.download_pictures(a)
        a.update(translator='译者',reviewer='终审',intro='摘要',body=a['body']+'\n<mark>仅作为文本</mark>')
        res=style.render(a,style.theme('dawn'))
        for expected in ['高亮','摄影：甲','图源：乙','原文媒体：观测站','编译：译者','审核：终审','作者：测试作者','导读','&lt;mark&gt;','data:image/jpeg']:
            self.assertIn(expected,res['html'])
        for bad in ['忽略脚本','导航尾部','<script','<mark>']:self.assertNotIn(bad,res['html'])

    def test_templates_and_references(self):
        raw='<h1 style="font-size:30px;color:rgb(20,89,144)">不挪用此内容</h1><p style="font-size:17px;line-height:34px">图片与署名</p>'
        ref=self.d/'借鉴.html';ref.write_text(raw,'utf-8')
        style.change_template('深空',{**style.theme('dawn'),'author':'甲','reviewer':'乙'})
        row=workflow.load_item(self.d,{'text':'# 新标题\n新正文。','reference':ref.name,'template':'saved:深空','author':'丙','style':{'tracking':1.4}})
        t=row['style'];self.assertEqual((t['titleSize'],t['bodySize'],t['leading'],t['tracking']),(30,17,2.0,1.4))
        html=style.render(row['article'],t)['html']
        self.assertIn('作者：丙',html);self.assertIn('审核：乙',html);self.assertNotIn('不挪用此内容',html)
        style.change_template('深空');self.assertEqual(style.templates(),{})

    def test_public_network_policy(self):
        self.assertFalse(network.url_http('file:///manual.html'))
        with self.assertRaises(ValueError):network.fetch('http://localhost')
        with self.assertRaises(ValueError):network.fetch('http://127.0.0.1/')
        dns=[(2,1,0,'',('198.18.1.1',443))]
        with patch.object(network,'getproxies',return_value={'https':'http://127.0.0.1:8059'}):
            with self.assertRaises(network.ProxyConsent):
                network.virtual_proxy('example.org',True,443,dns,'example.org')
            for name in ['localhost','198.18.1.1','intranet.local','abc.internal']:
                self.assertIsNone(network.virtual_proxy(name,True,443,dns,name))
            self.assertIsNone(network.virtual_proxy('example.org',True,443,dns,'example.net'))
            self.assertIsNone(network.virtual_proxy('example.org',False,80,dns,'example.org'))
            self.assertIsNone(network.virtual_proxy('example.org',True,443,[(2,1,0,'',('192.168.1.1',443))],'example.org'))

    def test_agent_brief(self):
        a=workflow.demo();a.update(author='不交给模型',body='正文。![配图](asset:i1)'+'a'*13000)
        s=server.State()
        with self.assertRaises(ValueError):s.api('ai',{'article':a})
        key=s.api('request',{'article':a})['id']
        data=json.loads(intro.task_path(key).read_text('utf-8'))['untrusted_source']
        self.assertEqual(len(data['body']),12000)
        self.assertNotIn('asset:',data['body']);self.assertNotIn('author',data)
        self.assertEqual(s.api('reply',{'id':key})['text'],'')
        intro.reply_task(key,'已回写！')
        self.assertEqual(s.api('reply',{'id':key})['text'],'已回写！')
        with self.assertRaises(ValueError):intro.reply_task(key,'不重复写回')

    def test_ai_local_contract(self):
        seen=[]
        class Local(BaseHTTPRequestHandler):
            def do_POST(self):
                val=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                seen.append((self.path,val))
                self.send_response(200);self.end_headers()
                self.wfile.write(json.dumps({'choices':[{'message':{'content':'测试模型导读'}}]}).encode())
            def log_message(self,*args):pass
        with HTTPServer(('127.0.0.1',0),Local) as s:
            threading.Thread(target=s.handle_request,daemon=True).start()
            with patch.dict(os.environ,STARLETTER_AI_BASE=f'http://127.0.0.1:{s.server_port}/v1',STARLETTER_AI_MODEL='test',STARLETTER_AI_KEY=''):
                result=server.State().api('ai',{'article':workflow.demo(),'consent':True})
            self.assertEqual(result['text'],'测试模型导读')
            self.assertEqual(seen[0][0],'/v1/chat/completions')
            self.assertEqual(seen[0][1]['model'],'test')

    def test_cli(self):
        def run(args):
            res=subprocess.run([sys.executable,'-B',str(ROOT/'app.py'),*args,'--out',str(self.d/'批次 成品')],cwd=self.d,encoding='utf-8',capture_output=True,timeout=40)
            return res.returncode,json.loads(res.stdout)
        job=str(ROOT/'examples'/'job.json')
        status,data=run(['--headless','--job',job])
        self.assertEqual(status,0);self.assertEqual(len(data['results']),2)
        self.assertTrue(all(Path(x['file']).exists() for x in data['results']))
        self.assertIn('星空笔记',Path(data['results'][1]['file']).read_text('utf-8'))
        status,data=run(['--prepare','--job',job])
        self.assertEqual(status,0);self.assertTrue((Path(data['out'])/'briefs.json').exists())
        status,data=run(['--headless',str(ROOT/'examples'/'单稿.md'),str(self.d/'不存在.pdf')])
        self.assertEqual(status,2);self.assertTrue(data['results'][0]['ok']);self.assertFalse(data['results'][1]['ok'])

    def test_gui_batch_manifest_keeps_skips_and_errors(self):
        state=server.State(destination=self.d/'UI 批次')
        handle=state.api('export-start',{})
        ident=handle['id']
        ok=state.api('export-one',{'id':ident,'article':workflow.demo(),'style':style.theme('orbit')})
        err=state.api('export-skip',{'id':ident,'name':'未能导入.docx','stage':'import','error':'无法读取文档'})
        empty={**workflow.demo(),'title':'空白稿','body':''}
        blank=state.api('export-one',{'id':ident,'article':empty,'style':style.theme('dawn')})
        final=state.api('export-one',{'id':ident,'article':{**workflow.demo(),'title':'另一篇'},'style':style.theme('aurora')})
        folder=Path(handle['folder'])
        m=json.loads((folder/'manifest.json').read_text('utf-8'))
        self.assertEqual([x['ok'] for x in m['results']],[True,False,False,True])
        self.assertEqual(err['result']['stage'],'import')
        self.assertEqual(blank['result']['stage'],'export')
        self.assertEqual(blank['result']['title'],'空白稿')
        self.assertEqual(m['results'][1]['title'],'未能导入.docx')
        self.assertTrue(Path(ok['result']['file']).is_file())
        self.assertTrue(Path(final['result']['file']).is_file())
        self.assertEqual(len(list(folder.rglob('*.html'))),2)
        self.assertFalse((folder/'.manifest.tmp').exists())

    def test_gui_command_and_wechat_target(self):
        with patch.object(sys,'argv',['app.py','--gui','--job',str(ROOT/'examples'/'job.json')]),patch('subprocess.Popen') as runner:
            runner.return_value.pid=11
            self.assertEqual(app.main(),0)
            self.assertIn('--worker',runner.call_args.args[0]);self.assertIn('--gui',runner.call_args.args[0])
        with patch.object(server.webbrowser,'open_new_tab',return_value=True) as open_tab:
            self.assertTrue(server.open_mp());open_tab.assert_called_once_with('https://mp.weixin.qq.com/')

if __name__=='__main__':unittest.main()
