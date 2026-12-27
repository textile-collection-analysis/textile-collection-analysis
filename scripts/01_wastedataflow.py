"""Collect ORIGINAL England local-authority returns; filter textile rows without assuming units."""
import argparse, csv, io, json, re
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from common import RAW, PROCESSED, get, download, write_csv, number, year_from

INDEX='https://www.data.gov.uk/dataset/0e0c12d8-24f6-461f-b4bc-f6d6a5bf2de5/waste-data-flow'
YEARS=['2019-20','2020-21','2021-22','2022-23','2023-24','2024-25']
COLS=['financial_year','authority','period','question_number','material_group','row_text',
      'column_text','question_text','collate_text','reported_value','reported_unit',
      'quantity_tonnes','unit_check','raw_record_json','source_url','raw_file']
TEXTILE=re.compile(r'\btextil\w*\b|\bclothing\b|\bclothes\b', re.I)

def index_links():
    page=get(INDEX)
    soup=BeautifulSoup(page.text,'html.parser')
    links={}
    for a in soup.select('a[href]'):
        text=a.get_text(' ',strip=True).lower()
        yr=year_from(text)
        if yr in YEARS and ('waste collection' in text or 'waste collection and recycling' in text):
            if 'q100' in text: continue   # one canonical general raw return per year
            href=urljoin(INDEX,a['href'])
            if '.csv' in href.lower(): links[yr]=href
    return links

def read_csv(path):
    # Defra CSV often has a leading comment line, then the real 'Authority' header.
    raw=path.read_bytes().decode('utf-8-sig',errors='replace')
    lines=raw.splitlines(keepends=True)
    ix=next((i for i,s in enumerate(lines) if re.match(r'^\s*["\']?Authority["\']?\s*[,;]',s,re.I)),None)
    if ix is None:
        raise ValueError(f'Cannot find the Authority header: {path}. Inspect original format before processing.')
    data=''.join(lines[ix:])
    dialect=csv.Sniffer().sniff(lines[ix],delimiters=',;\t')
    reader=csv.DictReader(io.StringIO(data),dialect=dialect)
    required={'Authority','Period','RowText','ColText','Data'}
    if not required.issubset(set(reader.fieldnames or [])):
        raise ValueError(f'Unrecognised schema in {path}: {reader.fieldnames}')
    return list(reader)

def main(download_files=True):
    links={}
    if download_files:
        try: links=index_links()
        except Exception as exc: print(f'NOTICE: index unavailable: {exc}; checking locally downloaded originals.')
    output=[]; counts=[]
    for yr in YEARS:
        path=RAW/f'wastedataflow_{yr}.csv'
        url=links.get(yr,'')
        if download_files and url:
            try: download(url,path,'Defra WasteDataFlow raw local authority returns')
            except Exception as exc: print(f'NOTICE: {yr} download unavailable: {exc}. A manual original-source download may be placed at {path}.')
        if not path.exists():
            counts.append({'year':yr,'download':'unavailable','textile_rows':0,'source_url':url}); continue
        data=read_csv(path)
        found=0
        for r in data:
            fields=[r.get(k,'') or '' for k in ['MaterialGroup','RowText','ColText','QuText','CollateText']]
            if not TEXTILE.search(' '.join(fields)): continue
            value=number(r.get('Data'))
            label=' '.join(fields).lower()
            # Only infer the measurement unit where the ORIGINAL label explicitly specifies it.
            unit='tonnes' if re.search(r'\btonnes?\b|\btonnage\b',label) else ('kg' if re.search(r'\bkg\b|kilograms?',label) else '')
            tonnes = (value if unit=='tonnes' else value/1000 if unit=='kg' else None) if value is not None else None
            output.append(dict(financial_year=yr, authority=r.get('Authority',''),period=r.get('Period',''),
                 question_number=r.get('QuestionNumber',''),material_group=r.get('MaterialGroup',''),
                 row_text=r.get('RowText',''),column_text=r.get('ColText',''),
                 question_text=r.get('QuText',''),collate_text=r.get('CollateText',''),
                 reported_value=r.get('Data',''),reported_unit=unit,quantity_tonnes=tonnes,
                 unit_check='verified_in_label' if unit else 'UNIT_REVIEW_REQUIRED',
                 raw_record_json=json.dumps(r,ensure_ascii=False),source_url=url,
                 raw_file=str(path.name)))
            found+=1
        counts.append({'year':yr,'download':str(path.name),'original_rows':len(data),
                       'textile_rows':found,'source_url':url})
    write_csv(PROCESSED/'wastedataflow_textile_records.csv', output, COLS)
    (PROCESSED/'wastedataflow_counts.json').write_text(json.dumps(counts,indent=2),encoding='utf8')
    if not output: print('WARNING: zero textile records; do NOT claim dataset was collected. Inspect source files and field labels.')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--local-only',action='store_true',help='Parse original CSVs already put in data/raw/.')
    main(not ap.parse_args().local_only)
