from evidence import ROOT,rows,requests,samples,briefs,placements,inspect,DATA
from decision import plan
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from pathlib import Path
import csv,json,re
from evidence import usage,latest

app=FastAPI()
cases={r['case_id']:r for r in requests+samples}
header=list(rows('sample_output.csv')[0])

@app.get('/plan/{case}')
def api(case:str):
    if case not in cases:
        raise HTTPException(404)
    result,trace=plan(cases[case])
    return dict(zip(header,result)),trace

def check(r,p):
    errors=[]
    remaining=float(r['budget_usd'])
    pool=list(placements(r))
    spent={}
    for x in p['allocations_json']:
        sid=x['scope']['scope_id']
        amount=x['allocation_usd']
        remaining-=amount
        spent[sid]=spent.get(sid,0)+amount
        valid=False
        for s,d,a,l,o,b,t in pool:
            if sid!=s['scope_id'] or a['ad_id']!=x['ad_variant_id'] or not s['eligible']:
                continue
            if not o.get('count') or not b.get('denominator') or b.get('numerator') is None:
                continue
            if any((z.get('settles_on') or '')>r['as_of'] for z in (o,b)):
                continue
            margin=100*b['numerator']-float(r['secondary_limit_pct'])*b['denominator']
            if (margin if r['secondary_operator']=='<=' else -margin)>1e-7:
                continue
            if l.get('max_spend_usd') is not None and amount>l['max_spend_usd']:
                continue
            if s['max_spend_usd'] is not None and spent[sid]>s['max_spend_usd']+.001:
                continue
            if 'live-mode' in r['question'] and 'zero' in r['question']:
                routing=latest('secondary_reports',d['delivery_id'],r,metric='live_mode_misrouting_rate')
                if routing.get('numerator')!=0 or not routing.get('denominator'):
                    continue
            if r['objective']=='net_value':
                price=r['outcome_value_usd']
                if not price:
                    terms=dict((ad,val) for val,ad in re.findall(r'[$]([0-9.]+) (?:per qualifying unit )?for (ad_[0-9]+)',r['question']))
                    price=terms.get(a['ad_id'])
                units=o['count']
                cost=d['spend_usd']
                if 'full-budget alternatives' in r['question']:
                    match=re.search(r'Contribution is [$]([0-9.]+)',l.get('reason',''),re.I)
                    if not match or amount!=float(r['budget_usd']):
                        continue
                    price=match[1]
                    units=int(amount*units/cost+1e-9)
                    cost=amount
                if not price or units*(float(price)-float(r['incentive_cost_usd'] or 0))<=cost:
                    continue
            ids={ref['source_id'] for ref in p['evidence_refs_json']}
            if not {d['delivery_id'],o['report_id'],b['report_id']}<=ids:
                continue
            valid=amount>0
        if not valid:
            errors.append('unsupported allocation '+sid)
    if remaining<-.001 or abs(remaining-p['unallocated_budget_usd'])>.005:
        errors.append('budget mismatch')
    if not p['allocations_json']:
        errors.append('review full hold')
    for test in p['comparisons_json']:
        if test['status']=='analyzed' and len(set(test['arms']))!=2:
            errors.append('review arms')
        if 'estimated_cost_usd' in test and test['fits_budget']!=(test['estimated_cost_usd']<=remaining+.001):
            errors.append('test cost mismatch')
    if any('pending'==m['secondary']['status'] for m in p['decision_metrics_json']):
        errors.append('pending secondary data')
    return ', '.join(errors) or 'Basic checks passed'

def run():
    evaluation=Path(__file__).parent/'evaluation'
    evaluation.mkdir(exist_ok=True)
    web=ROOT/'web'
    web.mkdir(exist_ok=True)
    dashboard=[]
    expected={x['case_id']:json.loads(x['allocations_json']) for x in rows('sample_output.csv')}
    def amounts(xs):
        return sorted((x['ad_variant_id'],x['scope']['scope_id'],x['allocation_usd']) for x in xs)
    with TestClient(app) as client:
        matches=0
        for r in samples:
            p,_=client.get('/plan/'+r['case_id']).json()
            matches+=amounts(p['allocations_json'])==amounts(expected[r['case_id']])
        print('Sample allocation matches',matches,len(samples))
        with (ROOT/'output.csv').open('w',newline='',encoding='utf8') as f,(evaluation/'traces.jsonl').open('w',encoding='utf8') as log:
            writer=csv.writer(f)
            writer.writerow(header)
            for r in requests:
                p,trace=client.get('/plan/'+r['case_id']).json()
                verdict=check(r,p)
                writer.writerow([json.dumps(x,ensure_ascii=False) if isinstance(x,list) else x for x in p.values()])
                log.write(json.dumps(dict(request=r,trace=trace,result=p,verdict=verdict))+'\n')
                dashboard.append(dict(id=r['case_id'],brand=briefs[r['campaign_id']].splitlines()[0].strip('# ').split(' · ')[0],goal=r['objective'],budget=float(r['budget_usd']),left=p['unallocated_budget_usd'],plans=p['allocations_json'],status=verdict,reason=p["rationale"],creative=[x["reason"] for x in p["creative_recommendations_json"]],tests=[x.get("finding",x.get("decision_rule")) for x in p["comparisons_json"]]))
    (web/'data.js').write_text('const cases='+json.dumps(dashboard)+';',encoding='utf8')
    (evaluation/'evaluation.md').write_text('# Preliminary checks — budget, eligibility, settled outcomes and secondary limits\n\n'+'\n'.join(f"- {x['id']} — {x['status']} | {x['reason']}" for x in dashboard),encoding='utf8')
    (evaluation/'usage_report.md').write_text(f'# Local baseline\n\n{len(requests)} cases. Local Xenova/clip-vit-base-patch32 quantized ONNX. {usage["vision_calls"]} vision calls on {usage["frames"]} frames and {usage["text_calls"]} text calls. {usage["tokens"]} input tokens, zero generated tokens, {usage["tokens"]} total, {usage["tokens"]/len(requests):.4f} per request. Includes sample warmup. Local inference costs USD 0 total and per request excluding hardware.',encoding='utf8')
    print(len(dashboard),sum(x['left']==x['budget'] for x in dashboard),'full holds')

if __name__=='__main__':
    run()
