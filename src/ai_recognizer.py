"""
Production-grade Quran Surah recognizer.

Uses faster-whisper for Arabic speech-to-text and N-gram matching
against a comprehensive Quran database for reliable Surah identification.
"""

import logging
import os
import re
from collections import Counter
from config import MODELS_DIR
from quran_data import SURAHS, get_all_surah_starts

logger = logging.getLogger(__name__)

try:
    from faster_whisper import WhisperModel
    WHISPER_AVAILABLE = True
except ImportError:
    WHISPER_AVAILABLE = False
    logger.warning("faster-whisper not installed. Run: pip install faster-whisper")


def _ngrams(text: str, n: int = 3) -> list:
    """Generate character n-grams from text."""
    text = text.strip()
    if len(text) < n:
        return [text]
    return [text[i:i+n] for i in range(len(text) - n + 1)]


def _ngram_similarity(text1: str, text2: str, n: int = 3) -> float:
    """
    Compute n-gram similarity between two texts.
    More robust than SequenceMatcher for Arabic with diacritics variations.
    """
    if not text1 or not text2:
        return 0.0
    
    grams1 = Counter(_ngrams(text1, n))
    grams2 = Counter(_ngrams(text2, n))
    
    # Intersection count
    common = sum((grams1 & grams2).values())
    total = max(sum(grams1.values()), sum(grams2.values()))
    
    if total == 0:
        return 0.0
    return common / total


def _clean_arabic(text: str) -> str:
    """Normalize Arabic text for comparison."""
    # Remove tashkeel
    text = re.sub(r'[\u064B-\u065F\u0670]', '', text)
    # Normalize alef
    text = re.sub(r'[إأآٱ]', 'ا', text)
    # Normalize taa marbuta
    text = text.replace('ة', 'ه')
    # Normalize ya
    text = text.replace('ى', 'ي')
    # Remove tatweel
    text = text.replace('\u0640', '')
    # Collapse spaces
    text = re.sub(r'\s+', ' ', text).strip()
    return text


class AIRecognizer:
    """
    Production-grade Surah recognizer.
    
    Uses:
    - faster-whisper (CTranslate2) for fast, accurate Arabic STT
    - Character trigram matching for robust Surah identification
    - Multiple matching strategies with confidence scoring
    """

    def __init__(self, model_size: str = "small"):
        self.model_size = model_size
        self.model = None
        self._loaded = False
        self._surah_cache = {}
        self._prepare_surah_index()

    def _prepare_surah_index(self):
        """Pre-process all Surah starts for fast matching."""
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
        """Lazy-load Whisper model."""
        if self._loaded:
            return
        self._loaded = True
        if not WHISPER_AVAILABLE:
            return
        try:
            logger.info(f"Loading Whisper '{self.model_size}'...")
            self.model = WhisperModel(
                self.model_size, device="cpu", compute_type="int8",
                download_root=MODELS_DIR
            )
            logger.info("✅ Whisper loaded!")
        except Exception as e:
            logger.error(f"Whisper load failed: {e}")

    def transcribe(self, filepath: str, max_seconds: float = 120) -> str:
        """Transcribe audio file (up to max_seconds)."""
        self._ensure_model()
        if not self.model:
            logger.warning("Whisper not available for transcription")
            return ""

        logger.info(f"Transcribing: {os.path.basename(filepath)} (max {max_seconds}s)")
        try:
            segments, info = self.model.transcribe(
                filepath,
                beam_size=5,
                language="ar",
                initial_prompt="بسم الله الرحمن الرحيم الحمد لله رب العالمين",
                vad_filter=True,
                vad_parameters=dict(
                    min_silence_duration_ms=300,
                    speech_pad_ms=200,
                ),
            )

            parts = []
            for seg in segments:
                if seg.start > max_seconds:
                    break
                parts.append(seg.text.strip())

            text = " ".join(parts)
            logger.info(f"Transcribed ({len(text)} chars): {text[:200]}...")
            return text
        except Exception as e:
            logger.error(f"Transcription error: {e}")
            return ""

    def identify_surah(self, text: str) -> dict:
        """
        Identify which Surah the text belongs to using multi-strategy matching.
        
        Strategies (in order of reliability):
        1. Exact substring match of Surah opening
        2. Word-level overlap matching
        3. Character trigram similarity
        """
        empty = {"number": 0, "name_ar": "غير معروفة", "name_en": "Unknown", "confidence": 0.0}
        
        if not text or len(text.strip()) < 5:
            return empty

        cleaned = _clean_arabic(text)
        cleaned_words = cleaned.split()

        best = dict(empty)

        for num, cache in self._surah_cache.items():
            ref = cache["cleaned"]
            ref_words = cache["words"]
            score = 0.0

            # Strategy 1: First 20 chars of reference found in first 400 chars of text
            if len(ref) >= 10:
                search_ref = ref[:min(25, len(ref))]
                if search_ref in cleaned[:400]:
                    score = 0.95

            # Strategy 2: Word overlap in first N words
            if score < 0.8 and len(ref_words) >= 2:
                # Check how many of the first 5 reference words appear
                # in the first 20 words of the text
                text_first = set(cleaned_words[:25])
                ref_first = ref_words[:min(5, len(ref_words))]
                matches = sum(1 for w in ref_first if w in text_first)
                word_score = matches / len(ref_first)
                if word_score > 0.6:
                    score = max(score, 0.5 + word_score * 0.4)

            # Strategy 3: Trigram similarity
            if score < 0.7:
                # Compare against first portion of text
                text_portion = cleaned[:min(len(ref) + 100, len(cleaned))]
                tri_score = _ngram_similarity(text_portion, ref)
                score = max(score, tri_score)

            if score > best["confidence"]:
                best = {
                    "number": num,
                    "name_ar": cache["name_ar"],
                    "name_en": cache["name_en"],
                    "confidence": round(score, 3),
                }

        # If best match is Al-Fatiha with low-mid confidence,
        # it might just be that the transcription starts with Fatiha
        # (which is always recited). In that case, try matching
        # against the SECOND half of the text.
        if best["number"] == 1 and 0.5 < best["confidence"] < 0.9 and len(cleaned) > 100:
            second_half = cleaned[len(cleaned)//3:]
            second_best = dict(empty)
            for num, cache in self._surah_cache.items():
                if num == 1:
                    continue
                ref = cache["cleaned"]
                tri_score = _ngram_similarity(second_half[:len(ref)+80], ref)
                if tri_score > second_best["confidence"]:
                    second_best = {
                        "number": num,
                        "name_ar": cache["name_ar"],
                        "name_en": cache["name_en"],
                        "confidence": round(tri_score, 3),
                    }
            if second_best["confidence"] > 0.35:
                logger.info(f"Overriding Fatiha match with: {second_best['name_ar']} ({second_best['confidence']})")
                best = second_best

        logger.info(f"Result: سورة {best['name_ar']} (conf={best['confidence']})")
        return best

    def recognize_from_file(self, filepath: str) -> dict:
        """Full pipeline: transcribe → identify."""
        text = self.transcribe(filepath, max_seconds=120)
        if not text:
            return {"number": 0, "name_ar": "غير معروفة", "name_en": "Unknown", "confidence": 0.0}
        return self.identify_surah(text)


# ─── Singleton ───
_instance = None

def get_recognizer(model_size="small") -> AIRecognizer:
    global _instance
    if _instance is None:
        _instance = AIRecognizer(model_size)
    return _instance
