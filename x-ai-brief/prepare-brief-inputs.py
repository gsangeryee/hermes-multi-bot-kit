#!/usr/bin/env python3
"""One fresh snapshot per run. Replays and dry runs never write to the archive."""
import argparse
import collections
import concurrent.futures as futures
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode, unquote
from brief_web import ARCHIVE, CST, DROP, HERE, SCRATCH, get, now, read, write

LIST = os.getenv('AI_BRIEF_X_LIST_ID', '')
LIST_NAME = os.getenv('AI_BRIEF_X_LIST_NAME', 'Watchlist')
AI = re.compile(r'\b(ai|ml|llms?|gpt|rag|mcp|gpu|tpu|agents?|agentsdk|diffusion|inference|cli|model[s]?|transformers?|open.?weights?|embeddings?|cuda|reasoning|tts|asr)\b|agentic|openai|anthropic|claude|deepseek|codex|gemini|openclaw|hermes|grok|qwen|ollama|llama|mistral|copilot|cursor|antigravity|hugging.?face|vibe.?cod|show hn|人工智能|模型|智能体',re.I)

def keys(p):
    url = (p.get('url') or '').split('?')[0].split('#')[0].rstrip('/')
    ident = str(p.get('id') or '')
    m = re.fullmatch(r'https?://(?:www\.)?(?:x|twitter)\.com/[^/]+/status/(\d+)',url,re.I)
    return [k for k in (ident, m[1] if m else '',url) if k]

def x_index(x,end):
    if end.tzinfo is None or dt.datetime.fromisoformat(x['collected_at']) != end or x['status']['list']['id'] != LIST:
        raise ValueError('snapshot time or list mismatch')
    start = end-dt.timedelta(days=1)
    saved, excluded = collections.Counter(), collections.Counter()
    rows, aliases = {}, {}
    for p in x['posts']:
        saved.update(set(p['sources']))
        try:
            stamp = dt.datetime.fromisoformat(p.get('created_at_iso') or '')
            if stamp.tzinfo is None:
                raise ValueError()
        except ValueError:
            excluded['unknown_time']+=1
            continue
        if not start < stamp <= end:
            excluded['outside']+=1
            continue
        ids = keys(p)
        if not ids:
            excluded['missing_id_url']+=1
            continue
        key = next((aliases[i] for i in ids if i in aliases),ids[0])
        row = rows.setdefault(key,dict(p,sources=[]))
        for i in ids:
            aliases[i] = key
        row['sources'] = sorted(set(row['sources']+p['sources']))
    rank = {}
    for n,p in enumerate(x['top_by_engagement'],1):
        key = next((aliases[i] for i in keys(p) if i in aliases),None)
        if key:
            rank.setdefault(key,n)
    list_source = 'list:' + x['status']['list']['name']
    order = dict.fromkeys([*rank,*(k for k,p in rows.items() if list_source in p['sources']),*rows])
    counts = collections.Counter(s for p in rows.values() for s in p['sources'])
    groups = []
    for g in [x['status']['list'],*x['status']['searches']]:
        name = 'search:'+g['query'] if 'query' in g else list_source
        groups.append({**g,'source':name,'saved':saved[name],'within_24h':counts[name]})
    ok = [g for g in groups if not g['error'] and g.get('backend')=='opencli']
    complete = (len(groups)==len(ok)==11 and len(x['posts'])==x['in_window_posts']
                and not excluded['unknown_time'] and not excluded['missing_id_url'] and bool(rows))
    info = dict(status='ok' if complete else 'partial' if ok else 'failed',raw=sum(g['count'] for g in groups),
                saved=len(x['posts']),unique_24h=len(rows),excluded=dict(excluded),top_saved=len(x['top_by_engagement']),
                top_24h=len(rank),groups=groups,collected_at=x['collected_at'])
    return info, [dict(rows[k],rank=rank.get(k)) for k in order]

def collect_x(run,end,replay,dry):
    out = run/'x-drop'
    if replay:
        path = replay
    else:
        cmd = [sys.executable,str(HERE/'fetch-x-opencli.py'),'--snapshot-at',end.isoformat(),
               '--list-id',LIST,'--list-name',LIST_NAME,'--out-dir',str(out),'--budget','110']
        subprocess.run(cmd,capture_output=True,timeout=115)
        path = out/(str(end.date())+'.json')
    x = read(path)
    info, rows = x_index(x,end)
    if not dry and rows:
        DROP.mkdir(parents=True,exist_ok=True)
        write(DROP/path.name,x)
        write(DROP/'latest.json',x)
    return info,rows

def hn(route,run,end,replay):
    hits, pages, errors = {}, [], []
    deadline = time.monotonic()+48
    def fetch(lo,hi,depth):
        subset = {}
        page = 0
        while True:
            filt = f'created_at_i>{lo},created_at_i<{hi+1}'+(',points>30' if route=='search' else '')
            url = 'https://hn.algolia.com/api/v1/'+route+'?'+urlencode(dict(tags='story',numericFilters=filt,hitsPerPage=1000,page=page))
            if replay:
                data = read(replay/f'hn-{route}-{page}-{end:%Y%m%d}.json')
                if filt not in unquote(data.get('params','')):
                    raise ValueError('HN replay window mismatch')
            else:
                left = deadline-time.monotonic()
                if left < 1 or len(pages)>=15:
                    raise TimeoutError('HN time/page budget')
                data = json.loads(get(url,min(12,left),6_000_000)[0])
            write(run/f'hn-{route}-{len(pages)}.json',data)
            total = int(data['nbHits'])
            if int(data['page']) != page:
                raise ValueError('wrong page')
            pages.append(dict(url=url,nbHits=total,nbPages=data['nbPages'],page=page,returned=len(data['hits'])))
            for h in data['hits']:
                if lo < int(h['created_at_i']) <= hi and (route!='search' or (h.get('points') or 0)>30):
                    subset[h['objectID']] = hits[h['objectID']] = h
            page += 1
            if page >= data['nbPages'] or page>=5 or not data['hits']:
                break
        if len(subset)==total and data.get('exhaustiveNbHits',True):
            return
        if depth>=3 or hi-lo<2 or replay:
            errors.append('coverage incomplete')
            return
        mid = (lo+hi)//2
        fetch(lo,mid,depth+1)
        fetch(mid,hi,depth+1)
    try:
        fetch(int(end.timestamp())-86400,int(end.timestamp()),0)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        errors.append(str(exc)[:90] if isinstance(exc,(ValueError,TimeoutError)) else type(exc).__name__)
    return dict(route=route,pages=pages,unique=len(hits),errors=errors,
                status='ok' if not errors else 'partial' if hits else 'failed'),hits

def local_topics(path):
    if not path:
        return []
    # Only ingest the plain text titles explicitly selected by the caller.
    if not path.is_file() or path.stat().st_size > 256_000:
        raise ValueError('expected a UTF-8 title list under 256 KB')
    return [line.strip()[:175] for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]

def history(day):
    result = []
    for path in sorted(ARCHIVE.glob('????-??-??/topic-snapshot.json'), reverse=True):
        date = path.parent.name
        if date > day:
            continue
        try:
            old = read(path)
            result.append(dict(date=date,mode=old.get('mode'),topics=[
                [c.get('no'),c.get('選題一句話') or c.get('选题一句话') or c.get('title'),c.get('開場畫面可拍的對照或操作') or c.get('首屏可拍的对照或操作') or c.get('首屏演示') or c.get('demo')]
                for c in old.get('candidates',[])],gaps=old.get('gaps'),leads=old.get('leads')))
        except (OSError,ValueError,AttributeError,TypeError):
            result.append(dict(date=date,error='unreadable'))
        if date < day:
            break
    return result

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--topics', type=Path, help='optional UTF-8 file, one title per line')
    ap.add_argument('--dry-run',action='store_true')
    ap.add_argument('--replay-x',type=Path)
    ap.add_argument('--replay-hn',type=Path)
    a = ap.parse_args()
    if bool(a.replay_x)!=bool(a.replay_hn) or (a.replay_x and not a.dry_run):
        ap.error('replay requires both files and --dry-run')
    if not (LIST.isascii() and LIST.isdigit()):
        ap.error('Set AI_BRIEF_X_LIST_ID to your numeric X list ID, or run python3 demo.py offline.')
    titles = local_topics(a.topics)
    t = time.monotonic()
    SCRATCH.mkdir(parents=True,exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix='brief-',dir=SCRATCH))
    end = dt.datetime.fromisoformat(read(a.replay_x)['collected_at']) if a.replay_x else now()
    if end.tzinfo is None:
        ap.error('snapshot lacks timezone')
    end = end.astimezone(CST)
    start = end-dt.timedelta(days=1)
    with futures.ThreadPoolExecutor(3) as ex:
        x = ex.submit(collect_x,run,end,a.replay_x,a.dry_run)
        routes = [ex.submit(hn,r,run,end,a.replay_hn) for r in ('search_by_date','search')]
        try:
            xs,posts = x.result()
        except Exception as exc:
            xs,posts = dict(status='failed',error=type(exc).__name__,groups=[],unique_24h=0),[]
        (recent,latest),(hot,trending) = [f.result() for f in routes]
    merged = {**latest,**trending}
    stories = sorted(merged.values(),key=lambda h:-(h.get('points') or 0))
    selected = [h for h in stories if AI.search(str(h.get('title'))+' '+str(h.get('url')))]
    hs = dict(routes=[recent,hot],unique=len(merged),overlap=len(latest.keys() & trending.keys()),signals=len(selected))
    gaps = [k+':'+s['status'] for k,s in [('X',xs),('HN latest',recent),('HN hot',hot)] if s['status']!='ok']
    day = str(end.date())
    prior = history(day)
    if any('error' in p for p in prior):
        gaps.append('history unreadable')
    status = dict(date=day,dry_run=a.dry_run,replay=bool(a.replay_x),topic_count=len(titles),x=xs,hn=hs,gaps=gaps,
                  window_beijing=dict(start=start.isoformat(),end=end.isoformat()),
                  window_utc=dict(start=start.astimezone(dt.timezone.utc).isoformat(),end=end.astimezone(dt.timezone.utc).isoformat()))
    write(run/'signals.json',dict(x=posts,hn=stories))
    # A compact, reader-addressable index for detailed follow-up on shortlisted items.
    write(run/'signal-details.jsonl','\n'.join(json.dumps([k,v],ensure_ascii=False) for k,v in
        [(f'X{i}',{f:p.get(f) for f in ('author','url','created_at_iso','sources','text','quoted_tweet')}) for i,p in enumerate(posts,1)]+
        [('H'+h['objectID'],{f:h.get(f) for f in ('title','url','created_at','points')}) for h in selected]))
    digest = dict(run=str(run),window=status['window_beijing'],gaps=gaps,pool_titles=titles,previous=prior,
        x_counts=[[g['source'],g['count'],g['saved'],g['within_24h'],g['error']] for g in xs['groups']],
        x_columns='id,original_rank,author,likes,preview (all eligible rows in order)',
        x=[[f'X{i}',p['rank'],p['author'],p['likes'],' '.join(p['text'].split())[:140]] for i,p in enumerate(posts,1)],
        hn_counts=[len(latest),len(trending),hs['overlap'],len(stories),len(selected)],
        hn_columns='id,points,title (AI/Show HN screening only)',
        hn=[['H'+h['objectID'],h['points'],h['title']] for h in selected])
    # One JSON row per signal, no fragile string replacement inside post text.
    def encode(v):
        return json.dumps(v,ensure_ascii=False,separators=(',',':'))
    fields = []
    for key,val in digest.items():
        value = '[\n'+',\n'.join(map(encode,val))+'\n]' if isinstance(val,list) else encode(val)
        fields.append(encode(key)+':'+value)
    write(run/'digest-input.json','{\n'+',\n'.join(fields)+'\n}')
    status['elapsed_s'] = round(time.monotonic()-t,2)
    write(run/'status.json',status)
    print(json.dumps(dict(run=str(run),dry_run=a.dry_run,replay=status['replay'],elapsed_s=status['elapsed_s'],
        gaps=gaps,topic_count=len(titles),x_raw=xs.get('raw'),x_unique=xs['unique_24h'],top=xs.get('top_24h'),
        hn=digest['hn_counts'],digest_chars=len((run/'digest-input.json').read_text())),ensure_ascii=False))

if __name__=='__main__':
    main()
