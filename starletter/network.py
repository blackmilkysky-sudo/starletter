"""Only fetch requested public HTTP(S) resources. Never reuse browser credentials."""
import http.client, ipaddress, socket, time, re, contextvars
from urllib.request import getproxies
from urllib.parse import urlsplit, urljoin, urlunsplit, quote

UA = 'Starletter/1.0 (+local reader)'
LIMIT = 6 * 1024 * 1024

def url_http(url):
    if not isinstance(url, str) or len(url)>4096 or any(ord(c)<32 for c in url) or "\\" in url:
        return ""
    try:
        p=urlsplit(url.strip())
        if p.scheme not in ("http","https") or p.username is not None or not p.hostname or '%' in p.hostname:
            return ""
        p.hostname.encode('idna')
        _=p.port
        return urlunsplit(p)
    except (ValueError,UnicodeError):
        return ""

def _public(ip):
    a=ipaddress.ip_address(ip)
    if getattr(a,'ipv4_mapped',None):
        a=a.ipv4_mapped
    return a.is_global and not (a.is_reserved or a.is_multicast or a.is_unspecified or getattr(a,'is_site_local',False))

class ProxyConsent(ValueError):
    """A user-selected public host is using a local virtual-DNS resolver."""
PROXY_DEFAULT=False
PROXY_REQUEST=contextvars.ContextVar('proxy_request',default=False)

def virtual_proxy(host,tls,port,addresses,original):
    # Never directly dial a fake IP. Allow a single explicitly approved HTTPS
    # host through the user's existing loopback HTTP CONNECT proxy, with SNI and
    # ordinary TLS verification. No ambient proxy credentials or redirect trust.
    if not tls or port!=443 or not addresses or host!=original:return None
    if not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2}|com|net|org|gov|edu|museum|int|info|space|science|news|online|site|press|art|xyz|blog|app|dev|tech|cloud)',host):return None
    if not all(ipaddress.ip_address(a[4][0]) in ipaddress.ip_network('198.18.0.0/15') for a in addresses):return None
    p=urlsplit(getproxies().get('https',''))
    if p.hostname not in ('127.0.0.1','::1') or p.scheme!='http' or p.username is not None or not p.port:return None
    if not (PROXY_REQUEST.get() or PROXY_DEFAULT):
        raise ProxyConsent('“'+host+'”由本机代理分配了虚拟地址。是否仅为本次读取使用系统已有的本机代理，按 HTTPS 验证该域名？不携带账号或登录信息。')
    return p

class HttpStatus(ValueError):
    def __init__(self,status):
        self.status=status
        super().__init__(f"网站返回 {status}。可改为粘贴正文或导入另存的 HTML。")

def fetch(url,image=False,*,kinds=None,limit=LIMIT,extra_headers=None,guard=None,redirects=True):
    # Resolve once per hop, verify each address and pin the connection to that address.
    # HTTPConnection still sets Host / SNI from the original hostname.
    start=time.monotonic()
    for hop in range(5):
        clean=url_http(url)
        if not clean: raise ValueError("请检查 HTTP(S) 链接，不支持带账号的网址。")
        if guard is not None:guard(clean)
        p=urlsplit(clean)
        host=p.hostname.encode('idna').decode('ascii')
        tls=p.scheme=='https'
        port=p.port or (443 if tls else 80)
        if port not in (80,443): raise ValueError("只读取公共网页的 80 / 443 端口。")
        if host.endswith(('.local','.localhost','.internal')) or host=='localhost':
            raise ValueError("不读取内网或本机网页。")
        addresses=socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
        if hop==0:original=host
        proxy=None
        if not addresses or not all(_public(e[4][0]) for e in addresses):
            proxy=virtual_proxy(host,tls,port,addresses,original)
        if not proxy and (not addresses or not all(_public(e[4][0]) for e in addresses)):
            raise ValueError("仅允许公开网站，不读取本机或内网地址。")
        if time.monotonic()-start>20: raise ValueError("网页读取超时，请改用粘贴正文。")
        addresses.sort(key=lambda e:e[0]!=socket.AF_INET)
        def dial(*_,**kw):
            last=None
            for af,st,proto,_,addr in addresses[:3]:
                sock=socket.socket(af,st,proto)
                try:
                    sock.settimeout(7)
                    sock.connect(addr)
                    return sock
                except OSError as exc:
                    last=exc
                    sock.close()
            raise last
        if proxy:
            conn=http.client.HTTPSConnection(proxy.hostname,proxy.port,timeout=10)
            conn.set_tunnel(host,443)
        else:
            conn=(http.client.HTTPSConnection if tls else http.client.HTTPConnection)(host,port,timeout=8)
            conn._create_connection=dial
        try:
            path=quote(p.path or '/',safe="/:@%!?&=+;,#$'()*-._~")
            if p.query: path+="?"+quote(p.query,safe="/:@%!?&=+;,$'()*-._~")
            conn.request('GET',path,headers={'User-Agent':UA,'Accept':', '.join(kinds) if kinds else ('image/*' if image else 'text/html,application/xhtml+xml,text/plain;q=0.8'),'Accept-Encoding':'identity',**(extra_headers or {})})
            res=conn.getresponse()
            if res.status in (301,302,303,307,308):
                if not redirects or extra_headers:raise ValueError('未跟随此类请求的跳转。')
                dest=urljoin(clean,res.getheader('Location',''))
                if tls and urlsplit(dest).scheme!='https': raise ValueError("不接受 HTTPS 降级跳转。")
                url=dest
                continue
            if res.status!=200: raise HttpStatus(res.status)
            kind=res.headers.get_content_type()
            if image:
                if not kind.startswith("image/"): raise ValueError("不是图片数据。")
            elif kind not in (kinds or ('text/html','text/plain','application/xhtml+xml')):
                raise ValueError("链接不是可读取的网页；请先下载文档，再从文件导入。")
            if res.getheader("Content-Encoding","identity").lower()!='identity':
                raise ValueError("站点只返回压缩内容，请另存网页后导入。")
            data=bytearray()
            while True:
                if time.monotonic()-start>25: raise ValueError("读取超时。")
                block=res.read(65536)
                if not block:break
                data.extend(block)
                if len(data)>limit: raise ValueError("网页、接口响应或配图超过读取上限。")
            return bytes(data),clean,kind
        finally: conn.close()
    raise ValueError("网页跳转次数过多。")
