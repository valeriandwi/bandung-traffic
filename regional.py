"""Public viewing links listed by Isola Bandung. Resolve short-lived HLS URLs in memory."""
import re,time
from urllib.parse import urljoin,urlsplit
import requests

KBB='atcs-dishubkbb.urbanaccess.net'
KAB='cctv.bandungkab.go.id'
PUBLIC={'pelindung.bandung.go.id':'/video/','pelindung.bandung.go.id:3443':'/video/',
        'dishub.bandungkab.go.id':'/cctv/',KAB:'/',KBB:'/'}
cache={}
def permitted(url):
    u=urlsplit(url)
    return u.scheme=='https' and u.netloc in PUBLIC and u.path.startswith(PUBLIC[u.netloc]) and '..' not in u.path

def resolve(cam,fetch):
    if cam.get('stream_cctv'):return cam['stream_cctv']
    if cam.get('external'):raise ValueError('Provider player only')
    key=cam['id']
    cached=cache.get(key)
    if cached and cached[0]>time.monotonic():return cached[1]
    src=cam['source']
    if 'provider_id' in cam:
        website=fetch(src,1500000).decode()
        rows=re.findall(r'\{\s*id:\s*(\d+),[^{}]*?streamUrl:\s*"([^"]+)"',website)
        for n,url in rows:
            if permitted(url) and urlsplit(url).netloc==KAB:
                cache['regency-'+n]=(time.monotonic()+600,url)
        if key not in cache:raise ValueError('Public feed unavailable')
        return cache[key][1]
    if urlsplit(src).netloc!=KBB:raise ValueError('Unknown directory')
    html=fetch(src,500000).decode()
    match=re.search(r'src="(channels/[a-zA-Z0-9-]+/config\.js)"',html)
    if not match:raise ValueError('No public player configuration')
    config=fetch(urljoin(src,match[1]),200000).decode()
    link=re.search(r'"source"\s*:\s*"(memfs/[\w.-]+\.m3u8)"',config)
    if not link:raise ValueError('No public HLS source')
    url=urljoin(src,link[1])
    cache[key]=(time.monotonic()+300,url)
    return url

# With SMALL_STREAMS, a master playlist's smallest variant that still fills the detector input is used.
SMALL_STREAMS=False
MIN_WIDTH,MIN_HEIGHT=512,288

def variant(raw):
    """Return the variant URI to follow in a master playlist."""
    rows,info=[],None
    for line in raw.splitlines():
        line=line.strip()
        if line.startswith('#EXT-X-STREAM-INF:'):info=line
        elif line and not line.startswith('#'):
            size=re.search(r'RESOLUTION=(\d+)x(\d+)',info or '')
            rate=re.search(r'(?<!AVERAGE-)BANDWIDTH=(\d+)',info or '')
            rows.append((line,(int(size[1]),int(size[2])) if size else None,int(rate[1]) if rate else 0))
            info=None
    if not rows:return None
    sized=[r for r in rows if r[1]]
    if not SMALL_STREAMS or len(sized)!=len(rows):return rows[-1][0]
    fit=[r for r in sized if r[1][0]>=MIN_WIDTH and r[1][1]>=MIN_HEIGHT]
    if not fit:return max(sized,key=lambda r:(r[1][0]*r[1][1],r[2]))[0]
    return min(fit,key=lambda r:(r[1][0]*r[1][1],-r[2]))[0]

def latest(cam,fetch):
    url=resolve(cam,fetch)
    root=urlsplit(url).netloc
    for level in range(2):
        raw=fetch(url,100000).decode('utf8')
        lines=[v.strip() for v in raw.splitlines() if v.strip() and not v.startswith('#')]
        if not raw.startswith('#EXTM3U') or not lines:raise ValueError('Playlist unavailable')
        master='#EXT-X-STREAM-INF:' in raw and not level
        target=urljoin(url,variant(raw) if master else lines[-1])
        if not permitted(target) or urlsplit(target).netloc!=root:raise ValueError('Unsupported media origin')
        if master:
            url=target
            cache[cam['id']]=(time.monotonic()+60,url)
            continue
        seq=re.search(r'#EXT-X-MEDIA-SEQUENCE:(\d+)',raw)
        if not seq or not urlsplit(target).path.endswith('.ts') or '#EXT-X-ENDLIST' in raw or '#EXT-X-KEY:' in raw:
            raise ValueError('No supported live segment')
        return int(seq[1])+len(lines)-1,target
    raise ValueError('No variant')
