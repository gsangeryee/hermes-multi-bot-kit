"""Bounded public HTTPS reader. Never follow redirects without a new address check."""
import datetime as dt
import ipaddress
import json
import os
from pathlib import Path
import queue
import re
import socket
import shutil
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlsplit, urljoin, parse_qsl

HERE = Path(__file__).resolve().parent
CST = dt.timezone(dt.timedelta(hours=8))
os.umask(0o077)

def setting(key, default):
    return Path(os.getenv(key) or default).expanduser().resolve()

ARCHIVE = setting('AI_BRIEF_ARCHIVE', '~/ai-topic-brief')
DROP = setting('AI_BRIEF_X_DROPDIR', ARCHIVE / 'x-drop')
SCRATCH = ARCHIVE / 'runs'
FAKE = ipaddress.ip_network('198.18.0.0/15')

def write(path, data):
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as f:
        f.write(text)
    os.replace(f.name, path)

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def now():
    return dt.datetime.now(CST)

def hostname(url):
    if not isinstance(url, str) or len(url) > 2048 or re.search(r'[\s\x00-\x1f\x7f\\]',url):
        raise ValueError('invalid URL')
    p = urlsplit(url)
    h = p.hostname or ''
    if (p.scheme != 'https' or p.netloc.lower() not in (h,h+':443')
            or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',h)
            or h.endswith(('.local','.localhost','.lan','.internal','.home','.arpa','.onion','.invalid','.test'))
            or h in ('metadata.google.internal','metadata.goog','instance-data.ec2.internal')
            or any(re.search(r'key|auth|token|password|secret|signature|credential|^sig$',k,re.I)
                   for k,v in parse_qsl(p.query,keep_blank_values=True))):
        raise ValueError('public HTTPS domain required')
    return h

def pin(h, addresses):
    valid = []
    for raw in addresses:
        ip = ipaddress.ip_address(raw)
        if ip.version==6 and ip in ipaddress.ip_network('::ffff:0:0:0/96'):
            ip = ipaddress.IPv4Address(int(ip) & 0xffffffff)
        if str(ip)=='168.63.129.16':
            raise ValueError('platform metadata')
        if ip in FAKE and os.getenv('AI_BRIEF_ALLOW_FAKE_IP') == '1':
            # Local TUN Fake-IP pool: allow validated public HTTPS domains only;
            # real private/loopback/metadata IPs stay blocked and curl verifies TLS.
            hostname('https://' + h)
        elif (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback
              or ip.is_link_local or ip.is_unspecified or ip.is_private
              or (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo
                  or ip in ipaddress.ip_network('2001:20::/28')
                  or ip not in ipaddress.ip_network('2000::/3')))):
            raise ValueError('non-public DNS answer')
        valid.append(ip)
    if not valid:
        raise ValueError('no DNS answer')
    return min(valid, key=lambda ip: ip.version)

def resolve(h, timeout):
    # Bound the system resolver too (curl's timeout starts only after pinning).
    result = queue.Queue()
    def lookup():
        try:
            result.put([i[4][0] for i in socket.getaddrinfo(h,443,type=socket.SOCK_STREAM)])
        except OSError:
            result.put([])
    threading.Thread(target=lookup,daemon=True).start()
    try:
        return pin(h,result.get(timeout=max(.01,min(4,timeout))))
    except queue.Empty:
        raise TimeoutError('DNS timeout')

def get(url, seconds=12, limit=2_000_000):
    deadline = time.monotonic()+seconds
    seen = set()
    for hop in range(4):
        h = hostname(url)
        if url in seen:
            raise ValueError('redirect cycle')
        seen.add(url)
        ip = resolve(h,deadline-time.monotonic())
        addr = str(ip) if ip.version == 4 else f'[{ip}]'
        left = deadline-time.monotonic()
        if left < .1:
            raise TimeoutError('fetch deadline')
        # No .curlrc, ambient credentials, proxy-side re-resolution or automatic redirects.
        # A Fake-IP TUN/router sees its own sentinel; TLS still verifies the original name.
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'body'
            cmd = [shutil.which('curl') or 'curl','-q','-sS','--globoff','--noproxy','*','--proto','=https',
                   '--resolve',f'{h}:443:{addr}','--connect-timeout','4','--max-time',f'{left:.2f}',
                   '--max-filesize',str(limit),'-o',str(out),'-w','%{json}','--url',url]
            p = subprocess.run(cmd,capture_output=True,timeout=left+.5,env={'PATH':'/usr/bin:/bin','LC_ALL':'C'})
            if p.returncode:
                raise ValueError(f'curl {p.returncode}')
            meta = json.loads(p.stdout)
            if ipaddress.ip_address(meta['remote_ip']) != ip:
                raise ValueError('connection pin mismatch')
            status = meta['http_code']
            if status in (301,302,303,307,308) and meta.get('redirect_url'):
                url = urljoin(url,meta['redirect_url'])
                continue
            if status != 200:
                raise ValueError(f'HTTP {status}')
            if not out.is_file() or not 0 < out.stat().st_size <= limit:
                raise ValueError('empty or oversized response')
            mime = (meta.get('content_type') or '').split(';')[0].lower()
            if not (mime.startswith('text/') or mime in ('application/json','application/xhtml+xml','application/markdown')):
                raise ValueError('unexpected content type')
            return out.read_text(encoding='utf-8',errors='replace'), dict(url=url,ip=str(ip),
                fake_ip=ip in FAKE, status=status, mime=mime, bytes=out.stat().st_size,read_at=now().isoformat())
    raise ValueError('redirect limit')
