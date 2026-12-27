"""Source downloads and reproducibility metadata."""
from pathlib import Path
import csv, hashlib, json, re
from datetime import datetime, timezone
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'data' / 'raw'
PROCESSED = ROOT / 'data' / 'processed'
REVIEWED = ROOT / 'data' / 'reviewed'
for p in [RAW, PROCESSED, REVIEWED]: p.mkdir(parents=True, exist_ok=True)
AGENT = {'User-Agent': 'Academic Research Dataset Builder/1.0 (UK textile materials; public data)'}

def utcnow():
    return datetime.now(timezone.utc).isoformat()

def get(url, params=None, timeout=45):
    try:
        r = requests.get(url, params=params, headers=AGENT, timeout=timeout)
        r.raise_for_status()
        return r
    except requests.RequestException as exc:
        raise RuntimeError(f'Original-source request FAILED: {url} | {exc}. Do not replace with an unofficial dataset.') from exc

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def record(source, path, url, data, status=200, **extra):
    entry = dict(source=source, file=str(Path(path).relative_to(ROOT)), url=url,
                 timestamp_utc=utcnow(), http_status=status, bytes=len(data),
                 sha256=sha256(data), **extra)
    with (ROOT / 'data' / 'provenance.jsonl').open('a', encoding='utf8') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')

def download(url, path, source):
    r = get(url, timeout=90)
    data = r.content
    if not data: raise RuntimeError(f'Empty source response: {r.url}')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    record(source, path, r.url, data, r.status_code, content_type=r.headers.get('content-type',''))
    return data

def write_csv(path, rows, columns):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction='ignore')
        w.writeheader(); w.writerows(rows)
    print(f'{path.relative_to(ROOT)}: {len(rows)} rows')

def number(value):
    s = str(value or '').strip().replace(',', '').replace(' ', '')
    if not s or s in {'-', ':', '..', 'c', 'u', 'x'}: return None
    try: return float(s)
    except ValueError: return None

def year_from(text):
    m = re.search(r'(20\d\d)[-–](\d\d|20\d\d)', text)
    return f'{m.group(1)}-{m.group(2)}' if m else ''
