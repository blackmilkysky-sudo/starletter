"""Interactive keyword watch + visual acceptance, with synthetic data and no network."""
from pathlib import Path
import sys,time,tempfile,threading,json
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from starletter import style,server,watch
from test_watch import DOMAIN,FEED,feed,HTML,Clock

def run(out=None):
    with tempfile.TemporaryDirectory(prefix='starletter-watch-ui-') as tmp,sync_playwright() as p:
        d=Path(tmp);style.LOCAL=d/'profile';preview=p.chromium.launch(channel='msedge',headless=True)
        clock=Clock();db=d/'watch.sqlite3'
        def sink(url,**kw):
            if fn:=kw.get('guard'):fn(url)
            if url.endswith('/robots.txt'):return b'User-agent: *\nAllow: /\n',url,'text/plain'
            if url==FEED:return feed([('one','客星记录：日期和天象不相同','虚构示例：比较记录与观测方式，不代表实际资料。'),
                                     ('two','东亚古历的二十四节气','虚构示例：说明节气如何标注并保留来源。')]),url,'text/xml'
            return HTML,url,'text/html'
        watch3=watch.Engine(db,clock,reader_factory=lambda:watch.src.Reader(sink,clock,clock.sleep))
        data=server.make_server([],d/'exports');data.state.watch=watch3
        threading.Thread(target=data.serve_forever,daemon=True).start()
        context=preview.new_context(viewport={'width':1440,'height':950},
            color_scheme='light',reduced_motion='reduce')
        context.add_init_script("Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>{window.lastStarletterCopy=t}},configurable:true});")
        page=context.new_page();page.set_default_timeout(8500)
        page.on('dialog',lambda dg:dg.accept())
        errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)))
        t=lambda s:page.locator(s)
        def snap(name):
            if out: page.screenshot(path=str(out/name))
        def theme(value):
            expect(t('html')).to_have_attribute('data-theme',value)
        def action(btn):t(btn).click()
        def no_modal():expect(t('#modal')).not_to_be_visible()
        try:
            page.goto(data.entry);expect(t('#paper')).to_contain_text('从地球出发');theme('light')
            page.emulate_media(color_scheme='dark');theme('dark')
            action('#preferences');expect(t('#modal')).to_contain_text('如使用此工作流请注明「星笺」')
            expect(t('#modal')).to_contain_text(watch.VERSION)
            t('[name=starAppearance][value=light]').check();theme('light')
            page.reload();expect(t('#paper')).to_contain_text('从地球出发');theme('light')
            action('#preferences');expect(t('[name=starAppearance][value=light]')).to_be_checked()
            t('[name=starAppearance][value=dark]').check();theme('dark')
            t('#closeForm button').click();snap('星笺-排版深色.png')
            page.emulate_media(color_scheme='light');theme('dark')
            action('#preferences');t('[name=starAppearance][value=system]').check();theme('light');t('#closeForm button').click()
            t('#navWatch').focus();page.keyboard.press('Enter')
            expect(t('#watchPage')).to_be_visible();expect(t('#composition')).not_to_be_visible()
            expect(t('#watchResults')).to_contain_text('暂无可显示的线索')
            t('#watchTerms').fill('客星\n二十四节气')
            action('#sourceAdd');t('#sourceName').fill('星图阅览室 · 虚构');t('#sourceUrl').fill(FEED)
            action('#sourceConfirm');no_modal()
            t('#watchCadence').select_option('daily');t('#watchDaily').fill('08:30')
            t('#watchZone').select_option('cn');t('#watchOrder').select_option('oldest')
            t('#watchTop').fill('2');t('#watchAge').select_option('7');t('#watchUndated').uncheck()
            t('#wake').check()
            action('#watchAdvanced summary');t('#autoFull').check();t('#fullHosts').fill(DOMAIN);t('#watchFullN').fill('1')
            action('#watchSave')
            expect(t('#watchSave')).to_be_disabled();expect(t('#watchRun')).to_be_enabled()
            expect(t('#nextWatch')).to_contain_text('08:30')
            expect(t('#nextWatch')).to_contain_text('UTC+08:00')
            assert watch3.snapshot()['config']['order']=='oldest'
            assert watch3.snapshot()['config']['ageDays']==7 and watch3.snapshot()['config']['maxCandidates']==2
            action('#watchRun');expect(t('#watchResults .watchCard')).to_have_count(2,timeout=13000)
            expect(t('#watchResults')).to_contain_text('有正文')
            expect(t('#watchResults')).to_contain_text('来源标注发布 2026-12-15')
            expect(t('#lastWatch')).not_to_contain_text('未检查')
            expect(t('#watchState')).to_contain_text('取正文 1/1 篇')
            action('#watchAdvanced summary');expect(t('#toast')).not_to_be_visible(timeout=6000);page.emulate_media(color_scheme='dark');theme('dark');snap('星笺-监测深色.png')
            page.emulate_media(color_scheme='light');theme('light');snap('星笺-监测浅色.png')
            watch3.suggest(['historical astronomy','暦象年表'],'Agent 建议');action('#suggestWords')
            expect(t('#modal')).to_contain_text('Agent 建议')
            t('#suggestItems input').first.check();action('#acceptSuggest');no_modal()
            expect(t('#watchTerms')).to_have_value('客星\n二十四节气\nhistorical astronomy')
            expect(t('#suggestCount')).to_have_text('1')
            # User opens only original, does not navigate any logged-in editor.
            with patch.object(server.webbrowser,'open_new_tab',return_value=True) as browser:
                page.get_by_role('button',name='打开原文',exact=True).first.click()
                page.wait_for_function('true');time.sleep(.3);assert browser.call_count==1
            page.get_by_role('button',name='导入正文',exact=True).first.click()
            expect(t('#paper')).to_contain_text('仅用于演示')
            expect(t('#composition')).to_be_visible();expect(t('#watchPage')).not_to_be_visible()
            action('#navWatch');expect(t('#watchResults .watchCard')).to_have_count(1)
            t('#watchScope').select_option('all');expect(t('#watchResults')).to_contain_text('已导入')
            action('#webDiscover');t('#queryWords').fill('客星')
            expect(t('#queryAgent')).to_have_value('workbuddy')
            expect(t('#searchCopy')).to_have_text('复制给 WorkBuddy')
            expect(t('#agentHandoffHint')).to_contain_text('不代表能读取受限全文')
            action('#workBuddyHelp summary')
            expect(t('#workBuddyHelp')).to_contain_text('官方定时说明')
            expect(t('#workBuddyHelp a')).to_have_attribute('href',__import__('re').compile(r'https://www\.workbuddy\.cn/'))
            t('#buddyMode').select_option('cloud-daily')
            expect(t('#agentHandoffHint')).to_contain_text('复制不会创建任务')
            action('#searchCopy')
            expect(t('#webTaskText')).to_have_value(__import__('re').compile('云端执行只在对话中交付 JSON'))
            assert 'start.cmd' not in t('#webTaskText').input_value()
            t('#buddyMode').select_option('local-daily')
            action('#searchCopy')
            expect(t('#webTaskText')).to_have_value(__import__('re').compile('已明确授权'))
            assert '--watch-add-results' in t('#webTaskText').input_value()
            for x,name in [('codex','Codex'),('antigravity','Antigravity'),('deepseek','DeepSeek Harness')]:
                t('#queryAgent').select_option(x)
                expect(t('#searchCopy')).to_contain_text(name)
                expect(t('#buddyModeLabel')).not_to_be_visible()
            t('#queryAgent').select_option('workbuddy');t('#buddyMode').select_option('instant')
            t('#workBuddyHelp').evaluate("(node) => node.open=false")
            if out: page.screenshot(path=str(out/'星笺-推荐WorkBuddy.png'))
            with patch.object(server.webbrowser,'open_new_tab',return_value=True) as browser:
                action('#toBing');expect(t('#modalMsg')).to_contain_text('已打开默认浏览器')
                assert browser.call_count==1 and browser.call_args.args[0].startswith('https://www.bing.com/search?')
            action('#searchCopy')
            expect(t('#webTaskText')).to_have_value(__import__('re').compile('site:mp.weixin.qq.com'))
            t('#queryScope').select_option('web');expect(t('#toBing')).to_be_enabled()
            action('#searchImport')
            u='https://mp.weixin.qq.com/s/FAKE-SAMPLE'
            t('#webResultsText').fill(json.dumps({'version':1,'kind':'starletter-search','articles':[
               {'title':'《古星图编校》整理札记（虚构）','url':u,'publisher':'天文史示例',
                'published':'2026-12-17','dateEvidence':u,'note':'合成页面，仅用于演示。'}]},ensure_ascii=False))
            action('#webJsonImport');no_modal()
            t('#watchChannel').select_option('wechat');expect(t('#watchResults .watchCard')).to_have_count(1)
            expect(t('#watchResults')).to_contain_text('公众号')
            expect(t('#watchResults')).to_contain_text('整理札记')
            t('#watchChannel').select_option('all');expect(t('#watchResults .watchCard')).to_have_count(3)
            expect(t('#toast')).not_to_be_visible(timeout=6000)
            page.evaluate("document.querySelector('.watchConfig').scrollTop=0;document.querySelector('#watchPage').scrollTop=0;document.querySelector('#watchAdvanced').open=false")
            snap('星笺-每日查新.png')
            page.set_viewport_size({'width':460,'height':920})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
            action('#help');expect(t('#modal')).to_contain_text('关闭窗口后')
            assert not errors,errors
            print('WATCH_UI_PASS')
        except:
            snap('监测失败.png');print(page.locator('body').inner_text()[:2800],errors);raise
        finally: preview.close();data.shutdown();data.server_close()

if __name__=='__main__':
    out=Path(sys.argv[1]) if len(sys.argv)>1 else None
    if out:out.mkdir(parents=True,exist_ok=True)
    run(out)
