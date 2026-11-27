"""V1.3 candidate-chain structural gates: every retained candidate traceable to
task/conditions, comparable cost, and exclusive accounting of mutually exclusive
options. Checks declared structure only; it cannot judge whether the evidence
truly fits the product or whether a better simple candidate was missed.
"""
from decimal import Decimal, InvalidOperation
import re

SCENARIOS = ('low', 'base', 'high')
SCREENING = {'retained', 'eliminated', 'pending', 'withdrawn'}
ACCOUNTING = {'bom', 'alternative'}
PLASTIC = ('POM', 'PMMA', 'PA-', 'PA6', 'PA66', 'PP', 'PET', 'PVC', 'PE ',
           '尼龙', '聚甲醛', '聚碳酸酯', '亚克力', '塑料', '树脂', 'SAN', 'EVA')
ABS_LIKE = ('ABS', 'PA-757', 'PA757', 'POLYLAC', '757')
PC_ABS_ALLOY = re.compile(
    r'(?<![A-Z0-9])(?:PC\s*[/／-]\s*ABS|ABS\s*[/／-]\s*PC|PC\+ABS|ABS\+PC)(?![A-Z0-9])'
)


def _texts(option):
    return ' '.join(str(option.get(k) or '') for k in ('name', 'material', 'process', 'spec'))


def _plain_abs_mentioned(text):
    t = text.upper()
    return not PC_ABS_ALLOY.search(t) and any(k in t for k in ABS_LIKE)


def _plastic_mentioned(text):
    t = text.upper()
    return bool(PC_ABS_ALLOY.search(t)) or any(k.upper() in t for k in PLASTIC) or 'PC ' in t or t.endswith('PC')


def _amount(row, s='base'):
    try:
        if row.get(s) is None:
            return None
        return Decimal(str(row[s])) * Decimal(str(row['quantity']))
    except (InvalidOperation, KeyError, TypeError):
        return None


def gate(d, errors, warnings):
    p = d.get('project', {})
    schema = p.get('skill_schema')
    if schema == '1.2':
        warnings.append('skill_schema 1.2: V1.3 candidate-chain fields not enforced; '
                        'migrate explicitly per data-contract V1.3 (option cost references, '
                        'screening status, exclusive accounting, savings recompute)')
        return
    if schema != '1.3':
        return
    comps = {}
    for c in d.get('components', []):
        if c.get('id'):
            comps[c['id']] = c
    costs = {}
    for c in d.get('costs', []):
        if c.get('id'):
            costs[c['id']] = c
    material_rows = [r for r in costs.values()
                     if r.get('category') == 'material' and not r.get('included_in')]

    # --- options: screening status, selection and cost traceability ---
    for cid, c in comps.items():
        seen_opt = set()
        selected_count = 0
        option_ids = set()
        for o in c.get('options', []):
            oid = o.get('id')
            label = f"{cid}/{oid or o.get('name')}"
            if oid:
                if oid in seen_opt:
                    errors.append(f'{label}: duplicate option id within component')
                seen_opt.add(oid)
                option_ids.add(oid)
            screen = o.get('screening') or {}
            status = screen.get('status')
            if status is not None and status not in SCREENING:
                errors.append(f'{label}: invalid screening status {status}')
            if o.get('selected'):
                selected_count += 1
                if status not in (None, 'retained'):
                    errors.append(f'{label}: selected option must be screening.status=retained')
            if status in ('retained', 'withdrawn'):
                if not o.get('cost_refs') and not o.get('shared_cost_note'):
                    if status == 'retained' or o.get('selected'):
                        errors.append(f'{label}: retained/selected candidate has no cost_refs '
                                      f'or shared_cost_note; a rationale or "pending inquiry" is not a cost')
                    else:
                        warnings.append(f'{label}: withdrawn candidate without cost account; keep the comparison trail')
            if status == 'retained' and not o.get('task_refs') and not o.get('conditions'):
                errors.append(f'{label}: retained candidate traces to neither task_refs nor conditions')
            if status == 'eliminated' and not (screen.get('note') or '').strip():
                errors.append(f'{label}: eliminated candidate requires a screening.note reason')
            for ref in o.get('cost_refs') or []:
                row = costs.get(ref)
                if row is None:
                    errors.append(f'{label}: cost_refs points to unknown cost row {ref}')
                elif row.get('component_id') != cid:
                    errors.append(f'{label}: cost_refs {ref} belongs to another component')
        if selected_count > 1:
            errors.append(f'{cid}: more than one option marked selected')

    # --- cost rows: option references and exclusive accounting ---
    bom_groups = {}
    for r in material_rows:
        acc = r.get('accounting')
        if acc is not None and acc not in ACCOUNTING:
            errors.append(f"{r['id']}: accounting must be bom or alternative")
        oid = r.get('option_id')
        if oid is not None:
            comp = comps.get(r.get('component_id'))
            if comp is None or oid not in {o.get('id') for o in comp.get('options', [])}:
                errors.append(f"{r['id']}: option_id {oid} does not match its component options")
            if r.get('accounting') != 'alternative':
                bom_groups.setdefault(r.get('component_id'), set()).add(oid)
    for cid, oids in bom_groups.items():
        if len(oids) > 1:
            errors.append(f'{cid}: mutually exclusive candidates {sorted(oids)} both counted '
                          f"in the base BOM; keep alternative accounts with accounting=alternative")
    selected_bom_gap=[]
    for cid, c in comps.items():
        for o in c.get('options', []):
            if not (o.get('selected') and o.get('cost_refs')):
                continue
            bom_rows = [r for r in material_rows if r.get('component_id') == cid]
            if bom_rows and not any(r.get('option_id') == o.get('id') for r in bom_rows):
                selected_bom_gap.append(cid)
    for cid in selected_bom_gap:
        warnings.append(f'{cid}: selected candidate account is not yet reflected in its base BOM rows; '
                        f'obtain the same-figure quotation before replacing the baseline row')

    # --- savings: recomputable deltas, withdrawn records, unknown-as-zero ---
    for s in d.get('savings', []):
        sid = s.get('cost_id')
        status = s.get('status') or 'active'
        if status not in ('active', 'withdrawn'):
            errors.append(f'savings {sid}: invalid status {status}')
        if status == 'withdrawn':
            if not (s.get('withdrawn_reason') or '').strip():
                errors.append(f'savings {sid}: withdrawn savings require withdrawn_reason')
            continue
        delta = s.get('delta_base')
        if delta is None:
            continue
        alt_id = s.get('alternative_cost_id')
        try:
            dv = Decimal(str(delta))
        except (InvalidOperation, TypeError):
            errors.append(f'savings {sid}: invalid delta_base')
            continue
        origin = costs.get(sid)
        if not (s.get('estimate_basis') or '').strip() and not s.get('boundary'):
            warnings.append(f'savings {sid}: active delta without boundary note; record the aligned '
                            f'comparison boundary (function scope, spec, batch, acceptance, tax/logistics)')
        if alt_id:
            alt = costs.get(alt_id)
            if alt is None:
                errors.append(f'savings {sid}: alternative_cost_id {alt_id} is not a known cost row')
                continue
            if origin is None or alt.get('component_id') != origin.get('component_id'):
                errors.append(f'savings {sid}: alternative_cost_id must belong to the same component '
                              f'as an equally scoped alternative, not to another part')
                continue
            a = _amount(origin)
            b = _amount(alt)
            if a is None or b is None:
                errors.append(f'savings {sid}: delta references a cost row with unknown base price; '
                              f'an unknown price must not be counted as zero')
                continue
            expected = b - a
            if abs(expected - dv) > Decimal('0.005'):
                errors.append(f'savings {sid}: delta_base {dv} does not recompute from '
                              f'alternative {alt_id} ({b - a}); only recomputable deltas may be stated as savings')
        elif not (s.get('estimate_basis') or '').strip():
            errors.append(f'savings {sid}: engineering-estimated delta requires estimate_basis '
                          f'(assumptions, boundary and pending conditions); without it the saving is unverified')

    # --- preference: plain ABS evaluated first for plastic parts when enabled ---
    pref = ((p.get('preferences') or {}).get('material') or {})
    if pref.get('active'):
        for cid, c in comps.items():
            opts = c.get('options', [])
            if not opts:
                continue
            texts = [_texts(o) for o in opts]
            if not any(_plastic_mentioned(t) for t in texts):
                continue
            materials = (str(o.get('material') or _texts(o)) for o in opts)
            if any(_plain_abs_mentioned(material) for material in materials):
                continue
            if not (c.get('abs_exclusion_reason') or '').strip():
                warnings.append(f'{cid}: plastic preference active but no plain-ABS candidate listed '
                                f'and no abs_exclusion_reason recorded')


def comparison_summary(d):
    comps = [c for c in d.get('components', []) if c.get('id')]
    retained = eliminated = pending = withdrawn_opts = no_cost = 0
    for c in comps:
        for o in c.get('options', []):
            status = (o.get('screening') or {}).get('status')
            if status == 'retained':
                retained += 1
                if not o.get('cost_refs') and not o.get('shared_cost_note'):
                    no_cost += 1
            elif status == 'eliminated':
                eliminated += 1
            elif status == 'pending':
                pending += 1
            elif status == 'withdrawn':
                withdrawn_opts += 1
    withdrawn_savings = sum(1 for s in d.get('savings', []) if s.get('status') == 'withdrawn')
    pref = ((d.get('project', {}) or {}).get('preferences') or {}).get('material') or {}
    return {
        'retained_options': retained,
        'retained_without_cost_account': no_cost,
        'eliminated_options': eliminated,
        'pending_comparisons': pending,
        'withdrawn_options': withdrawn_opts,
        'withdrawn_savings': withdrawn_savings,
        'material_preference': pref.get('plastic') if pref.get('active') else None,
    }
