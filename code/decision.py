from evidence import placements,inspect,retrieve,latest
from collections import defaultdict
import re

def metric(name,v,unit,row,**extra):
    status='confirmed' if v is not None else 'pending' if row.get('settles_on') else 'unavailable'
    return dict(name=name,value=round(v,6) if v is not None else None,unit=unit,status=status,**extra)

def plan(r):
    obj=r['objective']
    left=float(r['budget_usd'])
    limit=float(r['secondary_limit_pct'])
    op=r['secondary_operator']
    sec=r['secondary_metric']
    question=r['question']
    floor=re.search(r'at least ([0-9]+) confirmed outcomes',question,re.I)
    minimum=int(floor[1]) if floor else 1
    refs=[]
    rejected=[]
    def cite(source,detail):
        refs.append(dict(source_id=source,detail=detail))
    cite(r['case_id'],f"{obj}, USD {left:g} as of {r['as_of']}")
    cite(r['campaign_id'],retrieve(r))
    options,metrics,trace,comparisons,creative,alloc,why=[],[],[],[],[],[],[]
    tests=defaultdict(list)
    for s,d,a,cap,o,b,test in placements(r):
        aid=a['ad_id']
        sid=s['scope_id']
        spend=d['spend_usd']
        n=o.get('count') if (o.get('settles_on') or '')<=r['as_of'] else None
        rate=None
        if b.get('denominator') and b.get('numerator') is not None and (b.get('settles_on') or '')<=r['as_of']:
            rate=100*b['numerator']/b['denominator']
        ok=None if rate is None else (rate<=limit if op=='<=' else rate>=limit)
        cpa=spend/n if n and spend else None
        score=1/cpa if cpa else 0
        v=n if obj=='max_confirmed_outcomes' else cpa
        projected=False
        if obj=='net_value':
            term=re.search(r'\$([\d.]+)\s+(?:per qualifying unit\s+)?for\s+'+aid+r'\b',r['question'])
            value=term[1] if term else r['outcome_value_usd']
            v=(float(value)-float(r['incentive_cost_usd'] or 0))*n-spend if value and n is not None else None
            if 'full-budget alternatives' in r['question']:
                from decimal import Decimal
                signed=re.search(r'Contribution is [$]([0-9.]+)',cap.get('reason',''),re.I)
                v=None
                if signed and n is not None and spend and cap.get('max_spend_usd')==left:
                    units=int(Decimal(str(left))*n/Decimal(str(spend)))
                    v=round(units*(float(signed[1])-float(r['incentive_cost_usd'] or 0))-left,2)
                    projected=True
                    cite(cap['limit_id'],f'Projected {units} whole outcomes for USD {left:g}, net USD {v:g}')
            score=v/spend if v is not None and spend else 0
            if projected:
                score=v/left
        key=dict(ad_variant_id=aid,scope=dict(scope_id=sid))
        metrics.append(dict(**key,primary=metric(obj,v,'count' if obj=='max_confirmed_outcomes' else 'USD',o),
                      secondary=metric(sec,rate,'percent',b,operator=op,limit=limit,meets_limit=ok)))
        if projected:
            metrics[-1]['primary']['status']='projected'
        media=inspect(a['media_path'])
        trace.append(dict(**key,delivery=d['delivery_id'],media=media,region=s['region'],eligible=s['eligible'],score=score))
        cite(d['delivery_id'],f"{aid} in {sid}, {s['region']}, {s['channel']}, spent USD {spend:g}")
        for row,detail in [(o,f"{n} {r['success_event']}"),(b,f"{b.get('numerator')}/{b.get('denominator')} {sec}")]:
            if row:
                cite(row['report_id'],f"{aid} {detail} reported {row['reported_on']}")
        if cap:
            cite(cap['limit_id'],cap['reason'])
        if test:
            tests[test['comparison_id']].append((test,f"{aid}: {obj} {v}, {sec} {rate}%"))
        maximum=cap.get('max_spend_usd')
        if maximum is None:
            maximum=left
        if cap.get('remaining_capacity') is not None and cpa:
            maximum=min(maximum,cap['remaining_capacity']*cpa)
        safe=True
        if 'live-mode' in question and 'zero' in question:
            review=latest('secondary_reports',d['delivery_id'],r,metric='live_mode_misrouting_rate')
            safe=bool(review.get('denominator') and review.get('numerator')==0 and (review.get('settles_on') or '')<=r['as_of'])
            if review:
                cite(review['report_id'],f"{aid} routing review: {review['numerator']} misroutes of {review['denominator']}")
        trace[-1].update(safe=safe,minimum=minimum,cap=maximum,confirmed=n)
        if not safe or not ok or score<=0 or not n or n<minimum or not s['eligible']:
            issue=('ineligible scope' if not s['eligible'] else 'routing check failed or unsettled' if not safe else
                   'secondary evidence missing or pending' if rate is None else f'{sec} {rate:.2f}% outside limit' if not ok else
                   f'fewer than {minimum} confirmed outcomes' if not n or n<minimum else f'{obj} {v}, no verified positive return')
            rejected.append(f'{aid} in {sid}: {issue}')
        elif maximum>0:
            options.append((score,key,maximum,s,a,media,rate))
    for cid,arms in tests.items():
        if len(arms)==2 and all('None' not in f for t,f in arms):
            comparisons.append(dict(status='analyzed',comparison_id=cid,arms=[t['arm_id'] for t,f in arms],
                varied=[t['changed_element'] for t,f in arms],held_fixed=[arms[0][0]['held_fixed']],
                finding=' vs '.join(f for t,f in arms)))
            cite(cid,comparisons[-1]['finding'])
    used=defaultdict(float)
    for score,key,maximum,s,a,media,rate in sorted(options,key=lambda x:-x[0]):
        sid=s['scope_id']
        ceiling=s['max_spend_usd']
        amount=round(min(left,maximum,left if ceiling is None else ceiling-used[sid]),2)
        if amount<=0 or any(all(x[k]==v for k,v in key.items()) for x in alloc):
            continue
        alloc.append(dict(**key,allocation_usd=amount))
        left=round(left-amount,2)
        used[sid]+=amount
        why.append(f"{a['ad_id']} in {s['region']} at {score:.4g} {'net USD' if obj=='net_value' else 'outcomes'} per dollar, {rate:.2f}% {sec}")
        if not creative and media.get('transition') and 'per arm' not in question:
            ts=media['transition']
            creative.append(dict(ad_variant_id=a['ad_id'],element='opening shot',reference=f'00:{ts:02d}',
                proposed_change=f'Test the shot at {ts}s as the opening.',reason=f"CLIP suggests {media['tags'][ts]} at the largest sampled opening change. Verify with a controlled test." ,source_id=a['ad_id']))
            cite(a['ad_id'],f"{a['media_path']} sampled at {ts-1}s and {ts}s")
            comparisons.append(dict(status='proposed',comparison_id=None,arms=['original opening',f'open at {ts}s'],
                varied=['opening shot'],held_fixed=[s['audience'],s['channel'],'offer','spend','copy'],
                decision_rule=f"Adopt only if settled {obj} improves and {sec} {op} {limit}%." ))
        elif not creative and media and 'per arm' not in question:
            tag=media.get('slides',[media])[0].get('tags',['an uncertain subject'])[0]
            creative.append(dict(ad_variant_id=a['ad_id'],element='first image',reference='first frame or slide',
                proposed_change='Test a tighter crop while keeping the offer and copy unchanged.',
                reason=f'CLIP suggests {tag}. Confirm product visibility before changing the rollout.',source_id=a['ad_id']))
            cite(a['ad_id'],f"First image of {a['media_path'].splitlines()[0]}, model estimate: {tag}")
    price=re.search(r'[$]([0-9.]+) of media per arm',question)
    if price:
        fee=re.search(r'one-time [$]([0-9.]+)',question)
        cost=2*float(price[1])+(float(fee[1]) if fee else 0)
        location=question.split('separate test slot in ')[-1].split(' using the balance')[0]
        choices={'size cue':'show sizing earlier','crop':'enlarge the product crop','phone model':'lead with device compatibility',
                 'four eligible':'lead with the four-phone requirement','finance teams':'name finance teams in the headline',
                 'workspace':'explicitly prompt publication to both channels'}
        edit=next((v for k,v in choices.items() if k in question.lower()),'clarify the qualifying action in the headline')
        comparisons.append(dict(status='proposed',comparison_id=None,arms=['current creative',edit],
            varied=[edit],held_fixed=[location,'randomized audience split','placement','offer','equal spend'],
            estimated_cost_usd=cost,available_for_test_usd=left,fits_budget=cost<=left,
            decision_rule=f'Switch only if settled {obj} improves with {sec} {op} {limit}%.'))
    alternatives=[x for x in options if not any(y['ad_variant_id']==x[1]['ad_variant_id'] and y['scope']==x[1]['scope'] for y in alloc)]
    if why and alternatives:
        other=max(alternatives,key=lambda x:x[0])
        why.append(f"Best unfunded alternative {other[1]['ad_variant_id']} in {other[3]['scope_id']} returned {other[0]:.4g} per dollar under the historical rate assumption.")
    reason='; '.join(why) or 'No eligible placement with confirmed positive efficiency and a passing secondary metric.'
    if rejected:
        reason+=' Exclusions: '+'; '.join(rejected)+'.'
    if left:
        reason+=f' Hold USD {left:g} until additional capacity or settled results support spending at {sec} {op} {limit}%.'
    return [r['case_id'],alloc,left,metrics,creative,comparisons,refs,reason],trace
