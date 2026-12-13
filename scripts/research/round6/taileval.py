import json, sys
sys.argv = ['x']
exec(open('/exp/fulleval.py').read().split('rows = []')[0])  # helpers, models, transcripts
plan = [tuple(x) for x in json.load(open('/exp/tail-plan.json'))]
shard, n = int(__import__('os').environ['SHARD']), int(__import__('os').environ['SHARDS'])
manifest = {c: {r['file']: r for r in json.loads((C / c / 'manifest.json').read_text())} for c in ('corpus', 'corpus-b', 'corpus-c')}
def room_tail(x, seed, rt, tail):
    x = np.concatenate([np.zeros(int(.5 * RATE)), x, np.zeros(int(tail * RATE))])
    y = np.convolve(x, rir(rt, seed))[:len(x)]
    rms = np.sqrt(np.mean(y[np.abs(y) > 0.02 * np.abs(y).max()] ** 2))
    return y + pink(len(y), seed) * rms / 10 ** (30 / 20)
import os
DRY = os.environ.get('DRY') == '1'
out = open(f'/exp/{"dry" if DRY else "tail"}-{shard}.jsonl', 'w')
for i, (corpus, f) in enumerate(plan):
    if i % n != shard: continue
    r = manifest[corpus][f]; x = pcm_samples((C / corpus / f).read_bytes())
    for rt in (0.4,):
        audio = (C / corpus / f).read_bytes() if DRY else browser_path(room_tail(x, i, rt, 2.5))
        if DRY and r['kind'] == 'positive': continue
        locale = r['locale'] if r['locale'] in ('hi-IN', 'kn-IN') else 'en-IN'
        res = consent.check(audio, locale, W[corpus].get(f, '') if locale == 'en-IN' else '', None)
        if locale != 'en-IN':
            own = next((v['free_decode'] for v in res['verifiers'] if v['language'] == locale), '')
            res = consent.check(audio, locale, own, None)
        out.write(json.dumps({'corpus': corpus, 'file': f, 'split': r['split'], 'locale': r['locale'],
                              'group': 'single' if r['kind'] == 'positive' else 'conflict', 'room': 'dry' if DRY else f'tail2.5_rt{rt}',
                              'decision': res['decision'], 'overlap_score': res.get('overlap_score'),
                              'outside_speech_s': res.get('outside_speech_s'), 'sustained': res.get('outside_sustained_s')}) + '\n'); out.flush()
print('done', shard)
