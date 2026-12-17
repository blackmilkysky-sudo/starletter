"""Isolated Edge: upload, local-only batch, partial result, explicit Agent reply."""
import argparse,json,re,subprocess,sys,tempfile,time
from pathlib import Path
import pymupdf as pdf
from playwright.sync_api import sync_playwright,expect

def synthetic_pdf():
    with pdf.open() as doc:
        p=doc.new_page()
        p.insert_text((58,77),'合成星图档案',fontname='china-s',fontsize=22)
        p.insert_text((55,126),'本文用于演示，不含事实主张。',fontname='china-s',fontsize=12)
        return doc.tobytes()

def run(root,python,shots):
    with tempfile.TemporaryDirectory(prefix='starletter-visible-batch-') as tmp,sync_playwright() as p:
        d=Path(tmp);out=d/'已排版'
        cmd=[str(python),'-B','app.py','--serve','--out',str(out)]
        # Use a pristine unpacked app in release verification. For a direct
        # smoke run, copy source-only via the staging script first.
        worker=subprocess.Popen(cmd,cwd=root,encoding='utf-8',stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        b=None
        try:
            url=worker.stdout.readline().strip()
            assert url.startswith('http://127.0.0.1:'),worker.stderr.read()
            origin=url.split('/#')[0]
            b=p.chromium.launch(channel='msedge',headless=True)
            page=b.new_page(viewport={'width':1440,'height':950},reduced_motion='reduce')
            page.set_default_timeout(8000)
            traffic=[]
            errors=[]
            def route(r):
                traffic.append(r.request.url)
                if r.request.url.startswith(origin+'/'):
                    if '/api/export-one' in r.request.url:time.sleep(.27)
                    r.continue_()
                else:r.abort()
            page.route('**/*',route)
            page.on('dialog',lambda msg:msg.accept())
            page.on('pageerror',lambda exc:errors.append(str(exc)))
            q=page.locator
            page.goto(url);expect(q('#paper')).to_contain_text('从地球出发')
            assert q('#exportAll').is_visible()
            q('#files').set_input_files([
                {'name':'合成星图档案.pdf','mimeType':'application/pdf','buffer':synthetic_pdf()},
                {'name':'合成破损.docx','mimeType':'application/octet-stream','buffer':b'not a valid docx'},
                {'name':'合成小史试稿.md','mimeType':'text/markdown','buffer':'# 合成小史试稿\n\n问一问日月的资料。'.encode()}])
            expect(q('#modalTitle')).to_contain_text('有 1 篇未能导入')
            expect(q('#continueBatch')).to_contain_text('排版并导出可用的 2 篇')
            q('#closeForm button').click()
            expect(q('#queue .entry')).to_have_count(3)
            q('#queue .entry').nth(0).click();page.get_by_role('button',name='新月金',exact=False).click()
            q('#queue .entry').nth(2).click();page.get_by_role('button',name='极光青',exact=False).click()
            page.locator('#blank').click()
            page.locator('#title').fill('待补正文')
            q('#queue .entry').first.click()
            expect(q('#batchLabel')).to_have_text('批量排版并导出 2 篇')
            expect(q('#batchSummary')).to_contain_text('2 篇待修正')
            if shots:page.screenshot(path=str(shots/'星笺-批量排版入口.png'))
            q('#exportAll').click()
            expect(q('#batchStatus')).to_contain_text('正在处理')
            expect(q('#closeForm button')).to_be_disabled()
            expect(q('#modalTitle')).to_have_text('已导出 2 篇')
            expect(q('#batchTotals')).to_contain_text('2 篇未导出')
            expect(q('#batchOutput')).to_contain_text('合成破损.docx')
            expect(q('#batchOutput')).to_contain_text('待补正文：正文为空')
            if shots:page.screenshot(path=str(shots/'星笺-分项排版结果.png'))
            manifest=json.loads(next(out.rglob('manifest.json')).read_text('utf-8'))
            checks=manifest['results']
            assert [r['ok'] for r in checks]==[True,False,True,False],checks
            assert checks[1]['stage']=='import' and checks[3]['stage']=='export'
            assert checks[1]['title']=='合成破损.docx'
            assert all(Path(row['file']).is_relative_to(out) for row in checks if row['ok'])
            assert '#453829' in Path(checks[0]['file']).read_text('utf-8')
            assert '#283B3C' in Path(checks[2]['file']).read_text('utf-8')
            assert len(list(out.rglob('*.html')))==2 and len(list(out.rglob('*.txt')))>=2
            assert not any(x.endswith(('/api/ai','/api/request','/api/wechat')) for x in traffic)
            assert all(x.startswith(origin+'/') for x in traffic)
            # The bridge is an explicit user choice. A human-authorized local
            # Agent can answer a specific request with the documented CLI.
            q('#closeForm button').click()
            q('#agentHelp').click()
            expect(q('#modal')).to_contain_text('不会自动连接部署 Agent')
            q('#closeForm button').click()
            q('[data-tab=metadata]').click();q('#ai').click();q('#request').click()
            expect(q('#taskLabel')).to_contain_text('请让 Agent')
            ticket=re.search(r'\b[a-f0-9]{16}\b',q('#taskLabel').inner_text())[0]
            reply='这是明确同意后，通过本机命令回填的示例导读。'
            ret=subprocess.run([str(python),'-B','app.py','--reply',ticket,'--text',reply],
                               cwd=root,encoding='utf-8',capture_output=True,timeout=18)
            assert json.loads(ret.stdout)['ok'] is True,ret
            expect(q('#draft')).to_have_value(reply)
            q('#adopt').click();expect(q('#paper')).to_contain_text(reply)
            assert not any(x.endswith(('/api/ai','/api/wechat')) for x in traffic)
            assert not errors,errors
            print('BATCH_UI_EDGE_OK: 2 output / 2 failures in manifest / per-article style / no automatic agent or network calls')
            print('EXPLICIT_AGENT_REPLY_CLI_OK')
        finally:
            if b:b.close()
            worker.terminate();worker.wait(timeout=10)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('unpacked_root',type=Path,help='freshly extracted release folder')
    ap.add_argument('--python',type=Path,default=Path(sys.executable))
    ap.add_argument('--shots',type=Path)
    ns=ap.parse_args()
    root=ns.unpacked_root.resolve()
    assert not (root/'local').exists(), 'Use a fresh exclusive test copy, not a user workspace.'
    assert (root/'app.py').is_file()
    sys.path.insert(0,str(root))
    if ns.shots:ns.shots.mkdir(parents=True,exist_ok=True)
    run(root,ns.python,ns.shots)
