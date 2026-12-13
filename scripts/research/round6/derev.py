import json, sys
import numpy as np
from pathlib import Path
sys.path.insert(0, '/Users/reesepallath/WisprXscalar/backend')
import app.overlap as ov
from mic import load, pad, rir, noise_at, opus, clips, S
det = ov.OverlapDetector()
orig = ov.frame_features

def make_features(rt60, delay_ms=50, floor=0.1):
    def ff(samples):
        x = np.asarray(samples, dtype=np.float64)
        if len(x) < ov.WINDOW: x = np.pad(x, (0, ov.WINDOW - len(x)))
        count = 1 + (len(x) - ov.WINDOW) // ov.HOP
        index = np.arange(ov.WINDOW)[None, :] + ov.HOP * np.arange(count)[:, None]
        power = np.abs(np.fft.rfft(x[index] * np.hanning(ov.WINDOW), ov.N_FFT)) ** 2 + 1e-10
        if rt60:
            d = int(delay_ms / 10); k = np.exp(-2 * (3 * np.log(10) / rt60) * delay_ms / 1000)
            late = np.zeros_like(power); late[d:] = k * power[:-d]
            # smooth late estimate over time (reverb is smooth)
            power = np.maximum(power - late, floor * power)
        low = 10 * np.log10(power[:, ov.LOW_BINS]); mel = 10 * np.log10(power @ ov._mel().T + 1e-10)
        energy = 10 * np.log10(power.sum(1))
        low = np.clip(low - low.max(1, keepdims=True), -60, 0) / 60
        mel = np.clip(mel - mel.max(1, keepdims=True), -60, 0) / 60
        level = np.clip(energy - np.percentile(energy, 95), -60, 0)[:, None] / 60
        frame = np.concatenate([low, mel, level], axis=1)
        off = max(map(abs, ov.CONTEXT)); padded = np.pad(frame, ((off,) * 2, (0, 0)), mode="edge")
        return np.concatenate([padded[off + c: off + c + count] for c in ov.CONTEXT], axis=1), energy
    return ff

ROOMS = {'dry': lambda x, s: x,
         'rt0.3': lambda x, s: np.convolve(x, rir(0.3, s))[:len(x)],
         'rt0.5': lambda x, s: np.convolve(x, rir(0.5, s))[:len(x)],
         'room_typical': lambda x, s: opus(noise_at(np.convolve(x, rir(0.4, s))[:len(x)], 30, s))}

pos = [(p, i) for i, (c, r, p) in enumerate(clips())]
neg = []
for f in ['dev_c', 'heldout_c']:
    for r in json.load(open(S / (f + '.json'))):
        if r['kind'] != 'positive' and r.get('accepted') and r.get('outside_speech_s', 0) in (None,) or (r['kind'] != 'positive' and r.get('accepted') and (r.get('outside_speech_s') or 0) <= 0.3):
            neg.append((S / 'corpus-c' / r['file'], len(neg) + 1000))
print(len(pos), 'pos', len(neg), 'verifier-approved conflicts not caught by outside rule')
audio = {}
for p, s in pos + neg:
    audio[p] = load(p)
for cfg in [None, 0.3, 0.5, 0.8]:
    ov.frame_features = make_features(cfg) if cfg else orig
    for room, f in ROOMS.items():
        ps = np.array([det.score(f(pad(audio[p]), s)) for p, s in pos])
        ns = np.array([det.score(f(pad(audio[p]), s)) for p, s in neg])
        print(f"derev={cfg} room={room:13s} pos flagged@.25 {np.mean(ps>=.25)*100:5.1f}%  pos med {np.median(ps):.2f} | neg caught@.25 {np.mean(ns>=.25)*100:5.1f}% neg med {np.median(ns):.2f}")
