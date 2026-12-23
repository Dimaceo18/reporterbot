"""Public HTML discovery. One sequential queue per site."""
import re,json,time
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit,urldefrag
from urllib.request import build_opener,Request,HTTPRedirectHandler
from concurrent.futures import ThreadPoolExecutor

SITES={
'afisha.relax.by':('events',r'/(?:conserts|concerts|kino|cinema|theatre|expo|exhibitions|kids|party|afisha)/|/minsk/'),
'www.kvitki.by':('events',r'/bilietai/|/tickets/|/bilety/|/ru/.*-\d+'),
'ticketpro.by':('events',r'/event|/concert|/koncert|/teatr|/spektakl|/afisha'),
'24afisha.by':('events',r'/event|/minsk|/afisha|/concert'),
'bycard.by':('cinema',r'/movie|/film|/kino|/cinema|/afisha'),
'silverscreen.by':('cinema',r'/movie|/film|/kino|/cinema|/afisha'),
'www.slivki.by':('deal',r'skidk|akci|kupon|coupon|/minsk/'),
'skidy.by':('deal',r'skidk|akci|kupon|coupon|/minsk/'),
'kupon.by':('deal',r'skidk|akci|kupon|coupon|/minsk/'),
'minsknews.by':('news',r'/[\w-]{25,}/'),
'times.by':('news',r'/news/|/obshchestvo/|/kultura/'),
'www.onliner.by':('news',r'/20\d\d/\d\d/'),
'smartpress.by':('news',r'/news/|/idea/|/afisha/'),
'blizko.by':('news',r'/novosti/|/news/|/afisha/')}
TOPIC=re.compile('афиш|выставк|музе|ярмарк|киноп|киноте|спектак|фестивал|откры[лт]|концерт|бесплат|каток|куда сходить|премьер|скидк|распродаж|новое кафе|новый ресторан|vystavk|festival|koncert|konczert|afisha|otkry|yarmark|teatr|kuda-shodit',re.I)
def allowed(url,host):
    p=urlsplit(url)
    domain=host.removeprefix('www.')
    return p.scheme=='https' and p.hostname in {host,domain,'www.'+domain,*(['people.onliner.by','realt.onliner.by','money.onliner.by'] if domain=='onliner.by' else [])} and not p.username and p.port in (None,443)
class Redirect(HTTPRedirectHandler):
    def __init__(self,host): self.host=host
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed(newurl,self.host): raise ValueError('redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
class Document(HTMLParser):
    def __init__(self,raw):
        super().__init__()
        self.links={}
        self.meta={}
        self.text=[]
        self.schema=[]
        self.tag=''
        self.link=''
        self.script=None
        self.skip=False
        self.feed(raw)
        self.close()
    def handle_starttag(self,t,attrs):
        a=dict(attrs)
        if t=='a': self.link=a.get('href') or ''
        if t in ('style','script','noscript','svg'): self.skip=True
        if t=='script' and 'ld+json' in (a.get('type') or ''): self.script=[]
        if t=='meta':
            k=a.get('property') or a.get('name')
            if k in ('og:title','og:image','description','article:published_time','og:description'):
                self.meta[k]=a.get('content') or ''
        if t=='time' and a.get('datetime'): self.text.append(a['datetime'])
        if t in ('h1','article'): self.text.append('@@MAIN@@')
    def handle_endtag(self,t):
        if t=='a': self.link=''
        if t in ('style','script','noscript','svg'): self.skip=False
        if t=='script' and self.script is not None:
            try: self.schema.append(json.loads(''.join(self.script)))
            except ValueError: pass
            self.script=None
    def handle_data(self,d):
        if self.script is not None: self.script.append(d)
        if self.skip: return
        d=' '.join(d.split())
        if not d: return
        if self.link: self.links[self.link]=(self.links.get(self.link,'')+' '+d).strip()[:250]
        self.text.append(d)
    def record(self,url,kind):
        info=[]
        photo=self.meta.get('og:image','')
        def visit(obj):
            nonlocal photo
            if isinstance(obj,list):
                for v in obj: visit(v)
            elif isinstance(obj,dict):
                for k,v in obj.items():
                    if k=='image' and isinstance(v,str) and not photo: photo=v
                    if k in ('headline','name','datePublished','startDate','endDate','validThrough','price','priceCurrency','addressLocality','streetAddress','eventStatus','description') and isinstance(v,(str,float,int)):
                        info.append(k+' '+str(v)[:450])
                    elif isinstance(v,(list,dict)) and k not in ('itemListElement','author','publisher'): visit(v)
        visit(self.schema)
        body=' '.join(self.text)
        if '@@MAIN@@' in body: body=body.split('@@MAIN@@',1)[1]
        text=' '.join([*(v for k,v in self.meta.items() if k!='og:image'),*info,body.replace('@@MAIN@@','')])
        text=' '.join(text.split())[:5200]
        if photo: photo=urljoin(url,photo)
        return dict(url=url,kind=kind,text=text,photo=photo if photo.startswith('https://') else '')
def get(url,host):
    if not allowed(url,host): raise ValueError('domain')
    request=Request(url,headers={'User-Agent':'AfishaMinskBot/1.0','Accept-Language':'ru-BY,ru;q=0.9'})
    with build_opener(Redirect(host)).open(request,timeout=12) as res:
        if 'html' not in res.headers.get_content_type(): raise ValueError('format')
        return res.geturl(),Document(res.read(3500000).decode(res.headers.get_content_charset() or 'utf-8','replace'))
def candidates(doc,url,host):
    kind,pattern=SITES[host]
    scores={}
    for href,label in doc.links.items():
        try:
            link=urldefrag(urljoin(url,href))[0]
            if not allowed(link,host) or len(link)>400: continue
        except ValueError: continue
        path=urlsplit(link).path.lower()
        if len(path)<5 or re.search(r'login|register|contacts|/about|personal|cart|privacy|\.pdf|/tag/|/author/',path): continue
        topic=bool(TOPIC.search(path+' '+label))
        if kind=='news' and not topic: continue
        score=3*bool(re.search(pattern,path))+2*topic+2*bool(re.search(r'\d{4,}|[\w]+-[\w]+-',path))+int(len(label)>18)
        if score: scores[link]=score
    return sorted(scores,key=scores.get,reverse=True)
def crawl(host):
    kind=SITES[host][0]
    rows=[]
    bad=0
    try:
        try: root,doc=get('https://'+host+'/',host)
        except OSError:
            time.sleep(2)
            root,doc=get('https://'+host+'/',host)
        links=candidates(doc,root,host)
        for link in links[:6]:
            time.sleep(0.65)
            try:
                url,page=get(link,host)
                rec=page.record(url,kind)
                if len(rec['text'])>=70: rows.append(rec)
                if len(rows)>=4: break
            except Exception: bad+=1
        if not rows and kind!='news':
            rec=doc.record(root,kind)
            if len(rec['text'])>200: rows.append(rec)
        return host,rows,f'страниц {len(rows)}, ошибок {bad}'
    except Exception as e: return host,[],str(getattr(e,'code',type(e).__name__))
def collect():
    with ThreadPoolExecutor(7) as workers: return list(workers.map(crawl,SITES))
