"""Local/Cloud prompt contracts; never starts WorkBuddy or makes a network request."""
from pathlib import Path
from unittest.mock import patch
import tempfile,unittest,json
from datetime import datetime
from starletter import server,watch,watch_search

class WorkBuddyContract(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory(prefix='starletter-buddy-')
        self.addCleanup(d.cleanup)
        self.home=Path(d.name)
        self.now=datetime.fromisoformat('2026-12-17T12:00:00+08:00').timestamp()
        self.engine=watch.Engine(self.home/'test.sqlite3',clock=lambda:self.now)
        self.engine.configure({**watch.DEFAULT,'zone':'cn','yesterday':True,'terms':['客星']})

    def test_instant_workbuddy_is_an_explicit_handoff_only(self):
        server_state=server.State();server_state.watch=self.engine
        with patch.object(server.webbrowser,'open_new_tab') as browser:
            result=server_state.api('watch-search-task',{'scope':'wechat','agent':'workbuddy'})['task']
            browser.assert_not_called()
        self.assertIn('公众号信源搜索',result)
        self.assertIn('若当前版本和此任务可用',result)
        self.assertIn('不要登录',result)
        self.assertIn('2026-12-16',result)
        self.assertIn('导入结果',result)
        self.assertNotIn('--watch-add-results',result)

    def test_cloud_daily_dynamic_and_returns_metadata_only(self):
        prompt=self.engine.handoff('客星','all','workbuddy','cloud-daily')
        self.assertIn('每次执行',prompt)
        self.assertIn('UTC+08:00',prompt)
        self.assertIn('昨天',prompt)
        self.assertNotIn('2026-12-16',prompt)
        self.assertIn('云端执行只在对话中交付 JSON',prompt)
        self.assertIn('不要读取、写入或上传本机文件',prompt)
        self.assertNotIn('start.cmd',prompt)
        self.engine.configure({**watch.DEFAULT,'zone':'windows','terms':['客星']})
        prompt=self.engine.handoff('','wechat','workbuddy','cloud-daily')
        self.assertIn('勿用云端主机时区推测',prompt)

    def test_local_daily_requires_permission_and_same_result_schema(self):
        prompt=self.engine.handoff('','wechat','workbuddy','local-daily')
        self.assertIn('如果编辑已明确授权',prompt)
        self.assertIn('local/incoming',prompt)
        self.assertIn('--watch-add-results',prompt)
        self.assertIn('不要申请全盘权限',prompt)
        u='https://mp.weixin.qq.com/s/FAKE-FOR-TEST'
        inside={'version':1,'kind':'starletter-search','articles':[
               {'title':'合成客星记录','url':u,'publisher':'虚构机构','published':'2026-12-16','dateEvidence':u}]}
        self.assertEqual(self.engine.add_search_results(json.dumps(inside))['new'],1)
        self.assertEqual(self.engine.add_search_results(inside)['new'],0)
        self.assertEqual(self.engine.snapshot()['results'][0]['fetchStatus'],'metadata')
        self.assertFalse(self.engine.snapshot()['config']['enabled'])

    def test_other_agents_still_supported(self):
        for ident,name in [('codex','Codex'),('deepseek','DeepSeek Harness'),('antigravity','Antigravity')]:
            msg=self.engine.handoff('','all',ident,'instant')
            self.assertIn(name,msg)
            self.assertNotIn('公众号信源搜索',msg)
            self.assertIn('starletter-search',msg)
        with self.assertRaisesRegex(ValueError,'只为 WorkBuddy'):
            self.engine.handoff('','all','codex','local-daily')

if __name__=='__main__': unittest.main()
