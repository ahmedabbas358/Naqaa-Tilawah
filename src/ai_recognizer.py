"""
Lightweight Quran Surah recognizer from Arabic transcription text.

Uses `quran_data.SURAHS` with Arabic normalization, Basmalah stripping,
word-prefix overlap, and character trigram similarity. Optionally supports
`faster-whisper` when installed locally, without failing if absent.
"""

import logging
import os
import re
from collections import Counter

from config import MODELS_DIR
from quran_data import SURAHS

logger = logging.getLogger(__name__)

try:
    from faster_whisper import WhisperModel
    WHISPER_AVAILABLE = True
except ImportError:
    WHISPER_AVAILABLE = False

_BASMALAH_VARIANTS = (
    "بسم الله الرحمن الرحيم",
    "بسم اللة الرحمن الرحيم",
)


def _ngrams(text: str, n: int = 3) -> list:
    """Generate character n-grams from text."""
    text = text.strip()
    if len(text) < n:
        return [text] if text else []
    return [text[i:i + n] for i in range(len(text) - n + 1)]


def _ngram_similarity(text1: str, text2: str, n: int = 3) -> float:
    """Compute Dice/overlap n-gram similarity between two normalized Arabic strings."""
    if not text1 or not text2:
        return 0.0

    grams1 = Counter(_ngrams(text1, n))
    grams2 = Counter(_ngrams(text2, n))
    if not grams1 or not grams2:
        return 0.0

    common = sum((grams1 & grams2).values())
    total = max(sum(grams1.values()), sum(grams2.values()))
    return common / total if total else 0.0


def _clean_arabic(text: str) -> str:
    """Normalize Arabic text for robust matching across diacritics & punctuation."""
    if not text:
        return ""
    text = re.sub(r'[\u064B-\u065F\u0670\u06D6-\u06ED]', '', text)
    text = re.sub(r'[إأآٱا]', 'ا', text)
    text = text.replace('ؤ', 'و').replace('ئ', 'ي')
    text = text.replace('ة', 'ه').replace('ى', 'ي')
    text = text.replace('\u0640', '')
    text = re.sub(r'[^\w\s]', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def _strip_basmalah(cleaned_text: str) -> str:
    """Remove leading Basmalah so Surahs starting with Basmalah match cleanly."""
    for bas in _BASMALAH_VARIANTS:
        if cleaned_text.startswith(bas + " "):
            return cleaned_text[len(bas) + 1:].strip()
        if cleaned_text == bas:
            return ""
    return cleaned_text


class AIRecognizer:
    """Identifies Quran Surahs from Arabic text transcripts (and optionally local audio)."""

    def __init__(self, model_size: str = "small"):
        self.model_size = model_size
        self.model = None
        self._loaded = False
        self._surah_cache = {}
        self._prepare_surah_index()

    def _prepare_surah_index(self):
        for num, data in SURAHS.items():
            cleaned = _clean_arabic(data["start"])
            self._surah_cache[num] = {
                "name_ar": data["name_ar"],
                "name_en": data["name_en"],
                "cleaned": cleaned,
                "words": cleaned.split(),
                "trigrams": Counter(_ngrams(cleaned)),
            }

    def _ensure_model(self):
        if self._loaded:
            return
        self._loaded = True
        if not WHISPER_AVAILABLE:
            return
        try:
            os.makedirs(MODELS_DIR, exist_ok=True)
            logger.info(f"Loading Whisper '{self.model_size}'...")
            self.model = WhisperModel(
                self.model_size,
                device="cpu",
                compute_type="int8",
                download_root=MODELS_DIR,
            )
        except Exception as e:
            logger.error(f"Whisper load failed: {e}")

    def transcribe(self, filepath: str, max_seconds: float = 120) -> str:
        """Transcribe audio file locally when faster-whisper is available."""
        self._ensure_model()
        if not self.model:
            return ""

        try:
            segments, _ = self.model.transcribe(
                filepath,
                beam_size=5,
                language="ar",
                initial_prompt="بسم الله الرحمن الرحيم الحمد لله رب العالمين",
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=300, speech_pad_ms=200),
            )
            parts = []
            for seg in segments:
                if seg.start > max_seconds:
                    break
                parts.append(seg.text.strip())
            return " ".join(parts)
        except Exception as e:
            logger.error(f"Transcription error: {e}")
            return ""

    def identify_surah(self, text: str, exclude_fatiha: bool = False) -> dict:
        """
        Identify which Surah the text belongs to.

        Args:
            text: Raw Arabic transcript text.
            exclude_fatiha: Skip Al-Fatiha (number 1) when identifying the Surah
                recited after Al-Fatiha.
        """
        empty = {
            "number": 0,
            "name_ar": "غير معروفة",
            "name_en": "Unknown",
            "confidence": 0.0,
        }
        if not text or len(text.strip()) < 5:
            return empty

        cleaned_raw = _clean_arabic(text)
        cleaned = _strip_basmalah(cleaned_raw) or cleaned_raw
        cleaned_words = cleaned.split()
        if len(cleaned_words) < 2:
            return empty

        head_text = " ".join(cleaned_words[:30])
        head_words = cleaned_words[:18]
        best = dict(empty)

        for num, cache in self._surah_cache.items():
            if exclude_fatiha and num == 1:
                continue

            ref = cache["cleaned"]
            ref_words = cache["words"]
            score = 0.0

            # Strategy 1: Exact opening phrase match in head of Surah
            if len(ref) >= 10:
                prefix = ref[:min(24, len(ref))]
                if prefix in head_text[:300]:
                    score = 0.96

            # Strategy 2: Ordered opening word match
            if score < 0.90 and len(ref_words) >= 2:
                check_n = min(len(ref_words), 6)
                ref_head = ref_words[:check_n]
                matched = 0
                pos = 0
                for rw in ref_head:
                    for idx in range(pos, min(len(head_words), pos + 5)):
                        if head_words[idx] == rw:
                            matched += 1
                            pos = idx + 1
                            break
                ratio = matched / check_n
                if ratio >= 0.65:
                    score = max(score, 0.55 + ratio * 0.35)

            # Strategy 3: Character trigram similarity against matched prefix window
            if score < 0.70:
                text_portion = head_text[:min(len(ref) + 40, len(head_text))]
                tri_score = _ngram_similarity(text_portion, ref)
                if tri_score >= 0.40:
                    score = max(score, tri_score * 0.9)

            if score > best["confidence"]:
                best = {
                    "number": num,
                    "name_ar": cache["name_ar"],
                    "name_en": cache["name_en"],
                    "confidence": round(score, 3),
                }

        # Fallback: if Al-Fatiha was somehow matched at start of unsplit audio
        if best["number"] == 1 and not exclude_fatiha and best["confidence"] < 0.90 and len(cleaned_words) > 25:
            later_text = " ".join(cleaned_words[len(cleaned_words) // 3:])
            later_best = self.identify_surah(later_text, exclude_fatiha=True)
            if later_best["confidence"] > 0.50:
                best = later_best

        return best

    def recognize_from_file(self, filepath: str) -> dict:
        text = self.transcribe(filepath, max_seconds=120)
        if not text:
            return {"number": 0, "name_ar": "غير معروفة", "name_en": "Unknown", "confidence": 0.0}
        return self.identify_surah(text)


_instance = None


def get_recognizer(model_size: str = "small") -> AIRecognizer:
    global _instance
    if _instance is None:
        _instance = AIRecognizer(model_size)
    return _instance
