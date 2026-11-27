"""V1.2 structural gates for independently researched Chinese component costs.
This module checks declared evidence, not the truth of websites or search claims.
"""
from decimal import Decimal, InvalidOperation
from collections import defaultdict

SCENARIOS = ('low', 'base', 'high')
TYPES = {'standard', 'custom', 'mixed', 'raw', 'process'}
KINDS = {'standard', 'raw', 'process', 'service', 'allowance', 'specialist_margin'}
CHANNELS = {'wholesale', 'manufacturer', 'vertical', 'domestic_retail', 'process_market', 'public_disclosure'}
STAGES = {'exact', 'comparable', 'input'}
OUTCOMES = {'evidence', 'lead', 'no_match', 'blocked', 'unavailable'}
GRADES = {'E1','E2','E3','E4','E5'}

def money(x):
    if isinstance(x, bool): raise ValueError('boolean amount')
    v = Decimal(str(x))
    if not v.is_finite() or v < 0: raise ValueError('invalid amount')
    return v

def amount(r, s='base'):
    return None if r.get(s) is None else money(r[s]) * money(r['quantity'])

def gate(d, errors, warnings, valid_price):
    p=d['project']; market=p.get('cost_market'); access=p.get('price_research_access')
    if p.get('skill_schema') not in ('1.2','1.3'): errors.append("project.skill_schema must be '1.2' or '1.3'; migrate old projects explicitly")
    if access not in ('available','limited','unavailable'): errors.append('project.price_research_access required')
    if access in ('limited','unavailable') and not p.get('price_access_limit'): errors.append('document actual price access limits')
    src={r['id']:r for r in d.get('sources',[]) if r.get('id')}
    costs={r['id']:r for r in d.get('costs',[]) if r.get('id') and r.get('category')=='material' and not r.get('included_in')}
    for sid,x in src.items():
        if x.get('grade') in ('E1','E2','E3','E4') and (not x.get('date') or (x.get('grade')!='E1' and not x.get('url'))): errors.append(f'{sid}: price evidence requires date and public URL (E1 private records may omit URL)')
    models={}; targets={}; searches=defaultdict(list)
    for cid,r in costs.items():
        if r.get('procurement_type') not in TYPES: errors.append(f'{cid}: procurement_type required')
        if not r.get('classification_reason') or not r.get('spec'): errors.append(f'{cid}: classification_reason and actual procurement spec required')
        if r.get('procurement_type') in ('standard','raw','process'): targets[(cid,None)]=r
    for m in d.get('breakdowns',[]):
        cid=m.get('cost_id'); parent=costs.get(cid)
        if parent is None or cid in models: errors.append(f'{cid}: invalid/duplicate breakdown parent'); continue
        models[cid]=m; method=m.get('method'); items=m.get('inputs',[])
        if method not in ('build_up','market_benchmark'): errors.append(f'{cid}: invalid breakdown method')
        if not m.get('scope') or not m.get('reconciliation'): errors.append(f'{cid}: breakdown scope and reconciliation required')
        if not items: errors.append(f'{cid}: missing breakdown inputs'); continue
        custom=parent.get('procurement_type') in ('custom','mixed')
        kinds=[i.get('kind') for i in items]
        if custom and (not {'standard','raw'}.intersection(kinds) or not {'process','service'}.intersection(kinds) or kinds.count('specialist_margin')!=1):
            errors.append(f'{cid}: custom breakdown requires standard/raw parts, process/service and exactly one separate specialist_margin (unknown permitted)')
        if parent.get('grade')=='E4' and method!='build_up': errors.append(f'{cid}: E4 parent must reconcile to explicit build_up inputs')
        ids=set()
        for i in items:
            iid=i.get('id'); key=(cid,iid); label=f'{cid}/{iid}'
            if not iid or iid in ids: errors.append(f'{label}: invalid/duplicate input ID'); continue
            ids.add(iid)
            if i.get('kind') not in KINDS or i.get('grade') not in GRADES: errors.append(f'{label}: invalid kind/grade')
            if any(not i.get(k) for k in ('name','spec','unit','basis')): errors.append(f'{label}: missing name/spec/unit/basis')
            if i.get('currency')!=p.get('currency'): errors.append(f'{label}: currency mismatch')
            if i.get('kind') in ('standard','raw','process','service'): targets[key]=i
            try:
                if money(i['quantity'])<=0: raise ValueError('quantity must be positive')
                vals=[money(i[s]) for s in SCENARIOS if i.get(s) is not None]
                if vals!=sorted(vals): errors.append(f'{label}: nonmonotonic inputs')
            except (KeyError,ValueError,InvalidOperation,TypeError): errors.append(f'{label}: invalid amount')
            refs=i.get('source_ids',[])
            for sid in refs:
                if sid not in src: errors.append(f'{label}: unknown source {sid}'); continue
                x=src[sid]
                if x.get('price_basis') in ('foreign_retail','china_export','domestic_sample') or (x.get('price_market') and x['price_market']!=market): errors.append(f'{label}: ineligible price anchor {sid}')
            if i.get('grade')!='E5' and not any(valid_price(src.get(s,{}),market) and src[s].get('grade')==i.get('grade') for s in refs): errors.append(f'{label}: input grade requires corresponding domestic evidence')
            if i.get('grade')!='E5' and i.get('base') is None: errors.append(f'{label}: evidenced input must have numeric base')
            if i.get('kind')=='specialist_margin' and i.get('base')==0 and not i.get('basis'): errors.append(f'{label}: zero incremental margin requires explanation')
            if i.get('grade')=='E4' and not i.get('input_calculation'): errors.append(f'{label}: E4 input must show observable unit-price conversion, not nested black-box estimate')
            if i.get('grade')=='E5' and i.get('base') is not None and not i.get('assumption'): errors.append(f'{label}: E5 assumption required')
        if method=='build_up':
            if parent.get('grade') in ('E1','E2','E3'): errors.append(f'{cid}: direct procurement price uses market_benchmark, not build_up')
            try:
                for s in SCENARIOS:
                    vals=[amount(i,s) for i in items]; expected=None if any(v is None for v in vals) else sum(vals,Decimal(0))
                    actual=None if parent.get(s) is None else money(parent[s])
                    if (expected is None)!=(actual is None) or (expected is not None and actual is not None and abs(expected-actual)>Decimal('0.005')): errors.append(f'{cid}: {s} parent unit cost must equal inputs per one procurement unit; unknown must propagate')
                if parent.get('grade')=='E4' and not any(i.get('grade')!='E5' and i.get('base') is not None and amount(i)>0 for i in items): errors.append(f'{cid}: E4 requires a positive evidenced breakdown input')
            except (KeyError,ValueError,InvalidOperation,TypeError): errors.append(f'{cid}: unable to reconcile breakdown')
    for cid,r in costs.items():
        if (r.get('procurement_type') in ('custom','mixed') or r.get('grade')=='E4') and cid not in models:
            errors.append(f'{cid}: mandatory nonstandard/E4 cost breakdown missing')
        if r.get('grade')=='E5' and r.get('base') is not None and not r.get('assumption'): errors.append(f'{cid}: E5 assumption required')
    for x in d.get('price_searches',[]):
        key=(x.get('cost_id'),x.get('input_id')); label='/'.join(str(y) for y in key if y is not None)
        if key not in targets: errors.append(f'{label}: price search must target a standard/raw/process row or breakdown input'); continue
        if x.get('channel') not in CHANNELS or x.get('stage') not in STAGES or x.get('outcome') not in OUTCOMES: errors.append(f'{label}: invalid search channel/stage/outcome')
        if not all(x.get(k) for k in ('query','detail','date','venue')): errors.append(f'{label}: price search requires actual query, venue, date and result/obstacle detail')
        refs=x.get('source_ids',[])
        if any(s not in src for s in refs): errors.append(f'{label}: unknown search evidence source')
        if x.get('outcome')=='evidence' and not any(valid_price(src.get(s,{}),market) for s in refs): errors.append(f'{label}: evidence search requires eligible domestic price source')
        if x.get('outcome')=='unavailable' and access=='available': errors.append(f'{label}: unavailable search conflicts with declared access')
        searches[key].append(x)
    for key,r in targets.items():
        label='/'.join(str(y) for y in key if y is not None); logs=searches[key]; grade=r.get('grade')
        if not logs: errors.append(f'{label}: mandatory domestic price search log missing'); continue
        if grade in ('E1','E2','E3','E4') and not any(x.get('outcome')=='evidence' and set(x.get('source_ids',[])).intersection(r.get('source_ids',[])) for x in logs): errors.append(f'{label}: cited domestic price not traceable to search record')
        if grade=='E5' or (grade=='E4' and key[1] is None and r.get('procurement_type')=='standard'):
            if access!='unavailable':
                if len({x.get('channel') for x in logs})<3 or not {'exact','comparable'}.issubset({x.get('stage') for x in logs}): errors.append(f'{label}: unresolved price requires exact + comparable search across >=3 distinct domestic channel types')
                if not any(x.get('outcome')!='unavailable' for x in logs): errors.append(f'{label}: no actual attempted search despite available/limited access')
            elif not any(x.get('outcome') in ('blocked','unavailable') for x in logs): errors.append(f'{label}: unavailable access must be documented in actual search record')
            warnings.append(f'{label}: unresolved domestic price; research incomplete, not a market benchmark')
    if not costs: errors.append('no independent material cost rows')
    if not d.get('mechanism_search'): errors.append('mechanism_search required: record functional alternatives and screening')
    for m in d.get('mechanism_search',[]):
        if not all(m.get(k) for k in ('principle','query','result','screening')): errors.append('mechanism search row missing principle/query/result/screening')
        if any(s not in src for s in m.get('source_ids',[])): errors.append('mechanism search unknown source')
    if not errors:
        c=metrics(d)
        if c['supported_ratio'] is None or c['supported_ratio']<Decimal('.8'): warnings.append('Input-adjusted domestic evidence below trial 80% target; prioritize unsupported cost amounts')
        if c['direct_ratio'] is None or c['direct_ratio']<Decimal('.4'): warnings.append('Direct/comparable procurement evidence below trial 40% target; nonstandard products may legitimately differ')
        if c['unknown_rows']: warnings.append('Unknown independent BOM rows: monetary coverage denominator is known budget only')

def metrics(d):
    models={m['cost_id']:m for m in d.get('breakdowns',[])}
    total=direct=supported=Decimal(0); unknown=[]; gaps=[]; standards=[]
    for r in d.get('costs',[]):
        if r.get('category')!='material' or r.get('included_in') or r.get('accounting')=='alternative': continue
        cid=r['id']; v=amount(r); q=money(r['quantity']); grade=r['grade']; ev=Decimal(0)
        if r.get('procurement_type')=='standard': standards.append({'cost_id':cid,'grade':grade,'base_total':v,'direct_price':grade in ('E1','E2','E3') and v is not None})
        if v is None: unknown.append(cid); gaps.append({'cost_id':cid,'unsupported_amount':None}); continue
        total+=v
        if grade in ('E1','E2','E3'): direct+=v; ev=v
        elif grade=='E4' and cid in models and models[cid]['method']=='build_up':
            ev=min(v, sum((amount(i) for i in models[cid]['inputs'] if i.get('grade')!='E5' and i.get('base') is not None),Decimal(0))*q)
        supported+=ev
        if ev<v: gaps.append({'cost_id':cid,'unsupported_amount':v-ev})
    gaps.sort(key=lambda r:(r['unsupported_amount'] is None,r['unsupported_amount'] or 0),reverse=True)
    return {'known_budget':total,'direct_amount':direct,'supported_amount':supported,'unsupported_amount':total-supported,'direct_ratio':direct/total if total else None,'supported_ratio':supported/total if total else None,'unknown_rows':unknown,'gaps':gaps,'standard_rows':standards,'standard_direct_count':sum(x['direct_price'] for x in standards),'standard_count':len(standards)}

def breakdown_summary(d):
    rows=[]
    for m in d.get('breakdowns',[]):
        vals={}
        for s in SCENARIOS:
            core=[amount(i,s) for i in m['inputs'] if i['kind']!='specialist_margin']; margin=[amount(i,s) for i in m['inputs'] if i['kind']=='specialist_margin']
            vals[s]={'internal_known_subtotal':sum((v for v in core if v is not None),Decimal(0)),'internal_unknown_count':core.count(None),'specialist_margin':None if not margin or None in margin else sum(margin,Decimal(0)),'procurement_build_up':None if None in core+margin else sum(core+margin,Decimal(0))}
        rows.append({'cost_id':m['cost_id'],'method':m['method'],'scope':m['scope'],'reconciliation':m['reconciliation'],'per_unit':vals})
    return rows
