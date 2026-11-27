#!/usr/bin/env python3
"""Validate project data and generate an offline report + procurement handoff files."""
import argparse, csv, html, json, math, sys
from pathlib import Path
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse
from cost_guard import gate as cost_gate, metrics as effective_coverage, breakdown_summary
from candidate_guard import gate as candidate_chain_gate, comparison_summary
from price_evidence_guard import gate as price_record_gate

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = {'material':'独立材料/零部件及必要工艺BOM','assembly':'装配及测试','packaging':'包装','overhead':'管理/利润等','one_time':'一次性费用'}
SCENARIOS = ('low','base','high')
NAMES = {'low':'低情景','base':'基准','high':'高情景'}
EVIDENCE_REVIEW_LABELS = {
    'supported': '证据支持', 'conditional': '条件性', 'unresolved': '未解决', 'pending': '待复核',
}


def dec(x):
    if isinstance(x, bool): raise ValueError('boolean amount')
    d = Decimal(str(x))
    if not d.is_finite() or d < 0: raise ValueError('nonfinite or negative amount')
    return d


def valid_url(u):
    return isinstance(u,str) and urlparse(u).scheme in ('http','https') and bool(urlparse(u).netloc)


def validate_evidence_review(entries, sources, errors):
    if not isinstance(entries, list):
        errors.append('audit.evidence_review: expected a list')
        return
    for index, entry in enumerate(entries, 1):
        label = f'audit.evidence_review item {index}'
        if not isinstance(entry, dict):
            errors.append(f'{label}: expected an object')
            continue
        status = entry.get('status')
        if status not in ('supported', 'conditional', 'unresolved'):
            errors.append(f'{label}: invalid evidence status')
            continue
        fields = ('conclusion', 'applicability')
        if status in ('conditional', 'unresolved'):
            fields += ('gap', 'next_step')
        for field in fields:
            value = entry.get(field)
            if not isinstance(value, str) or not value.strip():
                errors.append(f'{label}: {field} required for {status}')
        refs = entry.get('source_ids', [])
        if not isinstance(refs, list) or any(not isinstance(ref, str) or ref not in sources for ref in refs):
            errors.append(f'{label}: source_ids must reference existing sources')
        elif status == 'supported' and not refs:
            errors.append(f'{label}: supported conclusions require source_ids')


def evidence_review_status(entries):
    if not entries:
        return 'pending'
    statuses = {entry['status'] for entry in entries}
    if 'unresolved' in statuses:
        return 'unresolved'
    if 'conditional' in statuses:
        return 'conditional'
    return 'supported'


def validate(d):
    errors, warnings = [], []
    p = d.get('project', {})
    for key in ('name','currency','cost_basis'):
        if not p.get(key): errors.append('project missing '+key)
    for key in ('quantity','cumulative_quantity'):
        if type(p.get(key)) is not int or p[key] <= 0: errors.append('invalid project '+key)
    indexes={}
    for group in ('requirements','sources','components','decisions','costs','suppliers','risks'):
        idx={}
        for r in d.get(group,[]):
            rid=r.get('id')
            if not isinstance(rid,str) or not rid or rid in idx: errors.append(f'{group}: missing/duplicate ID {rid}')
            else: idx[rid]=r
        indexes[group]=idx
    src, comp, costs = (indexes[k] for k in ('sources','components','costs'))
    for group, idx in indexes.items():
        for rid,r in idx.items():
            for s in r.get('source_ids',[]):
                if s not in src: errors.append(f'{rid}: unknown source {s}')
            for c in r.get('component_ids',[]):
                if c not in comp: errors.append(f'{rid}: unknown component {c}')
    for rid,r in src.items():
        if r.get('grade') not in ('E1','E2','E3','E4','E5','T','L'): errors.append(f'{rid}: invalid evidence grade')
        if r.get('url') and not valid_url(r['url']): errors.append(f'{rid}: invalid URL')
        if not r.get('supports'): warnings.append(f'{rid}: evidence content missing')
    def ancestors(cid):
        result=set()
        while cid in comp:
            par=comp[cid].get('parent_id')
            if par is None: break
            if par not in comp: errors.append(f'{cid}: missing parent {par}'); break
            if par in result or par==cid: errors.append(f'{cid}: parent cycle'); break
            result.add(par); cid=par
        return result
    parents={c:ancestors(c) for c in comp}
    for cid,r in comp.items():
        if r.get('tier') not in ('S','A','B'): errors.append(f'{cid}: invalid tier')
        for dep in r.get('dependencies',[]):
            if dep not in comp or dep==cid: errors.append(f'{cid}: invalid dependency {dep}')
        for opt in r.get('options',[]):
            for sid in opt.get('source_ids',[]):
                if sid not in src: errors.append(f'{cid}: unknown option source {sid}')
        if not r.get('recommendation'): warnings.append(f'{cid}: no recommendation')
        if r.get('tier')=='S' and not any(cid in k.get('component_ids',[]) for k in d.get('risks',[])):
            warnings.append(f'{cid}: S tier lacks validation/risk record')
    priced_components=set()
    for rid,r in costs.items():
        if r.get('category') not in CATEGORIES: errors.append(f'{rid}: invalid category')
        cid=r.get('component_id')
        if (cid is not None and cid not in comp) or (r.get('category')=='material' and cid not in comp): errors.append(f'{rid}: invalid component_id')
        if r.get('currency')!=p.get('currency'): errors.append(f'{rid}: currency mismatch')
        grade=r.get('grade')
        if grade not in ('E1','E2','E3','E4','E5'): errors.append(f'{rid}: invalid cost evidence grade')
        if grade in ('E1','E2','E3') and not any(src.get(x,{}).get('grade')==grade for x in r.get('source_ids',[])): errors.append(f'{rid}: cost evidence grade unsupported')
        if not r.get('basis'): errors.append(f'{rid}: missing cost basis')
        try:
            q=dec(r['quantity'])
            if q<=0: raise ValueError('zero quantity')
            values=[dec(r[k]) for k in SCENARIOS if r.get(k) is not None]
            if values!=sorted(values): errors.append(f'{rid}: nonmonotonic scenario')
        except (ValueError,InvalidOperation,KeyError,TypeError) as e: errors.append(f'{rid}: bad amount {e}')
        included=r.get('included_in')
        if included:
            if included not in costs or included==rid or costs.get(included,{}).get('included_in'): errors.append(f'{rid}: invalid included_in')
        elif r.get('category')=='material' and cid in comp: priced_components.add(cid)
    for cid in priced_components:
        overlap=parents[cid] & priced_components
        if overlap: errors.append(f'{cid}: parent/child double count with {sorted(overlap)}')
    for rid,r in indexes['suppliers'].items():
        if not r.get('source_ids'): warnings.append(f'{rid}: supplier without source; lead only')
        if r.get('status') in ('verified','已核实') and not any(valid_url(src.get(x,{}).get('url')) for x in r.get('source_ids',[])): errors.append(f'{rid}: verified supplier without linked evidence')
    if not comp: warnings.append('No components recorded')
    if not costs: warnings.append('No costs recorded')
    for c in CATEGORIES:
        if not any(r.get('category')==c and not r.get('included_in') for r in costs.values()): warnings.append(f'{c}: no cost rows; not investigated or not applicable')
    if not d.get('suppliers'): warnings.append('No suppliers recorded')
    if not d.get('audit',{}).get('method'): warnings.append('No audit method recorded')
    validate_evidence_review(d.get('audit', {}).get('evidence_review', []), src, errors)
    validate_v11(d, errors, warnings, indexes)
    cost_gate(d, errors, warnings, valid_price)
    errors.extend(price_record_gate(p, src.values()))
    candidate_chain_gate(d, errors, warnings)
    return errors,warnings


def signed(x):
    if isinstance(x, bool): raise ValueError('boolean amount')
    v=Decimal(str(x))
    if not v.is_finite(): raise ValueError('nonfinite delta')
    return v


def valid_price(source, market):
    return (source.get('price_market')==market and bool(source.get('price_detail'))
            and source.get('price_basis') in {'E1':{'domestic_quote'},'E2':{'domestic_bulk'},
            'E3':{'domestic_comparable','domestic_bulk'},'E4':{'domestic_input'}}.get(source.get('grade'),set()))


def validate_v11(d, errors, warnings, idx):
    p=d['project']; market=p.get('cost_market'); src=idx['sources']; costs=idx['costs']
    if not market or not isinstance(market,str): errors.append('project: cost_market required (CN by default)')
    if market!='CN' and not p.get('cost_market_authorization'): errors.append('non-CN sourcing requires explicit user authorization')
    if market=='CN' and p.get('currency')!='CNY': errors.append('CN cost benchmark must use CNY')
    for key in ('decision_summary','selected_route_id'):
        if not p.get(key): warnings.append('project: missing '+key)
    for rid,r in src.items():
        if r.get('grade') in ('E1','E2','E3','E4') and not valid_price(r,market):
            errors.append(f'{rid}: price evidence is not eligible domestic market evidence; use L or T for non-price leads')
    def price_refs(r, label, require=False):
        ids=r.get('source_ids',[])
        for sid in ids:
            if sid not in src: errors.append(f'{label}: unknown source {sid}'); continue
            x=src[sid]
            if x.get('price_basis') in ('foreign_retail','china_export','domestic_sample') or (x.get('price_market') and x['price_market']!=market):
                errors.append(f'{label}: ineligible price anchor {sid}; keep technical/auxiliary leads separate')
        if require and not any(valid_price(src.get(s,{}),market) for s in ids):
            errors.append(f'{label}: E4 requires domestic price inputs; downgrade to E5 if unavailable')
    for rid,r in costs.items():
        price_refs(r,rid,r.get('grade')=='E4')
        if r.get('grade')=='E4' and not r.get('model'): errors.append(f'{rid}: missing E4 cost model')
        if r.get('grade')=='E5' and any(r.get(k) is not None for k in SCENARIOS): warnings.append(f'{rid}: E5 amount is a placeholder, not market evidence')
    for cid,r in idx['components'].items():
        if not r.get('research_scope') or r.get('validation_priority') not in ('critical','normal'): warnings.append(f'{cid}: specify research scope and independent validation priority')
        if r.get('validation_priority')=='critical' and not any(cid in k.get('component_ids',[]) for k in d.get('risks',[])):
            warnings.append(f'{cid}: critical validation missing risk/test')
    scopes={r.get('research_scope') or cid for cid,r in idx['components'].items()}
    s_scopes={r.get('research_scope') or cid for cid,r in idx['components'].items() if r.get('tier')=='S'}
    if scopes and len(s_scopes)>len(scopes)/2: warnings.append('More than half of research scopes are S: review duplication and research/validation distinction')
    routes=d.get('routes',[]); ids=[r.get('id') for r in routes]
    if len(set(ids))!=len(ids) or any(not x for x in ids): errors.append('routes: missing or duplicate IDs')
    if p.get('selected_route_id') not in ids: warnings.append('routes: missing selected baseline route')
    for r in routes:
        if r.get('id')==p.get('selected_route_id') and r.get('delta_costs'): errors.append('selected baseline route must have no cost deltas')
        for key in ('mechanism','experience','complexity','conditions','upgrade_trigger'):
            if not r.get(key): warnings.append(f"route {r.get('id')}: missing {key}")
        for delta in r.get('delta_costs',[]):
            price_refs(delta,'route '+str(r.get('id')))
            if not delta.get('basis'): errors.append('route cost delta requires basis')
            try:
                for k in SCENARIOS:
                    if delta.get(k) is not None: signed(delta[k])
            except (ValueError,InvalidOperation,TypeError): errors.append('invalid route delta')
    for r in d.get('savings',[]):
        if r.get('cost_id') not in costs or costs.get(r.get('cost_id'),{}).get('category')!='material': errors.append('savings: invalid material cost_id')
        price_refs(r,'savings '+str(r.get('cost_id')))
        try:
            if r.get('delta_base') is not None: signed(r['delta_base'])
        except (ValueError,InvalidOperation,TypeError): errors.append('invalid savings delta')
        for key in ('alternative','tradeoff','condition','negotiation'):
            if not r.get(key): warnings.append(f"savings {r.get('cost_id')}: missing {key}")
    try:
        top=top_material(d)
        missing=[r['id'] for r in top if not any(x.get('cost_id')==r['id'] for x in d.get('savings',[]))]
        if missing: warnings.append('Top material costs missing alternative/negotiation card: '+','.join(missing))
    except (ValueError,InvalidOperation,TypeError,KeyError): pass
    stage_ids=set()
    for r in d.get('stages',[]):
        key=r.get('stage')
        if not key or key in stage_ids: errors.append('stage missing or duplicated')
        stage_ids.add(key)
        try:
            values=[dec(r[k]) for k in SCENARIOS if r.get(k) is not None]
            if values!=sorted(values): errors.append('stage: nonmonotonic range')
        except (ValueError,InvalidOperation,TypeError): errors.append('invalid stage budget')
        if not r.get('gate') or not r.get('basis'): warnings.append(f'{key}: missing gate or basis')
    if not d.get('stages'): warnings.append('Missing independent P0/EVT/DVT/PVT budget plan')
    if not d.get('supplier_search'): warnings.append('Missing local supplier search coverage log')
    if not d.get('audit',{}).get('complexity_review') or not d.get('audit',{}).get('cost_review'): warnings.append('Missing complexity or cost scope review')
    if not errors:
        for r in route_totals(d,totals(d)):
            known=[v for v in r['values'].values() if v is not None]
            if any(v<0 for v in known) or known!=sorted(known): errors.append(f"route {r['id']}: negative or nonmonotonic net BOM")


def top_material(d):
    rows=[r for r in d.get('costs',[]) if r['category']=='material' and not r.get('included_in') and r.get('accounting')!='alternative' and r.get('base') is not None]
    return sorted(rows,key=lambda r:dec(r['base'])*dec(r['quantity']),reverse=True)[:5]


def coverage(d):
    groups={k:{'rows':0,'amount':Decimal(0)} for k in ('E1-E3','E4','E5','unknown')}
    for r in d.get('costs',[]):
        if r['category']!='material' or r.get('included_in') or r.get('accounting')=='alternative': continue
        key='unknown' if r.get('base') is None else 'E1-E3' if r['grade'] in ('E1','E2','E3') else r['grade']
        groups[key]['rows']+=1
        if key!='unknown': groups[key]['amount']+=dec(r['base'])*dec(r['quantity'])
    return groups


def route_totals(d,t):
    result=[]
    for r in d.get('routes',[]):
        vals={}
        for s in SCENARIOS:
            b=t[s]['material']; delta=r.get('delta_costs',[])
            if b['missing'] or (r.get('id')!=d['project'].get('selected_route_id') and not delta) or any(x.get(s) is None for x in delta): vals[s]=None
            else: vals[s]=b['known']+sum((signed(x[s]) for x in delta),Decimal(0))
        result.append({'id':r.get('id'),'name':r.get('name'),'values':vals})
    return result


def totals(d):
    result={s:{c:{'known':Decimal(0),'missing':[]} for c in CATEGORIES} for s in SCENARIOS}
    for s in SCENARIOS:
        for c in CATEGORIES:
            if not any(r.get('category')==c and not r.get('included_in') and r.get('accounting')!='alternative' for r in d.get('costs',[])): result[s][c]['missing'].append('unscoped:'+c)
    for r in d.get('costs',[]):
        if r.get('included_in') or r.get('accounting')=='alternative': continue
        for s in SCENARIOS:
            b=result[s][r['category']]
            if r.get(s) is None: b['missing'].append(r['id'])
            else: b['known']+=dec(r[s])*dec(r['quantity'])
    return result


def fmt(v): return f'{v:,.2f}'

def esc(v):
    if v is None: return '待定'
    if isinstance(v,list): return html.escape('；'.join(str(x) for x in v))
    return html.escape(str(v),quote=True)


def table(headers, rows):
    return '<div class="tablewrap" tabindex="0" role="region" aria-label="可横向滚动的数据表"><table><thead><tr>'+''.join('<th>'+esc(x)+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(x)+'</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'


def sources_table(sources):
    rows = []
    for source in sources:
        url = source.get('url')
        link = '<a href="' + esc(url) + '">打开原始资料</a>' if valid_url(url) else '本项目输入'
        cells = [source.get(k) for k in ('id', 'title')]
        details = [source.get(k) for k in ('date', 'grade', 'price_detail', 'supports', 'limits')]
        rows.append('<tr id="source-' + esc(source['id']) + '">' +
                    ''.join('<td>' + esc(value) + '</td>' for value in cells) +
                    '<td>' + link + '</td>' +
                    ''.join('<td>' + esc(value) + '</td>' for value in details) + '</tr>')
    head = ['ID', '标题', '原始资料', '日期', '等级', '价格明细', '支撑内容', '局限']
    return ('<div class="tablewrap" tabindex="0" role="region" aria-label="可横向滚动的来源表"><table><thead><tr>' +
            ''.join('<th>' + esc(h) + '</th>' for h in head) +
            '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>')


def render(d, t, warnings):
    p=d['project']; currency=p['currency']; sections=[]
    au = d.get('audit', {})
    review_entries = au.get('evidence_review', [])
    review_status = EVIDENCE_REVIEW_LABELS[evidence_review_status(review_entries)]
    review_scope = '（仅反映已复核条目）' if review_entries else ''
    review_overview = (
        '<p><strong>脚本校验</strong> 通过　<strong>模型证据复核</strong> '
        + esc(review_status + review_scope) + '　<a href="#audit">查看审核明细</a></p>'
    )
    def section(id,title,body): sections.append((id,title,body))
    def recs(group, fields): return [[r.get(k) for k in fields] for r in d.get(group,[])]
    def amount(b): return fmt(b['known'])+('（已知小计；缺 '+','.join(b['missing'])+'）' if b['missing'] else '')
    def metric(title,b): return '<div class="metric"><span>'+esc(title)+'</span><strong>'+esc(currency+' '+amount(b))+'</strong></div>'
    b=t['base']['material']
    ec0=effective_coverage(d)
    incomplete=bool(ec0['gaps'] or any('unresolved domestic price' in w for w in warnings))
    def coverage_label(value):
        return '待定' if value is None else f'{value:.1%}'
    def ratio_card(title, value):
        return '<div class="metric"><span>' + esc(title) + '</span><strong>' + esc(coverage_label(value)) + '</strong></div>'
    p0 = next((stage for stage in d.get('stages', []) if stage.get('stage') == 'P0'), None)
    if p0:
        p0_budget = '待询' if p0.get('base') is None else currency + ' ' + fmt(dec(p0['base']))
        p0_card = '<div class="metric"><span>P0 原理验证预算基准 / 批</span><strong>' + esc(p0_budget) + '</strong></div>'
        p0_gate = '<p><strong>P0 继续投入门槛</strong>　' + esc(p0.get('gate')) + '</p>'
    else:
        p0_card, p0_gate = '', ''
    cs=comparison_summary(d)
    readiness=''
    if cs['retained_options'] or cs['pending_comparisons'] or cs['withdrawn_savings'] or cs['material_preference']:
        parts=['保留候选 '+str(cs['retained_options'])]
        if cs['pending_comparisons']: parts.append('待比较 '+str(cs['pending_comparisons']))
        if cs['eliminated_options']: parts.append('已淘汰 '+str(cs['eliminated_options']))
        if cs['withdrawn_savings']: parts.append('撤回差额 '+str(cs['withdrawn_savings'])+'（仅留痕）')
        if cs['material_preference']: parts.append('选材偏好：'+str(cs['material_preference'])+' 优先')
        readiness='<p class="muted">候选比较就绪度：'+'；'.join(parts)+'。结构校验不判断证据是否真正适用或候选是否漏查；人工复核见审核节。</p>'
    section('overview','执行摘要',
            '<p class="warn">' + ('价格证据尚不完整。合计含工程预算占位，优先核询高金额缺口。' if incomplete else '价格证据已按记录覆盖，实际条件需复核。') + '</p>' +
            review_overview + '<p>' + esc(p.get('summary')) + '</p><div class="metrics">' +
            metric('独立材料BOM基准 / 台', b) +
            ratio_card('有效国内价格证据', ec0['supported_ratio']) +
            ratio_card('完整采购件直接 / 可比价格', ec0['direct_ratio']) +
            p0_card + '</div>' + p0_gate +
            '<p class="muted">' + esc(f"首批 {p['quantity']} 台。{p['cost_basis']}") + '</p>' + readiness)
    section('decision','决策摘要 / 先看这里','<p>'+esc(p.get('decision_summary'))+'</p><p class="warn">独立材料BOM用于掌握市场成本与议价主动权；不是整机ODM/OEM报价，不含其新增毛利及整机装配、包装、开发、模具。</p>'+table(['技术路线','机制','体验','复杂度','成立条件','升级门槛'],recs('routes',['name','mechanism','experience','complexity','conditions','upgrade_trigger']))+table(['路线','低BOM','基准BOM','高BOM'],[[r['name'],*[None if r['values'][s] is None else fmt(r['values'][s]) for s in SCENARIOS]] for r in route_totals(d,t)]))
    section('requirements','02 / 需求与约束',table(['ID','类型','要求','状态','依据'],recs('requirements',['id','kind','text','status','basis'])))
    body='<h3>工作原理与机制</h3><p>'+esc(p.get('mechanism'))+'</p><h3>接口及整机兼容性</h3><p>'+esc(p.get('integration'))+'</p>'+table(['ID','上级','组件','功能','等级','理由','依赖'],recs('components',['id','parent_id','name','function','tier','reason','dependencies']))
    if d.get('engineering_notes'):
        body += '<h3>样件工程参数</h3>' + table(
            ['验证主题','设计假设及方法'],
            recs('engineering_notes',['title','detail']))
    STATUS_LABEL={'retained':'已比较·保留','eliminated':'已淘汰','pending':'待比较','withdrawn':'已撤回'}
    def option_chain_table(r):
        rows=[]
        for o in r.get('options',[]):
            if not any(o.get(k) for k in ('id','task_refs','conditions','boundary','screening','cost_refs','shared_cost_note','selected')):
                continue
            st=o.get('screening') or {}
            state=STATUS_LABEL.get(st.get('status'),st.get('status') or '—')
            if o.get('selected'): state='选定·'+state if st.get('status') else '选定'
            costref='；'.join(str(x) for x in (o.get('cost_refs') or [])) or o.get('shared_cost_note') or '—'
            rows.append([o.get('id') or o.get('name'),state,'；'.join(str(x) for x in (o.get('task_refs') or [])) or '—',o.get('conditions') or '—',o.get('boundary') or '—',costref,st.get('note') or '—'])
        if not rows: return ''
        return '<h4>候选比较明细</h4>'+table(['候选','状态','任务引用','工况与证据适用性','比较边界','成本引用/共用说明','筛选与淘汰说明'],rows)
    for r in d.get('components',[]):
        exclusion='<p>'+esc('ABS排除理由：'+str(r.get('abs_exclusion_reason')))+'</p>' if r.get('abs_exclusion_reason') else ''
        body+='<details><summary>'+esc(r['id']+' · '+r.get('name',''))+'</summary><p>'+esc(r.get('constraints'))+'</p>'+table(['方案','材料','工艺','规格','成本','权衡','证据'],[[o.get(k) for k in ('name','material','process','spec','cost','tradeoff','source_ids')] for o in r.get('options',[])])+option_chain_table(r)+exclusion+'<p>'+esc('推荐：'+str(r.get('recommendation'))+'\n备选：'+str(r.get('fallback'))+'\n状态：'+str(r.get('status'))+'\n证据：'+str(r.get('source_ids',[])))+'</p></details>'
    section('components','03 / 组件拆解与选型',body)
    section('decisions','04 / 关键技术决策',table(['ID','组件','问题','选择','替代','理由','状态','证据'],recs('decisions',['id','component_ids','question','choice','alternatives','reason','status','source_ids'])))
    rows=[]
    for r in d.get('costs',[]):
        rows.append([r['id'],r.get('name'),CATEGORIES[r['category']],r['quantity'],r.get('unit'),*(r.get(s) for s in SCENARIOS),None if r.get('base') is None else fmt(dec(r['base'])*dec(r['quantity'])),r.get('grade'),r.get('basis'),r.get('included_in'),{'alternative':'备选账'}.get(r.get('accounting'),''),r.get('source_ids')])
    body='<p class="warn">情景为预算假设，不是统计置信区间。已包含行不加总；未知值不计作零。</p>'+table(['费用类别',*[NAMES[s] for s in SCENARIOS]],[[label,*[amount(t[s][cat]) for s in SCENARIOS]] for cat,label in CATEGORIES.items()])
    cov=coverage(d); known=sum(x['amount'] for x in cov.values()); n=sum(x['rows'] for x in cov.values())
    body+= '<p class="warn">采购市场：'+esc(p.get('cost_market'))+'。海外零售价格不作为成本依据。下列其他费用单列，不推算整机供应商报价。</p>'+table(['价格证据','行数','行数占比','已知基准金额','已知金额占比'],[[k,v['rows'],f"{v['rows']/n:.1%}" if n else '—',fmt(v['amount']),f"{v['amount']/known:.1%}" if known else '—'] for k,v in cov.items()])+table(['ID','项目','类别','数量','单位','低单价','基准单价','高单价','基准小计','证据级','价格口径','已包含于','账本','来源'],rows)
    ec=effective_coverage(d)
    def pct(v): return '待定' if v is None else f'{v:.1%}'
    body+='<h3>有效价格证据（按输入金额，而非整行提级）</h3>'+table(['已知BOM预算','有效国内依据金额','有效覆盖率','整件直接/可比价格覆盖率','标准件直接/可比价格行数','未知成本行'],[[fmt(ec['known_budget']),fmt(ec['supported_amount']),pct(ec['supported_ratio']),pct(ec['direct_ratio']),str(ec['standard_direct_count'])+'/'+str(ec['standard_count']),ec['unknown_rows']]])+'<p class="warn">80%及40%为试行研究目标；覆盖不足、标准件价格未解决或未知行均须明示缺口。输入证据只支持相应金额，不代表真实成交或供应商利润。</p>'+table(['优先补查成本ID','未获依据金额'],[[x['cost_id'],None if x['unsupported_amount'] is None else fmt(x['unsupported_amount'])] for x in ec['gaps']])
    if d.get('research_rounds'):
        body += '<h3>补查前后对账</h3>' + table(
            ['记录','基准 / 台','有效金额 / 台','覆盖','整件金额 / 台','范围'],
            [[r.get('name'),r.get('known_base'),r.get('supported_amount'),pct(r.get('supported_ratio')),
              r.get('direct_amount'),r.get('notes')] for r in d['research_rounds']])
    if d.get('cost_research_followups'):
        body += '<h3>优先补证</h3>' + table(['顺序','采购项目','任务'],
                     recs('cost_research_followups',['priority','cost_ids','action']))
    active_sav=[s for s in d.get('savings',[]) if (s.get('status') or 'active')!='withdrawn']
    withdrawn_sav=[s for s in d.get('savings',[]) if s.get('status')=='withdrawn']
    if any(s.get('boundary') or s.get('estimate_basis') or s.get('alternative_cost_id') for s in active_sav):
        body+='<h3>降本与议价抓手（差额不自动累加）</h3>'+table(['成本ID','候选','每台差额','体验及风险','验证条件','边界','复算依据','证据','询价/议价问题'],[[s.get('cost_id'),s.get('alternative'),s.get('delta_base'),s.get('tradeoff'),s.get('condition'),s.get('boundary'),('复算自 '+str(s.get('alternative_cost_id'))) if s.get('alternative_cost_id') else s.get('estimate_basis'),s.get('source_ids'),s.get('negotiation')] for s in active_sav])
    else:
        body+='<h3>降本与议价抓手（差额不自动累加）</h3>'+table(['成本ID','候选','每台差额','体验及风险','验证条件','证据','询价/议价问题'],[[s.get(k) for k in ('cost_id','alternative','delta_base','tradeoff','condition','source_ids','negotiation')] for s in active_sav])
    if withdrawn_sav:
        body+='<h3>撤回的差额（仅留痕，不作议价抓手）</h3>'+table(['成本ID','原候选','原差额','撤回理由','证据'],[[s.get('cost_id'),s.get('alternative'),s.get('delta_base'),s.get('withdrawn_reason'),s.get('source_ids')] for s in withdrawn_sav])
    included=[r for r in d.get('costs',[]) if r['category']=='material' and not r.get('included_in') and r.get('base') is not None]
    if included:
        body+='<h3>采购BOM成本构成（已知项）</h3>'
        for r in sorted(included,key=lambda x:dec(x['base'])*dec(x['quantity']),reverse=True):
            val=dec(r['base'])*dec(r['quantity']); pct=float(val/b['known']*100) if b['known'] else 0
            body+='<p>'+esc(r.get('name'))+' · '+esc(fmt(val))+' · '+f'{pct:.1f}%</p><div class="bar"><i style="width:'+f'{pct:.2f}%'+ '"></i></div>'
    section('cost','05 / BOM及成本情景',body)
    detail='<p class="warn">下列均按一个采购组件核算，仅用于独立认识内部成本；不能再计入整机BOM。专业厂利润不等于整机主供应商利润；未知不计作零。</p>'
    summaries={r['cost_id']:r for r in breakdown_summary(d)}
    for m in d.get('breakdowns',[]):
        r=summaries[m['cost_id']]['per_unit']['base']
        detail+='<details><summary>'+esc(m['cost_id']+' · '+m['scope'])+'</summary><p>'+esc(m['method']+'；'+m['reconciliation'])+'</p>'+table(['内部已知小计','内部未知项数','专业厂增量利润','采购构成合计'],[[r['internal_known_subtotal'],r['internal_unknown_count'],r['specialist_margin'],r['procurement_build_up']]])+table(['输入ID','名称','类别','规格','数量/组件','单位','低单价','基准单价','高单价','证据','来源','口径'],[[i.get(k) for k in ('id','name','kind','spec','quantity','unit','low','base','high','grade','source_ids','basis')] for i in m['inputs']])+'</details>'
    detail+='<details><summary>国内价格查找记录</summary>'+table(['采购ID','输入ID','渠道','阶段','平台','检索词','结果','说明','日期','来源'],recs('price_searches',['cost_id','input_id','channel','stage','venue','query','outcome','detail','date','source_ids']))+'</details>'
    detail+='<details><summary>技术机制发散记录</summary>'+table(['物理原理','检索','结果','筛选理由','来源'],recs('mechanism_search',['principle','query','result','screening','source_ids']))+'</details>'
    section('breakdown','成本研究附录 / 非标拆解与查价',detail)
    section('suppliers','06 / 供应商与对接策略','<p>'+esc(p.get('sourcing_strategy'))+'</p>'+table(['ID','企业','类型','地点','地点性质','官网','联系方式','能力','匹配','核验','关联组','报价','证据','下一步'],recs('suppliers',['id','name','type','location','location_type','website','contact','capability','fit','status','group','quote','source_ids','next_action']))+ '<details><summary>本地搜索覆盖</summary>'+table(['区域','检索词','覆盖','缺口'],recs('supplier_search',['area','queries','coverage','gaps']))+'</details>')
    section('rfq','07 / 询价需求书',''.join('<h3>'+esc(r.get('title'))+'</h3><p>'+esc(r.get('body'))+'</p>' for r in d.get('rfqs',[])))
    section('risks','08 / 样品验证与开发路线','<h3>阶段独立投入（不与一次性费用重复加总）</h3>'+table(['阶段','内容','低','基准','高','依据','继续投入门槛'],recs('stages',['stage','scope','low','base','high','basis','gate']))+table(['ID','组件','风险','严重度','实验','通过条件','责任方','状态','来源'],recs('risks',['id','component_ids','risk','severity','test','pass_criteria','owner','status','source_ids']))+table(['步骤','行动','门槛','责任'],recs('roadmap',['step','action','gate','owner'])))
    audit_body = (
        '<h3>脚本校验</h3><p>通过。结果覆盖已配置的数据、引用和算术检查。</p>'
        '<p>' + esc('脚本提示：' + str(warnings)) + '</p>'
        '<h3>模型证据复核</h3><p>状态 ' + esc(review_status + review_scope) + '</p>'
    )
    if review_entries:
        audit_body += table(
            ['关键结论', '证据状态', '来源', '证据支持范围及适用条件', '证据缺口', '下一步与改判条件'],
            [[entry['conclusion'], EVIDENCE_REVIEW_LABELS[entry['status']], entry.get('source_ids', []),
              entry['applicability'], entry.get('gap', ''), entry.get('next_step', '')]
             for entry in review_entries],
        )
    else:
        audit_body += '<p class="warn">尚未记录模型证据复核，关键结论仍待复核。</p>'
    audit_body += (
        '<p>' + esc('审核方式：'+str(au.get('method'))+'\n状态：'+str(au.get('status'))+
                    '\n人工评分：'+str(au.get('score'))+'\n审核发现：'+str(au.get('findings'))+
                    '\n剩余缺口：'+str(au.get('remaining_gaps'))) + '</p>'
        '<p>' + esc('复杂度审核：'+str(au.get('complexity_review'))+
                    '\n成本审核：'+str(au.get('cost_review'))) + '</p>'
        '<details id="sources"><summary>完整来源及价格口径</summary>'
        + sources_table(d.get('sources', [])) + '</details>'
    )
    section('audit','09 / 审核与证据', audit_body)
    nav='<nav>'+''.join('<a href="#'+i+'">'+esc(title)+'</a>' for i,title,_ in sections)+'</nav>'
    content=''.join('<section id="'+i+'"><h2>'+esc(title)+'</h2>'+body+'</section>' for i,title,body in sections)
    template=(ROOT/'assets/report-template.html').read_text(encoding='utf-8')
    for k,v in {'TITLE':esc(p['name']),'VERSION':esc(p.get('version')),'SUBTITLE':esc(str(p.get('date',''))+' · '+str(p.get('market',''))+' · 前期开发报告'),'NAV':nav,'CONTENT':content}.items(): template=template.replace('@@'+k+'@@',v)
    return template


def safe_cell(x):
    if isinstance(x,(list,dict)): x=json.dumps(x,ensure_ascii=False)
    if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@','\t','\r')): return "'"+x
    return x


def write_csv(path, rows, fields):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f); w.writerow(fields)
        for r in rows: w.writerow([safe_cell(r.get(k)) for k in fields])


def write_xlsx(out,d):
    try: from openpyxl import Workbook
    except ImportError: return False
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table,TableStyleInfo
    for filename,group,fields in [('bom.xlsx','costs',COST_FIELDS),('suppliers.xlsx','suppliers',SUPPLIER_FIELDS)]:
        wb=Workbook(); ws=wb.active; ws.title='BOM' if group=='costs' else 'Suppliers'; ws.append(fields+(['low_total','base_total','high_total'] if group=='costs' else []))
        for i,r in enumerate(d.get(group,[]),2):
            ws.append([safe_cell(r.get(k)) for k in fields])
            if group=='costs':
                for j,s in enumerate(SCENARIOS,len(fields)+1):
                    c=get_column_letter(fields.index(s)+1); q=get_column_letter(fields.index('quantity')+1); inc=get_column_letter(fields.index('included_in')+1)
                    ws.cell(i,j,f'=IF({inc}{i}<>"","",IF(OR({c}{i}="",{q}{i}=""),"",{c}{i}*{q}{i}))').number_format='#,##0.00'
        ws.freeze_panes='C2'; ws.auto_filter.ref=ws.dimensions
        for cell in ws[1]: cell.fill=PatternFill('solid',fgColor='254D40'); cell.font=Font(color='FFFFFF',bold=True)
        for col in ws.columns:
            width=min(50,max(12,len(str(col[0].value))+3,*(min(50,len(str(c.value or ''))+2) for c in col[1:])))
            ws.column_dimensions[col[0].column_letter].width=width
        for row in ws.iter_rows(min_row=2):
            for c in row: c.alignment=Alignment(vertical='top',wrap_text=True)
        if group=='costs':
            sm=wb.create_sheet('Summary'); sm.append(['category','scenario','known_subtotal','unknown_rows'])
            last=max(2,ws.max_row); cat=get_column_letter(fields.index('category')+1); inc=get_column_letter(fields.index('included_in')+1)
            for category in CATEGORIES:
                for j,s in enumerate(SCENARIOS,len(fields)+1):
                    c=get_column_letter(j); raw=get_column_letter(fields.index(s)+1)
                    sm.append([category,s,f'=SUMIFS(BOM!{c}2:{c}{last},BOM!{cat}2:{cat}{last},A{sm.max_row+1})',f'=COUNTIFS(BOM!{cat}2:{cat}{last},A{sm.max_row+1},BOM!{inc}2:{inc}{last},"",BOM!{raw}2:{raw}{last},"")'])
            sm.append(['口径','material为独立BOM；其他费用单列；不代表整机供应商报价；未知行另列']); sm.freeze_panes='C2'
            for cell in sm[1]: cell.fill=PatternFill('solid',fgColor='254D40'); cell.font=Font(color='FFFFFF',bold=True)
            for k,w in zip('ABCD',[25,24,24,20]): sm.column_dimensions[k].width=w
        wb.save(out/filename)
    return True

COST_FIELDS=['id','component_id','name','category','quantity','unit','currency','low','base','high','grade','source_ids','basis','included_in','model','procurement_type','classification_reason','spec','assumption','option_id','accounting']
SUPPLIER_FIELDS=['id','name','type','location','location_type','website','contact','capability','fit','status','group','quote','source_ids','next_action']


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('project',type=Path); ap.add_argument('out',type=Path); ap.add_argument('--no-xlsx',action='store_true'); ap.add_argument('--check-only',action='store_true'); args=ap.parse_args()
    d=json.loads(args.project.read_text(encoding='utf-8')); errors,warnings=validate(d)
    if args.check_only:
        print(json.dumps({'errors':errors,'warnings':warnings,'effective_coverage':None if errors else effective_coverage(d),'comparison':comparison_summary(d)},ensure_ascii=False,default=str,indent=2)); return 2 if errors else 0
    if errors: print('\n'.join(errors),file=sys.stderr); return 2
    t=totals(d); out=args.out; out.mkdir(parents=True,exist_ok=True)
    (out/'project.json').write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'report.html').write_text(render(d,t,warnings),encoding='utf-8')
    (out/'cost-summary.json').write_text(json.dumps({'categories':t,'independent_bom':{s:t[s]['material'] for s in SCENARIOS},'coverage':coverage(d),'effective_coverage':effective_coverage(d),'comparison':comparison_summary(d),'routes':route_totals(d,t),'stages':d.get('stages',[]),'note':'Independent procurement BOM only; no inferred ODM/OEM quote'},ensure_ascii=False,default=str,indent=2),encoding='utf-8')
    rows=[dict(i,cost_id=m['cost_id'],method=m['method']) for m in d.get('breakdowns',[]) for i in m['inputs']]
    write_csv(out/'cost-breakdown.csv',rows,['cost_id','method','id','name','kind','spec','quantity','unit','currency','low','base','high','grade','source_ids','basis','assumption','input_calculation'])
    write_csv(out/'price-searches.csv',d.get('price_searches',[]),['cost_id','input_id','channel','stage','venue','query','date','outcome','detail','source_ids'])
    (out/'cost-breakdown-summary.json').write_text(json.dumps(breakdown_summary(d),ensure_ascii=False,default=str,indent=2),encoding='utf-8')
    write_csv(out/'negotiation.csv',d.get('savings',[]),['cost_id','alternative','delta_base','tradeoff','condition','source_ids','negotiation','status','withdrawn_reason','estimate_basis','alternative_cost_id','boundary'])
    write_csv(out/'bom.csv',d.get('costs',[]),COST_FIELDS); write_csv(out/'suppliers.csv',d.get('suppliers',[]),SUPPLIER_FIELDS)
    for name,group,fields in [('decisions.md','decisions',['question','choice','alternatives','reason','status','source_ids']),('validation.md','risks',['risk','severity','test','pass_criteria','owner','status','source_ids'])]:
        (out/name).write_text('# '+group+'\n\n'+'\n\n'.join('## '+r['id']+'\n'+'\n'.join('- '+k+': '+str(r.get(k)) for k in fields) for r in d.get(group,[])),encoding='utf-8')
    (out/'rfq.md').write_text('# 询价需求\n\n'+'\n\n---\n\n'.join('## '+str(r.get('title'))+'\n\n'+str(r.get('body')) for r in d.get('rfqs',[])),encoding='utf-8')
    xlsx=not args.no_xlsx and write_xlsx(out,d)
    review_entries = d.get('audit', {}).get('evidence_review', [])
    (out/'audit.json').write_text(json.dumps({
        'structural_validation': 'passed',
        'model_evidence_review': {'status': evidence_review_status(review_entries), 'entries': review_entries},
        'warnings': warnings,
        'xlsx_generated': xlsx,
        'cost_research_status': 'incomplete' if effective_coverage(d)['gaps'] or any(
            'unresolved domestic price' in w for w in warnings) else 'declared_evidence_complete',
        'effective_coverage': effective_coverage(d),
        'note': 'No external evidence or engineering validation performed by script.',
    }, ensure_ascii=False, default=str, indent=2), encoding='utf-8')
    print('Generated',out,'; XLSX:',xlsx,'; warnings:',len(warnings)); return 0

if __name__=='__main__': sys.exit(main())
