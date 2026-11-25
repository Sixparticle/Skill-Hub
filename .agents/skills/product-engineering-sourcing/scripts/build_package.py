#!/usr/bin/env python3
"""Validate project data and generate an offline report + procurement handoff files."""
import argparse, csv, html, json, math, sys
from pathlib import Path
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = {'material':'零部件采购BOM','assembly':'装配及测试','packaging':'包装','overhead':'管理/利润等','one_time':'一次性费用'}
SCENARIOS = ('low','base','high')
NAMES = {'low':'低情景','base':'基准','high':'高情景'}


def dec(x):
    if isinstance(x, bool): raise ValueError('boolean amount')
    d = Decimal(str(x))
    if not d.is_finite() or d < 0: raise ValueError('nonfinite or negative amount')
    return d


def valid_url(u):
    return isinstance(u,str) and urlparse(u).scheme in ('http','https') and bool(urlparse(u).netloc)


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
    return errors,warnings


def totals(d):
    result={s:{c:{'known':Decimal(0),'missing':[]} for c in CATEGORIES} for s in SCENARIOS}
    for s in SCENARIOS:
        for c in CATEGORIES:
            if not any(r.get('category')==c and not r.get('included_in') for r in d.get('costs',[])): result[s][c]['missing'].append('unscoped:'+c)
    for r in d.get('costs',[]):
        if r.get('included_in'): continue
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
    return '<div class="tablewrap"><table><thead><tr>'+''.join('<th>'+esc(x)+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(x)+'</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'


def render(d, t, warnings):
    p=d['project']; currency=p['currency']; sections=[]
    def section(id,title,body): sections.append((id,title,body))
    def recs(group, fields): return [[r.get(k) for k in fields] for r in d.get(group,[])]
    def amount(b): return fmt(b['known'])+('（已知小计；缺 '+','.join(b['missing'])+'）' if b['missing'] else '')
    def metric(title,b): return '<div class="metric"><span>'+esc(title)+'</span><strong>'+esc(currency+' '+amount(b))+'</strong></div>'
    b=t['base']['material']
    section('overview','01 / 执行摘要','<p>'+esc(p.get('summary'))+'</p><div class="metrics">'+metric('基准采购BOM / 台',b)+metric('一次性费用 / 批',t['base']['one_time'])+'</div><p class="muted">'+esc(f"批量 {p['quantity']} 台；累计摊销 {p['cumulative_quantity']} 台；{p['cost_basis']}")+'</p>')
    section('requirements','02 / 需求与约束',table(['ID','类型','要求','状态','依据'],recs('requirements',['id','kind','text','status','basis'])))
    body='<h3>工作原理与机制</h3><p>'+esc(p.get('mechanism'))+'</p><h3>接口及整机兼容性</h3><p>'+esc(p.get('integration'))+'</p>'+table(['ID','上级','组件','功能','等级','理由','依赖'],recs('components',['id','parent_id','name','function','tier','reason','dependencies']))
    for r in d.get('components',[]):
        body+='<details open><summary>'+esc(r['id']+' · '+r.get('name',''))+'</summary><p>'+esc(r.get('constraints'))+'</p>'+table(['方案','材料','工艺','规格','成本','权衡','证据'],[[o.get(k) for k in ('name','material','process','spec','cost','tradeoff','source_ids')] for o in r.get('options',[])])+'<p>'+esc('推荐：'+str(r.get('recommendation'))+'\n备选：'+str(r.get('fallback'))+'\n状态：'+str(r.get('status'))+'\n证据：'+str(r.get('source_ids',[])))+'</p></details>'
    section('components','03 / 组件拆解与选型',body)
    section('decisions','04 / 关键技术决策',table(['ID','组件','问题','选择','替代','理由','状态','证据'],recs('decisions',['id','component_ids','question','choice','alternatives','reason','status','source_ids'])))
    rows=[]
    for r in d.get('costs',[]):
        rows.append([r['id'],r.get('name'),CATEGORIES[r['category']],r['quantity'],r.get('unit'),*(r.get(s) for s in SCENARIOS),None if r.get('base') is None else fmt(dec(r['base'])*dec(r['quantity'])),r.get('grade'),r.get('basis'),r.get('included_in'),r.get('source_ids')])
    body='<p class="warn">情景为预算假设，不是统计置信区间。已包含行不加总；未知值不计作零。</p>'+table(['费用类别',*[NAMES[s] for s in SCENARIOS]],[[label,*[amount(t[s][cat]) for s in SCENARIOS]] for cat,label in CATEGORIES.items()])
    per=[]
    for s in SCENARIOS:
        groups=[t[s][c] for c in CATEGORIES if c!='one_time']; known=sum(x['known'] for x in groups); missing=sum((x['missing'] for x in groups),[]); once=t[s]['one_time']; per.append([NAMES[s],amount({'known':known,'missing':missing}),amount({'known':once['known']/p['cumulative_quantity'],'missing':once['missing']}),amount({'known':known+once['known']/p['cumulative_quantity'],'missing':missing+once['missing']})])
    body+=table(['情景','经常性 / 台','一次性摊销 / 台','合计情景 / 台'],per)+table(['ID','项目','类别','数量','单位','低单价','基准单价','高单价','基准小计','证据级','价格口径','已包含于','来源'],rows)
    included=[r for r in d.get('costs',[]) if r['category']=='material' and not r.get('included_in') and r.get('base') is not None]
    if included:
        body+='<h3>采购BOM成本构成（已知项）</h3>'
        for r in sorted(included,key=lambda x:dec(x['base'])*dec(x['quantity']),reverse=True):
            val=dec(r['base'])*dec(r['quantity']); pct=float(val/b['known']*100) if b['known'] else 0
            body+='<p>'+esc(r.get('name'))+' · '+esc(fmt(val))+' · '+f'{pct:.1f}%</p><div class="bar"><i style="width:'+f'{pct:.2f}%'+ '"></i></div>'
    section('cost','05 / BOM及成本情景',body)
    section('suppliers','06 / 供应商与对接策略','<p>'+esc(p.get('sourcing_strategy'))+'</p>'+table(['ID','企业','类型','地点','地点性质','官网','联系方式','能力','匹配','核验','关联组','报价','证据','下一步'],recs('suppliers',['id','name','type','location','location_type','website','contact','capability','fit','status','group','quote','source_ids','next_action'])))
    section('rfq','07 / 询价需求书',''.join('<h3>'+esc(r.get('title'))+'</h3><p>'+esc(r.get('body'))+'</p>' for r in d.get('rfqs',[])))
    section('risks','08 / 样品验证与开发路线',table(['ID','组件','风险','严重度','实验','通过条件','责任方','状态','来源'],recs('risks',['id','component_ids','risk','severity','test','pass_criteria','owner','status','source_ids']))+table(['步骤','行动','门槛','责任'],recs('roadmap',['step','action','gate','owner'])))
    au=d.get('audit',{}); section('audit','09 / 审核与证据','<p>'+esc('审核方式：'+str(au.get('method'))+'\n状态：'+str(au.get('status'))+'\n人工评分：'+str(au.get('score'))+'\n审核发现：'+str(au.get('findings'))+'\n剩余缺口：'+str(au.get('remaining_gaps'))+'\n脚本提示：'+str(warnings))+'</p>'+table(['ID','标题','URL','日期','等级','支撑内容','局限'],recs('sources',['id','title','url','date','grade','supports','limits'])))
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
            sm.append(['口径','已知小计；未知行另列，不代表完整成本']); sm.freeze_panes='C2'
            for cell in sm[1]: cell.fill=PatternFill('solid',fgColor='254D40'); cell.font=Font(color='FFFFFF',bold=True)
            for k,w in zip('ABCD',[25,24,24,20]): sm.column_dimensions[k].width=w
        wb.save(out/filename)
    return True

COST_FIELDS=['id','component_id','name','category','quantity','unit','currency','low','base','high','grade','source_ids','basis','included_in']
SUPPLIER_FIELDS=['id','name','type','location','location_type','website','contact','capability','fit','status','group','quote','source_ids','next_action']


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('project',type=Path); ap.add_argument('out',type=Path); ap.add_argument('--no-xlsx',action='store_true'); args=ap.parse_args()
    d=json.loads(args.project.read_text(encoding='utf-8')); errors,warnings=validate(d)
    if errors: print('\n'.join(errors),file=sys.stderr); return 2
    t=totals(d); out=args.out; out.mkdir(parents=True,exist_ok=True)
    (out/'project.json').write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'report.html').write_text(render(d,t,warnings),encoding='utf-8')
    (out/'cost-summary.json').write_text(json.dumps(t,ensure_ascii=False,default=str,indent=2),encoding='utf-8')
    write_csv(out/'bom.csv',d.get('costs',[]),COST_FIELDS); write_csv(out/'suppliers.csv',d.get('suppliers',[]),SUPPLIER_FIELDS)
    for name,group,fields in [('decisions.md','decisions',['question','choice','alternatives','reason','status','source_ids']),('validation.md','risks',['risk','severity','test','pass_criteria','owner','status','source_ids'])]:
        (out/name).write_text('# '+group+'\n\n'+'\n\n'.join('## '+r['id']+'\n'+'\n'.join('- '+k+': '+str(r.get(k)) for k in fields) for r in d.get(group,[])),encoding='utf-8')
    (out/'rfq.md').write_text('# 询价需求\n\n'+'\n\n---\n\n'.join('## '+str(r.get('title'))+'\n\n'+str(r.get('body')) for r in d.get('rfqs',[])),encoding='utf-8')
    xlsx=not args.no_xlsx and write_xlsx(out,d)
    (out/'audit.json').write_text(json.dumps({'structural_validation':'passed','warnings':warnings,'xlsx_generated':xlsx,'note':'No external evidence or engineering validation performed by script.'},ensure_ascii=False,indent=2),encoding='utf-8')
    print('Generated',out,'; XLSX:',xlsx,'; warnings:',len(warnings)); return 0

if __name__=='__main__': sys.exit(main())
