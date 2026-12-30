#!/usr/bin/env python3
"""Read approved public pages in parallel and return numbered verbatim excerpts."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin
from brief_web import SCRATCH, get, hostname, read, write

class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.parts = []
        self.links = []
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','noscript','svg','nav','footer'):
            self.skip += 1
        if tag=='a' and dict(attrs).get('href'):
            self.links.append(dict(attrs)['href'])
        if tag in ('p','div','li','h1','h2','h3','h4','br','tr','section','article','main'):
            self.parts.append('\n')
        if tag in ('td','th'):
            self.parts.append(' ')
    def handle_endtag(self,tag):
        if tag in ('script','style','noscript','svg','nav','footer'):
            self.skip = max(0,self.skip-1)
    def handle_data(self,data):
        if not self.skip:
            self.parts.append(data)

def extract(raw,url,mime):
    links = []
    if 'html' in mime or re.search(r'<!doctype html|<html\b',raw[:500],re.I):
        parser = Text()
        parser.feed(raw)
        raw = ''.join(parser.parts)
        for href in parser.links:
            try:
                u = urljoin(url,href).split('#')[0]
                if hostname(u)==hostname(url) and len(u)<=180 and u not in links and '?' not in u:
                    links.append(u)
            except ValueError:
                continue
    text = '\n'.join(' '.join(line.split()) for line in raw.splitlines() if line.strip())
    if len(text)<120 or re.search(r'just a moment\.\.\.|verify you are human|captcha challenge|access denied',text[:300],re.I):
        raise ValueError('no reliable page body')
    # Each selectable span is a literal substring of this archived text.
    spans = []
    for m in re.finditer(r'[^\n]+',text):
        a,b = m.span()
        while a<b:
            cut = min(b,a+370)
            if cut<b:
                cut = max(text.rfind(' ',a+160,cut),a+160)
            if cut>a:
                spans.append([a,cut])
            a = cut
    return text,spans,links

def page(item):
    run,key,req = item
    try:
        url = req['url']
        terms = [t.lower() for t in req.get('find',[]) if isinstance(t,str) and t][:10]
        raw,meta = get(url)
        text,spans,links = extract(raw,meta['url'],meta['mime'])
        write(run/(key+'.txt'),text)
        write(run/(key+'.json'),spans)
        def score(line):
            return sum(term in line.lower() for term in terms)
        lines = {i:text[a:b] for i,(a,b) in enumerate(spans,1)}
        order = sorted(lines,key=lambda i:-score(lines[i]))
        excerpt = {str(i):lines[i] for i in sorted(set([1]+order[:10]))}
        nav = sorted(links,key=lambda u:-score(u))[:8]
        return dict(key=key,**meta,lines=len(lines),excerpt=excerpt,links=nav)
    except Exception as e:
        return dict(key=key,status='unavailable',error=str(e)[:100] if isinstance(e,ValueError) else type(e).__name__)

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--run',type=Path)
    p.add_argument('urls',nargs='*')
    a = p.parse_args()
    if a.urls:
        import tempfile
        SCRATCH.mkdir(parents=True, exist_ok=True)
        run = Path(tempfile.mkdtemp(prefix='brief-test-',dir=SCRATCH))
        reqs = [dict(url=url) for url in a.urls]
    else:
        if not a.run:
            p.error('provide --run or public HTTPS URLs')
        run = a.run.resolve()
        if run.parent!=SCRATCH or not (run/'status.json').is_file():
            p.error('expected a prepared run directory')
        reqs = read(run/'requests.json')
    if not isinstance(reqs,list) or not 1<=len(reqs)<=12:
        p.error('expected 1 to 12 requests')
    dest = run/'official.json'
    old = read(dest) if dest.exists() else []
    items = [(run,'W'+str(i),r) for i,r in enumerate(reqs,len(old)+1)]
    with ThreadPoolExecutor(6) as ex:
        pages = list(ex.map(page,items))
    write(dest,old+pages)
    print(json.dumps(dict(run=str(run),pages=pages),ensure_ascii=False))

if __name__=='__main__':
    main()
