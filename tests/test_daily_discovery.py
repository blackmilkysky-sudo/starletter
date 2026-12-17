"""Daily date boundaries, ranking and public search handoff. Network is synthetic."""
from datetime import datetime,timezone,timedelta
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit

from starletter import watch,watch_policy as p,watch_search as q,watch_sources as s
from test_watch import Clock,feed,HTML,DOMAIN,BASE,FEED

def epoch(iso):return datetime.fromisoformat(iso).timestamp()

class DailyAndDiscovery(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory(prefix='starletter-1-2-');self.addCleanup(d.cleanup)
        self.path=Path(d.name)/'watch.sqlite3'
        self.clock=Clock()
        self.cfg={**watch.DEFAULT,'enabled':True,'cadence':'daily','dailyAt':'08:30','zone':'cn',
                  'terms':['历史星历','astronomical calendar'],'sources':[{'kind':'feed','name':'虚构刊物','url':FEED}]}
        self.calls=[]
        self.data=feed([('a','历史星历样例','甲'),('b','歷史星曆小样','乙')])

        def fetch(url,**kw):
            if fn:=kw.get('guard'):fn(url)
            self.calls.append(url)
            if url.endswith('/robots.txt'):return b'User-agent: *\nAllow: /',url,'text/plain'
            if url==FEED:return self.data,url,'text/xml'
            return HTML,url,'text/html'
        self.reader=lambda:s.Reader(fetch,self.clock,self.clock.sleep)
        self.e=watch.Engine(self.path,self.clock,self.reader)

    def test_daily_in_zone_manual_does_not_move_slot(self):
        self.clock.at=epoch('2026-12-17T16:00:00+00:00') # Beijing 00:00
        self.e.configure(self.cfg)
        self.assertEqual(self.e.snapshot()['nextRun'],'2026-12-18T00:30:00+00:00')
        self.e.execute(self.e.claim(True)) # manual early; next remains daily slot
        self.assertEqual(self.e.snapshot()['nextRun'],'2026-12-18T00:30:00+00:00')
        self.clock.at=epoch('2026-12-18T00:29:55+00:00');self.assertIsNone(self.e.tick())
        self.clock.at=epoch('2026-12-18T00:30:00+00:00')
        self.assertIsNotNone(self.e.tick())
        self.assertIsNone(self.e.tick())
        self.assertEqual(self.e.snapshot()['lastDaily'],'2026-12-18')
        self.assertEqual(self.e.snapshot()['nextRun'],'2026-12-19T00:30:00+00:00')

    def test_resume_after_multiday_miss_once(self):
        self.clock.at=epoch('2026-12-15T02:10:00+00:00')
        self.e.configure(self.cfg)
        self.assertIsNone(self.e.tick()) # no earlier same-day run at first enable
        self.clock.at=epoch('2026-12-19T01:01:00+00:00')
        other=watch.Engine(self.path,self.clock,self.reader)
        self.assertEqual(other.tick()['new'],1)
        self.assertIsNone(self.e.tick())
        self.assertEqual(other.snapshot()['lastDaily'],'2026-12-19')
        self.assertEqual(other.snapshot()['nextRun'],'2026-12-20T00:30:00+00:00')

    def test_tokyo_china_fixed_and_local_calendar_dates(self):
        now=epoch('2026-12-18T00:00:05+00:00')
        beijing=p.daily_slot(now,self.cfg)
        tokyo=p.daily_slot(now,{**self.cfg,'zone':'jp'})
        self.assertEqual(beijing[0],'2026-12-17')
        self.assertEqual(tokyo[0],'2026-12-18')
        row={'sourceDate':'2026-12-17T18:30:00-06:00','dateKind':'verified'}
        self.assertEqual(str(p.published(row,self.cfg)),'2026-12-18')
        z={**self.cfg,'zone':'windows','dailyAt':'09:30'}
        local=datetime.fromtimestamp(now)
        end=p.daily_slot(now,z)[1]
        self.assertEqual(datetime.fromtimestamp(end).hour,9)

    def test_top_n_age_is_publication_not_search_index(self):
        now=epoch('2026-12-17T10:10:00+00:00')
        self.clock.at=now
        rows=[s.link(BASE+'/'+i,i,dt,kind) for i,dt,kind in [
            ('old','2026-12-01','published'),('prev','2026-12-15','published'),
            ('latest','2026-12-17','published'),('updated','2026-12-17','modified'),
            ('miss','',''),('future','2026-12-20','published')]]
        cfg={**self.cfg,'ageDays':3,'includeUnverified':False,'maxCandidates':1}
        self.e.configure(cfg)
        with self.e.db(True) as c:r=self.e.store_hits(c,rows,cfg)
        self.assertEqual((r['eligible'],r['new']),(2,1))
        self.assertEqual(self.e.snapshot()['results'][0]['title'],'latest')
        cfg={**cfg,'order':'oldest'}
        self.e.configure(cfg)
        with self.e.db(True) as c:r=self.e.store_hits(c,rows,cfg)
        self.assertEqual(r['new'],1)
        self.assertEqual([k['title'] for k in self.e.snapshot()['results']],['prev','latest'])
        permitted={**cfg,'includeUnverified':True}
        self.assertEqual([k['title'] for k in p.choose(rows,permitted,now)],['prev','latest','updated','miss'])
        self.assertEqual([k['title'] for k in p.choose(rows,{**cfg,'yesterday':True},now)],[])

    def test_limit_downloads_independently_of_candidates(self):
        self.clock.at=epoch('2026-12-17T10:10:00+00:00')
        self.cfg.update(cadence='interval',maxCandidates=4,fullLimit=1,cacheFull=True,fullHosts=[DOMAIN])
        self.data=feed([(n,'历史星历 '+n,'合成示例') for n in ('a','b','c','d','e')])
        self.e.configure(self.cfg)
        out=self.e.tick()
        self.assertEqual((out['read'],out['eligible'],out['new'],out['fullTried'],out['cached']),(5,5,4,1,1))
        self.assertEqual(len(self.e.snapshot()['results']),4)
        self.assertEqual(sum(1 for u in self.calls if u not in (FEED,BASE+'/robots.txt')),1)

    def test_handoff_and_bing_url_never_request_results(self):
        self.clock.at=epoch('2026-12-17T10:10:00+00:00')
        self.e.configure({**self.cfg,'includeUnverified':False,'maxCandidates':4})
        prompt=self.e.handoff('星历','wechat')
        self.assertIn('site:mp.weixin.qq.com',prompt)
        self.assertNotIn('site:iau.org',prompt)
        u=self.e.bing('星历','web')
        self.assertEqual(urlsplit(u).hostname,'www.bing.com')
        self.assertEqual(parse_qs(urlsplit(u).query)['q'],['"星历"'])
        self.assertEqual(self.calls,[])
        meta=lambda u,t='2026-12-17': {'url':u,'title':'历史星历合成条目','published':t,'dateEvidence':u,'publisher':'虚构公众号'}
        value={'version':1,'kind':q.SEARCH_KIND,'articles':[
            meta('https://mp.weixin.qq.com/s/FAKE123?scene=1#rd'),
            meta('https://mp.weixin.qq.com/s/FAKE123?scene=2'),
            meta('https://www.bing.com/ck/a?fake=0'),
            meta('https://127.0.0.1/topic'),
            meta('https://site.example.org/review','2026'),
            {**meta('https://example.org/pub'),'dateEvidence':'https://other.example.org/pub'},
        ]}
        out=self.e.add_search_results(json.dumps(value))
        self.assertEqual((out['new'],out['skipped']),(1,2))
        r=self.e.snapshot()['results'][0]
        self.assertEqual(r['url'],'https://mp.weixin.qq.com/s/FAKE123');self.assertEqual(r['dateKind'],'verified')
        self.assertEqual(r['channel'],'wechat');self.assertEqual(r['fetchStatus'],'metadata')
        self.assertEqual(self.e.add_search_results(value)['new'],0);self.assertEqual(self.calls,[])

    def test_crossref_public_metadata_no_token(self):
        self.clock.at=epoch('2026-12-17T10:10:00+00:00')
        def api(u,**kw):
            self.assertEqual(urlsplit(u).hostname,'api.crossref.org')
            self.assertNotIn('extra_headers',kw)
            self.assertFalse(kw['redirects'])
            self.assertIn('from-pub-date:2026-12-11',parse_qs(urlsplit(u).query)['filter'][0])
            response={'message':{'items':[
                {'DOI':'10.1234/demo','title':['Astronomical calendar study'],
                 'container-title':['Demo Journal'],'published-online':{'date-parts':[[2026,12,16]]}},
                {'DOI':'10.1234/other','title':['Astronomical calendar updates'],
                 'published':{'date-parts':[[2026]]}}]}}
            return json.dumps(response).encode(),u,'application/json'
        opts={**self.cfg,'interval':15,'cadence':'interval','ageDays':7,'includeUnverified':False,
              'crossref':True,'terms':['astronomical calendar'],'sources':[]}
        runner=watch.Engine(self.path,self.clock,self.reader,scholarly=lambda t,c,n:q.crossref(t,c,n,fetch=api))
        runner.configure(opts)
        self.assertEqual(runner.tick()['new'],1)
        result=runner.snapshot()['results'][0]
        self.assertEqual(result['doi'],'10.1234/demo');self.assertEqual(result['dateKind'],'crossref')
        with self.assertRaisesRegex(ValueError,'Crossref'):runner.import_item(result['id'],True)
        self.assertFalse(self.calls)

if __name__=='__main__':unittest.main()
