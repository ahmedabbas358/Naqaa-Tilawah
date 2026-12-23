"""
Self-Training Machine Learning Engine for Prayer Audio Segmentation.

Pure-Python 2-layer MLP ensemble (Adam + L2 + feature standardization) with:
  1. Transition Classifier: distinguishes Takbeer / Tasmi' / Tasleem / noise
     from genuine Quranic recitation (including Huruf Muqatta'at like الم/يس).
  2. Rakah Boundary Classifier: detects genuine inter-rakah boundaries.
  3. Fatiha Split Scorer: identifies the true post-Amin pause per Rakah.

Learns continuously from three sources:
  - Curated multi-style bootstrap dataset (Hadr, Tadwir, Tartil, noisy AC, etc.)
  - Teacher-student distillation whenever Groq Whisper AI verifies boundaries
  - User feedback & Admin corrections, gated by stratified validation metrics
"""

import json
import logging
import math
import os
import random
import threading
import time
from typing import Optional

from config import ML_WEIGHTS_PATH
from database import db

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 2

TASK_DIMS = {
    "transition": 11,
    "rakah_boundary": 6,
    "fatiha_split": 9,
}


def _sigmoid(x: float) -> float:
    if x >= 35.0:
        return 1.0
    if x <= -35.0:
        return 0.0
    return 1.0 / (1.0 + math.exp(-x))


# ═══════════════════════════════════════════════════════════════
#   FEATURE EXTRACTORS (Used identically at train & inference)
# ═══════════════════════════════════════════════════════════════

def extract_island_features(idx: int, islands: list, frame_db: list, hop_ms: int,
                            total_ms: int, speech_p85: float, exit_thresh: float) -> list:
    """Extract 11 normalized acoustic & contextual features for an island."""
    s_ms, e_ms = islands[idx]
    dur_ms = max(1, e_ms - s_ms)
    gap_before = max(0, s_ms - (islands[idx - 1][1] if idx > 0 else 0))
    gap_after = max(0, (islands[idx + 1][0] if idx + 1 < len(islands) else total_ms) - e_ms)

    i0 = max(0, s_ms // hop_ms)
    i1 = min(len(frame_db), max(i0 + 1, int(math.ceil(e_ms / hop_ms))))
    raw_frames = frame_db[i0:i1] if frame_db else [-15.0]
    # Exclude padded silence edge frames so safety padding does not distort island energy/std
    isl_frames = [x for x in raw_frames if x >= exit_thresh - 2.0] or raw_frames
    mean_db = sum(isl_frames) / len(isl_frames)
    max_db = max(isl_frames)
    var_db = sum((x - mean_db) ** 2 for x in isl_frames) / len(isl_frames)
    std_db = math.sqrt(var_db)

    # Local +-15s neighborhood silence ratio
    n0 = max(0, (s_ms - 15000) // hop_ms)
    n1 = min(len(frame_db), max(n0 + 1, (e_ms + 15000) // hop_ms))
    nb_frames = frame_db[n0:n1] if frame_db else [-15.0]
    silent_cnt = sum(1 for x in nb_frames if x < exit_thresh)
    local_sil_ratio = silent_cnt / len(nb_frames)

    # Short neighbor islands (<= 5.5s) within +-20s
    short_neighbors = 0
    for j, (js, je) in enumerate(islands):
        if j == idx:
            continue
        if abs(((js + je) / 2.0) - ((s_ms + e_ms) / 2.0)) <= 20000 and (je - js) <= 5500:
            short_neighbors += 1

    rel_mean = max(-2.5, min(1.5, (mean_db - speech_p85) / 10.0))
    rel_max = max(-2.0, min(1.5, (max_db - speech_p85) / 10.0))
    norm_std = max(0.0, min(1.5, std_db / 10.0))

    return [
        math.log1p(dur_ms / 1000.0),
        math.log1p(gap_before / 1000.0),
        math.log1p(gap_after / 1000.0),
        rel_mean,
        rel_max,
        norm_std,
        local_sil_ratio,
        min(short_neighbors, 6) / 6.0,
        1.0 if idx == 0 else 0.0,
        1.0 if idx == len(islands) - 1 else 0.0,
        1.0 if (dur_ms <= 2400 and gap_after >= 2800) else 0.0,
    ]


def extract_boundary_features(span_ms: int, pruned_between: int, max_gap_ms: int,
                              total_silence_ms: int, prev_block_dur_ms: int) -> list:
    """Extract 6 structural features for a candidate inter-Rakah boundary."""
    return [
        math.log1p(max(0, span_ms) / 1000.0),
        min(pruned_between, 6) / 6.0,
        math.log1p(max(0, max_gap_ms) / 1000.0),
        math.log1p(max(0, total_silence_ms) / 1000.0),
        math.log1p(max(0, prev_block_dur_ms) / 1000.0),
        1.0 if (pruned_between > 0 and span_ms >= 4500) else 0.0,
    ]


def extract_fatiha_gap_features(t_rel_ms: float, gap_dur_ms: float, prev_mean_gap_ms: float,
                                prev_isl_dur_ms: float, prev_gap_ms: float, next_gap_ms: float,
                                prev_isl_db: float, speech_p85: float,
                                is_first_major_gap: bool) -> list:
    """Extract 9 features for a candidate Fatiha-end pause."""
    ratio = gap_dur_ms / max(150.0, prev_mean_gap_ms)
    return [
        t_rel_ms / 30000.0,
        abs(t_rel_ms - 28000.0) / 20000.0,
        math.log1p(max(0.0, gap_dur_ms) / 1000.0),
        min(ratio, 6.0) / 6.0,
        math.log1p(max(0.0, prev_isl_dur_ms) / 1000.0),
        math.log1p(max(0.0, prev_gap_ms) / 1000.0),
        math.log1p(max(0.0, next_gap_ms) / 1000.0),
        (prev_isl_db - speech_p85) / 10.0,
        1.0 if is_first_major_gap else 0.0,
    ]


# ═══════════════════════════════════════════════════════════════
#   COMPACT PURE-PYTHON MLP CLASSIFIER (Adam + L2 + Standardizer)
# ═══════════════════════════════════════════════════════════════

class CompactMLP:
    """Lightweight 2-layer neural classifier (input -> hidden tanh -> sigmoid)."""

    def __init__(self, input_dim: int, hidden_dim: int = 10, seed: int = 42):
        self.input_dim = input_dim
        self.hidden_dim = hidden_dim
        self.mean = [0.0] * input_dim
        self.std = [1.0] * input_dim
        rng = random.Random(seed)
        scale1 = math.sqrt(2.0 / max(1, input_dim + hidden_dim))
        scale2 = math.sqrt(2.0 / max(1, hidden_dim + 1))
        self.w1 = [[rng.gauss(0.0, scale1) for _ in range(input_dim)] for _ in range(hidden_dim)]
        self.b1 = [0.0] * hidden_dim
        self.w2 = [rng.gauss(0.0, scale2) for _ in range(hidden_dim)]
        self.b2 = 0.0

    def _standardize(self, x: list) -> list:
        return [(x[i] - self.mean[i]) / (self.std[i] if self.std[i] > 1e-6 else 1.0) for i in range(self.input_dim)]

    def predict_proba(self, x: list) -> float:
        xn = self._standardize(x)
        h = []
        for j in range(self.hidden_dim):
            z = self.b1[j] + sum(self.w1[j][i] * xn[i] for i in range(self.input_dim))
            h.append(math.tanh(max(-20.0, min(20.0, z))))
        out_z = self.b2 + sum(self.w2[j] * h[j] for j in range(self.hidden_dim))
        return _sigmoid(out_z)

    def fit(self, X: list, y: list, weights: list = None, epochs: int = 120,
            lr: float = 0.03, l2: float = 1e-3, seed: int = 42):
        if not X:
            return
        n = len(X)
        d = self.input_dim
        if weights is None:
            weights = [1.0] * n

        # Compute standardization stats
        self.mean = [sum(row[i] for row in X) / n for i in range(d)]
        self.std = []
        for i in range(d):
            var = sum((row[i] - self.mean[i]) ** 2 for row in X) / n
            self.std.append(math.sqrt(var) if var > 1e-8 else 1.0)

        Xs = [self._standardize(row) for row in X]

        # Re-init weights cleanly before full train
        rng = random.Random(seed)
        scale1 = math.sqrt(2.0 / max(1, d + self.hidden_dim))
        scale2 = math.sqrt(2.0 / max(1, self.hidden_dim + 1))
        self.w1 = [[rng.gauss(0.0, scale1) for _ in range(d)] for _ in range(self.hidden_dim)]
        self.b1 = [0.0] * self.hidden_dim
        self.w2 = [rng.gauss(0.0, scale2) for _ in range(self.hidden_dim)]
        self.b2 = 0.0

        # Adam state
        m_w1 = [[0.0] * d for _ in range(self.hidden_dim)]
        v_w1 = [[0.0] * d for _ in range(self.hidden_dim)]
        m_b1 = [0.0] * self.hidden_dim
        v_b1 = [0.0] * self.hidden_dim
        m_w2 = [0.0] * self.hidden_dim
        v_w2 = [0.0] * self.hidden_dim
        m_b2 = 0.0
        v_b2 = 0.0

        beta1, beta2, eps = 0.9, 0.999, 1e-8
        total_w = max(1e-6, sum(weights))

        for ep in range(1, epochs + 1):
            gw1 = [[0.0] * d for _ in range(self.hidden_dim)]
            gb1 = [0.0] * self.hidden_dim
            gw2 = [0.0] * self.hidden_dim
            gb2 = 0.0

            for idx in range(n):
                xn = Xs[idx]
                yi = y[idx]
                wi = weights[idx] / total_w

                h = [0.0] * self.hidden_dim
                for j in range(self.hidden_dim):
                    z = self.b1[j] + sum(self.w1[j][i] * xn[i] for i in range(d))
                    h[j] = math.tanh(max(-20.0, min(20.0, z)))
                p = _sigmoid(self.b2 + sum(self.w2[j] * h[j] for j in range(self.hidden_dim)))

                dz2 = (p - yi) * wi
                gb2 += dz2
                for j in range(self.hidden_dim):
                    gw2[j] += dz2 * h[j]
                    dh = dz2 * self.w2[j]
                    dz1 = dh * (1.0 - h[j] * h[j])
                    gb1[j] += dz1
                    for i in range(d):
                        gw1[j][i] += dz1 * xn[i]

            bc1 = 1.0 - beta1 ** ep
            bc2 = 1.0 - beta2 ** ep

            # Update b2 & w2
            m_b2 = beta1 * m_b2 + (1.0 - beta1) * gb2
            v_b2 = beta2 * v_b2 + (1.0 - beta2) * (gb2 * gb2)
            self.b2 -= lr * (m_b2 / bc1) / (math.sqrt(v_b2 / bc2) + eps)

            for j in range(self.hidden_dim):
                g2 = gw2[j] + l2 * self.w2[j]
                m_w2[j] = beta1 * m_w2[j] + (1.0 - beta1) * g2
                v_w2[j] = beta2 * v_w2[j] + (1.0 - beta2) * (g2 * g2)
                self.w2[j] -= lr * (m_w2[j] / bc1) / (math.sqrt(v_w2[j] / bc2) + eps)

                g1b = gb1[j]
                m_b1[j] = beta1 * m_b1[j] + (1.0 - beta1) * g1b
                v_b1[j] = beta2 * v_b1[j] + (1.0 - beta2) * (g1b * g1b)
                self.b1[j] -= lr * (m_b1[j] / bc1) / (math.sqrt(v_b1[j] / bc2) + eps)

                for i in range(d):
                    g1 = gw1[j][i] + l2 * self.w1[j][i]
                    m_w1[j][i] = beta1 * m_w1[j][i] + (1.0 - beta1) * g1
                    v_w1[j][i] = beta2 * v_w1[j][i] + (1.0 - beta2) * (g1 * g1)
                    self.w1[j][i] -= lr * (m_w1[j][i] / bc1) / (math.sqrt(v_w1[j][i] / bc2) + eps)

    def evaluate(self, X: list, y: list) -> dict:
        if not X:
            return {"accuracy": 0.0, "precision": 0.0, "recall": 0.0, "f1": 0.0, "n": 0}
        tp = fp = tn = fn = 0
        for row, yi in zip(X, y):
            pred = 1 if self.predict_proba(row) >= 0.5 else 0
            if pred == 1 and yi == 1:
                tp += 1
            elif pred == 1 and yi == 0:
                fp += 1
            elif pred == 0 and yi == 0:
                tn += 1
            else:
                fn += 1
        acc = (tp + tn) / len(X)
        prec = tp / (tp + fp) if (tp + fp) else 1.0
        rec = tp / (tp + fn) if (tp + fn) else 1.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        return {
            "accuracy": round(acc, 4),
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "n": len(X),
        }

    def to_dict(self) -> dict:
        return {
            "input_dim": self.input_dim,
            "hidden_dim": self.hidden_dim,
            "mean": self.mean,
            "std": self.std,
            "w1": self.w1,
            "b1": self.b1,
            "w2": self.w2,
            "b2": self.b2,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "CompactMLP":
        m = cls(d["input_dim"], d["hidden_dim"])
        m.mean = list(d["mean"])
        m.std = list(d["std"])
        m.w1 = [list(r) for r in d["w1"]]
        m.b1 = list(d["b1"])
        m.w2 = list(d["w2"])
        m.b2 = float(d["b2"])
        return m


# ═══════════════════════════════════════════════════════════════
#   BOOTSTRAP EXPERIENCE DATASET (Diverse Prayer Profiles)
# ═══════════════════════════════════════════════════════════════

def generate_bootstrap_dataset() -> dict:
    """
    Generate realistic, physically grounded acoustic training samples
    across diverse prayer scenarios (clean, noisy AC, Hadr, Tartil,
    Huruf Muqatta'at, short Surahs, Ruku/Sujud Takbeers & Tasmi').
    """
    rng = random.Random(2026)
    data = {"transition": [], "rakah_boundary": [], "fatiha_split": []}

    def _jitter(val: float, spread: float) -> float:
        return val + rng.uniform(-spread, spread)

    # --- 1. Transition vs Recitation ---
    for _ in range(35):
        # Middle Ruku/Sujud Takbeer (0.6-1.8s, 2.5-9s gaps, high local silence, 3-5 short neighbors)
        dur = _jitter(1100, 450)
        gb = _jitter(5000, 2500)
        ga = _jitter(4500, 2200)
        data["transition"].append((1, [
            math.log1p(dur / 1000.0), math.log1p(gb / 1000.0), math.log1p(ga / 1000.0),
            _jitter(0.0, 0.35), _jitter(0.1, 0.25), _jitter(0.15, 0.15),
            _jitter(0.75, 0.15), _jitter(0.65, 0.2), 0.0, 0.0, 1.0 if (dur <= 2400 and ga >= 2800) else 0.0,
        ]))

        # Tasmi' ("سمع الله لمن حمده / ربنا ولك الحمد": 2.0-4.5s inside Ruku/I'tidal)
        dur = _jitter(3000, 900)
        gb = _jitter(5500, 2000)
        ga = _jitter(2500, 1000)
        data["transition"].append((1, [
            math.log1p(dur / 1000.0), math.log1p(gb / 1000.0), math.log1p(ga / 1000.0),
            _jitter(-0.1, 0.35), _jitter(0.05, 0.25), _jitter(0.18, 0.18),
            _jitter(0.72, 0.15), _jitter(0.6, 0.2), 0.0, 0.0, 1.0 if (dur <= 2400 and ga >= 2800) else 0.0,
        ]))

        # Pre-Ruku trailing Takbeer (0.8-1.6s, 0.3-0.9s pre-gap, 4-8s Ruku post-gap)
        dur = _jitter(1100, 350)
        gb = _jitter(500, 220)
        ga = _jitter(5500, 2000)
        data["transition"].append((1, [
            math.log1p(dur / 1000.0), math.log1p(gb / 1000.0), math.log1p(ga / 1000.0),
            _jitter(-0.1, 0.45), _jitter(0.1, 0.25), _jitter(0.20, 0.20),
            _jitter(0.55, 0.15), _jitter(0.45, 0.20), 0.0, 0.0, 1.0,
        ]))

        # Opening Takbeer at file start or Tasleem at file end
        dur = _jitter(1200, 400)
        is_first = rng.choice([0.0, 1.0])
        data["transition"].append((1, [
            math.log1p(dur / 1000.0),
            math.log1p((0 if is_first else _jitter(7000, 4000)) / 1000.0),
            math.log1p((_jitter(900, 400) if is_first else 0) / 1000.0),
            _jitter(-0.1, 0.45), _jitter(0.1, 0.25), _jitter(0.20, 0.20),
            _jitter(0.65, 0.18), _jitter(0.35, 0.20), is_first, 1.0 - is_first, 0.0,
        ]))

        # Edited-compilation inter-Rakah Takbeer (bowing/rising off-axis voice, 1.5-3.5s,
        # noticeably quieter than main recitation, surrounded by tight video edits)
        dur = rng.uniform(1600, 3500)
        gb = rng.uniform(350, 1400)
        ga = rng.uniform(600, 3200)
        data["transition"].append((1, [
            math.log1p(dur / 1000.0), math.log1p(gb / 1000.0), math.log1p(ga / 1000.0),
            _jitter(-0.90, 0.28), _jitter(-0.35, 0.28), _jitter(0.30, 0.12),
            _jitter(0.08, 0.05), _jitter(0.12, 0.10), 0.0, 0.0, 1.0 if (dur <= 2400 and ga >= 2800) else 0.0,
        ]))

        # NEGATIVE (label=0): Normal continuous Quranic verse island (4-40s, short pauses, low local silence)
        dur = rng.uniform(4500, 35000)
        gb = _jitter(550, 300)
        ga = _jitter(600, 350)
        data["transition"].append((0, [
            math.log1p(dur / 1000.0), math.log1p(max(260, gb) / 1000.0), math.log1p(max(260, ga) / 1000.0),
            _jitter(-0.15, 0.30), _jitter(0.05, 0.20), _jitter(0.22, 0.22),
            _jitter(0.18, 0.12), _jitter(0.12, 0.12), 0.0, 0.0, 0.0,
        ]))

        # NEGATIVE (label=0): Huruf Muqatta'at (الم / يس / طه) or short opening ayah
        dur = _jitter(1500, 500)
        gb = _jitter(1300, 450)
        ga = _jitter(1400, 450)
        data["transition"].append((0, [
            math.log1p(dur / 1000.0), math.log1p(gb / 1000.0), math.log1p(ga / 1000.0),
            _jitter(-0.15, 0.35), _jitter(0.05, 0.20), _jitter(0.22, 0.22),
            _jitter(0.22, 0.10), _jitter(0.15, 0.12), 0.0, 0.0, 0.0,
        ]))

        # NEGATIVE (label=0): Choral Amin
        dur = _jitter(1350, 450)
        gb = _jitter(400, 150)
        ga = _jitter(1400, 550)
        data["transition"].append((0, [
            math.log1p(dur / 1000.0), math.log1p(gb / 1000.0), math.log1p(ga / 1000.0),
            _jitter(0.0, 0.35), _jitter(0.15, 0.20), _jitter(0.20, 0.20),
            _jitter(0.18, 0.10), _jitter(0.12, 0.10), 0.0, 0.0, 0.0,
        ]))

    # --- 2. Rakah Boundary vs Intra-Surah Pause ---
    for _ in range(30):
        # True Rakah boundary (Ruku + Sujud1 + Sujud2 = 12-40s span, 2-5 pruned bursts, >=3s max gap)
        span = _jitter(24000, 10000)
        pruned = rng.randint(2, 5)
        max_g = _jitter(6000, 2500)
        tot_sil = max(max_g, span * 0.78)
        prev_dur = rng.uniform(25000, 180000)
        data["rakah_boundary"].append((1, [
            math.log1p(span / 1000.0), min(pruned, 6) / 6.0,
            math.log1p(max_g / 1000.0), math.log1p(tot_sil / 1000.0),
            math.log1p(prev_dur / 1000.0), 1.0,
        ]))

        # True Rakah boundary without audible Takbeers (long Tashahhud/break >= 7s)
        span = _jitter(14000, 6000)
        data["rakah_boundary"].append((1, [
            math.log1p(span / 1000.0), 0.0,
            math.log1p(span / 1000.0), math.log1p(span / 1000.0),
            math.log1p(rng.uniform(20000, 120000) / 1000.0), 0.0,
        ]))

        # Edited-compilation inter-Rakah bridge (1 pruned Takbeer, 3.0-8.0s span, long prev block)
        span = rng.uniform(3200, 8200)
        max_g = rng.uniform(1400, 3800)
        tot_sil = min(span, max_g + rng.uniform(700, 2200))
        data["rakah_boundary"].append((1, [
            math.log1p(span / 1000.0), 1.0 / 6.0,
            math.log1p(max_g / 1000.0), math.log1p(tot_sil / 1000.0),
            math.log1p(rng.uniform(60000, 180000) / 1000.0),
            1.0 if span >= 4500 else 0.0,
        ]))

        # NEGATIVE: Intra-Surah / post-Amin pause (0.6-3.2s, 0 pruned bursts)
        span = rng.uniform(500, 3200)
        data["rakah_boundary"].append((0, [
            math.log1p(span / 1000.0), 0.0,
            math.log1p(span / 1000.0), math.log1p(span / 1000.0),
            math.log1p(rng.uniform(15000, 90000) / 1000.0), 0.0,
        ]))

    # --- 3. Fatiha End Post-Amin Split ---
    for _ in range(40):
        # POSITIVE: Real post-Amin gap (16-48s, 0.7-3.0s gap, 2-5x intra-Fatiha pauses, Amin-shaped prev island)
        t_rel = rng.uniform(16000, 48000)
        gap_d = rng.uniform(750, 2800)
        prev_mean = rng.uniform(280, 550)
        prev_isl = rng.uniform(700, 2200)
        prev_g = rng.uniform(220, 650)
        next_g = rng.uniform(350, 1800)
        data["fatiha_split"].append((1, [
            t_rel / 30000.0, abs(t_rel - 28000.0) / 20000.0,
            math.log1p(gap_d / 1000.0), min(gap_d / prev_mean, 6.0) / 6.0,
            math.log1p(prev_isl / 1000.0), math.log1p(prev_g / 1000.0),
            math.log1p(next_g / 1000.0), _jitter(0.0, 0.2), 1.0,
        ]))

        # POSITIVE: Fast Hadr Fatiha (10-16s, 0.55-1.5s gap)
        t_rel = rng.uniform(10000, 16000)
        gap_d = rng.uniform(550, 1500)
        prev_mean = rng.uniform(220, 400)
        data["fatiha_split"].append((1, [
            t_rel / 30000.0, abs(t_rel - 28000.0) / 20000.0,
            math.log1p(gap_d / 1000.0), min(gap_d / prev_mean, 6.0) / 6.0,
            math.log1p(rng.uniform(700, 1600) / 1000.0), math.log1p(rng.uniform(200, 500) / 1000.0),
            math.log1p(rng.uniform(300, 900) / 1000.0), _jitter(0.0, 0.2), 1.0,
        ]))

        # NEGATIVE: Mid-Fatiha verse pause (8-22s, small 0.3-0.65s gap, ratio ~1.0-1.5x, long verse island)
        t_rel = rng.uniform(7000, 24000)
        gap_d = rng.uniform(280, 650)
        prev_mean = gap_d * rng.uniform(0.75, 1.15)
        data["fatiha_split"].append((0, [
            t_rel / 30000.0, abs(t_rel - 28000.0) / 20000.0,
            math.log1p(gap_d / 1000.0), min(gap_d / prev_mean, 6.0) / 6.0,
            math.log1p(rng.uniform(2800, 6500) / 1000.0), math.log1p(rng.uniform(250, 550) / 1000.0),
            math.log1p(rng.uniform(250, 600) / 1000.0), _jitter(-0.2, 0.2), 0.0,
        ]))

        # NEGATIVE: Later pause AFTER Huruf Muqatta'at (not the first major gap! prev_gap >= 0.8s!)
        t_rel = rng.uniform(24000, 52000)
        gap_d = rng.uniform(900, 2500)
        prev_mean = rng.uniform(500, 1100)
        data["fatiha_split"].append((0, [
            t_rel / 30000.0, abs(t_rel - 28000.0) / 20000.0,
            math.log1p(gap_d / 1000.0), min(gap_d / prev_mean, 6.0) / 6.0,
            math.log1p(rng.uniform(900, 2000) / 1000.0), math.log1p(rng.uniform(900, 2200) / 1000.0),
            math.log1p(rng.uniform(350, 900) / 1000.0), _jitter(-0.15, 0.2), 0.0,
        ]))

    return data


# ═══════════════════════════════════════════════════════════════
#   ML ENGINE SINGLETON (Train, Persist, Predict, Distill)
# ═══════════════════════════════════════════════════════════════

class PrayerMLEngine:
    def __init__(self, weights_path: str = ML_WEIGHTS_PATH):
        self.weights_path = weights_path
        self._lock = threading.RLock()
        self.models = {}
        self.metrics = {}
        self.version = 1
        self.last_trained_at = 0.0
        self._new_since_train = 0

        self._load_or_bootstrap()

    def _load_or_bootstrap(self):
        with self._lock:
            if os.path.exists(self.weights_path):
                try:
                    with open(self.weights_path, "r", encoding="utf-8") as f:
                        payload = json.load(f)
                    if int(payload.get("schema_version", 1)) != SCHEMA_VERSION:
                        raise ValueError("ML weights schema upgraded")
                    self.version = int(payload.get("version", 1))
                    self.last_trained_at = float(payload.get("last_trained_at", 0.0))
                    self.metrics = payload.get("metrics", {})
                    for task, m_dict in payload.get("models", {}).items():
                        if task in TASK_DIMS:
                            self.models[task] = CompactMLP.from_dict(m_dict)
                    if len(self.models) == len(TASK_DIMS):
                        return
                except Exception as e:
                    logger.warning(f"Failed loading ML weights ({e}), rebuilding from bootstrap.")

            self.retrain(force_promote=True)

    def _save_weights(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.weights_path)), exist_ok=True)
        payload = {
            "schema_version": SCHEMA_VERSION,
            "version": self.version,
            "last_trained_at": self.last_trained_at,
            "metrics": self.metrics,
            "models": {task: m.to_dict() for task, m in self.models.items()},
        }
        tmp = f"{self.weights_path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.weights_path)

    def predict(self, task: str, features: list) -> float:
        with self._lock:
            model = self.models.get(task)
            if not model or len(features) != model.input_dim:
                return 0.5
            return model.predict_proba(features)

    def retrain(self, force_promote: bool = False) -> dict:
        """
        Train all 3 task models combining the curated bootstrap dataset
        with stored real experiences from SQLite (`ml_experiences`).
        Applies validation gating before promoting updated weights.
        """
        with self._lock:
            bootstrap = generate_bootstrap_dataset()
            report = {}
            promoted_any = False

            for task, dim in TASK_DIMS.items():
                X, y, w = [], [], []
                for lbl, feats in bootstrap.get(task, []):
                    if len(feats) == dim:
                        X.append(feats)
                        y.append(lbl)
                        w.append(1.0)

                real_rows = db.get_ml_experiences(task=task, limit=5000)
                real_count = 0
                for row in real_rows:
                    feats = row.get("features", [])
                    if len(feats) == dim:
                        X.append(feats)
                        y.append(int(row["label"]))
                        w.append(float(row.get("weight", 2.0)))
                        real_count += 1

                # Deterministic stratified 80/20 split
                pos_idx = [i for i, lbl in enumerate(y) if lbl == 1]
                neg_idx = [i for i, lbl in enumerate(y) if lbl == 0]
                train_idx, val_idx = [], []
                for idx_list in (pos_idx, neg_idx):
                    for k, idx in enumerate(idx_list):
                        if k % 5 == 0 and len(idx_list) >= 5:
                            val_idx.append(idx)
                        else:
                            train_idx.append(idx)

                candidate = CompactMLP(input_dim=dim, hidden_dim=10, seed=42)
                X_tr = [X[i] for i in train_idx]
                y_tr = [y[i] for i in train_idx]
                w_tr = [w[i] for i in train_idx]
                candidate.fit(X_tr, y_tr, weights=w_tr, epochs=130, lr=0.035, l2=1e-3, seed=42)

                X_val = [X[i] for i in val_idx] if val_idx else X_tr
                y_val = [y[i] for i in val_idx] if val_idx else y_tr
                val_m = candidate.evaluate(X_val, y_val)

                # Fit final weights on full dataset if validation passes safety gate
                old_f1 = self.metrics.get(task, {}).get("f1", 0.0)
                gate_ok = force_promote or (task not in self.models) or (val_m["f1"] >= max(0.68, old_f1 - 0.05))

                if gate_ok:
                    candidate.fit(X, y, weights=w, epochs=130, lr=0.035, l2=1e-3, seed=42)
                    self.models[task] = candidate
                    val_m["real_samples"] = real_count
                    val_m["total_samples"] = len(X)
                    val_m["promoted"] = True
                    self.metrics[task] = val_m
                    promoted_any = True
                else:
                    val_m["real_samples"] = real_count
                    val_m["total_samples"] = len(X)
                    val_m["promoted"] = False

                report[task] = val_m

            if promoted_any:
                self.version += 1 if self.last_trained_at > 0 else 0
                self.last_trained_at = time.time()
                self._new_since_train = 0
                self._save_weights()

            return report

    def reset_to_bootstrap(self, clear_experiences: bool = False) -> dict:
        with self._lock:
            if clear_experiences:
                try:
                    db.clear_ml_experiences()
                except Exception as exc:
                    logger.warning("Could not clear ML experiences during reset: %s", exc)
            self.models = {}
            self.metrics = {}
            self.version = 1
            self.last_trained_at = 0.0
            self._new_since_train = 0
            return self.retrain(force_promote=True)

    def record_teacher_from_job(self, job_id: str, snapshot: dict,
                                fatiha_ranges: list, surah_ranges: list):
        """
        Teacher-student distillation: when Groq Whisper AI verified prayer bounds,
        automatically convert the recording's acoustic islands & gaps into labeled
        training data for the offline ML model.
        """
        if not snapshot or not (fatiha_ranges or surah_ranges):
            return

        recited_spans = list(fatiha_ranges) + list(surah_ranges)
        items = []

        # 1. Label acoustic islands against AI-verified recitation intervals
        for item in snapshot.get("islands", []):
            s_ms, e_ms = item["start_ms"], item["end_ms"]
            mid = (s_ms + e_ms) / 2.0
            in_recitation = any(rs <= mid <= re for rs, re in recited_spans)
            label = 0 if in_recitation else 1  # 1 = transition, 0 = recitation
            items.append(("transition", label, item["features"], "ai_teacher", 2.5, job_id))

        # 2. Label candidate Fatiha splits against AI-verified surah_start
        for cand in snapshot.get("fatiha_gaps", []):
            g_mid = (cand["g_start"] + cand["g_end"]) / 2.0
            is_true_split = any(abs(g_mid - ss) <= 1200 for ss, _ in surah_ranges)
            items.append(("fatiha_split", 1 if is_true_split else 0, cand["features"], "ai_teacher", 2.5, job_id))

        # 3. Label boundary gaps
        for bnd in snapshot.get("boundaries", []):
            b_mid = (bnd["prev_end"] + bnd["cur_start"]) / 2.0
            # Boundary is positive if adjacent rakahs straddle it
            is_bnd = any(abs(prev_e - bnd["prev_end"]) <= 1200 and abs(next_s - bnd["cur_start"]) <= 1200
                         for (_, prev_e), (next_s, _) in zip(recited_spans[:-1], recited_spans[1:]))
            items.append(("rakah_boundary", 1 if is_bnd else 0, bnd["features"], "ai_teacher", 2.5, job_id))

        if items:
            db.add_ml_experiences(items)
            self._maybe_auto_retrain(len(items))

    def learn_from_feedback(self, job_id: str, feedback: str) -> int:
        """Convert explicit user feedback on a processed job into labeled training samples."""
        job = db.get_job(job_id)
        if not job:
            return 0
        db.set_job_feedback(job_id, feedback)
        snapshot = job.get("features") or {}
        if not snapshot:
            return 0

        items = []
        rakahs_det = int(job.get("rakahs_detected", 0) or 0)
        if feedback == "good":
            islands_snap = snapshot.get("islands", [])
            bnds_snap = snapshot.get("boundaries", [])
            has_pos_trans = any(bool(x.get("predicted_transition")) for x in islands_snap)
            has_pos_bnd = any(bool(b.get("chosen")) for b in bnds_snap)
            # Guard against legacy pre-sync snapshots where split_edited_taraweeh left all-0 transitions/boundaries
            skip_all_zero_multi = (rakahs_det >= 2 and not has_pos_bnd)
            for item in islands_snap:
                if skip_all_zero_multi and not has_pos_trans:
                    continue
                items.append(("transition", 1 if item.get("predicted_transition") else 0, item["features"], "user_feedback", 1.8, job_id))
            for cand in snapshot.get("fatiha_gaps", []):
                items.append(("fatiha_split", 1 if cand.get("chosen") else 0, cand["features"], "user_feedback", 1.8, job_id))
            for bnd in bnds_snap:
                if skip_all_zero_multi:
                    continue
                items.append(("rakah_boundary", 1 if bnd.get("chosen") else 0, bnd["features"], "user_feedback", 1.8, job_id))

        elif feedback == "missed_fatiha":
            # User says Fatiha remained -> chosen split was wrong (if any) or unsplit candidate gaps should score higher
            for cand in snapshot.get("fatiha_gaps", []):
                if cand.get("chosen"):
                    items.append(("fatiha_split", 0, cand["features"], "user_feedback", 2.2, job_id))
                elif cand.get("t_rel", 0) >= 14000 and cand.get("gap_dur", 0) >= 450:
                    items.append(("fatiha_split", 1, cand["features"], "user_feedback", 2.0, job_id))

        elif feedback == "clipped_surah":
            # Penalize aggressive transition pruning & premature Fatiha cut
            for item in snapshot.get("islands", []):
                if item.get("predicted_transition") and item.get("dur_ms", 0) >= 900:
                    items.append(("transition", 0, item["features"], "user_feedback", 2.2, job_id))
            for cand in snapshot.get("fatiha_gaps", []):
                if cand.get("chosen"):
                    items.append(("fatiha_split", 0, cand["features"], "user_feedback", 2.0, job_id))

        elif feedback == "kept_takbeer":
            # Short bursts near edges/silences that were kept should lean toward transition=1
            for item in snapshot.get("islands", []):
                if not item.get("predicted_transition") and item.get("dur_ms", 0) <= 4500:
                    items.append(("transition", 1, item["features"], "user_feedback", 2.2, job_id))

        if items:
            db.add_ml_experiences(items)
            self._maybe_auto_retrain(len(items))
        return len(items)

    def _maybe_auto_retrain(self, added_count: int):
        self._new_since_train += added_count
        threshold = int(db.get_config("auto_retrain_every", 5))
        if self._new_since_train >= max(1, threshold * 3):
            try:
                self.retrain(force_promote=False)
            except Exception as e:
                logger.warning(f"Auto-retrain skipped: {e}")

    def get_summary(self) -> dict:
        stats = db.get_ml_stats()
        return {
            "version": self.version,
            "last_trained_at": self.last_trained_at,
            "metrics": self.metrics,
            "dataset": stats,
        }


ml_engine = PrayerMLEngine()
