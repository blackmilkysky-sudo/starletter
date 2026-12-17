"""Daily slot, publication dates, and ranking for the watch inbox."""
from datetime import date, datetime, timedelta, timezone
import re

ZONES={'windows':None,'utc':timezone.utc,'cn':timezone(timedelta(hours=8)),
       'jp':timezone(timedelta(hours=9))}
WINDOWS=(0,1,3,7,14,30,90,365)
PUBLISHED={'published','crossref','verified'}
DEFAULTS={'cadence':'interval','dailyAt':'08:30','zone':'windows','ageDays':0,
          'yesterday':False,'includeUnverified':True,'order':'newest','maxCandidates':20,'fullLimit':4}
MAX_SELECT=80
MAX_FULL=12

def checked(v):
    out={**DEFAULTS}
    for k,choices in [('cadence',('interval','daily')),('zone',ZONES),('order',('newest','oldest'))]:
        x=v.get(k,out[k])
        if not isinstance(x,str) or x not in choices:raise ValueError('监测计划选项无效。')
        out[k]=x
    val=v.get('dailyAt',out['dailyAt'])
    if not isinstance(val,str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',val):
        raise ValueError('每日时间请填写 HH:MM。')
    out['dailyAt']=val
    def check_num(name,lo,hi,choices=None):
        x=v.get(name,out[name])
        if type(x)!=int or not lo<=x<=hi or (choices is not None and x not in choices):
            raise ValueError('日期范围或篇数无效。')
        out[name]=x
    check_num('maxCandidates',1,MAX_SELECT)
    check_num('fullLimit',1,MAX_FULL)
    check_num('ageDays',0,365,WINDOWS)
    for k in ('yesterday','includeUnverified'):
        out[k]=v.get(k,out[k]) is True
    return out

def local(ts,cfg):
    # An omitted tzinfo follows Windows' rules for the actual date, not a fixed
    # offset captured at app start. Fixed UTC offsets can be chosen explicitly.
    return datetime.fromtimestamp(ts,ZONES[cfg['zone']])

def daily_slot(now,cfg):
    """Latest due wall-clock slot and tomorrow's date; called with saved settings."""
    p=local(now,cfg)
    h,m=map(int,cfg['dailyAt'].split(':'))
    def when(d):return p.replace(year=d.year,month=d.month,day=d.day,hour=h,minute=m,
                                 second=0,microsecond=0,fold=0).timestamp()
    day=p.date()
    if when(day)>now:day-=timedelta(days=1)
    return day.isoformat(),when(day+timedelta(days=1))

def published(r,cfg):
    if r.get('dateKind') not in PUBLISHED:return None
    v=r.get('sourceDate','')
    try:
        if len(v)==10:return date.fromisoformat(v)
        d=datetime.fromisoformat(v.replace('Z','+00:00'))
        # Compare timezone-aware publication timestamps in the watch zone.
        if d.tzinfo is not None:d=local(d.timestamp(),cfg)
        return d.date()
    except (ValueError,TypeError,OverflowError):return None

def criteria(cfg,now):
    today=local(now,cfg).date()
    if cfg['yesterday']:
        d=today-timedelta(days=1)
        return d,d
    return today-timedelta(days=cfg['ageDays']-1) if cfg['ageDays'] else None,today

def choose(rows,cfg,now,filter_age=True):
    low,high=criteria(cfg,now)
    dated=[];uncertain=[]
    for item in rows:
        d=published(item,cfg)
        if d is None:
            if not filter_age or cfg['includeUnverified']:uncertain.append(item)
        elif not filter_age or (d<=high and (low is None or d>=low)):
            dated.append((d,instant(item),item))
    # Undated rows always trail dated rows. ISO timestamps with known offsets can
    # order same-day rows by real instant; day-only is not an assumed exact time.
    dated.sort(key=lambda x:(x[0],x[1]),reverse=cfg['order']=='newest')
    return [r for _,_,r in dated]+uncertain

def instant(item):
    v=item.get('sourceDate','')
    if isinstance(v,str) and len(v)>10:
        try:
            t=datetime.fromisoformat(v.replace('Z','+00:00'))
            if t.tzinfo:return t.astimezone(timezone.utc).timestamp()
        except (ValueError,OverflowError):pass
    return 0
