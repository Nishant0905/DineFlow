"""Score single-speaker consent clips under realistic microphone effects with the shipped overlap detector."""
import json, subprocess, sys, tempfile, wave, os
from pathlib import Path
import numpy as np
sys.path.insert(0, '/Users/reesepallath/WisprXscalar/backend')
from app.overlap import OverlapDetector, frame_features, active_frames, RATE
S = Path('/private/tmp/claude-501/s/595870316797/scratchpad')
det = OverlapDetector()
rng = np.random.default_rng(7)

def load(p):
    with wave.open(str(p)) as w:
        assert w.getframerate() == RATE and w.getsampwidth() == 2, (p, w.getframerate())
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float64) / 32768

def clips():
    out = []
    for c in ['corpus', 'corpus-b', 'corpus-c']:
        for r in json.load(open(S / c / 'manifest.json')):
            if r.get('kind') == 'positive' and r.get('condition') == 'clean':
                out.append((c, r, S / c / r['file']))
    return out

def rir(rt60, seed):
    r = np.random.default_rng(seed); n = int(RATE * rt60 * 1.2); t = np.arange(n) / RATE
    h = r.standard_normal(n) * np.exp(-6.9 * t / rt60); h[0] = 1.0 / 0.35  # direct path dominant-ish
    h[:int(0.002*RATE)] = 0; h[0] = 3.0
    return h / np.sqrt((h ** 2).sum())

def pink(n, seed):
    r = np.random.default_rng(seed); f = np.fft.rfft(r.standard_normal(n)); k = np.arange(len(f)); k[0] = 1
    x = np.fft.irfft(f / np.sqrt(k), n); return x / x.std()

def speech_rms(x):
    _, e = frame_features(x); a = active_frames(e)
    fr = np.lib.stride_tricks.sliding_window_view(np.pad(x, (0, 512)), 512)[::160][:len(a)]
    return np.sqrt((fr[a] ** 2).mean())

def opus(x, kbps=32):
    with tempfile.TemporaryDirectory() as d:
        src, enc, dst = f'{d}/a.wav', f'{d}/a.caf', f'{d}/b.wav'
        with wave.open(src, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
        subprocess.run(['afconvert', '-f', 'caff', '-d', 'opus', '-b', str(kbps * 1000), src, enc], check=True)
        subprocess.run(['afconvert', '-f', 'WAVE', '-d', 'LEI16@16000', '-c', '1', enc, dst], check=True)
        return load(dst)

def pad(x, lead=0.6, tail=0.8):
    return np.concatenate([np.zeros(int(lead * RATE)), x, np.zeros(int(tail * RATE))])

def noise_at(x, snr, seed, kind='pink'):
    n = pink(len(x), seed) if kind == 'pink' else np.random.default_rng(seed).standard_normal(len(x))
    return x + n * speech_rms(x) / 10 ** (snr / 20)

TRANSFORMS = {
    'clean': lambda x, s: x,
    'gain_-20dB': lambda x, s: x * 0.1,
    'gain_+12dB_clip': lambda x, s: np.clip(x / np.abs(x).max() * 4, -1, 1),
    'noise_pink_40dB': lambda x, s: noise_at(x, 40, s),
    'noise_pink_30dB': lambda x, s: noise_at(x, 30, s),
    'noise_white_30dB': lambda x, s: noise_at(x, 30, s, 'white'),
    'reverb_rt0.3': lambda x, s: np.convolve(x, rir(0.3, s))[:len(x)],
    'reverb_rt0.6': lambda x, s: np.convolve(x, rir(0.6, s))[:len(x)],
    'opus_32k': lambda x, s: opus(x),
    'room_typical': lambda x, s: opus(noise_at(np.convolve(x, rir(0.4, s))[:len(x)], 30, s)),
}

if __name__ == '__main__':
    rows = []
    for i, (c, r, p) in enumerate(clips()):
        x = pad(load(p))
        for name, f in TRANSFORMS.items():
            rows.append({'corpus': c, 'file': r['file'], 'locale': r['locale'], 'transform': name,
                         'score': det.score(f(x.copy(), i))})
    json.dump(rows, open('mic-scores.json', 'w'))
    by = {}
    for r in rows: by.setdefault(r['transform'], []).append(r['score'])
    print(f"{len(rows)//len(TRANSFORMS)} clean single-speaker clips; threshold 0.25")
    for k, v in by.items():
        v = np.array(v); print(f"{k:18s} median {np.median(v):.3f} p90 {np.percentile(v,90):.3f}  flagged {np.mean(v>=0.25)*100:5.1f}%")
