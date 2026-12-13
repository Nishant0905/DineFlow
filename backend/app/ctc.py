"""Direct CTC scoring for the local IndicConformer models (and any NeMo-style CTC ONNX export).

sherpa-onnx returns only the best transcript. Consent verification needs more than that: it needs to know how
well *each* competing phrase explains the audio, compared with the unconstrained best path. This module runs
the same ONNX file with onnxruntime, computes NeMo-compatible log-mel features in numpy and exposes:

- ``logprobs(pcm)``: per-frame CTC log-probabilities (T x V).
- ``greedy(lp)``: best-path transcript and token ids (matches sherpa-onnx's decode).
- ``forced(lp, ids)``: CTC log-likelihood of one token sequence (sum over all alignments).

No network, no credentials, nothing retained. Optional: absent onnxruntime, ``available()`` is False and
callers fall back to the existing transcript-only path.
"""
import io
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000
N_FFT, WIN, HOP, MELS = 512, 400, 160, 80


@lru_cache(maxsize=1)
def _mel_filters():
    """Slaney-scale, Slaney-normalized mel filterbank (librosa defaults, as NeMo uses)."""
    def hz_to_mel(f):
        f = np.asarray(f, dtype=np.float64)
        mel = f / (200.0 / 3)
        log = f >= 1000.0
        return np.where(log, 15.0 + np.log(np.maximum(f, 1e-10) / 1000.0) / (np.log(6.4) / 27.0), mel)

    def mel_to_hz(m):
        m = np.asarray(m, dtype=np.float64)
        f = m * (200.0 / 3)
        log = m >= 15.0
        return np.where(log, 1000.0 * np.exp((np.log(6.4) / 27.0) * (m - 15.0)), f)

    freqs = np.linspace(0, SAMPLE_RATE / 2, N_FFT // 2 + 1)
    points = mel_to_hz(np.linspace(hz_to_mel(0), hz_to_mel(SAMPLE_RATE / 2), MELS + 2))
    diff = np.diff(points)
    ramps = points[:, None] - freqs[None, :]
    lower = -ramps[:-2] / diff[:-1, None]
    upper = ramps[2:] / diff[1:, None]
    weights = np.maximum(0, np.minimum(lower, upper))
    weights *= (2.0 / (points[2:MELS + 2] - points[:MELS]))[:, None]
    return weights.astype(np.float32)


def features(samples):
    """NeMo AudioToMelSpectrogramPreprocessor (inference settings): preemphasis 0.97, centered 25 ms Hann
    window in a 512-point FFT, 10 ms hop, power mel, log(x + 2^-24), per-feature normalization."""
    x = np.asarray(samples, dtype=np.float32)
    x = np.concatenate([x[:1], x[1:] - 0.97 * x[:-1]])
    pad = N_FFT // 2
    x = np.pad(x, (pad, pad), mode="reflect" if len(x) > pad else "constant")
    frames = 1 + (len(x) - N_FFT) // HOP
    window = np.zeros(N_FFT, dtype=np.float32)
    offset = (N_FFT - WIN) // 2
    window[offset:offset + WIN] = np.hanning(WIN + 1)[:-1]
    index = np.arange(N_FFT)[None, :] + HOP * np.arange(frames)[:, None]
    spectrum = np.abs(np.fft.rfft(x[index] * window, n=N_FFT)) ** 2
    mel = np.log(spectrum @ _mel_filters().T + 2 ** -24)
    valid = 1 + len(samples) // HOP
    mel = mel[:valid]
    mean = mel.mean(axis=0)
    std = mel.std(axis=0, ddof=1 if len(mel) > 1 else 0) + 1e-5
    return ((mel - mean) / std).T.astype(np.float32)  # (80, T)


def pcm_samples(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes)) as pcm:
        data = np.frombuffer(pcm.readframes(pcm.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0


class CtcModel:
    def __init__(self, model_path, tokens_path, threads=2):
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        self.session = onnxruntime.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
        self.tokens = [line.rsplit(" ", 1)[0] for line in Path(tokens_path).read_text(encoding="utf-8").splitlines()]
        self.blank = len(self.tokens) - 1
        # Language-masked exports (one language's slice of a shared multilingual vocabulary) give -inf to
        # every other language's tokens, and the same piece can appear in several slices. Index only the
        # pieces this model can actually emit.
        probe = self.logprobs(np.zeros(SAMPLE_RATE // 2, dtype=np.float32))
        live = np.isfinite(probe).all(axis=0)
        self.lookup = {}
        for index, token in enumerate(self.tokens):
            if live[index] and index != self.blank and token != "<unk>":
                self.lookup.setdefault(token, index)

    def logprobs(self, samples):
        feats = features(samples)[None]
        out = self.session.run(["logprobs"], {"audio_signal": feats,
                                             "length": np.array([feats.shape[2]], dtype=np.int64)})[0][0]
        return out.astype(np.float64)

    def text(self, ids):
        return "".join(self.tokens[i] for i in ids).replace("▁", " ").strip()

    def greedy(self, lp):
        best = lp.argmax(axis=1)
        ids, previous = [], self.blank
        for token in best:
            if token != previous and token != self.blank:
                ids.append(int(token))
            previous = token
        return self.text(ids), ids

    def encode(self, text):
        """Greedy longest-match SentencePiece-style tokenization against this model's vocabulary.
        Returns None if any character cannot be represented (the phrase is outside the model's alphabet)."""
        ids = []
        for word in text.split():
            piece, start = "▁" + word, 0
            while start < len(piece):
                for end in range(len(piece), start, -1):
                    candidate = piece[start:end]
                    if candidate in self.lookup:
                        ids.append(self.lookup[candidate])
                        start = end
                        break
                else:
                    return None
        return ids

    def forced(self, lp, ids):
        """log P(ids | audio) under CTC: forward algorithm over all alignments."""
        if not ids:
            return float(lp[:, self.blank].sum())
        states = [self.blank]
        for token in ids:
            states += [token, self.blank]
        n, frames = len(states), lp.shape[0]
        if frames < len(ids):
            return float("-inf")
        states = np.array(states)
        skip = np.zeros(n, dtype=bool)
        skip[2:] = (states[2:] != self.blank) & (states[2:] != states[:-2])
        alpha = np.full(n, -np.inf)
        alpha[0] = lp[0, states[0]]
        alpha[1] = lp[0, states[1]]
        for t in range(1, frames):
            stay = alpha
            step = np.concatenate([[-np.inf], alpha[:-1]])
            jump = np.concatenate([[-np.inf, -np.inf], alpha[:-2]])
            jump = np.where(skip, jump, -np.inf)
            alpha = np.logaddexp(np.logaddexp(stay, step), jump) + lp[t, states]
        return float(np.logaddexp(alpha[-1], alpha[-2]))

    def lattice(self, text):
        """Every tokenization of ``text`` as a CTC state graph: (token id per state, predecessor lists,
        initial states, final states). Returns None if the text cannot be spelled with this vocabulary.
        Scoring over all segmentations avoids depending on the exact SentencePiece split, which a longest-match
        guess gets wrong often enough to cost tens of nats on a perfectly matching utterance."""
        spelled = "▁" + "▁".join(text.split())
        n = len(spelled)
        longest = max(len(t) for t in self.lookup)
        edges = [(i, j, self.lookup[spelled[i:j]]) for i in range(n)
                 for j in range(i + 1, min(n, i + longest) + 1) if spelled[i:j] in self.lookup]
        reach = {0}
        for i, j, _ in sorted(edges):
            if i in reach:
                reach.add(j)
        if n not in reach:
            return None
        # States 0..n are blanks at character positions; n+1.. are token edges.
        tokens = [self.blank] * (n + 1) + [tok for _, _, tok in edges]
        ending = {}
        for index, (i, j, tok) in enumerate(edges):
            ending.setdefault(j, []).append((n + 1 + index, tok))
        preds = []
        for node in range(n + 1):
            preds.append([node] + [s for s, _ in ending.get(node, [])])
        for index, (i, j, tok) in enumerate(edges):
            state = n + 1 + index
            preds.append([state, i] + [s for s, t in ending.get(i, []) if t != tok])
        initial = [0] + [n + 1 + k for k, (i, _, _) in enumerate(edges) if i == 0]
        final = [n] + [s for s, _ in ending.get(n, [])]
        return tokens, preds, initial, final

    def score_lattices(self, lp, graphs):
        """log P(text | audio), summed over every tokenization and alignment, for several texts at once
        (one disjoint state graph, one forward pass). ``graphs`` are ``lattice()`` results; None scores -inf."""
        tokens, preds, initial, finals, offset = [], [], [], [], 0
        for graph in graphs:
            if graph is None:
                finals.append(None)
                continue
            g_tokens, g_preds, g_initial, g_final = graph
            tokens += g_tokens
            preds += [[offset + p for p in group] for group in g_preds]
            initial += [offset + s for s in g_initial]
            finals.append([offset + s for s in g_final])
            offset += len(g_tokens)
        if not tokens:
            return [float("-inf")] * len(graphs)
        size = len(tokens)
        width = max(len(p) for p in preds)
        table = np.full((size, width), size, dtype=np.int64)  # index `size` is a permanent -inf slot
        for state, group in enumerate(preds):
            table[state, :len(group)] = group
        tokens = np.array(tokens)
        alpha = np.full(size + 1, -np.inf)
        alpha[initial] = lp[0, tokens[initial]]
        for t in range(1, lp.shape[0]):
            gathered = alpha[table]
            with np.errstate(divide="ignore", invalid="ignore"):
                peak = gathered.max(axis=1)
                safe = np.where(np.isfinite(peak), peak, 0.0)
                summed = safe + np.log(np.exp(gathered - safe[:, None]).sum(axis=1))
            alpha[:size] = np.where(np.isfinite(peak), summed, -np.inf) + lp[t, tokens]
        out = []
        for final in finals:
            if final is None:
                out.append(float("-inf"))
            else:
                values = alpha[final]
                top = values.max()
                out.append(float(top + np.log(np.exp(values - top).sum())) if np.isfinite(top) else float("-inf"))
        return out
