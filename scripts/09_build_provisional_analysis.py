"""Create auditable, PROVISIONAL DEFRA textile collection tables from self-collected files.

Run from the extracted fashion_project folder:
    py scripts\\09_build_provisional_analysis.py

Requires two outputs from earlier original-source Python scripts:
    data/processed/wastedataflow_textile_records.csv
    data/processed/textile_tonnage_screened.csv

Does NOT assume reported collection equals actual recycling/reuse. It does not
build firm-to-firm edges or add different collection question routes together.
"""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve()
PROJECT = HERE.parent.parent if HERE.parent.name == 'scripts' else HERE.parent
DEFAULT_INPUT = PROJECT / 'data' / 'processed'

def read_csv(path):
    with Path(path).open('r', newline='', encoding='utf-8-sig') as f:
        yield from csv.DictReader(f)

def write_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--original', type=Path, default=DEFAULT_INPUT/'wastedataflow_textile_records.csv')
    p.add_argument('--screened', type=Path, default=DEFAULT_INPUT/'textile_tonnage_screened.csv')
    p.add_argument('--output-dir', type=Path, default=DEFAULT_INPUT)
    args = p.parse_args()
    if not args.original.exists() or not args.screened.exists():
        raise SystemExit('Input file missing. See --original and --screened options.')

    original = {}
    for idx, record in enumerate(read_csv(args.original), start=2):
        raw = json.loads(record['raw_record_json']) if record.get('raw_record_json') else {}
        original[str(idx)] = {
            'collate_id': str(raw.get('CollateID', '')).strip(),
            'collate_text': str(record.get('collate_text', raw.get('CollateText',''))).strip(),
            'row_ident': str(raw.get('RowIdent', '')).strip(),
            'col_ident': str(raw.get('ColIdent', '')).strip(),
            'reported_value': record.get('reported_value',''),
            'original_unit_check': record.get('unit_check', ''),
        }

    records = []
    cats = defaultdict(set)
    raw_ids = Counter()
    unlinked = 0
    for row in read_csv(args.screened):
        source = original.get(row['raw_csv_line'])
        if source is None:
            unlinked += 1
            continue
        site = source['collate_id'] or ('TEXT:'+source['collate_text'] if source['collate_text'] else 'NO_COLLATE_ID')
        # Separate material categories within the same original site/route/period,
        # rather than assuming two authorities' collection sites are equivalent.
        group = (row['financial_year'], row['authority'], row['period'],
                 row['question_number'], site, row['flow_category'])
        cats[group].add(row['material_category'])
        rid = (*group, source['row_ident'], source['col_ident'])
        raw_ids[rid] += 1
        records.append((row, source, site, group, rid))

    ambiguous = {key for key, values in cats.items()
                 if 'Textiles & footwear' in values and
                 ('Textiles only' in values or 'Footwear only' in values)}
    duplicate_ids = {key for key, n in raw_ids.items() if n > 1}
    extra_fields = ['collate_id', 'collate_text', 'row_ident', 'col_ident',
                    'original_reported_value', 'original_unit_check',
                    'site_specific_overlap', 'review_reason', 'aggregation_status']
    safe_fields = [
        'financial_year', 'authority', 'period', 'question_number',
        'collection_channel', 'collate_id', 'collate_text', 'material_category',
        'flow_category', 'tonnage_collected', 'source_url', 'raw_file', 'raw_csv_line'
    ]
    reviewed, safe, review_only = [], [], []
    counts = Counter(); year_counts = defaultdict(Counter)
    for row, src, site, group, rid in records:
        reasons=[]
        if group in ambiguous:
            reasons.append('mixed_textile_footwear_and_separate_categories_same_site_route')
        if rid in duplicate_ids:
            reasons.append('duplicate_source_identifiers')
        if row['question_number'] not in {'Q010','Q011','Q012','Q014','Q016','Q017','Q033'}:
            reasons.append('question_code_requires_manual_definition_check')
        if site == 'NO_COLLATE_ID' and row['question_number'] in ('Q014','Q016'):
            reasons.append('civic_amenity_site_identifier_missing')
        flagged = bool(reasons)
        new = dict(row)
        new.update({
            'collate_id': src['collate_id'], 'collate_text': src['collate_text'],
            'row_ident': src['row_ident'], 'col_ident': src['col_ident'],
            'original_reported_value': src['reported_value'],
            'original_unit_check': src['original_unit_check'],
            'site_specific_overlap': str(group in ambiguous).lower(),
            'review_reason': ';'.join(reasons),
            'aggregation_status': 'requires_review' if flagged else 'provisionally_unambiguous'
        })
        reviewed.append(new)
        if flagged:
            review_only.append(new)
            counts['requires_review'] += 1
            year_counts[row['financial_year']]['requires_review'] += 1
        else:
            safe.append({field:new.get(field, '') for field in safe_fields})
            counts['provisionally_unambiguous'] += 1
            year_counts[row['financial_year']]['provisionally_unambiguous'] += 1

    # Preserve source reporting channels, material classes and destination-intent
    # categories separately. These subtotals MUST NOT be added across Q014/Q016
    # or interpreted as independently validated completed recycling or reuse.
    panel = defaultdict(lambda: {'tonnes':0.0,'observations':0, 'urls':set()})
    for row in safe:
        key = (row['financial_year'],row['authority'],row['question_number'],
               row['collection_channel'],row['material_category'],row['flow_category'])
        panel[key]['tonnes'] += float(row['tonnage_collected'])
        panel[key]['observations'] += 1
        panel[key]['urls'].add(row['source_url'])
    panel_fields = ['financial_year','authority','question_number','collection_channel',
                    'material_category','flow_category','reported_collection_tonnes',
                    'source_observation_count','completeness','source_url']
    panel_rows = []
    for key, v in sorted(panel.items()):
        year, auth, question, channel, material, flow = key
        panel_rows.append(dict(zip(panel_fields, [year,auth,question,channel,material,flow,
                      round(v['tonnes'],6),v['observations'],
                      'provisional_not_national_total', ';'.join(sorted(v['urls']))])))

    write_csv(args.output_dir/'textile_row_audit.csv', list(records[0][0]) + extra_fields, reviewed)
    write_csv(args.output_dir/'textile_review_required.csv', list(records[0][0]) + extra_fields, review_only)
    write_csv(args.output_dir/'textile_unambiguous_records.csv', safe_fields, safe)
    write_csv(args.output_dir/'textile_authority_year_route_provisional.csv', panel_fields, panel_rows)
    quality = {
        'input_screened_records':len(records)+unlinked,
        'linked_source_records':len(records), 'unlinked_source_records':unlinked,
        'site_route_overlap_groups':len(ambiguous),
        'duplicate_original_identifier_groups':len(duplicate_ids),
        'rows_for_manual_review':len(review_only),
        'provisionally_unambiguous_rows':len(safe),
        'authority_year_route_material_flow_rows':len(panel_rows),
        'by_year':{y:dict(c) for y,c in sorted(year_counts.items())},
        'not_final': 'Annual route-level subtotals are provisional. Q014 and Q016 remain separate until original DEFRA question definitions and reporting boundaries are checked. Reuse/recycling refers to collection intent, not verified downstream treatment. Excluded ambiguous rows may cause incomplete authority-year coverage. No validated actor-to-actor transfers are provided. Do not sum material categories that overlap or claim a complete UK national total.'
    }
    (args.output_dir/'textile_provisional_quality.json').write_text(json.dumps(quality,indent=2),encoding='utf-8')
    print(json.dumps(quality,indent=2))

if __name__ == '__main__':
    main()
