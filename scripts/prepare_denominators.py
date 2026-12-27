"""Recreate authority demographic extract and source manifest from the original WasteDataFlow annual CSVs."""
import argparse, hashlib, json
from pathlib import Path
import pandas as pd
P=Path(__file__).resolve().parent.parent
a=argparse.ArgumentParser(); a.add_argument('--raw-dir',type=Path,default=P/'data/raw'); args=a.parse_args()
counts=json.loads((P/'data/wastedataflow_counts.json').read_text())
items=[]; demo=[]
for item in counts:
    f=args.raw_dir/item['download']; raw=f.read_bytes()
    d=pd.read_csv(f,skiprows=1,low_memory=False,dtype=str,keep_default_na=False)
    assert len(d)==item['original_rows']
    keep=((d.QuestionNumber=='Q001') & (d.RowText=='Population of Authority')) | ((d.QuestionNumber=='Q002') & d.RowText.isin(['Number of Households','Dwelling Stock']))
    q=d.loc[keep,['Authority','Period','QuestionNumber','RowText','Data']].copy()
    q.insert(0,'financial_year',item['year']); q['source_file']=f.name; q['source_url']=item['source_url']; demo.append(q)
    items.append(dict(item,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),verification='row count verified against annual source file; original retrieval date not recorded'))
pd.concat(demo,ignore_index=True).to_csv(P/'data/authority_demographics.csv',index=False)
pd.DataFrame(items).to_csv(P/'data/source_manifest.csv',index=False)
print('Authority records:',sum(len(q) for q in demo),'all six source files verified')
