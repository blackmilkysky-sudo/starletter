"""Synthetic watch protocol, pacing and persistence. No public network traffic."""
import tempfile, unittest, os, json, sys
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs
from xml.sax.saxutils import escape
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from starletter import watch, watch_sources as s, network

DOMAIN='observatory.example.org'
BASE='https://'+DOMAIN
FEED=BASE+'/rss'
PASSAGE='在本合成样例中，我们把虚构的星图与古历本放在一起，用时间线区分记录日期、推算日期和事件发生日期。这里没有真实历史主张，仅用于演示怎样观察正文读取。随后请打开原页核对图源、署名和授权，决定是否转成公众号草稿。'
HTML=('<article><h1>天文学史里的客星</h1><p>'+PASSAGE+'</p><p>'+PASSAGE+'</p></article>').encode()

def feed(items):
    records=[]
    for slug,title,desc in items:
        records.append('<item><title>'+title+'</title><link>'+escape(BASE+'/'+slug)+'</link><pubDate>Tue, 15 Dec 2026 03:17:02 GMT</pubDate><description>'+desc+'</description></item>')
    return ('<rss version="2.0"><channel>'+''.join(records)+'</channel></rss>').encode()

class Clock:
    def __init__(self): self.at=1_797_588_000
    def __call__(self):return self.at
    def sleep(self,n):self.at+=n

class TestWatch(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory(prefix='starletter-watch-')
        self.addCleanup(d.cleanup);self.path=Path(d.name)/'watch.sqlite3'
        self.clock=Clock();self.calls=[];self.cache={}
        self.payload=feed([('one?utm_campaign=sky','客星记录辨析','合成 RSS 示例'),
                           ('two','二十四节气观测手册','合成教学示例。'),
                           ('irrelevant','活动报告','与监测主题无关。')])
        self.robots=b'User-agent: *\nDisallow: /pay\n'
        def fetch(url,**kw):
            if kw.get('guard'):kw['guard'](url)
            self.calls.append(url)
            if url.endswith('/robots.txt'):
                if isinstance(self.robots,Exception):raise self.robots
                return self.robots,url,'text/plain'
            if url==FEED:return self.payload,url,'text/xml'
            return self.cache.get(url,HTML),url,'text/html'
        self.reader=lambda:s.Reader(fetch,self.clock,self.clock.sleep)
        self.e=watch.Engine(self.path,clock=self.clock,reader_factory=self.reader)
        self.cfg={**watch.DEFAULT,'terms':['客星','二十四节气'],'interval':15,
                  'sources':[{'kind':'feed','url':FEED,'name':'合成观测站'}],
                  'enabled':True,'fullHosts':[DOMAIN],'cacheFull':True,'domains':[DOMAIN]}

    def test_scheduler_two_rounds_and_persistence(self):
        self.e.configure(self.cfg)
        first=self.e.tick();first_at=self.clock.at
        self.assertEqual((first['new'],first['cached']),(2,2))
        p=self.e.snapshot();self.assertEqual(len(p['results']),2)
        self.assertEqual(p['results'][0]['dateKind'],'published')
        self.assertNotEqual(p['lastRun'],p['nextRun'])
        self.clock.at+=600
        self.assertIsNone(self.e.tick())
        self.clock.at=first_at+901
        self.payload=feed([('one?utm_campaign=converted','客星记录辨析','合成 RSS 示例'),
                           ('fresh','客星记录新页','合成资料。')])
        again=watch.Engine(self.path,clock=self.clock,reader_factory=self.reader)
        nxt=again.tick();self.assertEqual((nxt['new'],nxt['cached']),(1,1))
        hits=again.snapshot()['results'];self.assertEqual(len(hits),3)
        key=hits[0]['id'];body=again.import_item(key)['article']
        self.assertIn('虚构',body['body']);self.assertEqual(body['media'],'合成观测站')
        again.mark(key,'imported')
        self.assertEqual(len(again.snapshot()['results']),2)
        self.assertEqual(len(again.snapshot(archive=True)['results']),3)
        again.configure({**self.cfg,'cacheFull':False,'enabled':False})
        self.assertFalse(any(x['cached'] for x in again.snapshot(True)['results']))
        self.assertIsNone(again.tick())

    def test_nonoverlap_and_manual_limits(self):
        self.e.configure(self.cfg)
        ticket=self.e.claim(True);self.assertTrue(ticket)
        with self.assertRaisesRegex(ValueError,'已有'):self.e.claim(True)
        self.assertIsNone(self.e.tick())
        self.e.execute(ticket)
        with self.assertRaisesRegex(ValueError,'60 秒'):self.e.claim(True)
        other=watch.Engine(self.path,self.clock,self.reader)
        self.clock.at+=61
        self.assertTrue(other.claim(True))

    def test_scope_and_robots(self):
        self.payload=feed([('pay/report','客星史料','合成摘要。'),('one','客星报道','合成摘要。')])
        self.e.configure(self.cfg)
        r=self.e.tick();self.assertEqual((r['new'],r['cached']),(2,1))
        hit=next(x for x in self.e.snapshot()['results'] if x['fetchStatus']=='blocked')
        self.assertIn('robots',hit['fetchError'])
        self.assertNotIn(BASE+'/pay/report',self.calls)
        with self.assertRaisesRegex(ValueError,'robots'):self.e.import_item(hit['id'],True)
        self.assertFalse(s.host_allowed('notexample.org',['example.org']))
        cfg={**self.cfg,'domains':['else.example.org']}
        with self.assertRaisesRegex(ValueError,'限定域名'):self.e.configure(cfg)
        self.cache[BASE+'/one']=(b'<script type="application/ld+json">{"isAccessibleForFree": false}</script>'+HTML)
        with self.assertRaisesRegex(ValueError,'付费'):self.reader().full(BASE+'/one')
        self.robots=network.HttpStatus(403)
        with self.assertRaisesRegex(ValueError,'无法确认'):self.reader().discover(self.cfg['sources'][0])
        self.robots=network.HttpStatus(404)
        self.assertTrue(self.reader().discover(self.cfg['sources'][0]))

    def test_robots_wildcards_and_groups(self):
        rules,delay=s.robots_rules(b'User-agent: *\nDisallow: /anything\n\nUser-agent: Starletter\nDisallow: /private/*\nAllow: /private/public$\nDisallow: /campaign/*?*\nDisallow: /encoded%2f\nCrawl-delay: 2')
        self.assertEqual(delay,2.0)
        self.assertFalse(s.allowed(rules,BASE+'/private/no'))
        self.assertTrue(s.allowed(rules,BASE+'/private/public'))
        self.assertFalse(s.allowed(rules,BASE+'/private/public?token=demo'))
        self.assertFalse(s.allowed(rules,BASE+'/campaign/a?query=yes'))
        self.assertFalse(s.allowed(rules,BASE+'/encoded%2fpath'))
        self.assertTrue(s.allowed(rules,BASE+'/encoded/path'))
        self.assertTrue(s.allowed(rules,BASE+'/anything'))

    def test_atom_sitemap_index_and_dates(self):
        xml=('<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>古天文記録</title><link href="'+BASE+'/a"/><updated>2026-12-15T07:31:02+09:00</updated></entry></feed>').encode()
        a=s.xml_candidates(xml,FEED,'feed','样例')[0]
        self.assertEqual(a['dateKind'],'modified');self.assertIn('+09:00',a['sourceDate'])
        xml=('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>'+BASE+'/astronomical-calendar</loc><lastmod>2026-12-14</lastmod></url></urlset>').encode()
        a=s.xml_candidates(xml,BASE+'/map','sitemap','样例')[0]
        self.assertIn('calendar',a['title']);self.assertEqual(a['dateKind'],'modified')
        with self.assertRaisesRegex(ValueError,'子站点地图'):s.xml_candidates(b'<sitemapindex/>',BASE+'/map','sitemap','样例')
        with self.assertRaisesRegex(ValueError,'DTD'):
            s.xml_candidates(b'<!DOCTYPE rss><rss/>',FEED,'feed','样例')
        page='<nav><a href="/nav">真实不在正文</a></nav><main><li><time datetime="2026-12-16">12.16</time><a href="/topic">客星主题新文章</a></li><a href="https://another.example.com/a">不读取他站</a></main>'
        hits=s.index_candidates(page.encode(),BASE+'/news','样例');self.assertEqual(len(hits),1)
        self.assertEqual(hits[0]['sourceDate'],'2026-12-16');self.assertEqual(hits[0]['dateKind'],'listed')
        self.assertFalse(s.match(['solar term'], 'nonsolar terminology'));self.assertIn('天文史',s.match(['天文史'],'中国天文史料'))

    def test_suggestions_review_never_implicit(self):
        self.e.configure(self.cfg)
        self.e.suggest(['lunisolar calendar','古天文観測','客星'],'代理建议')
        reconstructed=watch.Engine(self.path,self.clock,self.reader)
        self.assertEqual(len(reconstructed.snapshot()['suggestions']),2)
        self.assertNotIn('古天文観測',reconstructed.snapshot()['config']['terms'])
        reconstructed.decide(['古天文観測'],['lunisolar calendar'])
        status=self.e.snapshot();self.assertIn('古天文観測',status['config']['terms'])
        self.assertNotIn('lunisolar calendar',status['config']['terms'])
        self.assertEqual(status['suggestions'],[])

    def test_brave_api_is_explicit_and_limited(self):
        feed=self.e.snapshot()
        self.assertFalse(feed['config']['search'])
        def stub(url,**kw):
            q=parse_qs(urlsplit(url).query)['q'][0]
            self.assertIn('"astronomical calendar"',q)
            self.assertIn('site:'+DOMAIN,q)
            self.assertFalse(kw['redirects'])
            self.assertEqual(kw['extra_headers']['X-Subscription-Token'],'synthetic-key')
            return json.dumps({'web':{'results':[{'url':BASE+'/fresh','title':'astronomical calendar research','page_age':'2026-12-08','description':'测试'},
                   {'url':'https://other.example.net/story','title':'not accepted'}]}}).encode(),url,'application/json'
        with patch.dict(os.environ,STARLETTER_BRAVE_KEY='synthetic-key'):
            hits=s.search(['astronomical calendar'],[DOMAIN],fetch=stub)
        self.assertEqual(len(hits),1);self.assertEqual(hits[0]['dateKind'],'indexed')

if __name__=='__main__':unittest.main()
