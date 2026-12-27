"""Screen DEFRA WasteDataFlow textiles for TONNAGE candidates (not yet validated final flows).

Run from the repository root:
    py scripts/08_screen_textile_tonnage.py

Input is created by the existing Python collector; never changes the original.
Outputs are screening candidates and a quality report; NOT audited Sankey edges.
"""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent if Path(__file__).resolve().parent.name == 'scripts' else Path(__file__).resolve().parent
INFILE = ROOT / 'data' / 'processed' / 'wastedataflow_textile_records.csv'
OUTFILE = ROOT / 'data' / 'processed' / 'textile_tonnage_screened.csv'
REPORT = ROOT / 'data' / 'processed' / 'textile_screening_quality.json'

# 'Collected for recycling' indicates a collection route, not proof of actual recycling.
def flow_type(column_text):
    c = ' '.join(column_text.lower().split()).replace('rejected/disposed', 'rejected / disposed')
    if not c.startswith('tonnage'):
        return None
    if 'recycling' in c and 'rejected' in c:
        return 'recycling_collected_but_rejected_disposed'
    if 'reuse' in c and 'rejected' in c:
        return 'reuse_collected_but_rejected_disposed'
    if 'recycling' in c:
        return 'collected_for_recycling'
    if 'reuse' in c:
        return 'collected_for_reuse'
    return None

CHANNEL = {
    'Q010': 'kerbside_local_authority_or_contractor',
    'Q011': 'commercial_nonhousehold_local_authority_or_contractor',
    'Q012': 'kerbside_community_noncontracted',
    'Q014': 'civic_amenity_site_Q014',
    'Q016': 'civic_amenity_site_Q016',
    'Q017': 'bring_site_local_authority_or_contractor',
    'Q033': 'bring_site_voluntary_community',
}

# First scan all records and identify possible overlap in material subcategories.
records = []
category_by_key = defaultdict(set)
totals = Counter()
years = defaultdict(Counter)
with INFILE.open('r', encoding='utf-8-sig', newline='') as f:
    for idx, row in enumerate(csv.DictReader(f), start=2):
        totals['all_textile_related'] += 1
        ft = flow_type(row['column_text'])
        if ft is None:
            totals['not_tonnage_measure'] += 1
            years[row['financial_year']]['not_tonnage_measure'] += 1
            continue
        try:
            val = float(row['quantity_tonnes'])
        except (ValueError, TypeError):
            totals['tonnage_missing_or_invalid'] += 1
            years[row['financial_year']]['tonnage_missing_or_invalid'] += 1
            continue
        if val < 0:
            totals['negative_tonnage_review'] += 1
            continue
        totals['tonnage_labelled_numeric'] += 1
        if row['row_text'].strip().lower() == 'carpets':
            totals['carpets_outside_fashion_scope'] += 1
            continue
        key = (row['financial_year'], row['authority'], row['period'], row['question_number'], ft)
        category_by_key[key].add(row['row_text'])
        records.append((idx,row,ft,val,key))

outfile_fields = [
    'raw_csv_line','financial_year','authority','period','question_number',
    'collection_channel','original_question_text','material_category','flow_category',
    'tonnage_collected','quantity_unit','possible_category_overlap',
    'data_status','source_url','raw_file'
]
flagged_keys = set()
for key, cats in category_by_key.items():
    if 'Textiles & footwear' in cats and (('Textiles only' in cats) or ('Footwear only' in cats)):
        flagged_keys.add(key)

OUTFILE.parent.mkdir(parents=True, exist_ok=True)
with OUTFILE.open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=outfile_fields)
    w.writeheader()
    for idx,row,ft,val,key in records:
        overlap = key in flagged_keys
        totals['fashion_scope_tonnage_candidates'] += 1
        totals['possibly_overlapping_rows'] += int(overlap)
        years[row['financial_year']]['fashion_tonnage_candidates'] += 1
        years[row['financial_year']]['possibly_overlapping_rows'] += int(overlap)
        w.writerow({
            'raw_csv_line':idx,
            'financial_year':row['financial_year'],
            'authority':row['authority'],
            'period':row['period'],
            'question_number':row['question_number'],
            'collection_channel':CHANNEL.get(row['question_number'],row['question_number']),
            'original_question_text':row['question_text'],
            'material_category':row['row_text'],
            'flow_category':ft,
            'tonnage_collected':val,
            'quantity_unit':'tonnes (column-label-based)',
            'possible_category_overlap':str(overlap).lower(),
            'data_status':'provisional_screened_not_final',
            'source_url':row['source_url'],
            'raw_file':row['raw_file'],
        })
report = {
    'totals':dict(totals),
    'by_year':{year:dict(cnt) for year,cnt in sorted(years.items())},
    'possibly_overlapping_reporting_groups':len(flagged_keys),
    'note':'Tonnage rows are identified from the original column label, not from reported_unit (the collector incorrectly sets tonnes for site counts and household counts). Carpets are excluded as outside clothing/footwear scope. Combined textile-and-footwear categories can overlap separately reported textile/footwear categories. Do not sum mixed and separate categories together without reviewing the flags. Q014 and Q016 routes should also be confirmed against DEFRA question definitions before national aggregation. Collection for recycling is not proof of actual recycling. These are not validated firm-to-firm network edges.',
    'original_input':INFILE.relative_to(ROOT).as_posix(),
    'screened_output':OUTFILE.relative_to(ROOT).as_posix(),
}
REPORT.write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
