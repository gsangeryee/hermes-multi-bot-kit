#!/usr/bin/env python3
"""Check references in an editorial draft and build a local report."""
import argparse
import datetime as dt
import fcntl
import hashlib
import html
from pathlib import Path
import re
import shutil
import sys
import tempfile
from brief_web import ARCHIVE, SCRATCH, hostname, now, read, write

def require(ok,message):
    if not ok:
        raise ValueError(message)

def field(item,name):
    v = item.get(name)
    require(isinstance(v,str) and v.strip() and not re.search(r'\[\d+\]|[\r\n]|https?://|\x00|\x60{3}',v),f'check {name}')
    return v.strip()

def card(c,n,pages,run,stage,at,signals):
    title,track,tag,reason,demo,alt,confidence,fact,signal = [
        field(c,k) for k in ('title','track','tag','why','demo','alt','confidence','fact','signal')]
    require(track in ('A','B'),'track A or B')
    label = 'B 軌（常青）'
    if track=='A':
        t = field(c,'template')
        require(t in ('A','B','C'),'template A/B/C')
        origin = dt.datetime.fromisoformat(field(c,'origin'))
        require(origin.tzinfo and dt.timedelta(0)<=at-origin<=dt.timedelta(hours=48),'A origin beyond 48h')
        label = 'A 軌（48h 快反）｜模板 '+t+{'A':' 新模型實測','B':' 新工具速通','C':' 熱門用法解析'}[t]
        label += '，截至 '+(origin+dt.timedelta(hours=48)).isoformat()
    params = c['params']
    require(isinstance(params,list) and len(params)==3 and len(set(params))==3,'three distinct checks')
    params = [field({'parameter':v},'parameter') for v in params]
    refs = c['refs']
    require(isinstance(refs,dict) and 1<=len(refs)<=3,'1-3 official sources')
    evidence,urls,ids = [],[],[]
    for key,lines in refs.items():
        require(re.fullmatch(r'W[1-9]\d*',key) and key in pages,'missing official page '+key)
        p = pages[key]
        require(p['status']==200 and isinstance(lines,list) and 1<=len(lines)<=8,'use retrieved pages and line numbers')
        url = p['url']
        host = hostname(url)
        text = (run/(key+'.txt')).read_text()
        spans = read(run/(key+'.json'))
        quotes = []
        for line in lines:
            require(type(line) is int and 1<=line<=len(spans),f'bad line {key}')
            a,b = spans[line-1]
            require(0 <= a < b <= len(text), 'invalid excerpt bounds')
            quote = text[a:b].strip()
            require(any(ch.isalnum() for ch in quote), 'empty evidence')
            quotes.append(quote)
        write(stage/'evidence'/(key+'.txt'),text)
        evidence.append(dict(id=key,source=key,author=host,url=url,read_at=p['read_at'],
                             published_at=c.get('dates',{}).get(key,'未知'),claim=fact,lines=lines,quotes=quotes))
        urls.append(url)
        ids.append(key)
    require(len(set(urls))==len(urls),'duplicate source URLs')
    cite = ''.join(f'[{i}]' for i in ids)
    info = dict(no=n,選題一句話=title,建議軌道=label,題材與商業標籤=tag,推薦理由=reason,
                開場畫面可拍的對照或操作=demo,需核對的3個硬參數=params,一手來源直達連結=urls,
                替代方案=alt,信心程度=confidence,發現訊號=signal,核實結論=fact,證據=evidence)
    signal_row = c['signal_id']
    require(signal_row in signals,'signal_id must be in current digest')
    origin = signals[signal_row]
    if signal_row.startswith('X'):
        link = origin['url']
        require(re.fullmatch(r'https://(?:x|twitter)\.com/[a-zA-Z0-9_]+/status/\d+',link),'invalid X signal URL')
        when = origin['created_at_iso']
    else:
        require(re.fullmatch(r'[0-9]+', origin['objectID']), 'invalid Hacker News ID')
        link = 'https://news.ycombinator.com/item?id='+origin['objectID']
        when = origin['created_at']
    # Ground the discovery in the local record, never mark a truncated X page as read.
    signal_text = (origin.get('text') if signal_row.startswith('X') else origin.get('title')) or ''
    record = ' '.join([signal_row,when,link,signal_text])
    source_file = stage/'evidence'/(signal_row+'.txt')
    write(source_file,record)
    discovered = '[' + signal_row + ']'
    info.update(訊號連結=link,訊號時間=when,訊號編號=signal_row)
    body = [f'## {n}. {title}',f'發現訊號（{when}，僅供參考） {signal} {discovered} {link}',f'原文核對 {evidence[0]["author"]} 等第一手資料顯示 {fact} {cite}',
            '```text',f'選題一句話｜{title}',f'建議軌道｜{label}',f'題材與商業標籤｜{tag}',
            f'推薦理由｜{reason}',f'開場畫面對照｜{demo}',*(f'硬參數 {i}｜{v}' for i,v in enumerate(params,1)),
            *('一手來源｜'+u for u in urls),f'替代方案｜{alt}',f'信心程度｜{confidence}','```']
    chat = f'{n}. {title} · {label}\n發現訊號 {signal_row} {signal} {discovered}\n核實 {evidence[0]["author"]} {fact} {cite}\n開場畫面｜{demo}\n'+ ' '.join(urls)
    return info,'\n'.join(body),chat

def render(md):
    lines = ['<!doctype html><html lang="zh-TW"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
             '<title>AI 晨報</title><style>body{max-width:54rem;margin:auto;padding:1.5rem;color:#192e42;font:17px/1.7 system-ui;overflow-wrap:anywhere}h2{margin-top:2em;color:#125278}pre{white-space:pre-wrap;background:#f0f6fa;padding:1em;border-left:4px solid #ce8415;font:inherit}a{color:#066796}</style><main>']
    code = False
    for raw in md.splitlines():
        if raw.startswith('```'):
            lines.append('</pre>' if code else '<pre>')
            code = not code
            continue
        if code:
            lines.append(html.escape(raw))
        elif raw:
            tag = 'h1' if raw.startswith('# ') else 'h2' if raw.startswith('## ') else 'p'
            line = html.escape(raw.split(' ',1)[1] if tag.startswith('h') else raw)
            line = re.sub(r'https://[^\s<>"]+',r'<a href="\g<0>">\g<0></a>',line)
            lines.append(f'<{tag}>{line}</{tag}>')
    return '\n'.join(lines+['</main></html>'])

def check(folder):
    snap = read(folder/'topic-snapshot.json')
    status = read(folder/'collection-status.json')
    md = (folder/'daily-brief.md').read_text()
    web = (folder/'daily-brief.html').read_text()
    chat = (folder/'chat-delivery.md').read_text()
    require(status['candidate_count']==snap['candidate_count']==len(snap['candidates']),'candidate count')
    require(web==render(md),'HTML differs')
    for i,c in enumerate(snap['candidates'],1):
        title = f"{i}. {c['選題一句話']}"
        require(c['no']==i and '## '+title+'\n' in md and html.escape(title) in web and title in chat,'card mismatch')
        require(len(c['需核對的3個硬參數'])==3 and 1<=len(c['一手來源直達連結'])<=3,'fields')
        require(all(v in md and html.escape(v) in web for v in [*c['需核對的3個硬參數'],*c['一手來源直達連結'],c['建議軌道']]),'fields differ')
    for c in snap['candidates']:
        signal_id = c['訊號編號']
        signal = (folder/'evidence'/(signal_id+'.txt')).read_text()
        require(c['訊號連結'] in signal and f'[{signal_id}]' in chat and f'[{signal_id}]' in md, 'signal mismatch')
        for ev in c['證據']:
            citation = '[' + ev['source'] + ']'
            require(all(citation in doc and ev['url'] in doc for doc in (md,chat)), 'missing citation')
            raw = (folder/'evidence'/(ev['source']+'.txt')).read_text()
            require(all(q and q in raw for q in ev['quotes']),'archived evidence mismatch')
    return dict(verified_at=now().isoformat(),candidate_count=len(snap['candidates']),references_and_excerpts_present=True,
                html_cards_match=True,files={f:hashlib.sha256((folder/f).read_bytes()).hexdigest() for f in (
                    'daily-brief.md','daily-brief.html','topic-snapshot.json','collection-status.json','chat-delivery.md')})

def publish(stage,day,full,run):
    target = ARCHIVE/day
    ARCHIVE.mkdir(exist_ok=True,parents=True)
    with (ARCHIVE/'.brief-publish.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(not target.is_symlink(),'archive symlink')
        require(not (run/'published').exists(), 'already published')
        target.mkdir(exist_ok=True)
        if not full and (target/'daily-brief.md').exists():
            write(target/'screening.json',read(stage/'topic-snapshot.json'))
            write(run/'published',now().isoformat())
            return
        old = run/'before-publish'
        old.mkdir(exist_ok=True)
        saved = []
        def replace(src,dst):
            require(not dst.parent.is_symlink() and not dst.is_symlink(),'unsafe destination')
            dst.parent.mkdir(exist_ok=True)
            bak = old/str(len(saved))
            if dst.exists():
                shutil.copyfile(dst,bak)
            else:
                bak = None
            saved.append((dst,bak))
            write(dst,src.read_text())
        try:
            for file in stage.rglob('*'):
                if file.is_file() and not file.name.endswith('.lock'):
                    replace(file,target/file.relative_to(stage))
            if full:
                verified = check(target)
                require(verified['files']==read(stage/'verification.json')['files'],'copy mismatch')
                replace(target/'daily-brief.md',ARCHIVE/'latest-full.md')
                write(run/'date.txt',day+'\n')
                replace(run/'date.txt',ARCHIVE/'latest-full-date.txt')
                write(target/'verification.json',dict(verified,status='passed',latest_full_updated=True))
            write(run/'published',now().isoformat())
        except BaseException:
            for dst,bak in reversed(saved):
                if bak:
                    write(dst,bak.read_text())
                else:
                    dst.unlink(missing_ok=True)
            raise

def build(run):
    require(run.parent==SCRATCH and run.name.startswith('brief-'),'invalid run')
    status = read(run/'status.json')
    draft = read(run/'draft.json')
    at = now()
    end = dt.datetime.fromisoformat(status['window_beijing']['end'])
    day = status['date']
    require(day==str(end.date()),'invalid snapshot date')
    dry = status['dry_run'] or status['replay']
    require(dry or 0<=(at-end).total_seconds()<1800,'expired input')
    require(not (run/'published').exists(),'already published')
    stage = Path(tempfile.mkdtemp(prefix='stage-',dir=run))
    pages = read(run/'official.json') if (run/'official.json').exists() else []
    gaps = list(status['gaps'])
    gaps += [p['key']+' '+p['error'] for p in pages if p['status']!=200]
    if draft.get('gap'):
        gaps.append(field(draft,'gap'))
    pool = f"本機提供 {status['topic_count']} 筆標題供比對。"
    note = pool + (' 資料缺口｜'+'、'.join(gaps) if gaps else '')
    cards = draft['cards']
    require(isinstance(cards,list) and len(cards)<=5,'0-5 cards')
    full = bool(cards)
    status.update(mode='full' if full else 'brief',candidate_count=len(cards),generated_at=at.isoformat(),gaps=gaps,
                  official=[{k:v for k,v in p.items() if k not in ('links','excerpt')} for p in pages],
                  summary={'status':'editorial' if full else 'off'})
    snap = {k:status[k] for k in ('date','mode','generated_at','window_utc','window_beijing','topic_count','candidate_count','gaps')}
    snap['candidates'] = []
    prior = read(run/'digest-input.json')['previous']
    if not full:
        snap['leads'] = field(draft,'screen')
        same = prior and prior[0].get('mode')=='brief' and prior[0]['leads']==snap['leads'] and not gaps
        reply = '今日無變化' if same else snap['leads']+'\n'+note
        if status['x']['status']!='ok' or any(r['status']!='ok' for r in status['hn']['routes']):
            reply = '來源不足，尚無法判斷。\n'+reply
    else:
        summary = field(draft,'summary')
        related,scan = field(draft,'pool'),field(draft,'scan')
        if prior and prior[0]['date']==day:
            require(draft.get('changes'),'same-day changes required')
        change = field(draft,'changes') if draft.get('changes') else ''
        signals = read(run/'signals.json')
        by_signal = {f'X{i}':v for i,v in enumerate(signals['x'],1)}
        by_signal.update({'H'+h['objectID']:h for h in signals['hn']})
        (stage/'evidence').mkdir()
        write(stage/'evidence'/'discovery-ledger.json',pages)
        title = ('【離線示範】' if status['replay'] else '') + 'AI 晨報 · ' + day
        intro = summary
        body = ['# '+title,'時間（UTC+8） '+status['window_beijing']['start']+' 至 '+end.isoformat()+f' · {len(cards)} 則候選','## 今日晨報摘要',intro]
        chat = [intro]
        for n,c in enumerate(cards,1):
            info,section,msg = card(c,n,{p['key']:p for p in pages},run,stage,at if not dry else end,by_signal)
            snap['candidates'].append(info)
            body.append(section)
            chat.append(msg)
        used = {ev['source']: ev['url'] for c in snap['candidates'] for ev in c['證據']}
        sources = '\n\n'.join(f'[{key}] {url}' for key,url in used.items())
        xs,hs = status['x'],status['hn']
        counts = f"X 時段內去重後 {xs['unique_24h']} 則，熱門榜同時段 {xs.get('top_24h',0)} 則。Hacker News 同時段去重後 {hs['unique']} 則，重疊 {hs['overlap']} 則。"
        body.extend(['## 歷史比對',related,pool,'## 動態速覽',scan,change,'## 來源與核對狀態',counts,note,sources])
        md = '\n\n'.join(body)+'\n'
        chat.extend([change,note,sources])
        reply = '\n\n'.join(v for v in chat if v)
        snap.update(summary=dict(generator='editorial',text=summary),pool_related=related,quick_scan=scan,changes=change,
                    report=dict(title=title,markdown_path='daily-brief.md',html_path='daily-brief.html'))
        write(stage/'daily-brief.md',md)
        write(stage/'daily-brief.html',render(md))
        write(stage/'chat-delivery.md',reply)
    write(stage/'collection-status.json',status)
    write(stage/'topic-snapshot.json',snap)
    if full:
        write(stage/'verification.json',dict(check(stage),status='passed',latest_full_updated=False))
    if not dry:
        publish(stage,day,full,run)
        reply = '本機存檔 ' + str(ARCHIVE/day) + '\n' + reply
    else:
        reply = 'DRY RUN '+str(stage)+'\n'+reply
    return reply

if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--run',required=True,type=Path)
    try:
        print(build(parser.parse_args().run.resolve()))
    except (Exception,SystemExit) as exc:
        if isinstance(exc,SystemExit) and exc.code==0:
            raise
        print('未存檔，檢查未通過。'+str(exc)[:360])
        sys.exit(1)
