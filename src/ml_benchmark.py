"""
Live acoustic + ML benchmark suite shared across the Telegram bot and FastAPI backend.
"""

from array import array
import math
import random
import sys

from processor import (
    HOP_MS,
    SAMPLE_RATE,
    PrayerProcessor,
    compute_frame_db_from_pcm_chunks,
    frames_to_islands,
)


def _tone_pcm(dur_ms: int, dbfs: float, noise_dbfs: float = -90.0) -> bytes:
    n = int(SAMPLE_RATE * dur_ms / 1000)
    amp = 32767.0 * (10.0 ** (dbfs / 20.0))
    noise_amp = 32767.0 * (10.0 ** (noise_dbfs / 20.0)) if noise_dbfs > -85.0 else 0.0
    rng = random.Random(77)
    arr = array("h")
    step = 2.0 * math.pi * 280.0 / SAMPLE_RATE
    for i in range(n):
        v = amp * math.sin(step * i) + (rng.uniform(-noise_amp, noise_amp) * 1.4 if noise_amp else 0.0)
        arr.append(max(-32767, min(32767, int(v))))
    if sys.byteorder != "little":
        arr.byteswap()
    return arr.tobytes()


def _silence_pcm(dur_ms: int, noise_dbfs: float = -90.0) -> bytes:
    n = int(SAMPLE_RATE * dur_ms / 1000)
    noise_amp = 32767.0 * (10.0 ** (noise_dbfs / 20.0)) if noise_dbfs > -85.0 else 0.0
    rng = random.Random(99)
    arr = array("h")
    for _ in range(n):
        v = int(rng.uniform(-noise_amp, noise_amp) * 1.4) if noise_amp else 0
        arr.append(max(-32767, min(32767, v)))
    if sys.byteorder != "little":
        arr.byteswap()
    return arr.tobytes()


def run_ml_benchmark() -> list:
    """Run multi-scenario acoustic+ML verification tests and return result entries."""
    scenarios = [
        ("صلاة نظيفة (ركعتان + الحروف المقطعة)", -90.0, -12.0),
        ("مسجد بضجيج مكيف (-22 dB)", -22.0, -10.0),
    ]
    results = []
    proc = PrayerProcessor({"remove_fatiha": True})

    for label, noise_db, voice_db in scenarios:
        parts = [
            _tone_pcm(1000, voice_db, noise_db), _silence_pcm(500, noise_db),
            _tone_pcm(20000, voice_db, noise_db), _silence_pcm(1400, noise_db),
            _tone_pcm(1200, voice_db, noise_db), _silence_pcm(1700, noise_db),
            _tone_pcm(28000, voice_db, noise_db),
            _silence_pcm(400, noise_db), _tone_pcm(1000, voice_db, noise_db), _silence_pcm(5000, noise_db),
            _tone_pcm(2600, voice_db, noise_db), _silence_pcm(2000, noise_db),
            _tone_pcm(1000, voice_db, noise_db), _silence_pcm(5000, noise_db),
            _tone_pcm(1000, voice_db, noise_db), _silence_pcm(2000, noise_db),
            _tone_pcm(1000, voice_db, noise_db), _silence_pcm(5000, noise_db),
            _tone_pcm(1000, voice_db, noise_db), _silence_pcm(500, noise_db),
            _tone_pcm(19000, voice_db, noise_db), _silence_pcm(1400, noise_db),
            _tone_pcm(26000, voice_db, noise_db),
            _silence_pcm(400, noise_db), _tone_pcm(1000, voice_db, noise_db), _silence_pcm(6000, noise_db),
        ]
        pcm = b"".join(parts)
        total_ms = int(len(pcm) / 2 / SAMPLE_RATE * 1000)
        chunks = [pcm[i:i + 16384] for i in range(0, len(pcm), 16384)]
        fdb = compute_frame_db_from_pcm_chunks(chunks, SAMPLE_RATE, 40, HOP_MS)
        isl = frames_to_islands(fdb, HOP_MS, total_ms)
        fatiha, surah, full = proc._run_acoustic_pipeline(fdb, isl, total_ms)
        ok = (
            len(full) == 2
            and len(fatiha) == 2
            and len(surah) == 2
            and 20500 <= surah[0][0] <= 23200
        )
        results.append({
            "name": label,
            "ok": ok,
            "rakahs": len(full),
            "surah_dur": [round((e - s) / 1000.0, 1) for s, e in surah],
        })
    return results
