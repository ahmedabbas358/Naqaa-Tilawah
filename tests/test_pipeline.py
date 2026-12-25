import ast
from array import array
import math
import os
import py_compile
import random
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

_TMP_TEST_DIR = tempfile.mkdtemp(prefix="naqaa_pipe_")
os.environ.setdefault("DB_PATH", os.path.join(_TMP_TEST_DIR, "pipe_bot.db"))
os.environ.setdefault("ML_WEIGHTS_PATH", os.path.join(_TMP_TEST_DIR, "pipe_weights.json"))

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from ai_recognizer import AIRecognizer
from processor import (
    HOP_MS,
    SAMPLE_RATE,
    PrayerProcessor,
    compute_frame_db_from_pcm_chunks,
    find_fatiha_split_acoustic,
    frames_to_islands,
    group_rakahs_acoustic,
    hybrid_segment_prayer,
    prune_transition_islands,
    trim_attached_tail_takbeer,
)


def _tone_pcm(dur_ms: int, dbfs: float, freq: float = 280.0, noise_dbfs: float = -90.0) -> bytes:
    """Generate signed 16-bit LE mono PCM audio at SAMPLE_RATE."""
    n = int(SAMPLE_RATE * dur_ms / 1000)
    amp = 32767.0 * (10.0 ** (dbfs / 20.0))
    noise_amp = 32767.0 * (10.0 ** (noise_dbfs / 20.0)) if noise_dbfs > -85.0 else 0.0
    rng = random.Random(42)
    arr = array("h")
    two_pi_f = 2.0 * math.pi * freq / SAMPLE_RATE
    for i in range(n):
        val = amp * math.sin(two_pi_f * i)
        if noise_amp > 0:
            val += rng.uniform(-noise_amp, noise_amp) * 1.4
        val = max(-32767, min(32767, int(val)))
        arr.append(val)
    if sys.byteorder != "little":
        arr.byteswap()
    return arr.tobytes()


def _silence_pcm(dur_ms: int, noise_dbfs: float = -90.0) -> bytes:
    n = int(SAMPLE_RATE * dur_ms / 1000)
    noise_amp = 32767.0 * (10.0 ** (noise_dbfs / 20.0)) if noise_dbfs > -85.0 else 0.0
    rng = random.Random(101)
    arr = array("h")
    for _ in range(n):
        val = int(rng.uniform(-noise_amp, noise_amp) * 1.4) if noise_amp > 0 else 0
        arr.append(max(-32767, min(32767, val)))
    if sys.byteorder != "little":
        arr.byteswap()
    return arr.tobytes()


def _build_realistic_prayer_pcm(noise_dbfs: float = -90.0, voice_dbfs: float = -12.0) -> tuple:
    """
    Build a realistic 2-Rakah prayer PCM stream and return (pcm_bytes, metadata_ms).
    Includes opening Takbeer, Fatiha with verse pauses + Amin, post-Amin pause,
    Surah (with Huruf Muqatta'at 'الم' + pause in Rakah 1!), Ruku, Tasmi',
    Sujud 1, Sitting, Sujud 2, Rakah 2, and final Tashahhud + Tasleem.
    """
    parts = []
    t = 0

    def add_voice(dur_ms):
        nonlocal t
        parts.append(_tone_pcm(dur_ms, voice_dbfs, noise_dbfs=noise_dbfs))
        s = t
        t += dur_ms
        return s, t

    def add_pause(dur_ms):
        nonlocal t
        parts.append(_silence_pcm(dur_ms, noise_dbfs=noise_dbfs))
        s = t
        t += dur_ms
        return s, t

    # Opening Takbeer
    add_voice(1000)
    add_pause(600)

    # Rakah 1: Fatiha (~22s with short 400ms verse pauses + Amin)
    r1_fatiha_start = t
    for d in (4500, 4000, 3500, 4000, 4500):
        add_voice(d)
        add_pause(350)
    add_voice(1400)  # Amin
    r1_amin_end = t
    add_pause(1400)  # Post-Amin structural pause
    r1_surah_start = t

    # Surah 1 starts with "الم" (1.2s) + 1.8s pause + continuous verses (~35s)
    add_voice(1200)
    add_pause(1800)
    for d in (6000, 7000, 6500, 7500, 6000):
        add_voice(d)
        add_pause(500)
    r1_surah_end = t

    # Ruku + Sujud cluster 1
    add_pause(400)
    add_voice(1000)  # Ruku Takbeer
    add_pause(5500)  # Ruku
    add_voice(2800)  # Sami'a Allahu liman hamidah + Rabbana wa laka al-hamd
    add_pause(2200)
    add_voice(1000)  # Sujud 1 Takbeer
    add_pause(5500)  # Sujud 1
    add_voice(1000)  # Sitting Takbeer
    add_pause(2500)  # Sitting
    add_voice(1000)  # Sujud 2 Takbeer
    add_pause(5500)  # Sujud 2
    add_voice(1000)  # Rising Takbeer
    add_pause(500)

    # Rakah 2: Fatiha (~20s) + Surah 2 (~30s)
    r2_fatiha_start = t
    for d in (4000, 3800, 3500, 4000, 3800):
        add_voice(d)
        add_pause(350)
    add_voice(1300)  # Amin
    r2_amin_end = t
    add_pause(1500)  # Post-Amin structural pause
    r2_surah_start = t
    for d in (7000, 7500, 7000, 7000):
        add_voice(d)
        add_pause(450)
    r2_surah_end = t

    # Final Ruku + Sujud + Tashahhud + Tasleem
    add_pause(400)
    add_voice(1000)
    add_pause(5000)
    add_voice(2600)
    add_pause(2000)
    add_voice(1000)
    add_pause(5000)
    add_voice(1000)
    add_pause(2000)
    add_voice(1000)
    add_pause(12000)  # Tashahhud
    add_voice(2200)   # Tasleem

    meta = {
        "total_ms": t,
        "r1_fatiha_start": r1_fatiha_start,
        "r1_amin_end": r1_amin_end,
        "r1_surah_start": r1_surah_start,
        "r1_surah_end": r1_surah_end,
        "r2_fatiha_start": r2_fatiha_start,
        "r2_amin_end": r2_amin_end,
        "r2_surah_start": r2_surah_start,
        "r2_surah_end": r2_surah_end,
    }
    return b"".join(parts), meta


class TestSyntaxAndImports(unittest.TestCase):
    def test_all_python_files_compile(self):
        py_files = [
            os.path.join(SRC_DIR, f)
            for f in os.listdir(SRC_DIR)
            if f.endswith(".py")
        ] + [os.path.join(ROOT_DIR, "test_processor.py")]
        for path in py_files:
            with open(path, "r", encoding="utf-8") as fh:
                ast.parse(fh.read(), filename=path)
            py_compile.compile(path, doraise=True)

    def test_bot_extract_url_with_mocked_telegram(self):
        # Mock telegram and dotenv if absent locally so we can import bot helper logic
        fake_telegram = types.ModuleType("telegram")
        fake_telegram.Update = object
        fake_telegram.InputFile = object
        fake_telegram.InlineKeyboardButton = lambda *a, **k: None
        fake_telegram.InlineKeyboardMarkup = lambda *a, **k: None

        fake_ext = types.ModuleType("telegram.ext")
        for cls_name in (
            "Application", "CallbackQueryHandler", "CommandHandler",
            "MessageHandler", "ContextTypes",
        ):
            setattr(fake_ext, cls_name, types.SimpleNamespace(DEFAULT_TYPE=object))
        fake_ext.filters = types.SimpleNamespace(
            AUDIO=1, VOICE=2, VIDEO=4, TEXT=8, COMMAND=16,
            Document=types.SimpleNamespace(ALL=32),
        )

        with patch.dict(sys.modules, {"telegram": fake_telegram, "telegram.ext": fake_ext}):
            if "bot" in sys.modules:
                del sys.modules["bot"]
            import bot
            self.assertEqual(
                bot._extract_url("تلاوة خاشعة https://youtu.be/abc123XYZ!"),
                "https://youtu.be/abc123XYZ",
            )
            self.assertEqual(bot._extract_url("hello world"), "")


class TestAcousticPipeline(unittest.TestCase):
    def _run_acoustic(self, pcm_bytes: bytes, total_ms: int):
        chunks = [pcm_bytes[i:i + 16384] for i in range(0, len(pcm_bytes), 16384)]
        frame_db = compute_frame_db_from_pcm_chunks(chunks, SAMPLE_RATE, 40, HOP_MS)
        islands = frames_to_islands(frame_db, HOP_MS, total_ms)
        proc = PrayerProcessor({"remove_fatiha": True})
        fatiha, surah, full = proc._run_acoustic_pipeline(frame_db, islands, total_ms)
        return islands, fatiha, surah, full

    def test_clean_two_rakah_prayer_preserves_muqattaat_and_removes_ruku_sujud(self):
        pcm, meta = _build_realistic_prayer_pcm(noise_dbfs=-90.0, voice_dbfs=-12.0)
        _, fatiha, surah, full = self._run_acoustic(pcm, meta["total_ms"])

        self.assertEqual(len(full), 2, f"Expected 2 rakahs, got {full}")
        self.assertEqual(len(surah), 2)
        self.assertEqual(len(fatiha), 2)

        # Rakah 1 Fatiha split must be in the post-Amin pause (between r1_amin_end and r1_surah_start)
        s1_start, s1_end = surah[0]
        self.assertGreaterEqual(s1_start, meta["r1_amin_end"] - 200)
        self.assertLessEqual(s1_start, meta["r1_surah_start"] + 200)
        # Ensure "الم" (first 1.2s of Surah 1) was NOT dropped!
        self.assertLess(s1_start, meta["r1_surah_start"] + 300)
        # Ensure Ruku/Sujud were NOT included at end of Surah 1
        self.assertLessEqual(abs(s1_end - meta["r1_surah_end"]), 700)

        # Rakah 2 split & end
        s2_start, s2_end = surah[1]
        self.assertGreaterEqual(s2_start, meta["r2_amin_end"] - 200)
        self.assertLessEqual(s2_start, meta["r2_surah_start"] + 200)
        self.assertLessEqual(abs(s2_end - meta["r2_surah_end"]), 700)

    def test_noisy_mosque_ac_prayer_still_segments_accurately(self):
        # Mosque AC hum at -22 dBFS, Imam recitation at -10 dBFS (old static -25dB failed!)
        pcm, meta = _build_realistic_prayer_pcm(noise_dbfs=-22.0, voice_dbfs=-10.0)
        _, fatiha, surah, full = self._run_acoustic(pcm, meta["total_ms"])

        self.assertEqual(len(full), 2, f"Expected 2 rakahs in noisy audio, got {full}")
        self.assertEqual(len(surah), 2)
        self.assertEqual(len(fatiha), 2)
        self.assertLessEqual(abs(surah[0][0] - (meta["r1_amin_end"] + 700)), 1000)
        self.assertLessEqual(abs(surah[1][0] - (meta["r2_amin_end"] + 700)), 1000)

    def test_synthetic_fast_prayer_from_test_processor(self):
        # Replicates test_processor.py synthetic 2-rakah timing
        rakah = (
            _tone_pcm(8000, -12.0) +
            _silence_pcm(1200) +
            _tone_pcm(15000, -10.0) +
            _tone_pcm(800, -8.0) +
            _silence_pcm(5000) +
            _tone_pcm(800, -8.0) +
            _silence_pcm(5000) +
            _silence_pcm(2000) +
            _silence_pcm(5000)
        )
        boundary = _tone_pcm(800, -8.0) + _silence_pcm(8000) + _tone_pcm(800, -8.0)
        full_pcm = rakah + boundary + rakah
        total_ms = int(len(full_pcm) / 2 / SAMPLE_RATE * 1000)

        _, fatiha, surah, full = self._run_acoustic(full_pcm, total_ms)
        self.assertEqual(len(full), 2)
        self.assertEqual(len(surah), 2)
        self.assertEqual(len(fatiha), 2)
        for s_ms, e_ms in surah:
            self.assertAlmostEqual((e_ms - s_ms) / 1000.0, 15.8, delta=1.5)

    def test_edited_youtube_taraweeh_compilation_splits_all_rakahs(self):
        # Simulates edited YouTube Taraweeh (Ruku/Sujud trimmed to 1-3s Takbeers/gaps)
        from processor import split_edited_taraweeh_group
        islands = [
            (260, 35320),      # Fatiha 1 (35.06s)
            (36880, 37380),    # Amin
            (38760, 133560),   # Surah 1
            (134480, 137240),  # Takbeer bridge
            (139260, 172640),  # Fatiha 2 (33.38s)
            (173640, 251040),  # Surah 2
            (251400, 253520),  # Takbeer bridge
            (254180, 287740),  # Fatiha 3 (33.56s)
            (289680, 369880),  # Surah 3
            (372180, 406020),  # Fatiha 4 (33.84s, direct 2.3s gap before it)
            (406680, 500980),  # Surah 4
        ]
        groups = split_edited_taraweeh_group(islands)
        self.assertEqual(len(groups), 4)
        self.assertEqual(groups[0][0], (260, 35320))
        self.assertEqual(groups[1][0], (139260, 172640))
        self.assertEqual(groups[2][0], (254180, 287740))
        self.assertEqual(groups[3][0], (372180, 406020))

    def test_trim_attached_tail_takbeer_removes_attached_takbeer(self):
        from processor import trim_attached_tail_takbeer
        # 30s Surah with 160ms breath dip at 27.8s before 2.2s attached Takbeer ending at 30s
        n_frames = 30000 // HOP_MS
        db = [-12.0] * n_frames
        # Brief 140ms breath dip around 27.8s (-24 dB = 12dB drop, too brief for 260ms island split)
        for idx in range(27740 // HOP_MS, 27880 // HOP_MS):
            db[idx] = -24.0
        trimmed = trim_attached_tail_takbeer(0, 30000, db, HOP_MS)
        self.assertGreaterEqual(trimmed, 27700)
        self.assertLessEqual(trimmed, 27920)

    def test_quiet_short_amin_is_trimmed_and_quiet_taraweeh_takbeer_pruned(self):
        # 2 edited Taraweeh rakahs with a quiet inter-rakah Takbeer (0.6s/1.0s gaps)
        # AND a quiet short 500ms Amin burst in Rakah 1 after 1.5s gap.
        rakah1 = (
            _tone_pcm(33000, -14.0, noise_dbfs=-42.0) +
            _silence_pcm(1500, noise_dbfs=-42.0) +
            _tone_pcm(500, -21.0, noise_dbfs=-42.0) +    # brief quiet congregation Amin
            _silence_pcm(1400, noise_dbfs=-42.0) +
            _tone_pcm(60000, -14.0, noise_dbfs=-42.0)     # Surah 1
        )
        bridge = (
            _silence_pcm(600, noise_dbfs=-42.0) +
            _tone_pcm(2400, -22.0, noise_dbfs=-42.0) +    # bowing Takbeer (quieter off-axis voice)
            _silence_pcm(1000, noise_dbfs=-42.0)
        )
        rakah2 = (
            _tone_pcm(32000, -14.0, noise_dbfs=-42.0) +
            _silence_pcm(400, noise_dbfs=-42.0) +
            _tone_pcm(600, -21.0, noise_dbfs=-42.0) +
            _silence_pcm(500, noise_dbfs=-42.0) +
            _tone_pcm(50000, -14.0, noise_dbfs=-42.0)
        )
        pcm = rakah1 + bridge + rakah2
        total_ms = int(len(pcm) / 2 / SAMPLE_RATE * 1000)
        chunks = [pcm[i:i + 16384] for i in range(0, len(pcm), 16384)]
        frame_db = compute_frame_db_from_pcm_chunks(chunks, SAMPLE_RATE, 40, HOP_MS)
        islands = frames_to_islands(frame_db, HOP_MS, total_ms)

        snap = {}
        proc = PrayerProcessor({"remove_fatiha": True})
        fatiha, surah, full = proc._run_acoustic_pipeline(frame_db, islands, total_ms, collector=snap)
        self.assertEqual(len(full), 2)
        self.assertEqual(len(surah), 2)
        # Quiet 500ms Amin (~34.5..35.0s) must fall BEFORE Surah 1 split (~35.7s)
        self.assertGreaterEqual(surah[0][0], 35000)
        # Collector must record positive transition & boundary examples after split
        self.assertTrue(any(x["predicted_transition"] for x in snap["islands"]))
        self.assertTrue(any(b["chosen"] for b in snap["boundaries"]))


class TestHybridAIPipelineAndSurahRecognition(unittest.TestCase):
    def _make_flat_db(self, total_ms: int, gaps: list) -> tuple:
        """Build synthetic frame_db & islands where `gaps` are silent (-55 dB) and rest is -12 dB."""
        n_frames = total_ms // HOP_MS
        db = [-12.0] * n_frames
        for gs, ge in gaps:
            for idx in range(max(0, gs // HOP_MS), min(n_frames, ge // HOP_MS)):
                db[idx] = -55.0
        islands = frames_to_islands(db, HOP_MS, total_ms)
        return db, islands

    def test_hybrid_ignores_quran_amin_quran_akbar_and_qunoot(self):
        # Timeline (seconds):
        # 0-18: Fatiha 1 ("الحمد لله رب العالمين ... غير المغضوب عليهم ولا الضالين") [NO AMIN word!]
        # 18-19.5: silence
        # 19.5-40: Surah At-Tin ("بسم الله الرحمن الرحيم والتين والزيتون وطور سينين وهذا البلد الأمين ... ولذكر الله أكبر")
        # 40-41: silence
        # 41-42.2: Ruku Takbeer ("الله أكبر")
        # 42.2-50: Ruku silence
        # 50-53: "سمع الله لمن حمده ربنا ولك الحمد"
        # 53-75: Dua Qunoot ("اللهم اهدنا فيمن هديت ... آمين ... آمين ...")
        # 75-85: Sujud silence
        # 85-103: Fatiha 2 + "آمين"
        # 103-104.5: silence
        # 104.5-120: Surah Al-Ikhlas ("بسم الله الرحمن الرحيم قل هو الله أحد ...")
        # 120-121: silence
        # 121-122: Ruku Takbeer ("الله أكبر")
        # 122-130: Ruku silence
        total_ms = 130000
        gaps = [
            (18000, 19500),
            (40000, 41000),
            (42200, 50000),
            (53000, 55000),
            (75000, 85000),
            (103000, 104500),
            (120000, 121000),
            (122000, 130000),
        ]
        db, islands = self._make_flat_db(total_ms, gaps)

        words = [
            # Rakah 1 Fatiha (Amin omitted by Whisper!)
            {"word": "الحمد", "start": 0.5, "end": 1.5},
            {"word": "لله", "start": 1.6, "end": 2.3},
            {"word": "رب", "start": 2.4, "end": 3.0},
            {"word": "العالمين", "start": 3.1, "end": 5.0},
            {"word": "مالك", "start": 6.0, "end": 7.0},
            {"word": "يوم", "start": 7.1, "end": 8.0},
            {"word": "الدين", "start": 8.1, "end": 9.5},
            {"word": "ولا", "start": 15.0, "end": 16.0},
            {"word": "الضالين", "start": 16.1, "end": 17.9},
            # Surah At-Tin with "الأمين" and "ولذكر الله أكبر" inside!
            {"word": "بسم", "start": 19.6, "end": 20.1},
            {"word": "الله", "start": 20.2, "end": 20.7},
            {"word": "الرحمن", "start": 20.8, "end": 21.5},
            {"word": "الرحيم", "start": 21.6, "end": 22.4},
            {"word": "والتين", "start": 22.8, "end": 24.0},
            {"word": "والزيتون", "start": 24.1, "end": 26.0},
            {"word": "وهذا", "start": 29.0, "end": 30.0},
            {"word": "البلد", "start": 30.1, "end": 31.2},
            {"word": "الأمين", "start": 31.3, "end": 32.8},
            {"word": "ولذكر", "start": 36.0, "end": 37.0},
            {"word": "الله", "start": 37.1, "end": 38.0},
            {"word": "أكبر", "start": 38.1, "end": 39.8},
            # Real Ruku Takbeer + Tasmi' + Qunoot
            {"word": "الله", "start": 41.1, "end": 41.6},
            {"word": "أكبر", "start": 41.6, "end": 42.1},
            {"word": "سمع", "start": 50.1, "end": 50.8},
            {"word": "الله", "start": 50.9, "end": 51.4},
            {"word": "لمن", "start": 51.5, "end": 52.0},
            {"word": "حمده", "start": 52.1, "end": 52.9},
            {"word": "اللهم", "start": 55.2, "end": 56.0},
            {"word": "اهدنا", "start": 56.1, "end": 57.0},
            {"word": "فيمن", "start": 57.1, "end": 58.0},
            {"word": "هديت", "start": 58.1, "end": 59.0},
            {"word": "آمين", "start": 60.0, "end": 61.0},
            {"word": "وتولنا", "start": 62.0, "end": 63.0},
            {"word": "آمين", "start": 65.0, "end": 66.0},
            # Rakah 2 Fatiha + Amin
            {"word": "الحمد", "start": 85.2, "end": 86.2},
            {"word": "لله", "start": 86.3, "end": 87.0},
            {"word": "رب", "start": 87.1, "end": 88.0},
            {"word": "العالمين", "start": 88.1, "end": 90.0},
            {"word": "ولا", "start": 98.0, "end": 99.0},
            {"word": "الضالين", "start": 99.1, "end": 101.0},
            {"word": "آمين", "start": 101.5, "end": 102.9},
            # Surah Al-Ikhlas
            {"word": "بسم", "start": 104.6, "end": 105.0},
            {"word": "الله", "start": 105.1, "end": 105.6},
            {"word": "الرحمن", "start": 105.7, "end": 106.3},
            {"word": "الرحيم", "start": 106.4, "end": 107.2},
            {"word": "قل", "start": 108.0, "end": 108.5},
            {"word": "هو", "start": 108.6, "end": 109.2},
            {"word": "الله", "start": 109.3, "end": 110.2},
            {"word": "أحد", "start": 110.3, "end": 112.0},
            {"word": "الله", "start": 121.1, "end": 121.5},
            {"word": "أكبر", "start": 121.6, "end": 122.0},
        ]

        fatiha, surah, full, s_names = hybrid_segment_prayer(words, [], islands, db, HOP_MS, total_ms)

        self.assertEqual(len(surah), 2, f"Expected 2 rakahs, got {surah}")
        # Surah 1 must start cleanly in [18s, 19.6s] and end around 40-41s (keeping "ولذكر الله أكبر"!)
        self.assertGreaterEqual(surah[0][0], 18000)
        self.assertLessEqual(surah[0][0], 19600)
        self.assertGreaterEqual(surah[0][1], 39900)
        self.assertLessEqual(surah[0][1], 41100)

        # Surah 2 must start in [103s, 104.6s] and end around 120-121s
        self.assertGreaterEqual(surah[1][0], 103000)
        self.assertLessEqual(surah[1][0], 104600)
        self.assertGreaterEqual(surah[1][1], 119900)
        self.assertLessEqual(surah[1][1], 121100)

        # Smart Surah identification
        self.assertEqual(s_names[0], "التين")
        self.assertEqual(s_names[1], "الإخلاص")

    def test_surah_recognizer_strips_basmalah(self):
        rec = AIRecognizer()
        res = rec.identify_surah("بسم الله الرحمن الرحيم إذا جاء نصر الله والفتح", exclude_fatiha=True)
        self.assertEqual(res["name_ar"], "النصر")
        self.assertGreaterEqual(res["confidence"], 0.85)


class TestProcessorModes(unittest.TestCase):
    def test_split_rakahs_always_keeps_fatiha_even_when_remove_fatiha_true(self):
        proc = PrayerProcessor({"remove_fatiha": True, "quality": "medium"})
        fake_pipeline = (
            [(0, 20000), (60000, 80000)],
            [(20000, 45000), (80000, 110000)],
            [(0, 45000), (60000, 110000)],
            ["الإخلاص", "الفلق"],
            {"islands": [], "frame_db": [], "total_ms": 120000},
        )
        captured = {}

        def fake_build(filepath, segments, surah_names, title, output_dir, merged, label, acoustic_ctx=None):
            captured["segments"] = segments
            captured["merged"] = merged
            captured["label"] = label
            return ["out1.mp3", "out2.mp3"]

        with patch.object(proc, "_run_pipeline", return_value=fake_pipeline):
            with patch.object(proc, "_build_output", side_effect=fake_build):
                res = proc.process_split_rakahs("in.mp3", "test", "output")

        self.assertEqual(res, ["out1.mp3", "out2.mp3"])
        self.assertEqual(captured["segments"], [(0, 45000), (60000, 110000)])
        self.assertFalse(captured["merged"])

    def test_recitation_only_respects_remove_fatiha_setting(self):
        fake_pipeline = (
            [(0, 20000)],
            [(20000, 45000)],
            [(0, 45000)],
            ["الإخلاص"],
            {"islands": [], "frame_db": [], "total_ms": 50000},
        )
        captured = {}

        def fake_build(filepath, segments, surah_names, title, output_dir, merged, label, acoustic_ctx=None):
            captured["segments"] = segments
            return ["out.mp3"]

        proc_rm = PrayerProcessor({"remove_fatiha": True})
        with patch.object(proc_rm, "_run_pipeline", return_value=fake_pipeline):
            with patch.object(proc_rm, "_build_output", side_effect=fake_build):
                proc_rm.process_recitation_only("in.mp3", "test", "output", merged=True)
        self.assertEqual(captured["segments"], [(20000, 45000)])

        proc_keep = PrayerProcessor({"remove_fatiha": False})
        with patch.object(proc_keep, "_run_pipeline", return_value=fake_pipeline):
            with patch.object(proc_keep, "_build_output", side_effect=fake_build):
                proc_keep.process_recitation_only("in.mp3", "test", "output", merged=True)
        self.assertEqual(captured["segments"], [(0, 45000)])

    def test_process_clean_applies_audio_filters(self):
        proc = PrayerProcessor({"quality": "low"})
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            # Create the output file requested as last arg
            out_file = cmd[-1]
            os.makedirs(os.path.dirname(out_file), exist_ok=True)
            with open(out_file, "wb") as f:
                f.write(b"fake_mp3_data")
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")

        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("processor._get_available_filters", return_value={"highpass", "afftdn", "loudnorm"}):
                with patch.object(proc, "_get_duration_ms", return_value=15000.0):
                    with patch("processor.subprocess.run", side_effect=fake_run):
                        files = proc.process_clean("in.mp3", "my_title_1", tmpdir)
            self.assertEqual(len(files), 1)
            self.assertTrue(os.path.exists(files[0]))
            ffmpeg_cmds = [c for c in calls if c and c[0] == "ffmpeg"]
            self.assertEqual(len(ffmpeg_cmds), 1)
            af_idx = ffmpeg_cmds[0].index("-af")
            af_val = ffmpeg_cmds[0][af_idx + 1]
            self.assertIn("highpass=f=80", af_val)
            self.assertIn("afftdn=nf=-25", af_val)
            self.assertIn("loudnorm=", af_val)

    def test_resolve_target_bitrate_prevents_inflation(self):
        proc = PrayerProcessor({"quality": "high"})
        with patch("processor.subprocess.run", return_value=types.SimpleNamespace(stdout="126000\n")):
            self.assertEqual(proc._resolve_target_bitrate("in.mp3"), "160k")
        with patch("processor.subprocess.run", return_value=types.SimpleNamespace(stdout="1411000\n")):
            self.assertEqual(proc._resolve_target_bitrate("in.wav"), "320k")

    def test_basmalah_after_fatiha_pause_is_not_skipped_as_amin(self):
        # 0-15000: Fatiha, 15000-15900: silence, 15900-17100: Basmalah (1200ms > 850ms), 17100-18100: pause, 18100-28000: Surah
        total_ms = 28000
        n_frames = total_ms // HOP_MS
        frame_db = [-14.0] * n_frames
        for gs, ge in [(15000, 15900), (17100, 18100)]:
            for idx in range(gs // HOP_MS, ge // HOP_MS):
                frame_db[idx] = -55.0
        sub_islands = frames_to_islands(frame_db, HOP_MS, total_ms)
        split_ms = find_fatiha_split_acoustic(sub_islands, frame_db, HOP_MS, sensitivity="normal")
        # Must split before Basmalah (15900ms), never skipping Basmalah past 17100ms
        self.assertLessEqual(split_ms, 15900)
        self.assertGreaterEqual(split_ms, 14800)

    def test_shallow_mid_verse_breath_not_clipped_as_takbeer(self):
        total_ms = 25000
        n_frames = total_ms // HOP_MS
        frame_db = [-14.0] * n_frames
        # Shallow 6dB mid-verse dip near the end (not a deep >=8dB Takbeer boundary)
        for idx in range(23200 // HOP_MS, 23450 // HOP_MS):
            frame_db[idx] = -20.0
        trimmed = trim_attached_tail_takbeer(0, total_ms, frame_db, HOP_MS)
        self.assertEqual(trimmed, total_ms)

    def test_multiformat_codec_resolution_and_export(self):
        proc_m4a = PrayerProcessor({"quality": "medium", "output_format": "m4a"})
        proc_wav = PrayerProcessor({"quality": "high", "output_format": "wav"})
        with patch("processor.subprocess.run", return_value=types.SimpleNamespace(stdout="1411000\n")):
            m4a_args = proc_m4a._resolve_codec_args("in.wav")
            wav_args = proc_wav._resolve_codec_args("in.wav")
        self.assertIn("aac", m4a_args)
        self.assertIn("pcm_s16le", wav_args)

        def fake_run(cmd, **kwargs):
            out_file = cmd[-1]
            os.makedirs(os.path.dirname(out_file), exist_ok=True)
            with open(out_file, "wb") as f:
                f.write(b"fake_audio")
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("processor._get_available_filters", return_value=set()):
                with patch.object(proc_m4a, "_get_duration_ms", return_value=12000.0):
                    with patch("processor.subprocess.run", side_effect=fake_run):
                        out_files = proc_m4a.process_clean("in.wav", "surah_m4a", tmpdir)
            self.assertEqual(len(out_files), 1)
            self.assertTrue(out_files[0].endswith(".m4a"))


class TestDownloaderHelpers(unittest.TestCase):
    def test_video_id_extraction_and_validation(self):
        import downloader
        self.assertEqual(downloader._extract_video_id("https://youtu.be/3L_Ml0Av1I4"), "3L_Ml0Av1I4")
        self.assertEqual(downloader._extract_video_id("https://www.youtube.com/watch?v=LC1Bmflu5lg&t=12"), "LC1Bmflu5lg")
        self.assertEqual(downloader._extract_video_id("https://www.youtube.com/shorts/abcdef12345"), "abcdef12345")
        self.assertEqual(downloader._extract_video_id("https://www.youtube.com/live/xyz98765432"), "xyz98765432")
        self.assertIsNone(downloader.download_audio_from_url("not a url"))


class TestCustomTrimAndAppReliability(unittest.TestCase):
    def test_normalize_trim_ranges_merges_overlaps_and_clamps(self):
        from processor import normalize_trim_ranges
        rngs = normalize_trim_ranges(
            [
                {"start_sec": 6.0, "end_sec": 9.5},
                {"start_sec": -2.0, "end_sec": 2.5},
                {"start_sec": 2.0, "end_sec": 4.0},
                {"start_sec": 5.0, "end_sec": 5.1},  # too short (<0.3s)
            ],
            total_ms=8000,
        )
        self.assertEqual(rngs, [(0, 4000), (6000, 8000)])

    def test_real_ffmpeg_custom_trim_merged_and_separate_with_peaks(self):
        import shutil
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg not installed")
        with tempfile.TemporaryDirectory() as tmpdir:
            src_wav = os.path.join(tmpdir, "sample_10s.wav")
            subprocess.run(
                [
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=10",
                    "-ar", "44100", "-ac", "1", src_wav,
                ],
                check=True,
                timeout=30,
            )
            proc = PrayerProcessor({
                "quality": "medium",
                "output_format": "mp3",
                "silence_gap": 0.4,
                "enforce_telegram_limit": False,
            })
            # Merged overlapping + disjoint ranges -> 2 clean segments: [0.5-3.0] and [6.0-8.0] = 4.5s + 0.4s gap
            merged_out = proc.process_custom_trim(
                src_wav, "تجربة_قص", tmpdir,
                ranges=[
                    {"start_sec": 6.0, "end_sec": 8.0},
                    {"start_sec": 0.5, "end_sec": 2.0},
                    {"start_sec": 1.5, "end_sec": 3.0},
                ],
                merged=True,
            )
            self.assertEqual(len(merged_out), 1)
            dur_s = proc._get_duration_ms(merged_out[0]) / 1000.0
            self.assertAlmostEqual(dur_s, 4.9, delta=0.5)
            self.assertEqual(proc.last_run_meta["engine_used"], "custom_trim")
            self.assertEqual(proc.last_run_meta["kept_sec"], 4.5)
            self.assertEqual(len(proc.last_run_meta["waveform_peaks"]), 64)
            self.assertTrue(all(0 <= p <= 100 for p in proc.last_run_meta["waveform_peaks"]))

            # Separate mode -> 2 independent clips
            sep_out = proc.process_custom_trim(
                src_wav, "تجربة_مفصل", tmpdir,
                ranges=[
                    {"start_sec": 0.5, "end_sec": 2.5},
                    {"start_sec": 6.0, "end_sec": 8.5},
                ],
                merged=False,
            )
            self.assertEqual(len(sep_out), 2)
            self.assertAlmostEqual(proc._get_duration_ms(sep_out[0]) / 1000.0, 2.0, delta=0.4)
            self.assertAlmostEqual(proc._get_duration_ms(sep_out[1]) / 1000.0, 2.5, delta=0.4)

    def test_enforce_telegram_limit_disabled_for_app_jobs(self):
        proc_app = PrayerProcessor({"enforce_telegram_limit": False})
        proc_tg = PrayerProcessor({"enforce_telegram_limit": True})
        with patch.object(proc_app, "_enforce_telegram_limit") as m_app:
            self.assertEqual(proc_app._maybe_limit_output("big.flac"), ["big.flac"])
            m_app.assert_not_called()
        with patch.object(proc_tg, "_enforce_telegram_limit", return_value=["big.mp3"]) as m_tg:
            self.assertEqual(proc_tg._maybe_limit_output("big.flac"), ["big.mp3"])
            m_tg.assert_called_once_with("big.flac")

    def test_build_output_preserves_chronological_segment_order(self):
        proc = PrayerProcessor({"output_format": "mp3", "enforce_telegram_limit": False})

        def fake_expand(seg_s, seg_e, islands, frame_db, hop_ms, max_pause_ms=3000):
            # Force segment 0 & 2 to split into 2 sub-ranges while segment 1 stays 1 sub-range
            if seg_s in (0, 20000):
                return [(seg_s, seg_s + 2000), (seg_s + 4000, seg_e)]
            return [(seg_s, seg_e)]

        def fake_export(filepath, ranges, out_path, **kwargs):
            return True

        def fake_batch(filepath, ranges, out_paths, **kwargs):
            return list(out_paths)

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("processor.compress_dead_air_ranges", side_effect=fake_expand):
                with patch.object(proc, "_export_ranges_single_pass", side_effect=fake_export):
                    with patch.object(proc, "_extract_batch_to_files", side_effect=fake_batch):
                        files = proc._build_output(
                            "in.wav",
                            [(0, 8000), (10000, 18000), (20000, 28000)],
                            ["الفلق", "الناس", "الإخلاص"],
                            "صلاة",
                            tmpdir,
                            merged=False,
                            label="الركعة",
                            acoustic_ctx={"islands": [(0, 1)], "frame_db": [-10.0]},
                        )
        self.assertEqual(len(files), 3)
        self.assertIn("الركعة_1", os.path.basename(files[0]))
        self.assertIn("الركعة_2", os.path.basename(files[1]))
        self.assertIn("الركعة_3", os.path.basename(files[2]))

    def test_sensitivity_modes_affect_heuristic_pruning_and_slow_fatiha(self):
        # Short opening recitation-like island (1.8s) + 0.5s gap + long verse
        islands = [(0, 1800), (2300, 32000)]
        kept_clip = prune_transition_islands(islands, 32000, frame_db=None, ml_weight=0.0, sensitivity="clipped_surah")
        self.assertIn(0, kept_clip)
        kept_norm = prune_transition_islands(islands, 32000, frame_db=None, ml_weight=0.0, sensitivity="normal")
        self.assertNotIn(0, kept_norm)

        # Mid Takbeer with 1.8s gaps on each side pruned under kept_takbeer, preserved under normal
        mid_islands = [(0, 20000), (21800, 24000), (25800, 50000)]
        self.assertNotIn(1, prune_transition_islands(mid_islands, 50000, ml_weight=0.0, sensitivity="kept_takbeer"))
        self.assertIn(1, prune_transition_islands(mid_islands, 50000, ml_weight=0.0, sensitivity="normal"))

        # Slow Taraweeh Fatiha ending at 74s inside a 180s Rakah must split at 74s-75.5s
        total_ms = 180000
        n_frames = total_ms // HOP_MS
        db = [-12.0] * n_frames
        for gs, ge in [(18000, 18400), (38000, 38450), (58000, 58450), (74000, 75500), (120000, 120450)]:
            for idx in range(gs // HOP_MS, ge // HOP_MS):
                db[idx] = -55.0
        sub_islands = frames_to_islands(db, HOP_MS, total_ms)
        split_ms = find_fatiha_split_acoustic(sub_islands, db, HOP_MS, ml_weight=0.0, sensitivity="normal")
        self.assertGreaterEqual(split_ms, 73800)
        self.assertLessEqual(split_ms, 75600)

    def test_split_rakahs_marks_remove_fatiha_applied_false_and_stats_reported(self):
        from processor import normalize_trim_ranges
        stats = {}
        out = normalize_trim_ranges(
            [{"start_sec": -1.0, "end_sec": 3.0}, {"start_sec": 9.0, "end_sec": 12.0}],
            total_ms=8000,
            stats=stats,
        )
        self.assertEqual(out, [(0, 3000)])
        self.assertEqual(stats["clamped_count"], 1)
        self.assertEqual(stats["dropped_count"], 1)

        proc = PrayerProcessor({"remove_fatiha": True, "enforce_telegram_limit": False})
        fake_pipeline = (
            [(0, 20000)],
            [(20000, 45000)],
            [(0, 45000)],
            ["الإخلاص"],
            {"islands": [], "frame_db": [], "total_ms": 50000},
        )
        with patch.object(proc, "_run_pipeline", return_value=fake_pipeline), \
             patch.object(proc, "_build_output", return_value=["r1.mp3"]):
            proc.process_split_rakahs("in.mp3", "t", "out")
        self.assertEqual(proc.last_run_meta["mode"], "rakahs")
        self.assertFalse(proc.last_run_meta["remove_fatiha_applied"])

    def test_export_ranges_pcm_concat_and_loudnorm_fallback(self):
        proc = PrayerProcessor({"output_format": "mp3", "enforce_telegram_limit": False})
        calls = []

        def fake_extract_long(filepath, s_ms, e_ms, out_path, **kwargs):
            with open(out_path, "wb") as fh:
                # 80,000 stereo s16le frames per clip (~1.8s each -> ~3.8s total)
                fh.write(b"\x01\x00\x02\x00" * 80000)
            return True

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if "loudnorm=" in " ".join(cmd):
                raise subprocess.CalledProcessError(1, cmd, stderr="loudnorm failed")
            with open(cmd[-1], "wb") as fh:
                fh.write(b"ID3ok")
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = os.path.join(tmpdir, "merged.mp3")
            with patch.object(proc, "_extract_single_segment_fast", side_effect=fake_extract_long), \
                 patch.object(proc, "_resolve_codec_args", return_value=["-c:a", "libmp3lame", "-b:a", "192k"]), \
                 patch("processor._get_available_filters", return_value={"loudnorm"}), \
                 patch("processor.subprocess.run", side_effect=fake_run):
                ok = proc._export_ranges_single_pass(
                    "in.wav",
                    [(0, 2000), (5000, 7000)],
                    out_file,
                    gaps_s=[0.25],
                    normalize_loudness=True,
                )
            self.assertTrue(ok)
            self.assertTrue(os.path.exists(out_file))
            self.assertEqual(len(calls), 2)
            self.assertIn("loudnorm=I=-16:TP=-1.5:LRA=11", " ".join(calls[0]))
            self.assertNotIn("loudnorm=", " ".join(calls[1]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
