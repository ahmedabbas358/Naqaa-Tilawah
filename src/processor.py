"""
Smart Prayer Audio Processor — v15.0 (Adaptive Acoustic + Hybrid AI Alignment)

Works reliably BOTH with and without GROQ_API_KEY:

1. Streaming Acoustic Analysis (<10 MB RAM for any recording length):
   - Streams 8 kHz mono PCM from FFmpeg in small chunks.
   - Computes adaptive local noise floor and speech thresholds with hysteresis
     (works on clean audio AND noisy/reverberant mosque recordings).
   - Builds a millisecond-accurate map of acoustic speech islands and pauses.

2. Pure Acoustic Prayer Engine (Default — works without any API key):
   - Prunes isolated Ruku / Sujud / Sitting / Tashahhud bursts (Takbeers, Tasmi',
     Tasleem) and opening/closing Takbeers while preserving short Quranic starts
     such as Huruf Muqatta'at (e.g., الم، يس، طه).
   - Groups remaining recitation blocks into Rakahs.
   - Splits Al-Fatiha at the highest-scoring post-Amin pause per Rakah.

3. Hybrid AI + Acoustic Engine (Optional — when GROQ_API_KEY is set):
   - Transcribes chunks via Groq Whisper (segments + word timestamps).
   - Detects Al-Fatiha by multi-phrase structural context + exact "الضالين" /
     standalone "آمين" matching (immune to substring false positives like "الأمين"
     and Qunoot "آمين" repetition, and resilient when Whisper omits "آمين").
   - Detects Ruku Takbeer ("الله أكبر") and Tasmi' ("سمع الله لمن حمده"),
     excluding Quranic "ولذكر الله أكبر" and Sujud Tilawah interruptions.
   - Snaps every AI boundary onto the verified acoustic silence gap.
   - Identifies Surahs using `ai_recognizer` + `quran_data` for smart naming.

4. Single-Pass Sample-Accurate FFmpeg Export & Audio Cleanup:
   - Uses `atrim` + `filter_complex_script` (no keyframe/VBR seek drift).
   - Applies high-pass rumble removal, gentle FFT denoising (when supported),
     smooth fades, and EBU R128 loudness normalization.
"""

from array import array
from datetime import datetime
import glob
import logging
import math
from operator import mul
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

from ai_recognizer import AIRecognizer
from config import QUALITY_PRESETS, OUTPUT_FORMAT_PRESETS, DOWNLOADS_DIR, TELEGRAM_MAX_UPLOAD_MB
from database import db
from ml_engine import (
    extract_boundary_features,
    extract_fatiha_gap_features,
    extract_island_features,
    ml_engine,
)

logger = logging.getLogger(__name__)

SAMPLE_RATE = 8000
FRAME_MS = 40
HOP_MS = 20
BYTES_PER_SAMPLE = 2

FADE_IN_S = 0.25
FADE_OUT_S = 0.30
INTRA_FADE_IN_S = 0.06
INTRA_FADE_OUT_S = 0.08
EXPORT_SAMPLE_RATE = 44100
EXPORT_CHANNELS = 2
EXPORT_FRAME_BYTES = EXPORT_CHANNELS * BYTES_PER_SAMPLE  # 4 bytes per stereo s16le frame


def _ensure_ffmpeg_on_path():
    """Fallback to static_ffmpeg binaries when system ffmpeg/ffprobe are not on PATH."""
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return
    try:
        import static_ffmpeg

        static_ffmpeg.add_paths()
    except Exception:
        pass


_ensure_ffmpeg_on_path()

# Structural Arabic markers (used after full normalization & punctuation strip)
FATIHA_PHRASES = (
    "الحمد لله",
    "رب العالمين",
    "مالك يوم",
    "يوم الدين",
    "اياك نعبد",
    "اياك نستعين",
    "اهدنا الصراط",
    "الصراط المستقيم",
    "انعمت عليهم",
    "غير المغضوب",
    "ولا الضالين",
)
FATIHA_STRONG_PHRASES = (
    "رب العالمين",
    "مالك يوم",
    "اياك نعبد",
    "اياك نستعين",
    "اهدنا الصراط",
    "الصراط المستقيم",
    "انعمت عليهم",
    "غير المغضوب",
    "ولا الضالين",
)
FATIHA_END_EXACT = {"الضالين", "الظالين", "ولالضالين", "والضالين", "ولاالضالين", "والظالين"}
AMIN_EXACT = {"امين", "امبن"}
TAKBEER_1_EXACT = {"الله", "اللة"}
TAKBEER_2_EXACT = {"اكبر"}
QURAN_AKBAR_PREFIX = {"لذكر", "ولذكر", "ذكر"}
QUNOOT_HINTS = ("اهدنا فيمن", "عافنا فيمن", "تولنا فيمن", "تباركت ربنا", "لك الحمد", "ولك الحمد")

_FILTER_CACHE = None
_RECOGNIZER = None


def _get_recognizer() -> AIRecognizer:
    global _RECOGNIZER
    if _RECOGNIZER is None:
        _RECOGNIZER = AIRecognizer()
    return _RECOGNIZER


def normalize_arabic(text: str) -> str:
    """Normalize Arabic text for robust matching (strips diacritics & punctuation)."""
    if not text:
        return ""
    text = re.sub(r'[\u064B-\u065F\u0670\u06D6-\u06ED]', '', text)
    text = re.sub(r'[أإآٱا]', 'ا', text)
    text = text.replace('ؤ', 'و').replace('ئ', 'ي')
    text = text.replace('ة', 'ه').replace('ى', 'ي')
    text = text.replace('\u0640', '')
    text = re.sub(r'[^\w\s]', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def _has_groq_key() -> bool:
    return bool(os.environ.get("GROQ_API_KEY", "").strip())


def _get_available_filters() -> set:
    """Inspect installed FFmpeg filters once so optional filters never crash."""
    global _FILTER_CACHE
    if _FILTER_CACHE is not None:
        return _FILTER_CACHE
    try:
        res = subprocess.run(
            ["ffmpeg", "-hide_banner", "-filters"],
            capture_output=True, text=True, timeout=10,
        )
        filters = set()
        for line in res.stdout.splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and re.match(r'^[TSC.]{3}$', parts[0]):
                filters.add(parts[1])
        _FILTER_CACHE = filters
    except Exception:
        _FILTER_CACHE = set()
    return _FILTER_CACHE


def _build_clean_filters(dur_s: float = 10.0, denoise: bool = True, normalize_loudness: bool = True) -> str:
    """Construct a safe FFmpeg audio cleanup filter chain."""
    avail = _get_available_filters()
    chain = []
    if not avail or "highpass" in avail:
        chain.append("highpass=f=80")
    if denoise and "afftdn" in avail:
        chain.append("afftdn=nf=-25")
    if normalize_loudness and dur_s >= 3.0 and (not avail or "loudnorm" in avail):
        chain.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    return ",".join(chain)


# ═══════════════════════════════════════════════════════════════
#   PURE PYTHON STREAMING ACOUSTIC ANALYSIS
# ═══════════════════════════════════════════════════════════════

def compute_frame_db_from_pcm_chunks(pcm_chunks, sample_rate: int = SAMPLE_RATE,
                                     frame_ms: int = FRAME_MS, hop_ms: int = HOP_MS) -> list:
    """
    Convert an iterable of raw signed 16-bit little-endian mono PCM byte chunks
    into overlapping frame dBFS values with minimal memory usage.
    """
    hop_samples = int(sample_rate * hop_ms / 1000)
    frames_per_window = max(1, int(round(frame_ms / hop_ms)))
    bytes_per_hop = hop_samples * BYTES_PER_SAMPLE

    buf = bytearray()
    hop_sq = []
    need_swap = sys.byteorder != "little"

    for chunk in pcm_chunks:
        if not chunk:
            continue
        buf.extend(chunk)
        full_bytes = (len(buf) // bytes_per_hop) * bytes_per_hop
        if full_bytes == 0:
            continue

        arr = array("h")
        arr.frombytes(bytes(buf[:full_bytes]))
        if need_swap:
            arr.byteswap()
        del buf[:full_bytes]

        for off in range(0, len(arr), hop_samples):
            sl = arr[off:off + hop_samples]
            sq = sum(map(mul, sl, sl))
            hop_sq.append(sq)

    # Trailing partial hop if at least half a hop
    if len(buf) >= bytes_per_hop // 2:
        even_len = (len(buf) // 2) * 2
        if even_len > 0:
            arr = array("h")
            arr.frombytes(bytes(buf[:even_len]))
            if need_swap:
                arr.byteswap()
            sq = sum(map(mul, arr, arr))
            # Scale proportionally to full hop_samples
            scaled = int(sq * (hop_samples / max(1, len(arr))))
            hop_sq.append(scaled)

    if not hop_sq:
        return []

    win_samples = hop_samples * frames_per_window
    max_sq = 32768.0 * 32768.0
    frame_db = []

    if frames_per_window == 1:
        for sq in hop_sq:
            mean_sq = sq / win_samples
            db = 10.0 * math.log10(max(mean_sq / max_sq, 1e-12))
            frame_db.append(db)
    elif frames_per_window == 2:
        for i in range(len(hop_sq) - 1):
            mean_sq = (hop_sq[i] + hop_sq[i + 1]) / win_samples
            db = 10.0 * math.log10(max(mean_sq / max_sq, 1e-12))
            frame_db.append(db)
        # Keep length aligned with hop_sq
        mean_sq = (hop_sq[-1] * 2) / win_samples
        frame_db.append(10.0 * math.log10(max(mean_sq / max_sq, 1e-12)))
    else:
        running = sum(hop_sq[:frames_per_window])
        for i in range(len(hop_sq)):
            if i == 0:
                cur = running
            elif i + frames_per_window <= len(hop_sq):
                running += hop_sq[i + frames_per_window - 1] - hop_sq[i - 1]
                cur = running
            else:
                tail = hop_sq[i:]
                cur = sum(tail) * (frames_per_window / len(tail))
            mean_sq = cur / win_samples
            frame_db.append(10.0 * math.log10(max(mean_sq / max_sq, 1e-12)))

    return frame_db


def _estimate_thresholds(vals: list) -> tuple:
    """Compute (enter_thresh, exit_thresh, p85) from a list of dBFS values."""
    valid = [x for x in vals if x > -75.0]
    if len(valid) < 10:
        valid = vals
    if not valid:
        return -35.0, -37.5, -20.0

    sv = sorted(valid)
    n = len(sv)
    p02 = sv[max(0, int(0.02 * (n - 1)))]
    p05 = sv[max(0, int(0.05 * (n - 1)))]
    p08 = sv[max(0, int(0.08 * (n - 1)))]
    p85 = sv[min(n - 1, int(0.85 * (n - 1)))]

    raw_floor = p02 if (p08 - p02) > 6.0 else p05
    noise_floor = max(raw_floor, -55.0) if p85 > -45.0 else raw_floor

    dyn = max(0.0, p85 - noise_floor)
    if dyn < 4.5:
        enter_thresh = noise_floor + max(1.5, dyn * 0.40)
    else:
        enter_thresh = noise_floor + max(4.0, min(14.0, dyn * 0.34))

    enter_thresh = min(enter_thresh, p85 - 3.0)
    exit_thresh = enter_thresh - 2.5
    return enter_thresh, exit_thresh, p85


def frames_to_islands(frame_db: list, hop_ms: int = HOP_MS, total_ms: int = 0) -> list:
    """
    Detect continuous speech islands [(start_ms, end_ms), ...] from frame dBFS
    using adaptive local+global thresholds and hysteresis.
    """
    if not frame_db:
        return []
    if total_ms <= 0:
        total_ms = len(frame_db) * hop_ms

    g_enter, g_exit, g_p85 = _estimate_thresholds(frame_db)

    # Local 3-minute thresholds guard against mic volume changes in long files
    win_frames = int((180 * 1000) / hop_ms)
    n_frames = len(frame_db)
    use_local = n_frames > win_frames

    local_params = []
    if use_local:
        for start_i in range(0, n_frames, win_frames):
            chunk = frame_db[start_i:start_i + win_frames]
            l_enter, l_exit, l_p85 = _estimate_thresholds(chunk)
            valid_c = [x for x in chunk if x > -75.0]
            if len(valid_c) >= 50:
                sc = sorted(valid_c)
                c_dyn = sc[int(0.85 * (len(sc) - 1))] - sc[int(0.02 * (len(sc) - 1))]
                # Only use local threshold if chunk has genuine speech+silence contrast
                if c_dyn >= 6.0 and l_p85 >= g_p85 - 12.0:
                    local_params.append((0.6 * l_enter + 0.4 * g_enter, 0.6 * l_exit + 0.4 * g_exit))
                    continue
            local_params.append((g_enter, g_exit))

    silence_hang = max(1, round(260 / hop_ms))
    min_speech_ms = 200

    raw_islands = []
    in_speech = False
    start_idx = 0
    last_above_idx = 0
    below_count = 0

    for idx, db in enumerate(frame_db):
        if use_local:
            enter_t, exit_t = local_params[min(idx // win_frames, len(local_params) - 1)]
        else:
            enter_t, exit_t = g_enter, g_exit

        if not in_speech:
            if db >= enter_t:
                in_speech = True
                start_idx = idx
                last_above_idx = idx
                below_count = 0
        else:
            if db >= exit_t:
                last_above_idx = idx
                below_count = 0
            else:
                below_count += 1
                if below_count >= silence_hang:
                    s_ms = start_idx * hop_ms
                    e_ms = min(total_ms, (last_above_idx + 1) * hop_ms)
                    if e_ms - s_ms >= min_speech_ms:
                        raw_islands.append([s_ms, e_ms])
                    in_speech = False
                    below_count = 0

    if in_speech:
        s_ms = start_idx * hop_ms
        e_ms = min(total_ms, (last_above_idx + 1) * hop_ms)
        if e_ms - s_ms >= min_speech_ms:
            raw_islands.append([s_ms, e_ms])

    if not raw_islands:
        return []

    # Merge islands separated by < 260ms
    merged = [raw_islands[0]]
    for s_ms, e_ms in raw_islands[1:]:
        if s_ms - merged[-1][1] < 260:
            merged[-1][1] = e_ms
        else:
            merged.append([s_ms, e_ms])

    # Apply tiny safety pads (80ms pre, 120ms post) without overlapping neighbors
    padded = []
    for k, (s_ms, e_ms) in enumerate(merged):
        prev_end = padded[-1][1] if padded else 0
        next_start = merged[k + 1][0] if k + 1 < len(merged) else total_ms

        pad_s = max(prev_end, s_ms - 80)
        if k > 0 and pad_s < merged[k - 1][1]:
            pad_s = (merged[k - 1][1] + s_ms) // 2

        pad_e = min(next_start, e_ms + 120)
        if k + 1 < len(merged) and pad_e > next_start:
            pad_e = (e_ms + next_start) // 2

        if pad_e > pad_s:
            padded.append((int(pad_s), int(pad_e)))

    return padded


def find_quietest_ms(frame_db: list, hop_ms: int, start_ms: int, end_ms: int) -> int:
    """
    Find the midpoint of the quietest region inside [start_ms, end_ms] in O(1) slice.
    Choosing the median index of frames near min_db prevents hugging consonant edges.
    """
    if not frame_db or end_ms <= start_ms:
        return max(0, (start_ms + end_ms) // 2)

    i0 = max(0, int(start_ms // hop_ms))
    i1 = min(len(frame_db), int(math.ceil(end_ms / hop_ms)))
    if i0 >= i1:
        return max(0, (start_ms + end_ms) // 2)

    window = frame_db[i0:i1]
    min_db = min(window)
    quiet_indices = [i0 + offset for offset, db in enumerate(window) if db <= min_db + 1.0]
    chosen_idx = quiet_indices[len(quiet_indices) // 2]
    best_ms = int(chosen_idx * hop_ms + hop_ms // 2)
    return max(start_ms, min(end_ms, best_ms))


def compute_waveform_peaks(frame_db: list, bars: int = 64) -> list:
    """Downsample frame_db values into compact 0..100 integer peaks for authentic UI waveforms."""
    if not frame_db or bars <= 0:
        return []
    n = len(frame_db)
    lo_db, _, hi_db = _estimate_thresholds(frame_db)
    span = max(8.0, hi_db - lo_db)
    peaks = []
    for i in range(bars):
        a = int((i * n) / bars)
        b = max(a + 1, int(((i + 1) * n) / bars))
        bucket = frame_db[a:min(n, b)]
        peak_db = max(bucket) if bucket else lo_db
        norm = (peak_db - lo_db) / span
        peaks.append(max(6, min(100, int(round(norm * 94.0 + 6.0)))))
    return peaks


def normalize_trim_ranges(raw_ranges: list, total_ms: int, min_len_ms: int = 300,
                          stats: dict = None) -> list:
    """
    Validate, clamp, sort, and merge user-requested custom trim ranges [(start_ms, end_ms)].
    Accepts dicts with start_sec/end_sec or start_ms/end_ms, or 2-tuples/lists in ms.
    Optionally populates `stats` with `clamped_count` and `dropped_count`.
    """
    if stats is not None:
        stats["clamped_count"] = 0
        stats["dropped_count"] = 0
    if not raw_ranges or total_ms <= 0:
        return []
    parsed = []
    for item in raw_ranges:
        s_ms = None
        e_ms = None
        if isinstance(item, dict):
            if item.get("start_ms") is not None and item.get("end_ms") is not None:
                s_ms = float(item["start_ms"])
                e_ms = float(item["end_ms"])
            elif item.get("start_sec") is not None and item.get("end_sec") is not None:
                s_ms = float(item["start_sec"]) * 1000.0
                e_ms = float(item["end_sec"]) * 1000.0
            elif item.get("start") is not None and item.get("end") is not None:
                s_ms = float(item["start"]) * 1000.0
                e_ms = float(item["end"]) * 1000.0
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            s_ms = float(item[0])
            e_ms = float(item[1])
        if s_ms is None or e_ms is None:
            if stats is not None:
                stats["dropped_count"] += 1
            continue
        if not (math.isfinite(s_ms) and math.isfinite(e_ms)):
            if stats is not None:
                stats["dropped_count"] += 1
            continue
        raw_s = int(round(s_ms))
        raw_e = int(round(e_ms))
        c_s = max(0, min(int(total_ms), raw_s))
        c_e = max(0, min(int(total_ms), raw_e))
        if c_e - c_s >= min_len_ms:
            if stats is not None and (c_s != raw_s or c_e != raw_e):
                stats["clamped_count"] += 1
            parsed.append((c_s, c_e))
        elif stats is not None:
            stats["dropped_count"] += 1

    if not parsed:
        return []
    parsed.sort(key=lambda x: (x[0], x[1]))
    merged = [parsed[0]]
    for s_ms, e_ms in parsed[1:]:
        prev_s, prev_e = merged[-1]
        if s_ms <= prev_e:
            merged[-1] = (prev_s, max(prev_e, e_ms))
        else:
            merged.append((s_ms, e_ms))
    return merged


def prune_transition_islands(islands: list, total_ms: int, frame_db: list = None,
                             hop_ms: int = HOP_MS, ml_weight: float = 0.0,
                             sensitivity: str = "normal", collector: dict = None) -> list:
    """
    Classify each acoustic island as 'recitation' or 'transition'
    (Takbeers, Tasmi', Tasleem, isolated clicks) combining structural rules
    and the trained MLP classifier when `frame_db` & `ml_weight > 0` are provided.
    """
    n = len(islands)
    if n == 0:
        return []

    speech_p85, exit_thresh = -15.0, -30.0
    if frame_db:
        _, exit_thresh, speech_p85 = _estimate_thresholds(frame_db)

    def _island_mean_db(s_i: int, e_i: int) -> float:
        if not frame_db:
            return speech_p85
        i0 = max(0, s_i // hop_ms)
        i1 = min(len(frame_db), max(i0 + 1, int(math.ceil(e_i / hop_ms))))
        raw = frame_db[i0:i1]
        active = [x for x in raw if x >= exit_thresh - 2.0] or raw
        return sum(active) / len(active)

    sens_bias = 0.0
    if sensitivity == "kept_takbeer":
        sens_bias = 0.22
    elif sensitivity == "clipped_surah":
        sens_bias = -0.22

    mid_min_gap = 1600 if sensitivity == "kept_takbeer" else (3000 if sensitivity == "clipped_surah" else 2000)
    mid_max_dur = 5800 if sensitivity == "kept_takbeer" else (4200 if sensitivity == "clipped_surah" else 5200)
    open_max_dur = 3000 if sensitivity == "kept_takbeer" else (1600 if sensitivity == "clipped_surah" else 2400)
    open_min_gap = 300 if sensitivity == "kept_takbeer" else (650 if sensitivity == "clipped_surah" else 350)
    trail_max_dur = 2800 if sensitivity == "kept_takbeer" else (1200 if sensitivity == "clipped_surah" else 2200)
    trail_min_after = 2200 if sensitivity == "kept_takbeer" else (3600 if sensitivity == "clipped_surah" else 2800)
    close_max_dur = 5800 if sensitivity == "kept_takbeer" else (4200 if sensitivity == "clipped_surah" else 5200)
    close_min_before = 1100 if sensitivity == "kept_takbeer" else (2200 if sensitivity == "clipped_surah" else 1400)

    kept = []
    for k, (s_ms, e_ms) in enumerate(islands):
        dur = e_ms - s_ms
        gap_before = s_ms - (islands[k - 1][1] if k > 0 else 0)
        gap_after = (islands[k + 1][0] if k + 1 < n else total_ms) - e_ms

        heur_trans = False
        is_quiet_edited_takbeer = False

        # 1. Middle Ruku/Sujud/Sitting burst (Takbeer / Tasmi')
        if dur <= mid_max_dur:
            if gap_before >= mid_min_gap and gap_after >= mid_min_gap:
                heur_trans = True
            elif (gap_before >= mid_min_gap + 800 and gap_after >= 1200) or (gap_after >= mid_min_gap + 800 and gap_before >= 1200):
                heur_trans = True

        # 1b. Edited-compilation inter-Rakah Takbeer (bowing/rising off-axis voice
        # sandwiched cleanly between two long >=15s recitation islands)
        if (
            not heur_trans
            and frame_db
            and 0 < k < n - 1
            and 1400 <= dur <= 3800
            and gap_before >= 300
            and gap_after >= 500
            and (islands[k - 1][1] - islands[k - 1][0]) >= 15000
            and (islands[k + 1][1] - islands[k + 1][0]) >= 15000
        ):
            cur_db = _island_mean_db(s_ms, e_ms)
            prev_db = _island_mean_db(*islands[k - 1])
            next_db = _island_mean_db(*islands[k + 1])
            if cur_db <= speech_p85 - 4.5 and cur_db <= min(prev_db, next_db) - 3.5:
                heur_trans = True
                is_quiet_edited_takbeer = True

        # 2. Opening Takbeer at file start
        if not heur_trans and k == 0 and dur <= open_max_dur and gap_after >= open_min_gap and n > 1:
            if sensitivity == "clipped_surah" and frame_db:
                cur_db = _island_mean_db(s_ms, e_ms)
                nxt_db = _island_mean_db(*islands[1])
                if cur_db <= nxt_db - 2.0 or dur <= 1050:
                    heur_trans = True
            else:
                heur_trans = True

        # 3. Trailing Takbeer attached before a clear Ruku/Sujud silence (>=2.8s);
        # guard full-voice final Surah verses preceded by only a short breath pause.
        if not heur_trans and dur <= trail_max_dur and gap_before >= 450 and gap_after >= trail_min_after:
            if frame_db:
                cur_db = _island_mean_db(s_ms, e_ms)
                prev_db = _island_mean_db(*islands[k - 1]) if k > 0 else speech_p85
                if cur_db <= prev_db - 2.5 or dur <= (1700 if sensitivity == "kept_takbeer" else 1350):
                    heur_trans = True
            else:
                heur_trans = True

        # 4. Rising Takbeer right after a Ruku/Sujud cluster (>=2.8s silence + prior break)
        if not heur_trans and k > 0 and dur <= trail_max_dur and gap_before >= trail_min_after and gap_after >= 300:
            if gap_before >= 4500 or (k >= 2 and (s_ms - islands[k - 2][1]) >= 5000):
                heur_trans = True

        # 5. Final Tasleem / closing Takbeer at end of recording (require real break or softer level)
        if not heur_trans and k == n - 1 and dur <= close_max_dur and gap_before >= close_min_before and n > 1:
            if gap_before >= 2200 or (sensitivity == "kept_takbeer" and gap_before >= 1500):
                heur_trans = True
            elif frame_db and dur <= 3600:
                cur_db = _island_mean_db(s_ms, e_ms)
                prev_db = _island_mean_db(*islands[k - 1])
                if cur_db <= prev_db - 2.5:
                    heur_trans = True

        feats = None
        if frame_db is not None or collector is not None:
            feats = extract_island_features(
                k, islands, frame_db or [], hop_ms, total_ms, speech_p85, exit_thresh
            )

        if ml_weight > 0.0 and feats is not None:
            ml_prob = ml_engine.predict("transition", feats)
            h_score = 1.0 if heur_trans else 0.0
            eff_w = min(ml_weight, 0.35) if is_quiet_edited_takbeer else ml_weight
            combined = (1.0 - eff_w) * h_score + eff_w * ml_prob + sens_bias
            # Safety guards: never drop long recitation islands; never drop mid-verse speech
            if dur > 6000:
                is_transition = False
            elif (
                not is_quiet_edited_takbeer
                and gap_before < 1200
                and gap_after < 1200
                and k not in (0, n - 1)
            ):
                is_transition = False
            else:
                is_transition = combined >= 0.50
        else:
            is_transition = heur_trans

        if collector is not None and feats is not None and len(collector.get("islands", [])) < 200:
            collector.setdefault("islands", []).append({
                "start_ms": s_ms,
                "end_ms": e_ms,
                "dur_ms": dur,
                "features": feats,
                "predicted_transition": is_transition,
            })

        if not is_transition:
            kept.append(k)

    return kept


def group_rakahs_acoustic(islands: list, kept_indices: list, ml_weight: float = 0.0,
                          collector: dict = None) -> list:
    """
    Group kept recitation islands into Rakah blocks:
    [[(s_ms, e_ms), ...], ...]
    """
    if not kept_indices:
        return []

    rakahs = [[islands[kept_indices[0]]]]
    for pos in range(1, len(kept_indices)):
        prev_idx = kept_indices[pos - 1]
        cur_idx = kept_indices[pos]
        prev_end = islands[prev_idx][1]
        cur_start = islands[cur_idx][0]
        span = cur_start - prev_end
        pruned_between = max(0, (cur_idx - prev_idx) - 1)
        had_pruned_between = pruned_between > 0

        # Compute max gap & total silence across any pruned bursts
        max_gap_ms = span
        total_sil_ms = span
        if had_pruned_between:
            pts = [islands[prev_idx][1]]
            sil_sum = 0
            max_g = 0
            for j in range(prev_idx + 1, cur_idx):
                g = max(0, islands[j][0] - pts[-1])
                sil_sum += g
                if g > max_g:
                    max_g = g
                pts.append(islands[j][1])
            g_last = max(0, islands[cur_idx][0] - pts[-1])
            sil_sum += g_last
            max_gap_ms = max(max_g, g_last)
            total_sil_ms = sil_sum

        prev_block_dur = rakahs[-1][-1][1] - rakahs[-1][0][0]
        heur_bnd = (had_pruned_between and span >= 4500) or (span >= 6000)

        feats = extract_boundary_features(
            span, pruned_between, max_gap_ms, total_sil_ms, prev_block_dur
        )
        if ml_weight > 0.0:
            ml_prob = ml_engine.predict("rakah_boundary", feats)
            h_score = 1.0 if heur_bnd else 0.0
            combined = (1.0 - ml_weight) * h_score + ml_weight * ml_prob
            is_new_rakah = (span >= 2500) and (combined >= 0.50)
        else:
            is_new_rakah = heur_bnd

        if collector is not None and len(collector.get("boundaries", [])) < 100:
            collector.setdefault("boundaries", []).append({
                "prev_end": prev_end,
                "cur_start": cur_start,
                "features": feats,
                "chosen": is_new_rakah,
            })

        if is_new_rakah:
            rakahs.append([islands[cur_idx]])
        else:
            rakahs[-1].append(islands[cur_idx])

    return rakahs


def trim_attached_tail_takbeer(r_start_ms: int, r_end_ms: int, frame_db: list, hop_ms: int = HOP_MS) -> int:
    """
    Detect an attached Ruku Takbeer ('الله أكبر') at the tail of a Rakah block
    when a genuine breath/reverb dip (8+ dB drop for >=100ms) occurred without dropping
    long enough (<260ms) to split into a separate acoustic island.
    Shallow 5-6 dB mid-verse breaths are ignored to protect the end of the Surah.
    """
    if not frame_db or (r_end_ms - r_start_ms) < 20000:
        return r_end_ms

    _, exit_thresh, speech_ref = _estimate_thresholds(frame_db)
    ref_s = max(r_start_ms, r_end_ms - 18000)
    ref_e = max(ref_s + 1000, r_end_ms - 4500)
    ref_i0 = max(0, ref_s // hop_ms)
    ref_i1 = min(len(frame_db), ref_e // hop_ms)
    if ref_i1 - ref_i0 >= 10:
        ref_sorted = sorted(frame_db[ref_i0:ref_i1])
        speech_ref = ref_sorted[len(ref_sorted) // 2]

    search_s = max(r_start_ms + 8000, r_end_ms - 3800)
    search_e = r_end_ms - 900
    i0 = max(2, search_s // hop_ms)
    i1 = min(len(frame_db) - 3, search_e // hop_ms)
    if i1 <= i0:
        return r_end_ms

    best_t = None
    best_score = float("inf")
    max_allowed_valley = min(speech_ref - 8.0, exit_thresh + 5.0)

    for idx in range(i0, i1 + 1):
        # 100ms (5 frames) smoothed valley prevents clipping fast mid-verse consonants/breaths
        valley_db = sum(frame_db[idx - 2:idx + 3]) / 5.0
        if valley_db > max_allowed_valley:
            continue

        t_ms = idx * hop_ms + hop_ms // 2
        tail_dur = r_end_ms - t_ms
        if not (900 <= tail_dur <= 3400):
            continue

        pre_0 = max(0, (t_ms - 1500) // hop_ms)
        pre_1 = max(pre_0 + 1, (t_ms - 120) // hop_ms)
        post_0 = min(len(frame_db) - 1, (t_ms + 140) // hop_ms)
        post_1 = min(len(frame_db), max(post_0 + 1, (r_end_ms - 150) // hop_ms))

        pre_peak = max(frame_db[pre_0:pre_1])
        post_peak = max(frame_db[post_0:post_1])

        if pre_peak >= valley_db + 7.5 and post_peak >= valley_db + 6.0:
            # Prefer deepest valley (slightly favoring typical ~1.8-2.6s Takbeer tail)
            dist_penalty = abs(tail_dur - 2200) * 0.001
            score = valley_db + dist_penalty
            if score < best_score:
                best_score = score
                best_t = t_ms

    if best_t is not None:
        logger.info(f"  [Tail Takbeer Trim] Trimmed attached Takbeer at {best_t/1000:.2f}s (tail {(r_end_ms-best_t)/1000:.2f}s)")
        return int(best_t)
    return r_end_ms


def split_edited_taraweeh_group(group: list) -> list:
    """
    Detect and split edited YouTube prayer compilations (where Ruku/Sujud
    silences were cut out by the video editor, leaving only 0.5-4.5s gaps
    or single Takbeer bursts between Rakahs).

    Looks for repeating consistent-length Al-Fatiha blocks (15-55s, +-25%)
    alternating with longer Surah recitations across >=120s audio.
    Returns [group] unchanged if no clear repeating Fatiha pattern exists.
    """
    if len(group) < 4 or (group[-1][1] - group[0][0]) < 120000:
        return [group]

    major_idx = [idx for idx, (s, e) in enumerate(group) if (e - s) >= 15000]
    if len(major_idx) < 4:
        return [group]

    f0_dur = group[major_idx[0]][1] - group[major_idx[0]][0]
    if not (15000 <= f0_dur <= 68000):
        return [group]

    rakah_start_majors = [0]  # indices into `major_idx`
    m_pos = 1
    while m_pos < len(major_idx):
        cur_gi = major_idx[m_pos]
        cur_dur = group[cur_gi][1] - group[cur_gi][0]
        prev_gi = major_idx[m_pos - 1]
        prev_dur = group[prev_gi][1] - group[prev_gi][0]

        # Must have progressed past at least one Surah block since last Fatiha start
        if m_pos - rakah_start_majors[-1] >= 2:
            matches_f0 = (0.75 * f0_dur <= cur_dur <= 1.25 * f0_dur)
            has_surah_follow = (m_pos + 1 < len(major_idx))
            between_bursts = [group[k] for k in range(prev_gi + 1, cur_gi)]
            has_short_takbeer_between = bool(between_bursts) and all((e - s) <= 4500 for s, e in between_bursts)
            direct_gap = group[cur_gi][0] - group[prev_gi][1]

            if matches_f0 and has_surah_follow and (has_short_takbeer_between or direct_gap >= 1400):
                # Extra safety: previous block before boundary shouldn't just be a tiny fragment
                if prev_dur >= 15000:
                    rakah_start_majors.append(m_pos)
                    m_pos += 2
                    continue
        m_pos += 1

    if len(rakah_start_majors) < 2:
        return [group]

    if len(rakah_start_majors) == 2:
        # Strict 2-rakah guard to prevent false splits on a single long Surah
        if len(major_idx) != 4:
            return [group]
        s1_dur = group[major_idx[1]][1] - group[major_idx[1]][0]
        s2_dur = group[major_idx[3]][1] - group[major_idx[3]][0]
        if s1_dur < 1.25 * f0_dur or s2_dur < 1.25 * f0_dur:
            return [group]

    sub_groups = []
    for r_i, start_m in enumerate(rakah_start_majors):
        g_start_idx = major_idx[start_m]
        if r_i + 1 < len(rakah_start_majors):
            next_f_gi = major_idx[rakah_start_majors[r_i + 1]]
            # Trim any short Takbeer bursts right before next Fatiha
            g_end_idx = next_f_gi - 1
            while g_end_idx > g_start_idx and (group[g_end_idx][1] - group[g_end_idx][0]) <= 4500:
                g_end_idx -= 1
            sub = group[g_start_idx:g_end_idx + 1]
        else:
            sub = group[g_start_idx:]
        if sub:
            sub_groups.append(sub)

    return sub_groups if len(sub_groups) >= 2 else [group]


def find_fatiha_split_acoustic(sub_islands: list, frame_db: list, hop_ms: int,
                               ml_weight: float = 0.0, sensitivity: str = "normal",
                               collector: dict = None) -> int:
    """
    Given the sub-islands of a single Rakah recitation block (Fatiha + Surah),
    find the optimal split millisecond immediately after Al-Fatiha (+ Amin)
    using heuristic structural scoring blended with the trained MLP scorer.
    """
    if len(sub_islands) < 2:
        return -1

    rec_start = sub_islands[0][0]
    rec_end = sub_islands[-1][1]
    rec_dur = rec_end - rec_start

    if rec_dur < 18000:
        return -1

    long_rakah_max = min(92000, rec_dur - 15000) if rec_dur >= 120000 else 65000
    if sensitivity == "missed_fatiha":
        min_offset = 6000 if rec_dur < 32000 else 9000
        max_offset = min(max(85000, long_rakah_max), rec_dur - 3000)
        min_gap_gate = 220
    elif sensitivity == "clipped_surah":
        min_offset = 7500 if rec_dur < 32000 else 14000
        max_offset = min(max(62000, min(long_rakah_max, 80000)), rec_dur - 4500)
        min_gap_gate = 350
    else:
        min_offset = 6500 if rec_dur < 32000 else 12000
        max_offset = min(long_rakah_max, rec_dur - 4000)
        min_gap_gate = 280

    if max_offset <= min_offset:
        return -1

    speech_p85, exit_thresh = -15.0, -30.0
    if frame_db:
        _, exit_thresh, speech_p85 = _estimate_thresholds(frame_db)

    early_floor = 7500 if rec_dur < 32000 else 15000
    candidates = []
    seen_gaps = []

    for k in range(len(sub_islands) - 1):
        g_start = sub_islands[k][1]
        g_end = sub_islands[k + 1][0]
        gap_dur = g_end - g_start
        prev_mean_gap = (sum(seen_gaps) / len(seen_gaps)) if seen_gaps else 400.0
        seen_gaps.append(gap_dur)

        if gap_dur < min_gap_gate:
            continue

        gap_mid = (g_start + g_end) / 2.0
        t_rel = gap_mid - rec_start
        if t_rel < min_offset or t_rel > max_offset:
            continue

        if rec_dur < 32000:
            weight = 1.25 if 7000 <= t_rel <= 19000 else 0.90
        else:
            if 18000 <= t_rel <= 52000:
                weight = 1.30
            elif 13000 <= t_rel < 18000 or 52000 < t_rel <= 68000:
                weight = 1.05
            elif 68000 < t_rel <= 92000 and rec_dur >= 120000:
                weight = 0.92
            else:
                weight = 0.80

        prev_s, prev_e = sub_islands[k]
        prev_dur = prev_e - prev_s
        prev_gap = (prev_s - sub_islands[k - 1][1]) if k > 0 else 0
        next_gap = (sub_islands[k + 2][0] - sub_islands[k + 1][1]) if (k + 2 < len(sub_islands)) else 0

        # Island energy relative to recording p85
        prev_isl_db = speech_p85
        if frame_db:
            i0 = max(0, prev_s // hop_ms)
            i1 = min(len(frame_db), max(i0 + 1, int(math.ceil(prev_e / hop_ms))))
            sl = frame_db[i0:i1]
            active_sl = [x for x in sl if x >= exit_thresh - 2.0] or sl
            if active_sl:
                prev_isl_db = sum(active_sl) / len(active_sl)

        # Avoid misclassifying a full-loudness Basmalah/first verse after a genuine
        # Fatiha exit gap (>550ms) as a congregation "Amin" echo.
        has_amin_shape = (
            500 <= prev_dur <= 3000
            and 180 <= prev_gap < 900
            and (prev_isl_db <= speech_p85 - 2.0 or prev_dur <= 950 or prev_gap <= 550)
        )
        amin_bonus = 400.0 if has_amin_shape else 0.0

        is_first_major = (
            t_rel >= early_floor
            and gap_dur >= 800
            and prev_gap < 900
            and not any(c["is_first_major"] for c in candidates)
        )

        feats = extract_fatiha_gap_features(
            t_rel, gap_dur, prev_mean_gap, prev_dur, prev_gap, next_gap,
            prev_isl_db, speech_p85, is_first_major,
        )
        heur_score = gap_dur * weight + amin_bonus
        if ml_weight > 0.0:
            ml_prob = ml_engine.predict("fatiha_split", feats)
            score = heur_score * ((1.0 - ml_weight) + ml_weight * (0.4 + 1.2 * ml_prob))
        else:
            ml_prob = 0.5
            score = heur_score

        candidates.append({
            "k": k,
            "g_start": g_start,
            "g_end": g_end,
            "gap_dur": gap_dur,
            "t_rel": t_rel,
            "prev_gap": prev_gap,
            "has_amin_shape": has_amin_shape,
            "is_first_major": is_first_major,
            "ml_prob": ml_prob,
            "features": feats,
            "score": score,
        })

    if not candidates:
        return -1

    first_clear = next(
        (c for c in candidates if c["t_rel"] >= early_floor and c["gap_dur"] >= 800 and c["prev_gap"] < 900),
        None,
    )
    if first_clear is None:
        first_clear = next(
            (c for c in candidates if early_floor <= c["t_rel"] <= 48000 and c["gap_dur"] >= 580 and c["prev_gap"] < 900),
            None,
        )
    best = max(candidates, key=lambda c: c["score"])
    # Protect full-loudness Basmalah / opening verse after a valid Fatiha exit gap (>=620ms)
    # when the following post-Basmalah gap is not an Amin continuation nor dramatically larger.
    earlier_basmalah_guard = next(
        (
            c for c in candidates
            if c["k"] < best["k"]
            and early_floor <= c["t_rel"] <= 48000
            and c["gap_dur"] >= 620
            and c["prev_gap"] < 900
            and not best["has_amin_shape"]
            and best["gap_dur"] < c["gap_dur"] * 1.45
        ),
        None,
    )
    if earlier_basmalah_guard is not None:
        first_clear = earlier_basmalah_guard
    if first_clear is not None and best is not first_clear:
        clearly_stronger_later = (
            first_clear["gap_dur"] < 1000
            and not (earlier_basmalah_guard is not None and first_clear is earlier_basmalah_guard)
            and (
                best["gap_dur"] >= first_clear["gap_dur"] * 1.6
                or (
                    best["has_amin_shape"]
                    and not first_clear["has_amin_shape"]
                    and best["gap_dur"] >= first_clear["gap_dur"] * 1.25
                )
            )
        )
        if not clearly_stronger_later:
            best = first_clear

    # Only skip a post-boundary burst as "Amin" when it is genuinely brief/soft
    # so Basmalah, Huruf Muqatta'at, or the first verse of a Surah is NEVER clipped.
    next_k = best["k"] + 1
    if not best["has_amin_shape"] and next_k < len(sub_islands) - 1:
        amin_s, amin_e = sub_islands[next_k]
        amin_dur = amin_e - amin_s
        after_cand = next((c for c in candidates if c["k"] == next_k), None)
        next_recit_dur = sub_islands[next_k + 1][1] - sub_islands[next_k + 1][0]
        if (
            after_cand is not None
            and 220 <= amin_dur <= 1500
            and after_cand["gap_dur"] >= 420
            and next_recit_dur >= 3000
        ):
            amin_db = speech_p85
            if frame_db:
                a0 = max(0, amin_s // hop_ms)
                a1 = min(len(frame_db), max(a0 + 1, int(math.ceil(amin_e / hop_ms))))
                asl = frame_db[a0:a1]
                active_asl = [x for x in asl if x >= exit_thresh - 2.0] or asl
                if active_asl:
                    amin_db = sum(active_asl) / len(active_asl)
            is_short_or_quiet_amin = (
                (amin_dur <= 850 and amin_db <= speech_p85 - 2.5)
                or (amin_dur <= 1500 and amin_db <= speech_p85 - 4.5)
            )
            if is_short_or_quiet_amin:
                best = after_cand

    if sensitivity == "missed_fatiha":
        min_required = 220
    elif sensitivity == "clipped_surah":
        min_required = 450 if (best["has_amin_shape"] or best["k"] > 0) else 550
    else:
        min_required = 280 if best["has_amin_shape"] else 400

    valid_choice = best["gap_dur"] >= min_required

    if collector is not None:
        for c in candidates:
            if len(collector.get("fatiha_gaps", [])) < 120:
                collector.setdefault("fatiha_gaps", []).append({
                    "g_start": c["g_start"],
                    "g_end": c["g_end"],
                    "gap_dur": c["gap_dur"],
                    "t_rel": c["t_rel"],
                    "features": c["features"],
                    "chosen": bool(valid_choice and c is best),
                })

    if not valid_choice:
        return -1

    quietest_ms = find_quietest_ms(frame_db, hop_ms, best["g_start"], best["g_end"])
    if best["gap_dur"] >= 260:
        return max(int(best["g_start"]) + 40, min(int(quietest_ms), int(best["g_end"]) - 180))
    return quietest_ms


def compress_dead_air_ranges(start_ms: int, end_ms: int, sub_islands: list,
                             frame_db: list, hop_ms: int, max_pause_ms: int = 3000) -> list:
    """
    Within a kept recitation span [start_ms, end_ms], split out any dead-air gaps
    longer than `max_pause_ms` so long silent pauses are removed on merge.
    """
    relevant = [
        (max(s, start_ms), min(e, end_ms))
        for s, e in sub_islands
        if e > start_ms and s < end_ms
    ]
    if len(relevant) < 2:
        return [(start_ms, end_ms)]

    chunks = []
    cur_start = start_ms
    for k in range(len(relevant) - 1):
        g_start = relevant[k][1]
        g_end = relevant[k + 1][0]
        if g_end - g_start > max_pause_ms:
            cut_out = min(g_end, g_start + 250)
            cut_in = max(g_start, g_end - 250)
            if cut_out - cur_start >= 500:
                chunks.append((cur_start, cut_out))
            cur_start = cut_in
    if end_ms - cur_start >= 500:
        chunks.append((cur_start, end_ms))

    return chunks if chunks else [(start_ms, end_ms)]


# ═══════════════════════════════════════════════════════════════
#   WHISPER + ACOUSTIC HYBRID LOGIC (Pure Python testable)
# ═══════════════════════════════════════════════════════════════

def _build_word_tokens(words: list, segments: list) -> list:
    """Normalize Whisper word stream (synthesizing words from segments if needed)."""
    raw_words = words
    if not raw_words and segments:
        raw_words = []
        for seg in segments:
            text = seg.get("text", "").strip()
            if not text:
                continue
            toks = text.split()
            s = float(seg.get("start", 0))
            e = float(seg.get("end", s + 0.5))
            dt = max(0.05, (e - s) / max(1, len(toks)))
            for idx, t in enumerate(toks):
                raw_words.append({"word": t, "start": s + idx * dt, "end": s + (idx + 1) * dt})

    tokens = []
    for w in raw_words:
        raw_txt = w.get("word", "")
        norm = normalize_arabic(raw_txt)
        if not norm:
            continue
        # If Whisper returned multiple words glued in one token, split cleanly
        parts = norm.split()
        s_ms = int(round(float(w.get("start", 0)) * 1000))
        e_ms = int(round(float(w.get("end", w.get("start", 0))) * 1000))
        if e_ms < s_ms:
            e_ms = s_ms
        if len(parts) == 1:
            tokens.append({"raw": raw_txt, "norm": parts[0], "start_ms": s_ms, "end_ms": e_ms})
        else:
            step = max(1, (e_ms - s_ms) // len(parts))
            for k, p in enumerate(parts):
                ps = s_ms + k * step
                pe = e_ms if k == len(parts) - 1 else ps + step
                tokens.append({"raw": p, "norm": p, "start_ms": ps, "end_ms": pe})
    return tokens


def _count_fatiha_hits(tokens: list, start_idx: int, end_idx: int) -> tuple:
    """Count total and strong Fatiha phrase hits in tokens[start_idx:end_idx]."""
    text = " ".join(t["norm"] for t in tokens[max(0, start_idx):end_idx])
    total_hits = sum(1 for p in FATIHA_PHRASES if p in text)
    strong_hits = sum(1 for p in FATIHA_STRONG_PHRASES if p in text)
    return total_hits, strong_hits, text


def _is_takbeer_at(tokens: list, idx: int) -> tuple:
    """Return (is_takbeer, end_token_idx) checking Quranic 'لذكر الله أكبر' guard."""
    if idx >= len(tokens):
        return False, idx
    t1 = tokens[idx]["norm"]

    if t1 in ("الله اكبر", "اللهأكبر", "اللة اكبر"):
        if idx > 0 and tokens[idx - 1]["norm"] in QURAN_AKBAR_PREFIX:
            return False, idx
        return True, idx

    if t1 in TAKBEER_1_EXACT and idx + 1 < len(tokens):
        t2 = tokens[idx + 1]["norm"]
        if t2 in TAKBEER_2_EXACT:
            if idx > 0 and tokens[idx - 1]["norm"] in QURAN_AKBAR_PREFIX:
                return False, idx
            return True, idx + 1

    return False, idx


def _is_tasmi_at(tokens: list, idx: int) -> bool:
    if idx >= len(tokens) or tokens[idx]["norm"] != "سمع":
        return False
    look = [t["norm"] for t in tokens[idx + 1:idx + 4]]
    return any(w in ("الله", "لمن", "حمده") for w in look)


def _nearest_island_idx(islands: list, ms: int) -> int:
    if not islands:
        return -1
    best_i = 0
    best_dist = float("inf")
    for idx, (s, e) in enumerate(islands):
        if s <= ms <= e:
            return idx
        d = min(abs(ms - s), abs(ms - e))
        if d < best_dist:
            best_dist = d
            best_i = idx
    return best_i


def hybrid_segment_prayer(words: list, segments: list, islands: list,
                          frame_db: list, hop_ms: int, total_ms: int) -> tuple:
    """
    Combine Whisper word timeline with verified acoustic islands.
    Returns: (fatiha_ranges, surah_ranges, full_ranges, surah_names)
    """
    tokens = _build_word_tokens(words, segments)
    if not tokens:
        return [], [], [], []

    # Step 1: Detect verified Al-Fatiha endings
    anchors = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]["norm"]
        prev_tok = tokens[i - 1]["norm"] if i > 0 else ""

        is_dhaallin = tok in FATIHA_END_EXACT
        is_amin = tok in AMIN_EXACT

        matched = False
        end_idx = i

        if is_dhaallin:
            total_hits, _, _ = _count_fatiha_hits(tokens, max(0, i - 65), i + 1)
            # "ولا الضالين" is unique to Al-Fatiha; otherwise require Fatiha context or file start
            if prev_tok == "ولا" or total_hits >= 1 or tokens[i]["start_ms"] < 25000:
                matched = True
                # Consume trailing standalone Amin (up to 5s ahead, max 8 tokens)
                j = i + 1
                while j < len(tokens) and j <= i + 8:
                    if tokens[j]["start_ms"] - tokens[end_idx]["end_ms"] > 5000:
                        break
                    if tokens[j]["norm"] in AMIN_EXACT:
                        end_idx = j
                    elif tokens[j]["norm"] not in ("ولا", "الضالين"):
                        break
                    j += 1

        elif is_amin:
            # Guard against Qunoot "آمين" spam or Quranic words (exact match already filters "الأمين")
            total_hits, strong_hits, ctx_text = _count_fatiha_hits(tokens, max(0, i - 65), i)
            in_qunoot = any(q in ctx_text for q in QUNOOT_HINTS)
            recent_tasmi = any(_is_tasmi_at(tokens, k) for k in range(max(0, i - 35), i))
            if not in_qunoot and not recent_tasmi and (strong_hits >= 1 or total_hits >= 2):
                matched = True
                j = i + 1
                while j < len(tokens) and tokens[j]["norm"] in AMIN_EXACT:
                    if tokens[j]["start_ms"] - tokens[end_idx]["end_ms"] <= 3000:
                        end_idx = j
                        j += 1
                    else:
                        break

        if matched:
            # Skip duplicate anchor if within 8s of previous anchor
            if anchors and (tokens[i]["start_ms"] - anchors[-1]["amin_end_ms"] < 8000):
                i = end_idx + 1
                continue

            # Backtrack to find start of Al-Fatiha (never crossing previous anchor or >=4.5s gap)
            min_back_idx = (anchors[-1]["amin_end_idx"] + 1) if anchors else 0
            last_valid_k = max(min_back_idx, i)
            found_start = None
            for k in range(i - 1, max(min_back_idx - 1, i - 65), -1):
                if k + 1 < len(tokens) and (tokens[k + 1]["start_ms"] - tokens[k]["end_ms"]) >= 4500:
                    break
                last_valid_k = k
                if tokens[k]["norm"] == "الحمد":
                    found_start = k
                elif tokens[k]["norm"] == "بسم" and found_start is not None:
                    if tokens[found_start]["start_ms"] - tokens[k]["start_ms"] <= 9000:
                        found_start = k
                        break

            if found_start is not None:
                f_text_start_ms = tokens[found_start]["start_ms"]
            else:
                f_text_start_ms = max(0, tokens[end_idx]["end_ms"] - 22000)

            # Snap Fatiha start to enclosing acoustic island
            if islands:
                isl_idx = _nearest_island_idx(islands, f_text_start_ms)
                f_start_ms = islands[isl_idx][0] if abs(islands[isl_idx][0] - f_text_start_ms) <= 4000 else f_text_start_ms
            else:
                f_start_ms = f_text_start_ms

            anchors.append({
                "fatiha_tok_idx": found_start if found_start is not None else last_valid_k,
                "fatiha_start_ms": max(0, int(f_start_ms)),
                "amin_end_idx": end_idx,
                "amin_end_ms": tokens[end_idx]["end_ms"],
            })
            i = end_idx + 1
        else:
            i += 1

    if not anchors:
        return [], [], [], []

    recognizer = _get_recognizer()
    all_fatiha, all_surah, all_full, surah_names = [], [], [], []

    for a_idx, anc in enumerate(anchors):
        amin_end_idx = anc["amin_end_idx"]
        amin_end_ms = anc["amin_end_ms"]
        f_start_ms = anc["fatiha_start_ms"]

        next_f_start = anchors[a_idx + 1]["fatiha_start_ms"] if a_idx + 1 < len(anchors) else total_ms
        next_f_tok_idx = (
            max(amin_end_idx + 1, anchors[a_idx + 1]["fatiha_tok_idx"])
            if a_idx + 1 < len(anchors)
            else len(tokens)
        )

        # Find first Surah token after Amin
        first_surah_idx = None
        for j in range(amin_end_idx + 1, next_f_tok_idx):
            is_tk, tk_end = _is_takbeer_at(tokens, j)
            if is_tk:
                continue
            if tokens[j]["norm"] in AMIN_EXACT:
                continue
            first_surah_idx = j
            break

        if first_surah_idx is None:
            continue

        first_s_ms = tokens[first_surah_idx]["start_ms"]

        # Snap Surah start to verified acoustic gap between Amin and first Surah word
        surah_start_ms = None
        if islands and first_s_ms - amin_end_ms <= 12000:
            target_mid = (amin_end_ms + first_s_ms) / 2.0
            best_gap = None
            best_dist = float("inf")
            for k in range(len(islands) - 1):
                g_s = islands[k][1]
                g_e = islands[k + 1][0]
                g_mid = (g_s + g_e) / 2.0
                if (amin_end_ms - 1500) <= g_mid <= (first_s_ms + 900):
                    # Do not jump past the first Surah island
                    if g_e <= first_s_ms + 1200:
                        d = abs(g_mid - target_mid)
                        if d < best_dist:
                            best_dist = d
                            best_gap = (g_s, g_e)
            if best_gap:
                surah_start_ms = find_quietest_ms(frame_db, hop_ms, best_gap[0], best_gap[1])

        if surah_start_ms is None:
            lo = max(f_start_ms + 1000, amin_end_ms - 250)
            hi = max(lo + 50, min(amin_end_ms + 3000, first_s_ms + 150))
            surah_start_ms = find_quietest_ms(frame_db, hop_ms, lo, hi)

        # Never clip the start of first Surah word or Basmalah (lead buffer 220ms)
        if surah_start_ms > max(amin_end_ms, first_s_ms - 220):
            surah_start_ms = max(amin_end_ms, first_s_ms - 220)

        # Find end of Surah (Ruku Takbeer / Tasmi' / next Fatiha)
        surah_end_ms = next_f_start
        surah_end_tok_idx = next_f_tok_idx
        found_boundary = False

        k = first_surah_idx
        while k < next_f_tok_idx:
            is_tk, tk_end = _is_takbeer_at(tokens, k)
            if is_tk:
                tk_start_ms = tokens[k]["start_ms"]
                # Verify Ruku/break evidence within 25s (silence >=1.8s or Tasmi'/Sujud/next Fatiha)
                has_evidence = False
                if tk_end + 1 >= next_f_tok_idx:
                    has_evidence = True
                else:
                    for m in range(tk_end + 1, min(next_f_tok_idx, tk_end + 40)):
                        if tokens[m]["start_ms"] - tokens[k]["end_ms"] > 25000:
                            break
                        if _is_tasmi_at(tokens, m) or tokens[m]["norm"] in ("سبحان", "العظيم", "الاعلى"):
                            has_evidence = True
                            break
                        m_tk, _ = _is_takbeer_at(tokens, m)
                        if m_tk:
                            has_evidence = True
                            break
                    if not has_evidence and islands:
                        for s_i, e_i in zip(islands[:-1], islands[1:]):
                            gap_s, gap_e = s_i[1], e_i[0]
                            if tk_start_ms - 500 <= gap_s <= tk_start_ms + 6000 and (gap_e - gap_s) >= 1800:
                                has_evidence = True
                                break

                if has_evidence:
                    # Snap strictly BEFORE tk_start_ms
                    prev_tok_end = tokens[k - 1]["end_ms"] if k > first_surah_idx else surah_start_ms + 1000
                    snapped = None
                    if islands:
                        for isl_idx in range(len(islands) - 1):
                            g_s = islands[isl_idx][1]
                            g_e = islands[isl_idx + 1][0]
                            if (tk_start_ms - 1500) <= g_e <= (tk_start_ms + 500) and g_s >= surah_start_ms + 1500:
                                snapped = find_quietest_ms(frame_db, hop_ms, g_s, g_e)
                                break
                    if snapped is None:
                        lo = max(surah_start_ms + 1500, prev_tok_end - 100)
                        hi = max(lo + 50, tk_start_ms - 60)
                        snapped = find_quietest_ms(frame_db, hop_ms, lo, hi)
                    min_preserve_end = min(tk_start_ms - 60, prev_tok_end + 140)
                    if min_preserve_end > surah_start_ms + 1500 and snapped < min_preserve_end:
                        snapped = min_preserve_end
                    surah_end_ms = snapped
                    surah_end_tok_idx = k
                    found_boundary = True
                    break
                k = tk_end + 1
                continue

            if _is_tasmi_at(tokens, k):
                tasmi_ms = tokens[k]["start_ms"]
                # Trace backward 1.5-20s for the Ruku silence start
                snapped = None
                if islands:
                    for isl_idx in range(len(islands) - 1, -1, -1):
                        g_s = islands[isl_idx][1]
                        if isl_idx + 1 < len(islands):
                            g_e = islands[isl_idx + 1][0]
                        else:
                            g_e = total_ms
                        if (tasmi_ms - 20000) <= g_s <= (tasmi_ms - 1000) and (g_e - g_s) >= 1800:
                            if g_s > surah_start_ms + 1500:
                                snapped = min(g_e, g_s + 200)
                                break
                surah_end_ms = snapped if snapped is not None else max(surah_start_ms + 2000, tasmi_ms - 3000)
                surah_end_tok_idx = k
                found_boundary = True
                break

            k += 1

        # If neither Takbeer nor Tasmi' was transcribed before next Fatiha, prune trailing Ruku/Sujud acoustically
        if not found_boundary and islands:
            span_islands = [
                isl for isl in islands
                if isl[1] > surah_start_ms and isl[0] < next_f_start
            ]
            if len(span_islands) >= 2:
                kept_idx = prune_transition_islands(span_islands, next_f_start)
                if kept_idx:
                    # Keep up to the end of the first contiguous recitation block
                    rakahs_in_span = group_rakahs_acoustic(span_islands, kept_idx)
                    if rakahs_in_span:
                        surah_end_ms = min(next_f_start, rakahs_in_span[0][-1][1])

        if surah_end_ms - surah_start_ms >= 3000:
            surah_text = " ".join(t["raw"] for t in tokens[first_surah_idx:min(surah_end_tok_idx, first_surah_idx + 60)])
            info = recognizer.identify_surah(surah_text, exclude_fatiha=True)
            s_name = info["name_ar"] if info.get("confidence", 0.0) >= 0.58 else ""

            all_fatiha.append((int(f_start_ms), int(surah_start_ms)))
            all_surah.append((int(surah_start_ms), int(surah_end_ms)))
            all_full.append((int(f_start_ms), int(surah_end_ms)))
            surah_names.append(s_name)

            logger.info(
                f"  Rakah {len(all_surah)}: Fatiha {f_start_ms/1000:.2f}-{surah_start_ms/1000:.2f}s | "
                f"Surah {surah_start_ms/1000:.2f}-{surah_end_ms/1000:.2f}s"
                + (f" [{s_name}]" if s_name else "")
            )
        else:
            logger.warning(f"  Skipping anchor at {f_start_ms/1000:.1f}s: surah segment too short")

    return all_fatiha, all_surah, all_full, surah_names


# ═══════════════════════════════════════════════════════════════
#   MAIN PROCESSOR CLASS
# ═══════════════════════════════════════════════════════════════

class PrayerProcessor:
    def __init__(self, settings: dict = None):
        s = settings or {}
        self.quality = s.get("quality", "high")
        self.remove_fatiha = s.get("remove_fatiha", True)
        self.silence_gap = float(s.get("silence_gap", 0.8))
        self.sensitivity = s.get("sensitivity", "normal")
        self.allow_ai = bool(s.get("allow_ai", True))
        self.ml_enabled = s.get("ml_enabled")  # None = read DB config dynamically
        self.ml_blend_weight = s.get("ml_blend_weight")  # None = read DB config dynamically
        self.enforce_telegram_limit = bool(s.get("enforce_telegram_limit", True))
        raw_fmt = str(s.get("output_format", "mp3") or "mp3").strip().lower()
        self.output_format = raw_fmt if raw_fmt in OUTPUT_FORMAT_PRESETS else "mp3"
        self.output_ext = OUTPUT_FORMAT_PRESETS[self.output_format]["ext"]
        self.bitrate = QUALITY_PRESETS.get(self.quality, QUALITY_PRESETS["high"])["bitrate"]
        self._active_tmp_dir = ""
        self.last_run_meta = {
            "duration_sec": 0.0,
            "kept_sec": 0.0,
            "rakahs_detected": 0,
            "engine_used": "acoustic",
            "surahs": [],
            "fatiha_ranges": [],
            "surah_ranges": [],
            "waveform_peaks": [],
            "features_snapshot": {},
        }

    def _get_tmp_dir(self) -> str:
        if self._active_tmp_dir and os.path.isdir(self._active_tmp_dir):
            return self._active_tmp_dir
        os.makedirs(DOWNLOADS_DIR, exist_ok=True)
        return DOWNLOADS_DIR

    def _enter_tmp_scope(self) -> str:
        d = tempfile.mkdtemp(prefix="naqaa_proc_")
        self._active_tmp_dir = d
        return d

    def _exit_tmp_scope(self, tmp_dir: str):
        if self._active_tmp_dir == tmp_dir:
            self._active_tmp_dir = ""
        if tmp_dir and os.path.isdir(tmp_dir):
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def _effective_ml_weight(self) -> float:
        enabled = bool(db.get_config("ml_enabled", True)) if self.ml_enabled is None else bool(self.ml_enabled)
        if not enabled:
            return 0.0
        raw_w = db.get_config("ml_blend_weight", 0.45) if self.ml_blend_weight is None else self.ml_blend_weight
        return max(0.0, min(1.0, float(raw_w)))

    def _maybe_limit_output(self, filepath: str) -> list:
        if self.enforce_telegram_limit:
            return self._enforce_telegram_limit(filepath)
        return [filepath]

    # ── FFmpeg helpers ──

    def _get_duration_ms(self, filepath: str) -> float:
        cmd = [
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration", "-of",
            "default=noprint_wrappers=1:nokey=1", filepath,
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=30)
            return float(res.stdout.strip()) * 1000.0
        except Exception:
            return 0.0

    def _resolve_target_bitrate(self, filepath: str) -> str:
        """
        Avoid needlessly inflating low-bitrate sources (e.g., 128k -> 320k)
        while respecting user quality limits and lossless inputs.
        """
        try:
            req_kbps = int(str(self.bitrate).rstrip("kK"))
        except ValueError:
            req_kbps = 192

        src_kbps = 0
        try:
            res = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-select_streams", "a:0",
                    "-show_entries", "stream=bit_rate", "-of",
                    "default=noprint_wrappers=1:nokey=1", filepath,
                ],
                capture_output=True, text=True, timeout=5,
            )
            val = res.stdout.strip()
            if val.isdigit() and int(val) > 0:
                src_kbps = int(val) // 1000
        except Exception:
            pass

        if src_kbps <= 0 and os.path.exists(filepath):
            dur_ms = self._get_duration_ms(filepath)
            if dur_ms > 0:
                src_kbps = int((os.path.getsize(filepath) * 8.0) / (dur_ms / 1000.0) / 1000.0)

        if 0 < src_kbps < 400:
            cap = min(req_kbps, max(128, src_kbps + 32))
            for step in (128, 160, 192, 256, 320):
                if step >= cap:
                    return f"{min(step, req_kbps)}k"
        return f"{req_kbps}k"

    def _extract_acoustic_map(self, filepath: str, total_ms: float) -> tuple:
        """Stream 8kHz mono s16le PCM from FFmpeg and extract (frame_db, islands)."""
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-i", filepath, "-vn",
            "-ac", "1", "-ar", str(SAMPLE_RATE),
            "-f", "s16le", "pipe:1",
        ]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        def _chunk_iter():
            try:
                while True:
                    chunk = proc.stdout.read(32768)
                    if not chunk:
                        break
                    yield chunk
            finally:
                if proc.stdout:
                    proc.stdout.close()

        frame_db = compute_frame_db_from_pcm_chunks(_chunk_iter(), SAMPLE_RATE, FRAME_MS, HOP_MS)
        stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        if proc.stderr:
            proc.stderr.close()
        ret = proc.wait()
        if ret != 0:
            logger.warning(f"Acoustic PCM extraction returned {ret}: {stderr_out[:200]}")

        actual_ms = int(total_ms) if total_ms > 0 else len(frame_db) * HOP_MS
        islands = frames_to_islands(frame_db, HOP_MS, actual_ms)
        logger.info(f"  Acoustic map: {len(frame_db)} frames, {len(islands)} speech islands")
        return frame_db, islands

    def _transcribe_dual(self, filepath: str, start_ms: int = 0, end_ms: int = 0) -> dict:
        """Transcribe a chunk using Groq Whisper with fast two-stage FFmpeg seek."""
        api_key = os.environ.get("GROQ_API_KEY", "").strip()
        if not api_key:
            return {"segments": [], "words": []}

        temp_path = os.path.join(self._get_tmp_dir(), f"whisper_{uuid.uuid4().hex[:8]}.mp3")
        try:
            start_s = max(0.0, start_ms / 1000.0)
            pre_s = max(0.0, start_s - 3.0)
            fine_s = start_s - pre_s

            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
            if pre_s > 0:
                cmd += ["-ss", f"{pre_s:.3f}"]
            cmd += ["-i", filepath]
            if fine_s > 0:
                cmd += ["-ss", f"{fine_s:.3f}"]
            if end_ms > start_ms:
                cmd += ["-t", f"{(end_ms - start_ms) / 1000.0:.3f}"]
            cmd += ["-vn", "-b:a", "48k", "-ac", "1", "-ar", "16000", temp_path]
            subprocess.run(cmd, capture_output=True, check=True, timeout=120)

            import requests

            with open(temp_path, "rb") as f:
                files_dict = {"file": ("audio.mp3", f, "audio/mpeg")}
                form_data = [
                    ("model", "whisper-large-v3"),
                    ("language", "ar"),
                    ("response_format", "verbose_json"),
                    ("timestamp_granularities[]", "segment"),
                    ("timestamp_granularities[]", "word"),
                    ("prompt", "بسم الله الرحمن الرحيم الحمد لله رب العالمين الرحمن الرحيم مالك يوم الدين إياك نعبد وإياك نستعين اهدنا الصراط المستقيم صراط الذين أنعمت عليهم غير المغضوب عليهم ولا الضالين آمين الله أكبر سمع الله لمن حمده ربنا ولك الحمد"),
                ]
                headers = {"Authorization": f"Bearer {api_key}"}
                resp = requests.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    headers=headers,
                    files=files_dict,
                    data=form_data,
                    timeout=120,
                )

            if resp.status_code != 200:
                logger.warning(f"  Groq API HTTP {resp.status_code}: {resp.text[:300]}")
                return {"segments": [], "words": []}

            result = resp.json()
            segs = result.get("segments", [])
            words = result.get("words", [])
            logger.info(f"  Whisper: {len(segs)} segments, {len(words)} words")
            return {"segments": segs, "words": words}

        except Exception as e:
            logger.warning(f"  Whisper transcription failed: {e}")
            return {"segments": [], "words": []}
        finally:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass

    # ── Pipelines ──

    def _run_pipeline(self, filepath: str) -> tuple:
        """
        Run Hybrid AI+Acoustic pipeline if GROQ_API_KEY is available,
        automatically falling back to ML+Acoustic pipeline if missing or empty.
        Returns: (fatiha_ranges, surah_ranges, full_ranges, surah_names, acoustic_ctx)
        """
        total_ms = self._get_duration_ms(filepath)
        if not total_ms:
            return [], [], [], [], None

        frame_db, islands = self._extract_acoustic_map(filepath, total_ms)
        noise_floor_db, _, speech_p85_db = _estimate_thresholds(frame_db) if frame_db else (-45.0, -30.0, -15.0)
        peaks = compute_waveform_peaks(frame_db, bars=64) if frame_db else []
        acoustic_ctx = {
            "frame_db": frame_db,
            "islands": islands,
            "total_ms": int(total_ms),
            "noise_floor_db": round(noise_floor_db, 2),
            "speech_p85_db": round(speech_p85_db, 2),
            "waveform_peaks": peaks,
        }

        ml_weight = self._effective_ml_weight()

        use_ai = _has_groq_key() and self.allow_ai and bool(db.get_config("allow_ai", True))
        logger.info(f"=== PIPELINE START (duration: {total_ms/1000:.1f}s, AI: {'YES' if use_ai else 'NO'}, ML: {'ON' if ml_weight > 0 else 'OFF'}) ===")

        if use_ai:
            chunk_duration_ms = 10 * 60 * 1000
            all_words = []
            all_segments = []
            for chunk_start in range(0, int(total_ms), chunk_duration_ms):
                chunk_end = min(chunk_start + chunk_duration_ms, int(total_ms))
                logger.info(f"  Transcribing chunk {chunk_start/1000:.0f}-{chunk_end/1000:.0f}s...")
                res = self._transcribe_dual(filepath, chunk_start, chunk_end)
                offset = chunk_start / 1000.0
                for s in res["segments"]:
                    s["start"] = s.get("start", 0) + offset
                    s["end"] = s.get("end", 0) + offset
                    all_segments.append(s)
                for w in res["words"]:
                    w["start"] = w.get("start", 0) + offset
                    w["end"] = w.get("end", 0) + offset
                    all_words.append(w)

            if all_words or all_segments:
                fatiha, surah, full, s_names = hybrid_segment_prayer(
                    all_words, all_segments, islands, frame_db, HOP_MS, int(total_ms)
                )
                if full:
                    snapshot = {}
                    # Collect acoustic feature snapshot so Groq AI acts as ML Teacher
                    _, _, _ = self._run_acoustic_pipeline(
                        frame_db, islands, int(total_ms),
                        ml_weight=ml_weight, collector=snapshot,
                    )
                    self.last_run_meta = {
                        "duration_sec": round(total_ms / 1000.0, 2),
                        "kept_sec": round(sum(max(0, e - s) for s, e in full) / 1000.0, 2),
                        "rakahs_detected": len(full),
                        "engine_used": "hybrid_ai",
                        "surahs": [n for n in s_names if n],
                        "fatiha_ranges": fatiha,
                        "surah_ranges": surah,
                        "noise_floor_db": acoustic_ctx["noise_floor_db"],
                        "speech_p85_db": acoustic_ctx["speech_p85_db"],
                        "waveform_peaks": peaks,
                        "features_snapshot": snapshot,
                    }
                    return fatiha, surah, full, s_names, acoustic_ctx
                logger.warning("  Hybrid AI found 0 rakahs; falling back to ML+Acoustic Engine...")

        snapshot = {}
        fatiha, surah, full = self._run_acoustic_pipeline(
            frame_db, islands, int(total_ms),
            ml_weight=ml_weight, collector=snapshot,
        )
        self.last_run_meta = {
            "duration_sec": round(total_ms / 1000.0, 2),
            "kept_sec": round(sum(max(0, e - s) for s, e in full) / 1000.0, 2),
            "rakahs_detected": len(full),
            "engine_used": "ml_acoustic" if ml_weight > 0 else "acoustic",
            "surahs": [],
            "fatiha_ranges": fatiha,
            "surah_ranges": surah,
            "noise_floor_db": acoustic_ctx["noise_floor_db"],
            "speech_p85_db": acoustic_ctx["speech_p85_db"],
            "waveform_peaks": peaks,
            "features_snapshot": snapshot,
        }
        return fatiha, surah, full, [""] * len(full), acoustic_ctx

    def _run_acoustic_pipeline(self, frame_db: list, islands: list, total_ms: int,
                               ml_weight: float = None, collector: dict = None) -> tuple:
        """ML + Adaptive Acoustic Prayer Segmentation (zero API keys needed)."""
        if ml_weight is None:
            ml_weight = self._effective_ml_weight()

        logger.info(f"=== ML+ACOUSTIC PRAYER SEGMENTATION (ml_weight={ml_weight:.2f}, sens={self.sensitivity}) ===")
        if not islands:
            return [], [], [(0, total_ms)]

        kept_idx = prune_transition_islands(
            islands, total_ms,
            frame_db=frame_db, hop_ms=HOP_MS,
            ml_weight=ml_weight, sensitivity=self.sensitivity, collector=collector,
        )
        if not kept_idx:
            logger.info("  All islands looked short; keeping full audio safely")
            return [], [], [(0, total_ms)]

        rakah_groups = group_rakahs_acoustic(
            islands, kept_idx, ml_weight=ml_weight, collector=collector,
        )
        # Split edited YouTube prayer compilations where Ruku/Sujud silences were trimmed out
        expanded_groups = []
        for grp in rakah_groups:
            split_grps = split_edited_taraweeh_group(grp)
            expanded_groups.extend(split_grps)
        rakah_groups = expanded_groups

        # Keep ML collector synchronized with post-expansion groups so user feedback &
        # teacher distillation never receive stale pre-split all-negative labels.
        if collector is not None:
            kept_spans = {(s, e) for grp in rakah_groups for (s, e) in grp}
            for item in collector.get("islands", []):
                item["predicted_transition"] = (item["start_ms"], item["end_ms"]) not in kept_spans

            existing_bnds = collector.setdefault("boundaries", [])
            bnd_by_ends = {(b["prev_end"], b["cur_start"]): b for b in existing_bnds}
            for b in existing_bnds:
                b["chosen"] = False
            for r_i in range(len(rakah_groups) - 1):
                prev_end_ms = rakah_groups[r_i][-1][1]
                cur_start_ms = rakah_groups[r_i + 1][0][0]
                if (prev_end_ms, cur_start_ms) in bnd_by_ends:
                    bnd_by_ends[(prev_end_ms, cur_start_ms)]["chosen"] = True
                elif len(existing_bnds) < 100:
                    pruned_between = 0
                    max_g = 0
                    sil_sum = 0
                    cursor = prev_end_ms
                    for s_i, e_i in islands:
                        if s_i >= prev_end_ms and e_i <= cur_start_ms:
                            pruned_between += 1
                            g = max(0, s_i - cursor)
                            sil_sum += g
                            if g > max_g:
                                max_g = g
                            cursor = e_i
                    g_last = max(0, cur_start_ms - cursor)
                    sil_sum += g_last
                    if g_last > max_g:
                        max_g = g_last
                    prev_block_dur = rakah_groups[r_i][-1][1] - rakah_groups[r_i][0][0]
                    existing_bnds.append({
                        "prev_end": prev_end_ms,
                        "cur_start": cur_start_ms,
                        "features": extract_boundary_features(
                            cur_start_ms - prev_end_ms,
                            pruned_between,
                            max_g,
                            sil_sum,
                            prev_block_dur,
                        ),
                        "chosen": True,
                    })

        logger.info(f"  Engine isolated {len(rakah_groups)} rakah block(s)")

        # Check which Rakahs ended right at a boundary without an already-pruned Takbeer island
        island_idx_by_end = {e: idx for idx, (_, e) in enumerate(islands)}

        all_fatiha = []
        all_surah = []
        all_full = []

        for r_idx, group in enumerate(rakah_groups):
            r_start = group[0][0]
            r_end = group[-1][1]
            if r_end - r_start < 3000:
                continue

            # If another Rakah follows AND no separate Takbeer island was already pruned after r_end,
            # inspect the last ~4s for a breath dip before an attached Ruku Takbeer.
            if r_idx + 1 < len(rakah_groups):
                next_r_start = rakah_groups[r_idx + 1][0][0]
                end_isl_i = island_idx_by_end.get(r_end)
                next_isl_i = island_idx_by_end.get(rakah_groups[r_idx + 1][0][1])
                had_separate_takbeer = False
                if end_isl_i is not None and end_isl_i + 1 < len(islands):
                    nxt_s, nxt_e = islands[end_isl_i + 1]
                    if nxt_e <= next_r_start and (nxt_e - nxt_s) <= 4500:
                        had_separate_takbeer = True
                if not had_separate_takbeer and (next_r_start - r_end) >= 1400:
                    r_end = trim_attached_tail_takbeer(r_start, r_end, frame_db, HOP_MS)

            split_ms = find_fatiha_split_acoustic(
                group, frame_db, HOP_MS,
                ml_weight=ml_weight, sensitivity=self.sensitivity, collector=collector,
            )
            all_full.append((r_start, r_end))
            if split_ms > r_start + 3000 and r_end - split_ms >= 3000:
                all_fatiha.append((r_start, split_ms))
                all_surah.append((split_ms, r_end))
                logger.info(
                    f"  Rakah {r_idx+1}: Fatiha {r_start/1000:.2f}-{split_ms/1000:.2f}s | "
                    f"Surah {split_ms/1000:.2f}-{r_end/1000:.2f}s"
                )
            else:
                all_surah.append((r_start, r_end))
                logger.info(f"  Rakah {r_idx+1}: Full block {r_start/1000:.2f}-{r_end/1000:.2f}s (no Fatiha split)")

        return all_fatiha, all_surah, all_full

    # ═══════════════════════════════════════════════════════════════
    #   PUBLIC PROCESSING MODES (API for bot.py)
    # ═══════════════════════════════════════════════════════════════

    def process_recitation_only(self, filepath: str, title: str,
                                output_dir: str, merged: bool = True) -> list:
        """Extract Surah recitations (removing Fatiha if enabled, Takbeers, Ruku, Sujud)."""
        os.makedirs(output_dir, exist_ok=True)
        tmp_dir = self._enter_tmp_scope()
        try:
            _, surah, full, surah_names, ctx = self._run_pipeline(filepath)

            if not full:
                total_ms = self._get_duration_ms(filepath)
                if total_ms <= 0:
                    raise RuntimeError("تعذر قراءة الملف الصوتي؛ تأكد من سلامته وأنه غير تالف.")
                return self._export_single(filepath, title, output_dir, "تلاوة")

            if self.remove_fatiha and surah:
                keep = surah
            else:
                keep = full

            self.last_run_meta["mode"] = "merged" if merged else "separate"
            self.last_run_meta["remove_fatiha_applied"] = bool(
                self.remove_fatiha and surah and self.last_run_meta.get("fatiha_ranges")
            )
            self.last_run_meta["kept_sec"] = round(sum(max(0, e - s) for s, e in keep) / 1000.0, 2)
            return self._build_output(filepath, keep, surah_names, title, output_dir, merged, "تلاوة", ctx)
        finally:
            self._exit_tmp_scope(tmp_dir)

    def process_full_auto(self, filepath: str, title: str,
                          output_dir: str, merged: bool = True) -> list:
        return self.process_recitation_only(filepath, title, output_dir, merged)

    def process_split_rakahs(self, filepath: str, title: str, output_dir: str) -> list:
        """
        Split into complete Rakahs (Fatiha + Surah), removing Ruku/Sujud/Takbeers.
        Always preserves Al-Fatiha as explicitly advertised by 'كل ركعة كاملة (فاتحة + سورة)'.
        """
        os.makedirs(output_dir, exist_ok=True)
        tmp_dir = self._enter_tmp_scope()
        try:
            _, _, full, surah_names, ctx = self._run_pipeline(filepath)

            if not full:
                total_ms = self._get_duration_ms(filepath)
                if total_ms <= 0:
                    raise RuntimeError("تعذر قراءة الملف الصوتي؛ تأكد من سلامته وأنه غير تالف.")
                return self._export_single(filepath, title, output_dir, "ركعة")

            self.last_run_meta["mode"] = "rakahs"
            self.last_run_meta["remove_fatiha_applied"] = False
            self.last_run_meta["kept_sec"] = round(sum(max(0, e - s) for s, e in full) / 1000.0, 2)
            return self._build_output(filepath, full, surah_names, title, output_dir, False, "الركعة", ctx)
        finally:
            self._exit_tmp_scope(tmp_dir)

    def process_clean(self, filepath: str, title: str, output_dir: str) -> list:
        """Clean and loudness-normalize the audio file."""
        os.makedirs(output_dir, exist_ok=True)
        tmp_dir = self._enter_tmp_scope()
        try:
            total_ms = self._get_duration_ms(filepath)
            if total_ms <= 0:
                raise RuntimeError("تعذر قراءة الملف الصوتي؛ تأكد من سلامته وأنه غير تالف.")
            dur_s = round(total_ms / 1000.0, 2)
            frame_db = []
            if os.path.isfile(filepath) and total_ms <= 300_000:
                frame_db, _ = self._extract_acoustic_map(filepath, total_ms)
            noise_floor_db, _, speech_p85_db = _estimate_thresholds(frame_db) if frame_db else (-45.0, -30.0, -15.0)
            peaks = compute_waveform_peaks(frame_db, bars=64) if frame_db else []
            self.last_run_meta = {
                "mode": "clean",
                "remove_fatiha_applied": False,
                "duration_sec": dur_s,
                "kept_sec": dur_s,
                "rakahs_detected": 0,
                "engine_used": "ffmpeg_clean",
                "surahs": [],
                "fatiha_ranges": [],
                "surah_ranges": [],
                "noise_floor_db": round(noise_floor_db, 2),
                "speech_p85_db": round(speech_p85_db, 2),
                "waveform_peaks": peaks,
                "features_snapshot": {},
            }
            return self._export_single(filepath, title, output_dir, "صوت_نظيف")
        finally:
            self._exit_tmp_scope(tmp_dir)

    def process_custom_trim(self, filepath: str, title: str, output_dir: str,
                            ranges: list, merged: bool = True,
                            denoise: bool = True, normalize_loudness: bool = True) -> list:
        """
        On-demand custom audio trimming: cut and export one or more exact
        user-specified time ranges (merged into one file or separate clips)
        with optional denoising and EBU R128 loudness normalization.
        """
        os.makedirs(output_dir, exist_ok=True)
        tmp_dir = self._enter_tmp_scope()
        try:
            total_ms = self._get_duration_ms(filepath)
            if total_ms <= 0:
                raise RuntimeError("تعذر قراءة الملف الصوتي؛ تأكد من سلامته وأنه غير تالف.")

            norm_stats = {}
            norm_ranges = normalize_trim_ranges(ranges, int(round(total_ms)), stats=norm_stats)
            if not norm_ranges:
                dur_disp = int(round(total_ms / 1000.0))
                raise RuntimeError(
                    f"نطاقات القص المحددة تقع خارج مدة التسجيل ({dur_disp // 60:02d}:{dur_disp % 60:02d}) أو أقصر من 0.3 ثانية."
                )

            kept_ms = sum(e - s for s, e in norm_ranges)
            dur_s = round(total_ms / 1000.0, 2)
            safe_title = self._safe(title)
            date = datetime.now().strftime("%Y-%m-%d")
            codec_args = self._resolve_codec_args(filepath)

            if merged or len(norm_ranges) == 1:
                parts_name = [p for p in (safe_title, "قص_مخصص", date) if p]
                out_path = os.path.join(output_dir, f"{'_'.join(parts_name)}{self.output_ext}")
                if os.path.exists(out_path):
                    out_path = os.path.join(output_dir, f"{'_'.join(parts_name)}_{uuid.uuid4().hex[:4]}{self.output_ext}")
                ok = self._export_ranges_single_pass(
                    filepath, norm_ranges, out_path,
                    gap_s=self.silence_gap if len(norm_ranges) > 1 else 0.0,
                    denoise=denoise,
                    normalize_loudness=normalize_loudness,
                    total_ms=total_ms,
                )
                results = self._maybe_limit_output(out_path) if ok else []
            else:
                out_paths = []
                for idx, _ in enumerate(norm_ranges):
                    name_parts = [p for p in (safe_title, f"مقطع_{idx + 1}", date) if p]
                    op = os.path.join(output_dir, f"{'_'.join(name_parts)}{self.output_ext}")
                    if os.path.exists(op):
                        op = os.path.join(output_dir, f"{'_'.join(name_parts)}_{uuid.uuid4().hex[:4]}{self.output_ext}")
                    out_paths.append(op)

                results = []
                for b_start in range(0, len(norm_ranges), 8):
                    done = self._extract_batch_to_files(
                        filepath,
                        norm_ranges[b_start:b_start + 8],
                        out_paths[b_start:b_start + 8],
                        codec_args=codec_args,
                        apply_loudnorm=normalize_loudness,
                        denoise=denoise,
                        total_ms=total_ms,
                    )
                    for op in done:
                        results.extend(self._maybe_limit_output(op))

            # Avoid decoding multi-hour originals just to draw UI waveform peaks
            frame_db = []
            if total_ms <= 300_000:
                frame_db, _ = self._extract_acoustic_map(filepath, total_ms)
            elif results and os.path.isfile(results[0]) and kept_ms <= 300_000:
                frame_db, _ = self._extract_acoustic_map(results[0], float(kept_ms))
            noise_floor_db, _, speech_p85_db = _estimate_thresholds(frame_db) if frame_db else (-45.0, -30.0, -15.0)
            peaks = compute_waveform_peaks(frame_db, bars=64) if frame_db else []

            self.last_run_meta = {
                "mode": "custom",
                "custom_merged": bool(merged),
                "remove_fatiha_applied": False,
                "clamped_count": int(norm_stats.get("clamped_count", 0)),
                "dropped_count": int(norm_stats.get("dropped_count", 0)),
                "duration_sec": dur_s,
                "kept_sec": round(kept_ms / 1000.0, 2),
                "rakahs_detected": len(norm_ranges),
                "engine_used": "custom_trim",
                "surahs": [f"مقطع {i + 1}" for i in range(len(norm_ranges))],
                "fatiha_ranges": [],
                "surah_ranges": norm_ranges,
                "noise_floor_db": round(noise_floor_db, 2),
                "speech_p85_db": round(speech_p85_db, 2),
                "waveform_peaks": peaks,
                "features_snapshot": {},
            }
            return results
        finally:
            self._exit_tmp_scope(tmp_dir)

    # ═══════════════════════════════════════════════════════════════
    #   SAMPLE-ACCURATE FFMPEG EXPORT & TELEGRAM SIZE HANDLING
    # ═══════════════════════════════════════════════════════════════

    def _extract_single_segment_fast(self, filepath: str, s_ms: int, e_ms: int, out_path: str,
                                     codec_args: list, apply_loudnorm: bool = False,
                                     denoise: bool = True, raw_pcm: bool = False,
                                     total_ms: float = 0.0,
                                     fade_in_s: float = FADE_IN_S,
                                     fade_out_s: float = FADE_OUT_S) -> bool:
        """
        Extract a single segment using fast two-stage input seeking (`-ss pre_s -i`)
        followed by sample-accurate `atrim` in O(1) RAM (no `asplit` full-file buffering).
        Falls back gracefully without `afftdn` and/or `loudnorm` if a filter fails.
        """
        s_s = max(0.0, s_ms / 1000.0)
        e_s = max(s_s + 0.05, e_ms / 1000.0)
        if total_ms > 0:
            max_s = total_ms / 1000.0
            s_s = min(s_s, max(0.0, max_s - 0.05))
            e_s = min(max_s, max(s_s + 0.05, e_s))
        dur_s = e_s - s_s
        if dur_s < 0.05:
            return False

        pre_s = max(0.0, s_s - 3.0) if s_s > 5.0 else 0.0
        fine_s = max(0.0, s_s - pre_s)
        fine_e = fine_s + dur_s
        fi = min(fade_in_s, dur_s / 4.0)
        fo = min(fade_out_s, dur_s / 4.0)
        fo_start = max(0.0, dur_s - fo)
        avail = _get_available_filters()

        attempts = [(bool(denoise), bool(apply_loudnorm))]
        if denoise:
            attempts.append((False, bool(apply_loudnorm)))
        if apply_loudnorm:
            attempts.append((False, False))

        last_err = None
        for use_dn, use_ln in attempts:
            af_parts = [
                f"atrim=start={fine_s:.3f}:end={fine_e:.3f}",
                "asetpts=PTS-STARTPTS",
                f"aformat=sample_rates={EXPORT_SAMPLE_RATE}:channel_layouts=stereo",
            ]
            if not avail or "highpass" in avail:
                af_parts.append("highpass=f=80")
            if use_dn and (not avail or "afftdn" in avail):
                af_parts.append("afftdn=nf=-25")
            if fi >= 0.01:
                af_parts.append(f"afade=t=in:st=0:d={fi:.3f}")
            if fo >= 0.01:
                af_parts.append(f"afade=t=out:st={fo_start:.3f}:d={fo:.3f}")
            if use_ln and dur_s >= 3.0 and (not avail or "loudnorm" in avail):
                af_parts.append("loudnorm=I=-16:TP=-1.5:LRA=11")

            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
            if pre_s > 0:
                cmd += ["-ss", f"{pre_s:.3f}"]
            cmd += ["-i", filepath, "-vn", "-af", ",".join(af_parts)]
            if raw_pcm:
                cmd += ["-f", "s16le", "-ac", str(EXPORT_CHANNELS), "-ar", str(EXPORT_SAMPLE_RATE), out_path]
            else:
                cmd += [*codec_args, out_path]
            try:
                subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=180)
                if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                    return True
            except Exception as e:
                last_err = e
                if os.path.exists(out_path):
                    try:
                        os.remove(out_path)
                    except OSError:
                        pass
                logger.warning(
                    "Segment FFmpeg failed (dn=%s, ln=%s, %s); retrying fallback if available",
                    use_dn, use_ln, type(e).__name__,
                )
        if last_err is not None:
            logger.error("Segment FFmpeg extraction failed after fallbacks: %s", last_err)
        return False

    def _extract_batch_to_files(self, filepath: str, ranges: list, out_paths: list,
                                codec_args: list, apply_loudnorm: bool = False,
                                denoise: bool = True, total_ms: float = 0.0,
                                fade_in_s: float = FADE_IN_S,
                                fade_out_s: float = FADE_OUT_S) -> list:
        """
        Extract segments using two-stage fast seeking per segment so memory stays O(1)
        even for multi-hour recordings without full-file `asplit` buffering.
        """
        if not ranges or len(ranges) != len(out_paths):
            return []
        done = []
        for (s_ms, e_ms), op in zip(ranges, out_paths):
            ok = self._extract_single_segment_fast(
                filepath, s_ms, e_ms, op,
                codec_args=codec_args,
                apply_loudnorm=apply_loudnorm,
                denoise=denoise,
                raw_pcm=False,
                total_ms=total_ms,
                fade_in_s=fade_in_s,
                fade_out_s=fade_out_s,
            )
            if ok:
                done.append(op)
        return done

    def _resolve_codec_args(self, filepath: str) -> list:
        """Return FFmpeg codec flags matching the selected `output_format` and bitrate ceiling."""
        fmt = self.output_format
        br = self._resolve_target_bitrate(filepath)
        if fmt == "m4a":
            return ["-c:a", "aac", "-b:a", br, "-movflags", "+faststart"]
        if fmt == "opus":
            return ["-c:a", "libopus", "-b:a", br, "-vbr", "on"]
        if fmt == "flac":
            return ["-c:a", "flac", "-compression_level", "5"]
        if fmt == "wav":
            return ["-c:a", "pcm_s16le"]
        return ["-c:a", "libmp3lame", "-b:a", br]

    def _export_ranges_single_pass(self, filepath: str, ranges: list, out_path: str,
                                   gap_s: float = 0.0, denoise: bool = True,
                                   normalize_loudness: bool = True,
                                   gaps_s: list = None,
                                   total_ms: float = 0.0,
                                   fade_profiles: list = None) -> bool:
        """
        Extract and seamlessly concatenate multiple [start_ms, end_ms] ranges
        using O(1)-RAM raw stereo s16le PCM assembly (unlimited segments, zero click/drift)
        and one final streaming encode pass with optional EBU R128 loudness normalization.
        """
        if not ranges:
            return False

        codec_args = self._resolve_codec_args(filepath)
        if len(ranges) == 1:
            fi, fo = fade_profiles[0] if (fade_profiles and len(fade_profiles) == 1) else (FADE_IN_S, FADE_OUT_S)
            ok = self._extract_batch_to_files(
                filepath, ranges, [out_path],
                codec_args=codec_args,
                apply_loudnorm=normalize_loudness,
                denoise=denoise,
                total_ms=total_ms,
                fade_in_s=fi,
                fade_out_s=fo,
            )
            return bool(ok)

        tmp_dir = self._get_tmp_dir()
        part_files = []
        merged_pcm = os.path.join(tmp_dir, f"merged_{uuid.uuid4().hex[:8]}.pcm")
        try:
            for idx, (s_ms, e_ms) in enumerate(ranges):
                pf = os.path.join(tmp_dir, f"part_{uuid.uuid4().hex[:8]}.pcm")
                fi, fo = (
                    fade_profiles[idx]
                    if (fade_profiles and idx < len(fade_profiles))
                    else (FADE_IN_S, FADE_OUT_S)
                )
                ok = self._extract_single_segment_fast(
                    filepath, s_ms, e_ms, pf,
                    codec_args=[],
                    apply_loudnorm=False,
                    denoise=denoise,
                    raw_pcm=True,
                    total_ms=total_ms,
                    fade_in_s=fi,
                    fade_out_s=fo,
                )
                if not ok:
                    return False
                part_files.append(pf)

            # Bit-exact frame-aligned PCM concatenation with per-boundary gaps (zero subprocess overhead)
            with open(merged_pcm, "wb") as out_fh:
                for idx, pf in enumerate(part_files):
                    with open(pf, "rb") as in_fh:
                        shutil.copyfileobj(in_fh, out_fh, length=65536)
                    if idx < len(part_files) - 1:
                        b_gap = float(gaps_s[idx]) if (gaps_s and idx < len(gaps_s)) else float(gap_s)
                        if b_gap > 0.02:
                            zero_frames = int(round(b_gap * EXPORT_SAMPLE_RATE))
                            remaining = zero_frames * EXPORT_FRAME_BYTES
                            zero_block = b"\x00" * 65536
                            while remaining > 0:
                                write_n = min(remaining, len(zero_block))
                                out_fh.write(zero_block[:write_n])
                                remaining -= write_n

            if not os.path.exists(merged_pcm) or os.path.getsize(merged_pcm) == 0:
                return False

            total_dur_s = os.path.getsize(merged_pcm) / float(EXPORT_SAMPLE_RATE * EXPORT_FRAME_BYTES)
            avail = _get_available_filters()
            use_ln_options = (
                [True, False]
                if (normalize_loudness and total_dur_s >= 3.0 and (not avail or "loudnorm" in avail))
                else [False]
            )
            for use_ln in use_ln_options:
                cmd = [
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "s16le", "-ar", str(EXPORT_SAMPLE_RATE), "-ac", str(EXPORT_CHANNELS),
                    "-i", merged_pcm,
                ]
                if use_ln:
                    cmd += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]
                cmd += [*codec_args, out_path]
                try:
                    subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=240)
                    if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                        return True
                except Exception as e:
                    logger.warning("Merged PCM encode failed (ln=%s, %s)", use_ln, type(e).__name__)
                    if os.path.exists(out_path):
                        try:
                            os.remove(out_path)
                        except OSError:
                            pass
            return False
        except Exception as e:
            logger.error("Merged FFmpeg export failed: %s", e)
            return False
        finally:
            for pf in part_files:
                if os.path.exists(pf):
                    try:
                        os.remove(pf)
                    except OSError:
                        pass
            if os.path.exists(merged_pcm):
                try:
                    os.remove(merged_pcm)
                except OSError:
                    pass

    def _trim_segment(self, filepath: str, start_ms: int, end_ms: int) -> str:
        """Fallback single-segment exporter."""
        temp = os.path.join(self._get_tmp_dir(), f"seg_{uuid.uuid4().hex[:8]}{self.output_ext}")
        if self._export_ranges_single_pass(filepath, [(start_ms, end_ms)], temp, gap_s=0.0):
            return temp
        if os.path.exists(temp):
            try:
                os.remove(temp)
            except OSError:
                pass
        return ""

    def _build_output(self, filepath: str, segments: list, surah_names: list,
                      title: str, output_dir: str, merged: bool, label: str,
                      acoustic_ctx: dict = None) -> list:
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")
        islands = (acoustic_ctx or {}).get("islands", [])
        frame_db = (acoustic_ctx or {}).get("frame_db", [])
        total_ms = float((acoustic_ctx or {}).get("total_ms", 0.0) or 0.0)
        intra_gap_s = min(0.35, max(0.18, self.silence_gap * 0.4))

        # Compress >3.5s dead-air gaps inside each kept recitation block cleanly
        def _expand_dead_air(seg_s: int, seg_e: int) -> list:
            if islands and frame_db:
                return compress_dead_air_ranges(seg_s, seg_e, islands, frame_db, HOP_MS, max_pause_ms=3500)
            return [(seg_s, seg_e)]

        if merged:
            expanded = []
            gaps_s = []
            fade_profiles = []
            for seg_idx, (s, e) in enumerate(segments):
                subs = _expand_dead_air(s, e)
                for sub_i, rng in enumerate(subs):
                    fi = FADE_IN_S if sub_i == 0 else INTRA_FADE_IN_S
                    fo = FADE_OUT_S if sub_i == len(subs) - 1 else INTRA_FADE_OUT_S
                    expanded.append(rng)
                    fade_profiles.append((fi, fo))
                    if sub_i < len(subs) - 1:
                        gaps_s.append(intra_gap_s)
                    elif seg_idx < len(segments) - 1:
                        gaps_s.append(self.silence_gap)

            detected_surahs = [n for n in surah_names if n]
            unique_surahs = list(dict.fromkeys(detected_surahs))
            surah_tag = ""
            if len(unique_surahs) == 1:
                surah_tag = f"سورة_{self._safe(unique_surahs[0])}"
            elif 1 < len(unique_surahs) <= 3:
                surah_tag = "_".join(self._safe(n) for n in unique_surahs)

            parts_name = [p for p in (safe_title, surah_tag or label, date) if p]
            name = f"{'_'.join(parts_name)}{self.output_ext}"
            out_path = os.path.join(output_dir, name)
            if os.path.exists(out_path):
                out_path = os.path.join(output_dir, f"{'_'.join(parts_name)}_{uuid.uuid4().hex[:4]}{self.output_ext}")

            ok = self._export_ranges_single_pass(
                filepath, expanded, out_path,
                gap_s=self.silence_gap,
                gaps_s=gaps_s,
                total_ms=total_ms,
                fade_profiles=fade_profiles,
            )
            if not ok:
                return []
            return self._maybe_limit_output(out_path)

        ordered_outputs = {}
        single_batch = []
        for idx, (s, e) in enumerate(segments):
            sub_ranges = _expand_dead_air(s, e)
            s_name = surah_names[idx] if idx < len(surah_names) and surah_names[idx] else ""
            surah_tag = f"سورة_{self._safe(s_name)}" if s_name else ""

            name_parts = [p for p in (safe_title, f"{label}_{idx + 1}", surah_tag, date) if p]
            out_path = os.path.join(output_dir, f"{'_'.join(name_parts)}{self.output_ext}")
            if os.path.exists(out_path):
                out_path = os.path.join(output_dir, f"{'_'.join(name_parts)}_{uuid.uuid4().hex[:4]}{self.output_ext}")

            if len(sub_ranges) == 1:
                single_batch.append((idx, sub_ranges[0], out_path))
            else:
                sub_fades = [
                    (
                        FADE_IN_S if si == 0 else INTRA_FADE_IN_S,
                        FADE_OUT_S if si == len(sub_ranges) - 1 else INTRA_FADE_OUT_S,
                    )
                    for si in range(len(sub_ranges))
                ]
                sub_gaps = [intra_gap_s] * (len(sub_ranges) - 1)
                if self._export_ranges_single_pass(
                    filepath, sub_ranges, out_path,
                    gap_s=intra_gap_s,
                    gaps_s=sub_gaps,
                    total_ms=total_ms,
                    fade_profiles=sub_fades,
                ):
                    ordered_outputs[idx] = self._maybe_limit_output(out_path)

        codec_args = self._resolve_codec_args(filepath)
        for b_start in range(0, len(single_batch), 8):
            chunk = single_batch[b_start:b_start + 8]
            done = self._extract_batch_to_files(
                filepath,
                [rng for _, rng, _ in chunk],
                [op for _, _, op in chunk],
                codec_args=codec_args,
                apply_loudnorm=True,
                denoise=True,
                total_ms=total_ms,
            )
            done_set = set(done)
            for idx, _, op in chunk:
                if op in done_set:
                    ordered_outputs[idx] = self._maybe_limit_output(op)

        files = []
        for idx in sorted(ordered_outputs.keys()):
            files.extend(ordered_outputs[idx])
        return files

    def _export_single(self, filepath: str, title: str, output_dir: str, label: str) -> list:
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")
        parts = [p for p in (safe_title, label, date) if p]
        if not parts:
            parts = ["audio", date, uuid.uuid4().hex[:6]]
        path = os.path.join(output_dir, f"{'_'.join(parts)}{self.output_ext}")
        if os.path.exists(path):
            path = os.path.join(output_dir, f"{'_'.join(parts)}_{uuid.uuid4().hex[:4]}{self.output_ext}")

        dur_s = max(1.0, self._get_duration_ms(filepath) / 1000.0)
        codec_args = self._resolve_codec_args(filepath)
        last_err = None
        for use_dn, use_ln in ((True, True), (False, True), (False, False)):
            af = _build_clean_filters(dur_s=dur_s, denoise=use_dn, normalize_loudness=use_ln)
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", filepath, "-vn"]
            if af:
                cmd += ["-af", af]
            cmd += [*codec_args, path]
            try:
                subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=240)
                last_err = None
                break
            except Exception as e:
                last_err = e
                logger.warning("Single export failed (dn=%s, ln=%s, %s); trying fallback", use_dn, use_ln, type(e).__name__)
        if last_err is not None:
            raise last_err
        return self._maybe_limit_output(path)

    def _enforce_telegram_limit(self, filepath: str) -> list:
        try:
            sz_mb = os.path.getsize(filepath) / 1048576.0
            if sz_mb <= TELEGRAM_MAX_UPLOAD_MB:
                return [filepath]

            dur_ms = self._get_duration_ms(filepath)
            if dur_ms:
                dur_sec = dur_ms / 1000.0
                target_kbps = int((TELEGRAM_MAX_UPLOAD_MB * 8 * 1024) / dur_sec)
                if target_kbps >= 24:
                    target_kbps = min(target_kbps, 96)
                    base, _ = os.path.splitext(filepath)
                    compressed = f"{base}_c.mp3"
                    subprocess.run([
                        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-i", filepath, "-c:a", "libmp3lame",
                        "-b:a", f"{target_kbps}k", "-ac", "1",
                        compressed,
                    ], capture_output=True, check=True, timeout=180)
                    new_sz = os.path.getsize(compressed) / 1048576.0
                    if new_sz <= TELEGRAM_MAX_UPLOAD_MB:
                        os.remove(filepath)
                        new_final = f"{base}.mp3"
                        os.rename(compressed, new_final)
                        return [new_final]
                    if os.path.exists(compressed):
                        os.remove(compressed)

            parts_n = int((sz_mb // 45.0) + 1)
            seg_time = int((dur_ms / 1000.0) / parts_n) + 1 if dur_ms else 1800

            base, ext = os.path.splitext(filepath)
            pattern = f"{base}_جزء%02d{ext}"
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-i", filepath, "-f", "segment",
                "-segment_time", str(seg_time),
                "-c", "copy", pattern,
            ], capture_output=True, check=True, timeout=180)

            chunked = sorted(glob.glob(f"{base}_جزء*{ext}"))
            if chunked:
                os.remove(filepath)
                return chunked
            return [filepath]
        except Exception as e:
            logger.error(f"Telegram limit handling failed: {e}")
            return [filepath]

    @staticmethod
    def _safe(text: str) -> str:
        if not text:
            return ""
        safe = ""
        for ch in text:
            if ch.isalnum() or ch in " _-" or "\u0600" <= ch <= "\u06FF":
                safe += ch
        safe = re.sub(r'\s+', ' ', safe).strip()
        return safe[:70]
