"""Run inside the DineFlow image: server consent check (verifier + one-voice check) on dry and room-processed clips.
Writes one JSON row per (clip, condition) with the verifier decision, overlap score and outside speech."""
import json, subprocess, sys, tempfile, wave
from pathlib import Path
import numpy as np
sys.path.insert(0, '/work/backend')
from app.consent_verifier import ConsentModels
from app.ctc import pcm_samples
from app.indic import IndicConformer
C = Path('/corpora'); RATE = 16000
sys.path.insert(0, '/exp')
consent = ConsentModels(IndicConformer('/indic-models', 4), '/consent-models/en', 4, 'all', True)

def whisper(name):
    out = {}
    for line in (C / name).read_text().splitlines():
        r = json.loads(line); seg = (r.get('en-IN') or {}).get('segments') or []
        out[r['file']] = ' '.join((s['text'] or '').strip() for s in seg if (s.get('no_speech_prob') or 0) < .6).strip()
    return out
W = {'corpus': whisper('whisper.jsonl'), 'corpus-b': whisper('whisper-b.jsonl'), 'corpus-c': whisper('whisper-c.jsonl')}

def rir(rt60, seed):
    r = np.random.default_rng(seed); n = int(RATE * rt60 * 1.2); t = np.arange(n) / RATE
    h = r.standard_normal(n) * np.exp(-6.9 * t / rt60); h[:int(0.002 * RATE)] = 0; h[0] = 3.0
    return h / np.sqrt((h ** 2).sum())

def pink(n, seed):
    r = np.random.default_rng(seed); f = np.fft.rfft(r.standard_normal(n)); k = np.arange(len(f)); k[0] = 1
    x = np.fft.irfft(f / np.sqrt(k), n); return x / x.std()

def wav_bytes(x):
    import io
    b = io.BytesIO()
    with wave.open(b, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    return b.getvalue()

def browser_path(x):
    """48 kHz Opus in WebM at 32 kb/s (Chrome MediaRecorder default class), then the server's own ffmpeg normalisation."""
    with tempfile.TemporaryDirectory() as d:
        Path(d, 'a.wav').write_bytes(wav_bytes(x))
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', f'{d}/a.wav', '-ar', '48000', '-c:a', 'libopus', '-b:a', '32k', f'{d}/a.webm'], check=True)
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', f'{d}/a.webm', '-ar', '16000', '-ac', '1', '-c:a', 'pcm_s16le', f'{d}/b.wav'], check=True)
        return Path(d, 'b.wav').read_bytes()

def room(x, seed, rt60, snr=30):
    x = np.concatenate([np.zeros(int(.6 * RATE)), x, np.zeros(int(.8 * RATE))])
    y = np.convolve(x, rir(rt60, seed))[:len(x)]
    rms = np.sqrt(np.mean(y[np.abs(y) > 0.02 * np.abs(y).max()] ** 2))
    return y + pink(len(y), seed) * rms / 10 ** (snr / 20)

rows = []
plan = []
for corpus in ['corpus', 'corpus-b', 'corpus-c']:
    for r in json.loads((C / corpus / 'manifest.json').read_text()):
        single = r['kind'] == 'positive' and r['condition'] == 'clean'
        conflict = corpus == 'corpus-c' and r['kind'] == 'negative'
        lone_negative = corpus in ('corpus', 'corpus-b') and r['kind'] == 'negative' and r['condition'] == 'clean'
        if single or conflict or lone_negative:
            plan.append((corpus, r, 'single' if single else 'conflict' if conflict else 'negative'))
conds = {'dry': None, 'room_rt0.4': 0.4, 'room_rt0.6': 0.6}
for i, (corpus, r, group) in enumerate(plan):
    raw = (C / corpus / r['file']).read_bytes()
    x = pcm_samples(raw)
    for cond, rt in conds.items():
        if rt == 0.6 and group != 'single':
            continue
        audio = raw if rt is None else browser_path(room(x, i, rt))
        locale = r['locale'] if r['locale'] in ('hi-IN', 'kn-IN') else 'en-IN'
        primary = W[corpus].get(r['file'], '') if locale == 'en-IN' else ''
        if locale != 'en-IN':
            primary = None  # regional: primary transcript is the session verifier's own decoding (as in the eval)
        res = consent.check(audio, locale, primary or '', None)
        if locale != 'en-IN':
            own = next((v['free_decode'] for v in res['verifiers'] if v['language'] == locale), '')
            res = consent.check(audio, locale, own, None)
        rows.append({'corpus': corpus, 'file': r['file'], 'split': r['split'], 'locale': r['locale'], 'group': group,
                     'condition': r['condition'], 'role': r.get('role'), 'phrase': r.get('phrase'), 'voice': r.get('voice'),
                     'room': cond, 'decision': res['decision'], 'overlap_score': res.get('overlap_score'),
                     'outside_speech_s': res.get('outside_speech_s')})
    if i % 50 == 0:
        print(i, len(plan), flush=True)
Path('/exp/full.json').write_text(json.dumps(rows))
print('done', len(rows))
