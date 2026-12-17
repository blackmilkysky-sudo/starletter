"""Local, synthetic, offline UI acceptance. Never launches WeChat or touches the real clipboard."""
from pathlib import Path
import sys, tempfile, threading, traceback, json
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from starletter import server,style,intro,workflow

def run(out):
    with tempfile.TemporaryDirectory(prefix='starletter-check-') as tmp,sync_playwright() as p:
        d=Path(tmp);style.LOCAL=d/'profile';intro.LOCAL=d/'profile'
        data=server.make_server([],d/'成品')
        threading.Thread(target=data.serve_forever,daemon=True).start()
        errors=[]
        browser=p.chromium.launch(channel='msedge',headless=True,args=['--no-first-run','--disable-background-networking'])
        w=browser.new_context(viewport={'width':1440,'height':920},reduced_motion='reduce')
        w.add_init_script("""window.received={}; Object.defineProperty(navigator,'clipboard',{configurable:true,value:{write:async function(items){for (const i of items){for(const t of i.types){window.received[t]=await (await i.getType(t)).text()}}}}});""")
        page=w.new_page();page.set_default_timeout(7000)
        page.on('pageerror',lambda exc:errors.append(str(exc)))
        page.on('dialog',lambda dlg:dlg.accept())
        page.on('console',lambda m:print(m.type,m.text[:200]) if m.type=='error' else None)
        page.route('**/*',lambda r:r.continue_() if r.request.url.startswith('http://'+data.authority+'/') else r.abort())
        def click(s):page.locator(s).click()
        def fill(s,v):page.locator(s).fill(v)
        def contains(s,v):expect(page.locator(s)).to_contain_text(v)
        def snap(name):
            if out:page.screenshot(path=str(out/name),full_page=True)
        try:
            page.goto(data.entry)
            contains('#paper','从地球出发')
            snap('星笺-主窗口.png')
            page.set_viewport_size(dict(width=1280,height=760));snap('小窗口.png')
            page.set_viewport_size(dict(width=1440,height=920))
            click('#paste');click('#textType')
            fill('#pasted','# 测试稿件\n\n观测星空的手册，**样稿**内容。\n\n## 标题二');click('#importBtn')
            contains('#paper','测试稿件')
            assert page.locator('#paper strong').inner_text()=='样稿'
            click('#ref');fill('#refText','<h1 style="font-size:32px;color:#215987">不带入的其他作者</h1><p style="font-size:19px;line-height:2.25">忽略正文</p>');click('#getRef')
            expect(page.locator('[data-style="bodySize"]')).to_have_value('19')
            expect(page.locator('[data-style="titleSize"]')).to_have_value('32')
            click('[data-tab=metadata]');fill('#author','测试作者');fill('#reviewer','测试审核');fill('[data-style=footer]','图片来源：测试素材')
            click('#ai');click('#request');contains('#taskLabel','请让 Agent')
            request=next((d/'profile'/'requests').glob('*.request.json'))
            intro.reply_task(request.name.split('.')[0],'已确认的 AI 导读回写测试。')
            expect(page.locator('#draft')).to_have_value('已确认的 AI 导读回写测试。')
            click('#adopt');contains('#paper','已确认的 AI 导读回写测试。')
            click('#saveTplMeta');fill('#tplName','定制测试');click('#storeTpl');expect(page.locator('#modal')).not_to_be_visible()
            contains('#paper','图片来源：测试素材')
            assert '测试作者' in (d/'profile'/'templates.json').read_text('utf-8')
            with patch.object(server,'open_mp',return_value=True) as fake_mp:
                click('#copyOne')
                page.wait_for_function("Object.keys(window.received).length==2")
                page.wait_for_timeout(300)
                assert fake_mp.call_count==1
            result=page.evaluate('window.received')
            assert '测试审核' in result['text/plain']
            assert '#215987' in result['text/html'] and '不带入的' not in result['text/html']
            pasted=page.evaluate("""() => {const field=document.createElement('div');field.contentEditable=true;document.body.appendChild(field);field.focus();document.execCommand('insertHTML',false,window.received['text/html']);const result=field.innerText;field.remove();return result}""")
            assert '测试审核' in pasted and '样稿' in pasted
            with page.expect_download() as dl:click('#saveDraft')
            dl.value.save_as(d/'副本.starletter')
            page.set_input_files('#files',str(d/'副本.starletter'))
            expect(page.locator('.q')).to_have_count(2)
            click('[data-tab=styles]');click('#applyAll');click('#exportAll')
            contains('#modalTitle','已导出 2 篇')
            assert len(list((d/'成品').glob('**/*.html')))==2
            click('#closeForm button')
            page.set_input_files('#files',[str(ROOT/'examples'/'单稿.md')]);contains('#paper','从地球出发')
            click('[data-mode=edit]');fill('#title','天文主题');click('[data-mode=preview]');contains('#paper','天文主题')
            click('#clear');click('#blank');fill('#body','手写正文');click('[data-mode=preview]');contains('#paper','手写正文')
            page.evaluate("""() => {const dt=new DataTransfer();dt.items.add(new File(['# 拖入稿\\n\\n拖放示例正文'],'拖放.md',{type:'text/markdown'})); document.querySelector('#drop').dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}))}""")
            contains('#paper','拖放示例正文')
            assert not errors,errors
            print('UI_SMOKE_PASS')
        except:
            snap('失败.png');print('page_errors:',errors);print(page.locator('body').inner_text()[:1200]);raise
        finally:
            browser.close();data.shutdown();data.server_close()
if __name__=='__main__':
    out=Path(sys.argv[1]) if len(sys.argv)>1 else None
    if out:out.mkdir(parents=True,exist_ok=True)
    run(out)
