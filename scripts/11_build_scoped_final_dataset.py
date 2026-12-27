"""Reproducibly create a conservative England textile collection dataset.

Run from the extracted project's root after scripts 08 and 09:
  py scripts\\11_build_scoped_final_dataset.py
Optional CLI paths support independent auditing on previously exported inputs.

Scope: England household kerbside (Q010, Q012) and bring-site (Q017, Q033)
collection for reuse/recycling or rejected collection, 2019-20 to 2024-25.
This is NOT actual downstream recycling and NOT a national total or firm-to-firm flow.
"""
import argparse, csv, json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve()
PROJECT = HERE.parent.parent if HERE.parent.name == 'scripts' else HERE.parent
parser=argparse.ArgumentParser()
parser.add_argument('--source-dir',type=Path,default=PROJECT/'data'/'processed')
parser.add_argument('--output-dir',type=Path,default=PROJECT/'data'/'final')
args=parser.parse_args()
S=args.source_dir; O=args.output_dir
O.mkdir(parents=True,exist_ok=True)

def read(name):
    with (S/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def write(name,rows,fields):
    with (O/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore')
        w.writeheader();w.writerows(rows)

VALID={'Q010':'household_kerbside_LA_contractor',
       'Q012':'household_kerbside_community_noncontracted',
       'Q017':'bring_site_LA_contractor',
       'Q033':'bring_site_voluntary_community'}
raw=read('textile_unambiguous_records.csv')
review=read('textile_review_required.csv')
selected=[r for r in raw if r['question_number'] in VALID]
assert len({(r['financial_year'],r['raw_file'],r['raw_csv_line']) for r in selected})==len(selected), 'Source line duplicated'
assert all(Decimal(r['tonnage_collected'])>=0 for r in selected)
flagged=Counter((r['financial_year'],r['authority'],r['question_number'],r['flow_category'])
                for r in review if r['question_number'] in VALID)
record_fields=['financial_year','geography','authority','period','question_number','collection_channel',
               'collate_id','collate_text','material_category','flow_category','tonnage_collected',
               'route_year_review_flag','source_url','raw_file','raw_csv_line']
records=[]
for r in sorted(selected,key=lambda x:(x['financial_year'],x['authority'],x['question_number'],x['period'],x['raw_csv_line'])):
    new=dict(r)
    new['geography']='England'
    new['collection_channel']=VALID[r['question_number']]
    new['route_year_review_flag']='partial_flagged_records_excluded' if flagged[(r['financial_year'],r['authority'],r['question_number'],r['flow_category'])] else 'no_flagged_records_in_route_year'
    records.append(new)
write('final_textile_collection_records.csv',records,record_fields)

# Authority-year-route-material-flow is a reproducible observational panel.
aggregated={}
for r in records:
    key=(r['financial_year'],r['authority'],r['question_number'],r['collection_channel'],r['material_category'],r['flow_category'])
    if key not in aggregated:
        aggregated[key]={'tonnes':Decimal(0),'n':0,'periods':set(),'csv_lines':[],'url':r['source_url'],'status':r['route_year_review_flag']}
    x=aggregated[key]
    x['tonnes']+=Decimal(r['tonnage_collected']); x['n']+=1
    x['periods'].add(r['period']); x['csv_lines'].append(r['raw_csv_line'])
panel_fields=['financial_year','geography','authority','question_number','collection_channel',
              'material_category','flow_category','reported_collection_tonnes','source_observation_count',
              'observed_reporting_periods','route_year_review_flag','source_csv_lines','source_url']
panel=[]
for key, x in sorted(aggregated.items()):
    year,authority,question,channel,material,flow=key
    panel.append(dict(zip(panel_fields,[year,'England',authority,question,channel,material,flow,
        str(x['tonnes']),x['n'],' | '.join(sorted(x['periods'])),x['status'],
        ' | '.join(x['csv_lines']),x['url']])))
write('final_authority_year_routes.csv',panel,panel_fields)

# Network edges are ONLY observed authority -> reported collection-channel/intent.
# They are not asserted actor-to-actor transactions nor recycling/disposal outcomes.
edge_fields=['financial_year','source_node','target_node','material_category','reported_intent',
             'weight_tonnes','edge_interpretation','route_year_review_flag','source_url']
edges=[]
for r in panel:
    edges.append(dict(zip(edge_fields,[r['financial_year'],r['authority'],
        r['collection_channel']+' | '+r['flow_category'],r['material_category'],r['flow_category'],
        r['reported_collection_tonnes'],'reported_collection_route_not_downstream_transfer',
        r['route_year_review_flag'],r['source_url']])))
write('reported_route_network_edges.csv',edges,edge_fields)

# Annual summary is a subtotal of SELECTED RECORDS, never a country total.
counts=defaultdict(lambda:{'n':0,'tonnes':Decimal(0),'authorities':set(),'partial':0})
for r in records:
    k=(r['financial_year'],r['collection_channel'],r['material_category'],r['flow_category'])
    x=counts[k];x['n']+=1;x['tonnes']+=Decimal(r['tonnage_collected']);x['authorities'].add(r['authority'])
    x['partial']+=r['route_year_review_flag']!='no_flagged_records_in_route_year'
summary_fields=['financial_year','collection_channel','material_category','flow_category',
                'observed_record_count','observed_authority_count','observed_tonnes_not_national_total',
                'records_from_partially_flagged_routes','interpretation']
summary=[]
for key,x in sorted(counts.items()):
    summary.append(dict(zip(summary_fields,[*key,x['n'],len(x['authorities']),str(x['tonnes']),
         x['partial'],'scope_limited_reported_collections_only'])))
write('annual_observed_subtotals.csv',summary,summary_fields)

excluded=Counter()
for r in raw:
    if r['question_number'] not in VALID: excluded['other_question_code_'+r['question_number']]+=1
for r in review:
    if r['question_number'] in VALID: excluded['ambiguous_'+r['question_number']]+=1
    else:excluded['review_other_question_code_'+r['question_number']]+=1
excluded_rows=[{'exclusion_reason':k,'row_count':v} for k,v in sorted(excluded.items())]
write('excluded_records_summary.csv',excluded_rows,['exclusion_reason','row_count'])

assert sum(Decimal(r['tonnage_collected']) for r in records)==sum(Decimal(r['reported_collection_tonnes']) for r in panel)
assert sum(Decimal(r['weight_tonnes']) for r in edges)==sum(Decimal(r['reported_collection_tonnes']) for r in panel)
quality={
 'dataset_status':'analysis_ready_for_scoped_England_household_collection_records_only',
 'geographical_scope':'England (not whole UK)',
 'years':sorted({r['financial_year'] for r in records}),
 'question_codes':VALID,
 'source_rows_kept':len(records),'panel_rows':len(panel),'reported_route_edge_rows':len(edges),
 'authorities':len({r['authority'] for r in records}),
 'authority_year_observations':len({(r['financial_year'],r['authority']) for r in records}),
 'rows_partly_flagged_route_year':sum(r['route_year_review_flag']!='no_flagged_records_in_route_year' for r in records),
 'source_rows_excluded_other_question_codes':sum(v for k,v in excluded.items() if k.startswith('other_question_code_')),
 'source_review_rows_not_included':len(review),
 'sources':sorted({r['source_url'] for r in records}),
 'checks':{'unique_raw_source_lines':'passed','nonnegative_quantities':'passed',
           'record_panel_tonnage_reconciliation':'passed','panel_edge_weight_reconciliation':'passed'},
 'limits':['Not complete UK textile generation/reuse/recycling/disposal material-flow dataset',
           'Q014/Q016 civic amenity routes withheld pending original reporting boundary checks',
           'Overlapping material-category reporting groups withheld',
           'Reported collection for recycling does NOT establish actual recycling',
           'Routes are reported collection channels, not verified inter-company transfers',
           'Do not sum categories with different material definitions and do not claim national totals']}
(O/'quality_and_scope.json').write_text(json.dumps(quality,indent=2),encoding='utf-8')
(O/'README.txt').write_text('''SCOPED ANALYSIS DATASET: England household textile and footwear collections (2019-20 to 2024-25).\n\nMAIN: final_authority_year_routes.csv (year / authority / reported channel / material / intended route; quantities in tonnes).\nSOURCE-LEVEL: final_textile_collection_records.csv (individual original DEFRA records plus audit references).\nNETWORK: reported_route_network_edges.csv (authority -> reported collection channel and intended route; NOT actual actor-to-actor material transfers).\nANNUAL: annual_observed_subtotals.csv (observed subset only, NOT England/UK national totals).\nAUDIT: excluded_records_summary.csv and quality_and_scope.json.\nREPRODUCIBILITY: 11_build_scoped_final_dataset.py re-creates all outputs from files produced by the collection and prior audit scripts.\n\nIMPORTANT: This is a completed, conservative DATASET FOR THE SPECIFIED STATISTICAL SUBSTUDY, not a full verified circular-material-flow network.\nScope excludes Q011 commercial sources and Q014/Q016 civic-amenity routes; review-flagged groups are withheld. Reported recycling/reuse describes collection INTENT only. Coverage is incomplete wherever flagged reports were excluded or not collected.\n''',encoding='utf-8')
print(json.dumps({'rows':len(records),'panel':len(panel),'edges':len(edges),'annual_summary':len(summary),'authorities':quality['authorities'],'authority_year':quality['authority_year_observations'],'periods':quality['years'],'reconciliation':'passed','files':sorted(f.name for f in O.iterdir())},indent=2))
