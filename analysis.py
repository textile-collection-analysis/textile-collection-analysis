# %% 
# 1. Setup and scope (execute from the repository root)
from pathlib import Path
import sys, subprocess, json, warnings
import pandas as pd
import numpy as np
from scipy import stats
import matplotlib.pyplot as plt

ROOT=Path.cwd()
assert (ROOT/'data/processed/wastedataflow_textile_records.csv').exists(), 'Run from the project root'
OUT=ROOT/'outputs'; FIG=ROOT/'figures'
OUT.mkdir(exist_ok=True); FIG.mkdir(exist_ok=True)
YEARS=['2019-20','2020-21','2021-22','2022-23','2023-24','2024-25']
CODE={'Q010':('Kerbside','LA/contractor'),'Q012':('Kerbside','Voluntary/community'),
      'Q017':('Bring site','LA/contractor'),'Q033':('Bring site','Voluntary/community')}
INTENTS=['collected_for_recycling','collected_for_reuse']
KEY=['financial_year','authority','question_number']
PY=sys.executable
print('Python',sys.version.split()[0],'; pandas',pd.__version__,'; NumPy',np.__version__)
# Pre-specified eligibility: collected-for-reuse/recycling records only, observed
# four distinct financial quarters, positive matched population, no review flags in
# that authority-code-year. No unreported route or period is assigned a zero.
# Primary H1/H3: authority-code fixed effects, year x broad route, cluster by authority.
# H2: compare routes within authority/year/operator, then average differences per
# authority; Wilcoxon and sign test. All tests two-sided, alpha=.05.
# Dwelling stock, stable operator-specific time trends, and unflagged completed
# contractor routes provide sensitivity checks. Friedman is secondary for complete
# matched contractor-code series. Observational, not causal.

# %%
# 2. Reproduce the screened data and check source-level aggregation
for name in ['08_screen_textile_tonnage.py','09_build_provisional_analysis.py','11_build_scoped_final_dataset.py']:
    subprocess.run([PY,str(ROOT/'scripts'/name)],cwd=ROOT,check=True,capture_output=True,text=True)
src=pd.read_csv(ROOT/'data/processed/wastedataflow_textile_records.csv',low_memory=False)
r=pd.read_csv(ROOT/'data/final/final_textile_collection_records.csv')
review=pd.read_csv(ROOT/'data/processed/textile_review_required.csv')
original_panel=pd.read_csv(ROOT/'data/final/final_authority_year_routes.csv')
assert len(src)==28019 and len(r)==11218 and len(original_panel)==3592
assert np.isclose(r.tonnage_collected.sum(),original_panel.reported_collection_tonnes.sum())
assert r.raw_csv_line.is_unique
print('Extracted rows:',len(src),' | scoped rows:',len(r),' | scoped aggregated rows:',len(original_panel),
      ' | local authorities:',r.authority.nunique())
print('Note: raw_csv_line identifies the source-derived textile CSV, not the full annual source CSV line.')

# %%
# 3. Construct annual denominator from the prefilled official authority data
d=pd.read_csv(ROOT/'data/authority_demographics.csv')
d=d.rename(columns={'Authority':'authority','Period':'period','RowText':'indicator','Data':'value'})
d['value']=pd.to_numeric(d.value,errors='coerce')
d['quarter']=d.period.str[:3].map({'Apr':1,'Jul':2,'Oct':3,'Jan':4})
assert d.quarter.notna().all()
dq=d.groupby(['financial_year','authority','indicator','quarter']).value.agg(['first','nunique']).reset_index()
assert dq['nunique'].le(1).all(), 'Conflicting denominators in same quarter'
den=dq.groupby(['financial_year','authority','indicator']).agg(value=('first','mean'),quarters=('first','count')).reset_index()
vals=den.pivot(index=['financial_year','authority'],columns='indicator',values='value').reset_index()
qs=den.pivot(index=['financial_year','authority'],columns='indicator',values='quarters').reset_index()
vals=vals.rename(columns={'Population of Authority':'population','Dwelling Stock':'dwellings','Number of Households':'legacy_households'})
qs=qs.rename(columns={'Population of Authority':'population_quarters','Dwelling Stock':'dwelling_quarters','Number of Households':'legacy_household_quarters'})
den=vals.merge(qs,on=['financial_year','authority'],validate='one_to_one')
den['year_index']=den.financial_year.map(dict(zip(YEARS,range(6))))
den=den.sort_values(['authority','year_index'])
den['population_change']=den.groupby('authority').population.pct_change(fill_method=None)
den['adjacent']=den.groupby('authority').year_index.diff().eq(1)
# Heuristic continuity warning (not a formal boundary crosswalk). Any named unit
# with a >25% adjacent annual population change is excluded from inferential models.
break_names=set(den.loc[den.adjacent & den.population_change.abs().gt(.25),'authority'])
print('Names with >25% adjacent population shift:',sorted(break_names))
den['boundary_warning']=den.authority.isin(break_names)
den.to_csv(OUT/'authority_year_denominators.csv',index=False)
print('Annual average of the quarterly prefilled population values; dwelling stock is a separate proxy.')
# Legacy household values are NOT used because WDF guidance states they are no longer updated.

# %%
# 4. Build the primary annual panel, independent of statistical outcomes
r['quarter']=r.period.str[:3].map({'Apr':1,'Jul':2,'Oct':3,'Jan':4})
assert r.quarter.notna().all()
col=r.loc[r.flow_category.isin(INTENTS)].copy()
rej=r.loc[~r.flow_category.isin(INTENTS)].groupby(KEY).tonnage_collected.sum().rename('rejected_tonnes').reset_index()
p=col.groupby(KEY).agg(collection_tonnes=('tonnage_collected','sum'),
    reporting_quarters=('quarter','nunique'),source_records=('tonnage_collected','size'),
    quarter_list=('quarter',lambda x:','.join(map(str,sorted(set(x)))))).reset_index()
flags=review.loc[review.question_number.isin(CODE),KEY].drop_duplicates().assign(review_flag=True)
p=p.merge(flags,on=KEY,how='left',validate='one_to_one')
p['review_flag']=p.review_flag.eq(True)
p=p.merge(rej,on=KEY,how='left',validate='one_to_one')
# NaN rejected_tonnes means no retained rejection record, not verified zero.
p=p.merge(den,on=['financial_year','authority'],how='left',validate='many_to_one')
p['route']=p.question_number.map({k:v[0] for k,v in CODE.items()})
p['operator']=p.question_number.map({k:v[1] for k,v in CODE.items()})
p['rate_per_1000_residents']=1000*p.collection_tonnes/p.population
p['rate_per_1000_dwellings']=1000*p.collection_tonnes/p.dwellings
p['eligible']=p.reporting_quarters.eq(4)&~p.review_flag&p.population.gt(0)&p.population_quarters.eq(4)&~p.boundary_warning.eq(True)
p['series']=p.authority+' | '+p.question_number
p['year_index']=p.financial_year.map(dict(zip(YEARS,range(6))))
assert not p.duplicated(KEY).any()
p.to_csv(OUT/'annual_collection_panel_all_observed.csv',index=False)
eligible=p.loc[p.eligible].copy()
eligible.to_csv(OUT/'analysis_dataset.csv',index=False)
print('Observed authority-code-year records:',len(p),' | authorities:',p.authority.nunique())
print('Primary eligible observations:',len(eligible),' | authorities:',eligible.authority.nunique())
print('Observed four quarters:',int(p.reporting_quarters.eq(4).sum()),' | exclusion for review or other eligibility criteria after complete-quarter screen:',int((p.reporting_quarters.eq(4)&~p.eligible).sum()))
print('Eligible counts by year and Q-code:')
print(eligible.groupby(['financial_year','question_number']).size().unstack(fill_value=0).to_string())
# Reports present in each quarter do not guarantee that every material category or
# voluntary organisation is covered. Rates describe recorded collection only.

# %%
# 5. Descriptive statistics and scoped collection shares
summ=eligible.groupby(['financial_year','question_number','route','operator']).agg(
    observations=('authority','size'),mean_rate=('rate_per_1000_residents','mean'),
    median_rate=('rate_per_1000_residents','median'),
    q1_rate=('rate_per_1000_residents',lambda x:x.quantile(.25)),
    q3_rate=('rate_per_1000_residents',lambda x:x.quantile(.75)),
    observed_collection_tonnes=('collection_tonnes','sum')).reset_index()
summ.to_csv(OUT/'descriptive_by_year_code.csv',index=False)
# The broad summaries cover the selected reporting subset only, not national flows.
shares=col.groupby(['financial_year','question_number','flow_category']).tonnage_collected.sum().reset_index()
shares['share_of_observed_selected_tonnes_pct']=100*shares.tonnage_collected/shares.groupby('financial_year').tonnage_collected.transform('sum')
shares.to_csv(OUT/'observed_route_intent_shares.csv',index=False)
coverage=p.groupby(['financial_year','question_number']).agg(observed=('eligible','size'),eligible=('eligible','sum')).reset_index()
coverage.to_csv(OUT/'coverage.csv',index=False)
print(summ[['financial_year','question_number','observations','median_rate']].round(3).to_string(index=False))
print('Observed selected reported collection tonnes by year (not England totals):')
print(col.groupby('financial_year').tonnage_collected.sum().round(2).to_string())

# %%
# 6. Fixed effects model: explicit within transformation and cluster-robust covariance
# Demean each regressor and outcome within authority-Q-code series; ordinary
# least squares on transformed data. Cluster at authority (all codes within the
# same authority are allowed correlated errors). CR1 small-sample correction
# counts the absorbed series parameters. Confirm coefficients with full dummy OLS.
def fe_model(frame,outcome,operator_time=False,check_dummy=False):
    dat=frame.copy()
    dat=dat.loc[dat[outcome].notna() & np.isfinite(dat[outcome])]
    n_per=dat.groupby('series').series.transform('size')
    dat=dat.loc[n_per.ge(2)].copy().reset_index(drop=True)
    kerb=dat.route.eq('Kerbside').astype(float)
    voluntary=dat.operator.eq('Voluntary/community').astype(float)
    x=pd.DataFrame(index=dat.index)
    for yr in YEARS[1:]:
        x['year_'+yr]=dat.financial_year.eq(yr).astype(float)
        x['kerb_x_'+yr]=x['year_'+yr]*kerb
        if operator_time: x['vol_x_'+yr]=x['year_'+yr]*voluntary
    y=dat[outcome].astype(float)
    xw=x-x.groupby(dat.series).transform('mean')
    yw=y-y.groupby(dat.series).transform('mean')
    X=xw.to_numpy(); Y=yw.to_numpy(); N,K=X.shape
    assert np.linalg.matrix_rank(X)==K, 'Design not full rank'
    beta=np.linalg.lstsq(X,Y,rcond=None)[0]; e=Y-X@beta
    bread=np.linalg.inv(X.T@X)
    score=pd.DataFrame(X*e[:,None]).groupby(dat.authority).sum().to_numpy()
    G=len(score); A=dat.series.nunique(); assert G>1 and N>A+K
    adjustment=G/(G-1)*(N-1)/(N-A-K)
    cov=adjustment*bread@(score.T@score)@bread
    se=np.sqrt(np.diag(cov)); t=beta/se; pvals=2*stats.t.sf(np.abs(t),G-1)
    crit=stats.t.ppf(.975,G-1)
    coef=pd.DataFrame({'term':x.columns,'estimate':beta,'cluster_se':se,'t':t,'p':pvals,
                       'ci_low':beta-crit*se,'ci_high':beta+crit*se})
    def wald(terms):
        inds=[x.columns.get_loc(i) for i in terms]; b=beta[inds]; v=cov[np.ix_(inds,inds)]
        assert np.linalg.matrix_rank(v)==len(inds)
        F=float(b@np.linalg.solve(v,b)/len(inds))
        return F,len(inds),G-1,float(stats.f.sf(F,len(inds),G-1))
    year_terms=[t for t in x.columns if t.startswith(('year_','kerb_x_','vol_x_'))]
    H1=wald(year_terms); H3=wald([t for t in x.columns if t.startswith('kerb_x_')])
    if check_dummy:
        dummy=pd.get_dummies(dat.series,dtype=float).to_numpy()
        b2=np.linalg.lstsq(np.column_stack([x.to_numpy(),dummy]),y.to_numpy(),rcond=None)[0][:K]
        assert np.allclose(beta,b2,rtol=1e-8,atol=1e-8), 'Within & dummy coefficients disagree'
    # Residual diagnostics summarize, not justify independent OLS assumptions.
    info={'N':N,'authorities':G,'authority_code_series':A,'within_R2':1-float(e@e)/(float(Y@Y)),
          'remaining_df':N-A-K,'rank':int(np.linalg.matrix_rank(X)),
          'residual_median':float(np.median(e)),'residual_abs_p95':float(np.quantile(np.abs(e),.95)),
          'max_abs_cluster_score':float(np.max(np.abs(score)))}
    return coef,info,H1,H3,dat

main, info, h1,h3,model_data=fe_model(eligible,'rate_per_1000_residents',check_dummy=True)
main.to_csv(OUT/'fixed_effects_coefficients.csv',index=False)
model_data.to_csv(OUT/'fixed_effects_sample.csv',index=False)
tests=[]
def record_fe(label,info,h1,h3):
    for h,val in [('H1',h1),('H3',h3)]:
        tests.append({'analysis':label,'hypothesis':h,'test':'cluster-robust joint Wald F',
                     'statistic':val[0],'df1':val[1],'df2':val[2],'p_value':val[3],
                     'observations':info['N'],'authorities':info['authorities'],
                     'series':info['authority_code_series'],'within_R2':info['within_R2']})
record_fe('Primary population-normalised model',info,h1,h3)
print('Primary model:',info)
print('H1 joint year-related terms:',h1,' | H3 route-by-year terms:',h3)
print(main.round(4).to_string(index=False))

# %%
# 7. Paired route comparison (H2): matched within authority, year and operator
# Do not treat repeated years as independent. Average matched route differences
# within each authority and then test the independent authority-level differences.
pair=eligible.pivot(index=['authority','financial_year','operator'],columns='route',values='rate_per_1000_residents').dropna().reset_index()
pair['difference_kerb_minus_bring']=pair['Kerbside']-pair['Bring site']
pair.to_csv(OUT/'matched_route_pairs.csv',index=False)
def pair_test(pair,label):
    by=pair.groupby('authority').difference_kerb_minus_bring.mean()
    diff=by.to_numpy()
    assert len(diff)>1
    w=stats.wilcoxon(diff,zero_method='wilcox',alternative='two-sided')
    nz=diff[diff!=0]
    sign=stats.binomtest(int((nz>0).sum()),len(nz),.5).pvalue
    rng=np.random.default_rng(2026)
    boot=np.median(rng.choice(diff,size=(10000,len(diff)),replace=True),axis=1)
    lo,hi=np.quantile(boot,[.025,.975])
    return {'analysis':label,'hypothesis':'H2','test':'Wilcoxon signed-rank',
            'statistic':float(w.statistic),'p_value':float(w.pvalue),'observations':len(pair),
            'authorities':len(diff),'mean_difference':float(diff.mean()),'median_difference':float(np.median(diff)),
            'median_bootstrap_ci_low':float(lo),'median_bootstrap_ci_high':float(hi),'sign_test_p':float(sign),
            'positive_authorities':int((diff>0).sum()),'negative_authorities':int((diff<0).sum())}
h2=pair_test(pair,'Primary matched within operator')
tests.append(h2)
print('H2 paired:',h2)
print('Matched authority-year-operator pairs by type:',pair.operator.value_counts().to_dict())
# Sensitivity using contractors alone. Voluntary matches are reported descriptively
# if sparse rather than treating tiny samples as strong evidence.
pc=pair.loc[pair.operator.eq('LA/contractor')]
if pc.authority.nunique()>1: tests.append(pair_test(pc,'Contractor matched pairs'))

# %%
# 8. Sensitivity analyses and diagnostics
sensitivity=[]
# Explore skew and influence of extreme values on conclusions.
eligible['log1p_rate']=np.log1p(eligible.rate_per_1000_residents)
diag=eligible.groupby('question_number').rate_per_1000_residents.agg(
    n='size',minimum='min',median='median',mean='mean',maximum='max',skew='skew',
    p95=lambda x:x.quantile(.95),p99=lambda x:x.quantile(.99)).reset_index()
diag.to_csv(OUT/'rate_distribution_diagnostics.csv',index=False)
print('Distribution diagnostics (reported intensity):')
print(diag.round(4).to_string(index=False))
for label,dsub,outcome,op in [
    ('Dwelling-stock normalisation',eligible.loc[eligible.dwelling_quarters.eq(4)&eligible.dwellings.gt(0)],'rate_per_1000_dwellings',False),
    ('Operator-specific yearly effects',eligible,'rate_per_1000_residents',True),
    ('LA/contractor routes only',eligible.loc[eligible.operator.eq('LA/contractor')],'rate_per_1000_residents',False),
    ('Exploratory log1p rate',eligible,'log1p_rate',False)]:
    coef,si,sh1,sh3,_=fe_model(dsub,outcome,operator_time=op)
    record_fe(label,si,sh1,sh3)
    coef.insert(0,'model',label); sensitivity.append(coef)
pd.concat(sensitivity,ignore_index=True).to_csv(OUT/'sensitivity_coefficients.csv',index=False)
# Friedman requires the same authority for all six years within a code.
fr=[]
for code in ['Q010','Q017']:
    wide=eligible.loc[eligible.question_number.eq(code)].pivot(index='authority',columns='financial_year',values='rate_per_1000_residents').reindex(columns=YEARS).dropna()
    f=stats.friedmanchisquare(*[wide[y].to_numpy() for y in YEARS])
    fr.append({'analysis':code+' balanced six-year comparison','hypothesis':'H1','test':'Friedman',
               'statistic':float(f.statistic),'df1':5,'p_value':float(f.pvalue),
               'authorities':int(len(wide)),'observations':int(wide.size),'kendall_W':float(f.statistic/(len(wide)*5))})
# Holm correction for the two secondary Friedman tests.
order=np.argsort([z['p_value'] for z in fr]); adjusted=np.maximum.accumulate([(len(fr)-i)*fr[j]['p_value'] for i,j in enumerate(order)])
for i,j in enumerate(order): fr[j]['holm_p']=min(1,float(adjusted[i]))
tests.extend(fr)
alltests=pd.DataFrame(tests)
is_primary=alltests.analysis.isin(['Primary population-normalised model','Primary matched within operator'])
idx=alltests.loc[is_primary].sort_values('p_value').index
pv=alltests.loc[idx,'p_value'].to_numpy()
alltests.loc[idx,'primary_holm_p']=np.minimum(1,np.maximum.accumulate((len(idx)-np.arange(len(idx)))*pv))
alltests.to_csv(OUT/'hypothesis_tests.csv',index=False)
print(alltests[['analysis','hypothesis','test','observations','authorities','statistic','p_value']].round(5).to_string(index=False))
# Kruskal-Wallis is not used: observations from the same authorities across routes
# and years are not independent. No causal claims, no missing-as-zero assumption.

# %%
# 9. Publication-ready plots (all sourced from the original DEFRA records)
plt.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False,'figure.dpi':120})
colors={'Q010':'#22577a','Q012':'#5998b7','Q017':'#a45c32','Q033':'#d09b64'}
fig,ax=plt.subplots(figsize=(8,4.5))
for code,sub in summ.groupby('question_number'):
    s=sub.set_index('financial_year').reindex(YEARS)
    ax.plot(YEARS,s.median_rate,'o-',label=code+' '+CODE[code][0]+' – '+CODE[code][1],color=colors[code])
ax.set_ylabel('Median tonnes per 1,000 residents'); ax.set_xlabel('Financial year')
ax.set_title('Reported collection intensity in eligible authority-code-years')
ax.legend(fontsize=8,frameon=False); ax.grid(axis='y',alpha=.2); fig.tight_layout()
fig.savefig(FIG/'01_collection_intensity_by_year.png',dpi=220); plt.close(fig)
fig,ax=plt.subplots(figsize=(8,4.5))
for code,sub in coverage.groupby('question_number'):
    s=sub.set_index('financial_year').reindex(YEARS)
    ax.plot(YEARS,s.eligible,'o-',label=code,color=colors[code])
ax.set_ylabel('Eligible authority-code observations'); ax.set_xlabel('Financial year'); ax.set_title('Reporting coverage after eligibility checks')
ax.legend(frameon=False,ncol=4); ax.grid(axis='y',alpha=.2); fig.tight_layout()
fig.savefig(FIG/'02_eligible_reporting_coverage.png',dpi=220); plt.close(fig)
fig,ax=plt.subplots(figsize=(7,4.3))
diff=pair.groupby('authority').difference_kerb_minus_bring.mean().sort_values()
ax.axhline(0,color='black',linewidth=.8); ax.scatter(np.arange(1,len(diff)+1),diff,c=np.where(diff>=0,'#22577a','#a45c32'),s=22)
ax.set_xlabel('Matched authorities, ordered by difference'); ax.set_ylabel('Kerbside minus bring site\n(tonnes per 1,000 residents)')
ax.set_title('Authority-level average of matched route differences'); ax.grid(axis='y',alpha=.2); fig.tight_layout()
fig.savefig(FIG/'03_matched_route_differences.png',dpi=220); plt.close(fig)
# Documented flows only: route-to-reported intent, no implied downstream recycling.
flow=col.groupby(['question_number','flow_category']).tonnage_collected.sum().unstack(fill_value=0).reindex(CODE)
flow.to_csv(OUT/'reported_route_intent_tonnes.csv')
# Sankey with widths proportional to tonnes; right side is collection intent.
from matplotlib.path import Path as MPath
from matplotlib.patches import PathPatch, Rectangle
flow=flow[['collected_for_recycling','collected_for_reuse']]
total=flow.to_numpy().sum()
scale=.72/total; gap=.035
fig,ax=plt.subplots(figsize=(9,5))
left={}; right={}; pos=.92
for code,row in flow.iterrows():
    h=row.sum()*scale; left[code]=pos; pos-=h+gap
    ax.add_patch(Rectangle((.21,left[code]-h),.025,h,color=colors[code],zorder=3))
    ax.text(.195,left[code]-h/2,f'{code}\n{row.sum():,.0f} t',ha='right',va='center',fontsize=9)
pos=.92
label={'collected_for_recycling':'Collected for\nrecycling','collected_for_reuse':'Collected for\nreuse'}
for intent in flow:
    h=flow[intent].sum()*scale; right[intent]=pos;pos-=h+gap
    ax.add_patch(Rectangle((.765,right[intent]-h),.025,h,color='#555555',zorder=3))
    ax.text(.805,right[intent]-h/2,f'{label[intent]}\n{flow[intent].sum():,.0f} t',ha='left',va='center',fontsize=9)
for code,row in flow.iterrows():
    for intent,v in row.items():
        if v<=0: continue
        h=v*scale; y1=left[code];y2=right[intent];left[code]-=h;right[intent]-=h
        verts=[(.235,y1),(.46,y1),(.54,y2),(.765,y2),(.765,y2-h),(.54,y2-h),(.46,y1-h),(.235,y1-h),(.235,y1)]
        codes=[MPath.MOVETO,MPath.CURVE4,MPath.CURVE4,MPath.CURVE4,MPath.LINETO,MPath.CURVE4,MPath.CURVE4,MPath.CURVE4,MPath.CLOSEPOLY]
        ax.add_patch(PathPatch(MPath(verts,codes),facecolor=colors[code],edgecolor='none',alpha=.58))
ax.set(xlim=(0,1),ylim=(0,1));ax.axis('off')
ax.set_title('Observed textile and footwear collection by reporting code and stated purpose',fontsize=11,pad=12)
fig.text(.5,.04,'2019–20 to 2024–25 | Selected reported records only. Not actual recycling or national totals.',ha='center',fontsize=9)
fig.subplots_adjust(left=.025,right=.975,top=.88,bottom=.09)
fig.savefig(FIG/'04_reported_collection_sankey.png',dpi=220); plt.close(fig)
print('Four figures saved. No figure represents confirmed recycling or national totals.')

# %%
# 10. Summary checks and final reportable results
assert eligible.rate_per_1000_residents.notna().all()
assert len(model_data)==info['N'] and model_data.authority.nunique()==info['authorities']
assert set(eligible.financial_year)==set(YEARS)
assert len(original_panel)==3592 and len(r)==11218
summary={'source_rows':len(src),'scoped_rows':len(r),'scoped_aggregated_rows':len(original_panel),
         'observed_collection_authority_code_years':len(p),'eligible_annual_observations':len(eligible),
         'eligible_authorities':eligible.authority.nunique(),'boundary_warning_names':sorted(break_names),
         'primary_fixed_effects':info,'H1':{'F':h1[0],'df1':h1[1],'df2':h1[2],'p':h1[3]},
         'H2':h2,'H3':{'F':h3[0],'df1':h3[1],'df2':h3[2],'p':h3[3]},
         'matched_pairs_by_operator':{str(k):int(v) for k,v in pair.operator.value_counts().items()}}
(OUT/'results_summary.json').write_text(json.dumps(summary,indent=2,default=lambda x:x.item()))
print(json.dumps(summary,indent=2,default=lambda x:x.item()))
