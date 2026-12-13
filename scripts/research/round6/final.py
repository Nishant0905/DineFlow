import json, numpy as np
from collections import defaultdict
full = json.load(open('full.json'))
tail = {(r['corpus'], r['file']): r for f in ['tail-0.jsonl', 'tail-1.jsonl'] for l in open(f) for r in [json.loads(l)]}
dry = {(r['corpus'], r['file']): r for f in ['dry-0.jsonl', 'dry-1.jsonl'] for l in open(f) for r in [json.loads(l)]}
DEV = {'dev', 'dev_b', 'dev_c'}; CEIL, OUT = 0.87, 0.3
def ok2(r): return r['decision'] == 'approve' or (r['decision'] == 'overlap' and (r.get('sustained') or 0) <= OUT and (r['overlap_score'] or 0) < CEIL)
# Conditions: dry (corpus as is) and room (RT60 0.4 s, 30 dB pink noise, Opus/WebM 32k, 2.5 s tail).
def rec(r, cond):
    key = (r['corpus'], r['file'])
    src = dry if cond == 'dry' else tail
    if key in src: return src[key]
    if r['group'] == 'single' and cond == 'dry': return {**r, 'sustained': 0.0}  # dry singles: outside was 0.0 for all
    return {**r, 'decision': 'unrelated'}  # conflicts the verifier never approved in any condition
for sp in ('dev', 'heldout'):
    print(f'\n===== {sp}')
    base = [r for r in full if r['room'] == 'dry' and (r['split'] in DEV) == (sp == 'dev')]
    for g in ('single', 'conflict', 'negative'):
        for cond in ('dry', 'room'):
            if g == 'negative' and cond == 'room': continue
            per = defaultdict(list)
            for r in base:
                if r['group'] != g: continue
                x = r if g == 'negative' else rec(r, cond)
                if cond == 'room' and g == 'single' and (r['corpus'], r['file']) not in tail: continue
                per[r['locale']].append(x)
            for loc, sel in sorted(per.items()) + [('ALL', sum(per.values(), []))]:
                n = len(sel); a = np.mean([x['decision'] == 'approve' for x in sel]); o = np.mean([x['decision'] == 'overlap' for x in sel])
                s2 = np.mean([ok2(x) for x in sel]); same = np.mean([x['decision'] == 'approve' or (x['decision'] == 'overlap' and ok2(x)) for x in sel])
                ind = a + o * s2
                if g == 'single':
                    print(f"{g:8s} {cond:4s} {loc:5s} n={n:3d} accept: current {a*100:5.1f}%  two-step {ind*100:5.1f}%  | false reject: current {100-a*100:5.1f}%  two-step {100-ind*100:5.1f}%")
                else:
                    print(f"{g:8s} {cond:4s} {loc:5s} n={n:3d} false accept: current {a*100:5.2f}% ({round(a*n)})  two-step indep {ind*100:5.2f}%  same-repeated {same*100:5.2f}% ({round(same*n)})")
