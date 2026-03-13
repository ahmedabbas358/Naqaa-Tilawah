"""
Smart Prayer Audio Processor — v10.0 (Directional Acoustic Anchoring)

Architecture:
  Phase 1: Groq Whisper AI transcribes audio with WORD-LEVEL timestamps
  Phase 2: Scan word timeline for prayer structure markers (approximate)
  Phase 3: DIRECTIONAL SILENCE SEARCH:
           - For surah_start: find LONGEST gap (>=0.8s) AFTER amin
           - For surah_end: find LONGEST gap (>=0.8s) BEFORE takbeer
           - This skips verse-internal micro-pauses (0.2-0.5s breathing)
  
  Fallback: ffmpeg silencedetect when GROQ_API_KEY is missing

Key improvement over v9:
  - Directional search (forward/backward) instead of nearest-point snap
  - Higher silence threshold (0.8s) avoids verse-internal breaths
  - Longest-gap priority ensures STRUCTURAL boundary, not micro-pause
"""

import logging
import os
import re
import uuid
import glob
import json
import subprocess
from datetime import datetime
from pydub import AudioSegment
from config import QUALITY_PRESETS, DOWNLOADS_DIR

logger = logging.getLogger(__name__)

FADE_MS = 500  # 500ms fade smooths boundary imprecision

# ═══════════════════════════════════════════════
#   WORD-LEVEL MARKERS for prayer structure
# ═══════════════════════════════════════════════

# Key words that mark end of Fatiha (normalized)
FATIHA_END_WORDS = ["الضالين", "الظالين"]

# Key word for Amin
AMIN_WORDS = ["امين", "آمين"]

# Takbeer words (must appear consecutively: الله + أكبر)
TAKBEER_WORD_1 = ["الله", "اللة"]
TAKBEER_WORD_2 = ["اكبر", "أكبر", "اکبر"]


def normalize_arabic(text: str) -> str:
    """Normalize Arabic text for robust matching."""
    if not text:
        return ""
    text = re.sub(r'[\u064B-\u065F\u0670]', '', text)  # Remove tashkeel
    text = re.sub(r'[أإآا]', 'ا', text)  # Normalize alef
    text = re.sub(r'ة', 'ه', text)  # Normalize ta marbuta
    text = re.sub(r'[يى]', 'ي', text)  # Normalize ya
    text = text.replace('\u0640', '')  # Remove tatweel
    return text


def _has_groq_key():
    return bool(os.environ.get("GROQ_API_KEY", "").strip())


def _is_fatiha_end_word(word: str) -> bool:
    n = normalize_arabic(word)
    return any(normalize_arabic(m) in n for m in FATIHA_END_WORDS)


def _is_amin_word(word: str) -> bool:
    n = normalize_arabic(word)
    return any(normalize_arabic(m) in n for m in AMIN_WORDS)


def _is_takbeer_word1(word: str) -> bool:
    n = normalize_arabic(word)
    return any(normalize_arabic(m) == n for m in TAKBEER_WORD_1)


def _is_takbeer_word2(word: str) -> bool:
    n = normalize_arabic(word)
    return any(normalize_arabic(m) == n for m in TAKBEER_WORD_2)


class PrayerProcessor:
    def __init__(self, settings: dict = None):
        s = settings or {}
        self.quality = s.get("quality", "high")
        self.remove_fatiha = s.get("remove_fatiha", True)
        self.output_format = "mp3"
        self.bitrate = QUALITY_PRESETS.get(self.quality, QUALITY_PRESETS["high"])["bitrate"]

    # ══════════════════════════════════════════════════════════════
    #   GROQ WHISPER AI — Word-level Arabic transcription
    # ══════════════════════════════════════════════════════════════

    def _transcribe_dual(self, filepath: str, start_ms: int = 0,
                          end_ms: int = 0) -> dict:
        """
        Transcribe audio using Groq Whisper with BOTH segment and word timestamps.
        Returns: {"segments": [...], "words": [...]}
        Segment boundaries align with actual acoustic pauses = perfect cut points.
        """
        api_key = os.environ.get("GROQ_API_KEY", "").strip()
        if not api_key:
            return {"segments": [], "words": []}

        temp_path = os.path.join(DOWNLOADS_DIR, f"whisper_{uuid.uuid4().hex[:8]}.mp3")

        try:
            if start_ms > 0 or end_ms > 0:
                cmd = ["ffmpeg", "-hide_banner", "-y",
                       "-i", filepath,
                       "-ss", str(start_ms / 1000.0)]
                if end_ms > 0:
                    cmd += ["-t", str((end_ms - start_ms) / 1000.0)]
                cmd += ["-b:a", "64k", "-ac", "1", "-ar", "16000", temp_path]
                subprocess.run(cmd, capture_output=True, check=True)
                audio_path = temp_path
            else:
                audio_path = filepath

            import requests

            with open(audio_path, "rb") as f:
                files_dict = {"file": ("audio.mp3", f, "audio/mpeg")}
                # Request BOTH segment and word timestamps
                form_data = [
                    ("model", "whisper-large-v3"),
                    ("language", "ar"),
                    ("response_format", "verbose_json"),
                    ("timestamp_granularities[]", "segment"),
                    ("timestamp_granularities[]", "word"),
                    ("prompt", "بسم الله الرحمن الرحيم الحمد لله رب العالمين الرحمن الرحيم مالك يوم الدين إياك نعبد وإياك نستعين اهدنا الصراط المستقيم صراط الذين أنعمت عليهم غير المغضوب عليهم ولا الضالين آمين الله أكبر سمع الله لمن حمده ربنا ولك الحمد سبحان ربي العظيم سبحان ربي الأعلى"),
                ]
                headers = {
                    "Authorization": f"Bearer {api_key}",
                }

                resp = requests.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    headers=headers,
                    files=files_dict,
                    data=form_data,
                    timeout=120
                )

                if resp.status_code != 200:
                    logger.warning(f"  Groq API HTTP {resp.status_code}: {resp.text[:300]}")
                    return {"segments": [], "words": []}

                result = resp.json()

            segs = result.get("segments", [])
            words = result.get("words", [])
            logger.info(f"  Whisper: {len(segs)} segments, {len(words)} words")

            for s in segs[:15]:
                logger.info(f"     SEG [{s.get('start',0):.1f}-{s.get('end',0):.1f}s] {s.get('text','')[:60]}")

            return {"segments": segs, "words": words}

        except Exception as e:
            logger.warning(f"  Whisper transcription failed: {e}")
            return {"segments": [], "words": []}
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    # ══════════════════════════════════════════════════════════════
    #   DSP: Pure Waveform Mathematical Valley Scanner
    # ══════════════════════════════════════════════════════════════

    def _find_physical_valley(self, filepath: str, search_start_ms: int, search_end_ms: int, window_ms: int = 50) -> int:
        """
        Scans the raw physical waveform between start_ms and end_ms.
        Calculates RMS energy in 'window_ms' rolling chunks.
        Returns the exact millisecond of the lowest physical energy (deepest silence valley).
        """
        try:
            # Load only the tiny segment we need into memory
            full_audio = AudioSegment.from_file(filepath)
            
            # Bound the search to actual audio length
            search_start_ms = max(0, search_start_ms)
            search_end_ms = min(len(full_audio), search_end_ms)
            
            if search_start_ms >= search_end_ms:
                return search_start_ms
                
            segment = full_audio[search_start_ms:search_end_ms]
            
            if len(segment) < window_ms:
                 return search_start_ms + int(len(segment)/2)
                 
            min_rms = float('inf')
            best_ms = 0
            
            # Scan frame by frame (in window_ms chunks)
            # Step by 10ms for ultra-high resolution
            for i in range(0, len(segment) - window_ms, 10):
                chunk = segment[i:i + window_ms]
                # rms represents the physical volume/energy
                if chunk.rms < min_rms:
                    min_rms = chunk.rms
                    # Store the exact center of this quiet chunk relative to original file
                    best_ms = search_start_ms + i + (window_ms // 2)
                    
            logger.info(f"  [DSP Valley Scanner] Found physical silence valley at {best_ms/1000:.3f}s (RMS: {min_rms})")
            return best_ms
            
        except Exception as e:
            logger.error(f"  [DSP Valley Scanner] Failed: {e}")
            # Fallback to midpoint if PyDub fails
            return search_start_ms + (search_end_ms - search_start_ms) // 2

    # ══════════════════════════════════════════════════════════════
    #   SILENCE DETECTION (ffmpeg) — used as fallback
    # ══════════════════════════════════════════════════════════════

    def _get_duration_ms(self, filepath: str) -> float:
        cmd = [
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration", "-of",
            "default=noprint_wrappers=1:nokey=1", filepath
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=True)
            return float(res.stdout.strip()) * 1000
        except Exception:
            return 0

    def _detect_silences(self, filepath: str, min_dur: float = 3.0,
                          noise_db: int = -35) -> list:
        """Find all silence periods using ffmpeg."""
        cmd = [
            "ffmpeg", "-hide_banner", "-i", filepath,
            "-af", f"silencedetect=noise={noise_db}dB:d={min_dur}",
            "-f", "null", "-"
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
            stderr = result.stderr
        except Exception as e:
            logger.error(f"silencedetect failed: {e}")
            return []

        silences = []
        starts = re.findall(r'silence_start:\s*([\d.]+)', stderr)
        ends = re.findall(r'silence_end:\s*([\d.]+)', stderr)

        for i in range(min(len(starts), len(ends))):
            s_ms = int(float(starts[i]) * 1000)
            e_ms = int(float(ends[i]) * 1000)
            dur_ms = e_ms - s_ms
            silences.append({
                "start_ms": s_ms,
                "end_ms": e_ms,
                "dur_ms": dur_ms,
            })

        logger.info(f"  silencedetect: {len(silences)} silences (>{min_dur}s, <{noise_db}dB)")
        return silences

    def _scan_silences_in_range(self, filepath: str, from_ms: int, to_ms: int,
                                min_dur: float = 0.8, noise_db: int = -30) -> list:
        """Scan a specific time range for all silence gaps."""
        s_s = max(0, from_ms / 1000.0)
        dur_s = max(0.5, (to_ms - from_ms) / 1000.0)

        cmd = [
            "ffmpeg", "-hide_banner",
            "-ss", str(s_s), "-i", filepath,
            "-t", str(dur_s),
            "-af", f"silencedetect=noise={noise_db}dB:d={min_dur}",
            "-f", "null", "-"
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True)
            starts = re.findall(r'silence_start:\s*([\d.]+)', res.stderr)
            ends = re.findall(r'silence_end:\s*([\d.]+)', res.stderr)

            silences = []
            for i in range(min(len(starts), len(ends))):
                sil_start = int((s_s + float(starts[i])) * 1000)
                sil_end = int((s_s + float(ends[i])) * 1000)
                silences.append({"start_ms": sil_start, "end_ms": sil_end,
                                 "dur_ms": sil_end - sil_start})
            return silences
        except Exception:
            return []

    def _find_gap_after(self, filepath: str, target_ms: int,
                        max_search_ms: int = 5000) -> dict:
        """
        Find the LONGEST silence gap that starts AT or AFTER target_ms.
        Searches forward from target_ms up to target_ms + max_search_ms.
        Uses 0.8s min_dur to skip verse-internal micro-pauses.
        Returns: {start_ms, end_ms, dur_ms} or None
        """
        silences = self._scan_silences_in_range(
            filepath, target_ms - 500, target_ms + max_search_ms, min_dur=0.8)

        # Filter to silences whose midpoint is AFTER target
        candidates = [s for s in silences
                      if (s["start_ms"] + s["end_ms"]) / 2 >= target_ms - 500]

        if not candidates:
            # Retry with lower threshold
            silences = self._scan_silences_in_range(
                filepath, target_ms - 500, target_ms + max_search_ms, min_dur=0.4)
            candidates = [s for s in silences
                          if (s["start_ms"] + s["end_ms"]) / 2 >= target_ms - 500]

        if not candidates:
            return None

        # Prefer the LONGEST gap (structural boundary > verse micro-pause)
        candidates.sort(key=lambda s: s["dur_ms"], reverse=True)
        best = candidates[0]
        logger.info(f"    > gap_after({target_ms/1000:.1f}s): "
                    f"{best['dur_ms']/1000:.2f}s at "
                    f"{best['start_ms']/1000:.1f}-{best['end_ms']/1000:.1f}s")
        return best

    def _find_gap_before(self, filepath: str, target_ms: int,
                         max_search_ms: int = 5000) -> dict:
        """
        Find the LONGEST silence gap that ends AT or BEFORE target_ms.
        Searches backward from target_ms down to target_ms - max_search_ms.
        Uses 0.8s min_dur to skip verse-internal micro-pauses.
        Returns: {start_ms, end_ms, dur_ms} or None
        """
        silences = self._scan_silences_in_range(
            filepath, target_ms - max_search_ms, target_ms + 500, min_dur=0.8)

        # Filter to silences whose midpoint is BEFORE target
        candidates = [s for s in silences
                      if (s["start_ms"] + s["end_ms"]) / 2 <= target_ms + 500]

        if not candidates:
            silences = self._scan_silences_in_range(
                filepath, target_ms - max_search_ms, target_ms + 500, min_dur=0.4)
            candidates = [s for s in silences
                          if (s["start_ms"] + s["end_ms"]) / 2 <= target_ms + 500]

        if not candidates:
            return None

        # Prefer the LONGEST gap (structural boundary > verse micro-pause)
        candidates.sort(key=lambda s: s["dur_ms"], reverse=True)
        best = candidates[0]
        logger.info(f"    < gap_before({target_ms/1000:.1f}s): "
                    f"{best['dur_ms']/1000:.2f}s at "
                    f"{best['start_ms']/1000:.1f}-{best['end_ms']/1000:.1f}s")
        return best

    # ══════════════════════════════════════════════════════════════
    #   MAIN PIPELINE
    # ══════════════════════════════════════════════════════════════

    def _run_pipeline(self, filepath: str) -> tuple:
        total_ms = self._get_duration_ms(filepath)
        if not total_ms:
            return [], [], []

        use_ai = _has_groq_key()
        logger.info(f"=== PIPELINE START (duration: {total_ms/1000:.1f}s, AI: {'YES' if use_ai else 'NO'}) ===")

        if use_ai:
            return self._run_word_pipeline(filepath, total_ms)
        else:
            return self._run_fallback_pipeline(filepath, total_ms)

    def _run_word_pipeline(self, filepath: str, total_ms: int) -> tuple:
        """
        HYBRID AI+DSP pipeline for prayer audio segmentation.
        
        Uses Whisper AI solely as a "Scout" to find the rough timestamp of 
        structural words (Amin, Takbeer). 
        Uses PyDub to mathematically scan the raw physical waveform around those
        timestamps to find the absolute deepest point of silence (zero-energy),
        preventing any AI-induced time shifting or clipping.
        
        Returns: (fatiha_segments, surah_segments, full_segments)
        """
        # === STEP 1: Get Whisper Word Transcription ===
        logger.info("=== STEP 1: WHISPER AI SCOUTING ===")
        chunk_duration_ms = 10 * 60 * 1000
        all_words = []

        for chunk_start in range(0, int(total_ms), chunk_duration_ms):
            chunk_end = min(chunk_start + chunk_duration_ms, int(total_ms))
            logger.info(f"  Transcribing chunk {chunk_start/1000:.0f}-{chunk_end/1000:.0f}s...")
            result = self._transcribe_dual(filepath, chunk_start, chunk_end)
            offset = chunk_start / 1000.0
            for w in result["words"]:
                w["start"] = w.get("start", 0) + offset
                w["end"] = w.get("end", 0) + offset
                all_words.append(w)

        if not all_words:
            logger.warning("  No text transcription, falling back...")
            return self._run_fallback_pipeline(filepath, total_ms)

        # === STEP 2: Hybrid Physical Boundary Extraction ===
        logger.info("=== STEP 2: HYBRID DSP BOUNDARY EXTRACTION ===")
        all_fatiha = []
        all_surah = []
        all_full = []
        
        i = 0
        rakah_num = 0
        last_takbeer_end = 0
        
        while i < len(all_words):
            word = all_words[i].get("word", "")
            n_text = normalize_arabic(word)
            
            # 1. Scout for Takbeer
            is_takbeer = False
            if "الله" in n_text and "اكبر" in n_text:
                is_takbeer = True
            elif any(normalize_arabic(m) in n_text for m in TAKBEER_WORD_1):
                if i + 1 < len(all_words):
                    w2 = normalize_arabic(all_words[i+1].get("word", ""))
                    if any(normalize_arabic(m) in w2 for m in TAKBEER_WORD_2):
                        is_takbeer = True
                        i += 1
            
            if is_takbeer:
                last_takbeer_end = all_words[i]["end"] * 1000
                i += 1
                continue
                
            # 2. Scout for Amin
            is_amin = any(normalize_arabic(m) in n_text for m in AMIN_WORDS)
            
            if is_amin:
                rakah_num += 1
                logger.info(f"  --- Rakah {rakah_num} detected around {all_words[i]['start']:.1f}s ---")
                
                amin_end_ms = all_words[i]["end"] * 1000
                
                # --- CUT 1: Physical Fatiha Start (after previous Takbeer) ---
                if last_takbeer_end > 0:
                    # Scan 3 seconds after the last Takbeer
                    fatiha_start_ms = self._find_physical_valley(filepath, int(last_takbeer_end), int(last_takbeer_end + 3000), window_ms=50)
                else:
                    # First rakah, scan from start to 5s
                    fatiha_start_ms = self._find_physical_valley(filepath, 0, 5000, window_ms=50)
                
                # --- CUT 2: Physical Surah Start (after Amin) ---
                # Surah starts somewhere in the 4 seconds after Amin
                surah_start_ms = self._find_physical_valley(filepath, int(amin_end_ms), int(amin_end_ms + 4000), window_ms=50)
                
                # Scout forward for the NEXT Takbeer (End of Surah)
                j = i + 1
                surah_end_approx = total_ms
                while j < len(all_words):
                    w_j = all_words[j]
                    n_j = normalize_arabic(w_j.get("word", ""))
                    
                    found_takbeer = False
                    start_j = j
                    if "الله" in n_j and "اكبر" in n_j:
                        found_takbeer = True
                    elif any(normalize_arabic(m) in n_j for m in TAKBEER_WORD_1) and j+1 < len(all_words):
                        w_j2 = normalize_arabic(all_words[j+1].get("word", ""))
                        if any(normalize_arabic(m) in w_j2 for m in TAKBEER_WORD_2):
                            found_takbeer = True
                            j += 1
                            
                    if found_takbeer:
                        # The start of the Takbeer word
                        surah_end_approx = all_words[start_j]["start"] * 1000
                        last_takbeer_end = all_words[j]["end"] * 1000
                        break
                        
                    # Also stop if we hit another Amin (meaning we missed a Takbeer)
                    if any(normalize_arabic(m) in n_j for m in AMIN_WORDS):
                        surah_end_approx = all_words[start_j]["start"] * 1000
                        break
                        
                    j += 1
                
                # --- CUT 3: Physical Surah End (before next Takbeer) ---
                # Scan mathematically up to 3 seconds backward from the upcoming Takbeer
                # Ensure we don't scan out of bounds
                scan_s = max(int(surah_end_approx - 3000), int(surah_start_ms + 1000))
                surah_end_ms = self._find_physical_valley(filepath, scan_s, int(surah_end_approx + 500), window_ms=50)
                
                if surah_end_ms - surah_start_ms >= 3000:
                    all_fatiha.append((fatiha_start_ms, surah_start_ms))
                    all_surah.append((surah_start_ms, surah_end_ms))
                    all_full.append((fatiha_start_ms, surah_end_ms))
                    
                    logger.info(f"  FATIHA: {fatiha_start_ms/1000:.3f} - {surah_start_ms/1000:.3f}s ")
                    logger.info(f"  SURAH:  {surah_start_ms/1000:.3f} - {surah_end_ms/1000:.3f}s ")
                else:
                    logger.warning(f"  Skipping Rakah {rakah_num}: surah too short")
                
                i = j
            else:
                i += 1
                
        logger.info(f"=== RESULT: {len(all_fatiha)} Fatiha, {len(all_surah)} Surah, {len(all_full)} Full ===")
        return all_fatiha, all_surah, all_full


    def _run_fallback_pipeline(self, filepath: str, total_ms: int) -> tuple:
        """Fallback pipeline using only ffmpeg silencedetect (no AI)."""
        logger.info("=== FALLBACK: ffmpeg silencedetect pipeline ===")

        silences = self._detect_silences(filepath, min_dur=3.0, noise_db=-35)
        if not silences:
            silences = self._detect_silences(filepath, min_dur=3.0, noise_db=-30)
        if not silences:
            silences = self._detect_silences(filepath, min_dur=2.5, noise_db=-25)

        if not silences:
            return [], [], [(0, int(total_ms))]

        # Estimate rakahs from duration (A typical rakah is 1-3 minutes)
        minutes = total_ms / 60000
        if minutes < 1.5:
            expected_rakahs = 1
        elif minutes < 4.0:
            expected_rakahs = 2
        elif minutes < 10.0:
            expected_rakahs = 4
        else:
            expected_rakahs = max(1, int(minutes / 2.5))

        max_boundaries = expected_rakahs - 1
        logger.info(f"  Expected {expected_rakahs} rakahs → looking for {max_boundaries} boundaries")

        if max_boundaries <= 0:
            # Single rakah
            all_full = [(0, int(total_ms))]
            all_fatiha = []
            all_surah = []

            split = self._find_fatiha_split_ffmpeg(filepath, 0, int(total_ms))
            if split > 0:
                all_fatiha.append((0, split))
                all_surah.append((split, int(total_ms)))
            else:
                all_surah.append((0, int(total_ms)))

            return all_fatiha, all_surah, all_full

        # Select top N deepest/longest silences as boundaries
        margin = 10000
        candidates = [s for s in silences
                      if s["start_ms"] > margin and s["end_ms"] < total_ms - margin]

        candidates.sort(key=lambda s: s["dur_ms"], reverse=True)

        selected = []
        for s in candidates:
            if len(selected) >= max_boundaries:
                break
            mid = (s["start_ms"] + s["end_ms"]) / 2
            too_close = any(abs(mid - (x["start_ms"] + x["end_ms"]) / 2) < 30000 for x in selected)
            if not too_close:
                selected.append(s)

        selected.sort(key=lambda s: s["start_ms"])
        logger.info(f"  Selected {len(selected)} boundaries")

        # Build rakahs
        all_fatiha = []
        all_surah = []
        all_full = []

        last_end = 0
        boundary_list = [(s["start_ms"], s["end_ms"]) for s in selected]

        for bnd_s, bnd_e in boundary_list:
            if bnd_s - last_end > 5000:
                r_start = last_end
                r_end = bnd_s
                all_full.append((r_start, r_end))

                split = self._find_fatiha_split_ffmpeg(filepath, r_start, r_end)
                if split > 0:
                    all_fatiha.append((r_start, split))
                    all_surah.append((split, r_end))
                else:
                    r_dur = (r_end - r_start) / 1000.0
                    if r_dur < 60:
                        all_fatiha.append((r_start, r_end))
                    else:
                        all_surah.append((r_start, r_end))
            last_end = bnd_e

        # Last rakah
        if int(total_ms) - last_end > 5000:
            r_start = last_end
            r_end = int(total_ms)
            all_full.append((r_start, r_end))

            split = self._find_fatiha_split_ffmpeg(filepath, r_start, r_end)
            if split > 0:
                all_fatiha.append((r_start, split))
                all_surah.append((split, r_end))
            else:
                r_dur = (r_end - r_start) / 1000.0
                if r_dur < 60:
                    all_fatiha.append((r_start, r_end))
                else:
                    all_surah.append((r_start, r_end))

        return all_fatiha, all_surah, all_full

    def _find_fatiha_split_ffmpeg(self, filepath: str, start_ms: int, end_ms: int) -> int:
        """Fine-grained silence detection within a Rakah to find Fatiha boundary."""
        dur_s = (end_ms - start_ms) / 1000.0
        if dur_s < 30:
            return -1

        cmd = [
            "ffmpeg", "-hide_banner",
            "-ss", str(start_ms / 1000.0),
            "-i", filepath,
            "-t", str(dur_s),
            "-af", "silencedetect=noise=-30dB:d=1.0",
            "-f", "null", "-"
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
            stderr = result.stderr
        except Exception:
            return -1

        starts = re.findall(r'silence_start:\s*([\d.]+)', stderr)
        ends = re.findall(r'silence_end:\s*([\d.]+)', stderr)

        # Look for first silence gap after 15s and before 70s
        for i in range(min(len(starts), len(ends))):
            sil_start = float(starts[i])
            sil_dur = float(ends[i]) - sil_start
            if 15.0 <= sil_start <= 70.0 and sil_dur >= 0.8:
                logger.info(f"  Fatiha split at {sil_start:.1f}s (silence {sil_dur:.1f}s)")
                return start_ms + int(float(ends[i]) * 1000)

        return -1

    # ══════════════════════════════════════════════════════════════
    #   PROCESSING MODES (API for bot.py)
    # ══════════════════════════════════════════════════════════════

    def process_recitation_only(self, filepath: str, title: str,
                                  output_dir: str, merged: bool = True) -> list:
        fatiha, surah, full = self._run_pipeline(filepath)

        if not full:
            return self._export_single(filepath, title, output_dir, "تلاوة")

        if self.remove_fatiha and surah:
            keep = surah
        else:
            keep = full

        return self._build_output(filepath, keep, title, output_dir, merged, "تلاوة")

    def process_full_auto(self, filepath: str, title: str,
                           output_dir: str, merged: bool = True) -> list:
        return self.process_recitation_only(filepath, title, output_dir, merged)

    def process_split_rakahs(self, filepath: str, title: str,
                               output_dir: str) -> list:
        fatiha, surah, full = self._run_pipeline(filepath)

        if not full:
            return self._export_single(filepath, title, output_dir, "ركعة")

        if self.remove_fatiha and surah:
            keep = surah
        else:
            keep = full

        files = []
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")

        for i, (s, e) in enumerate(keep):
            part = self._trim_segment(filepath, s, e)
            if not part:
                continue
            name = f"{safe_title}_الركعة_{i+1}_{date}.mp3" if safe_title \
                else f"الركعة_{i+1}_{date}_{uuid.uuid4().hex[:6]}.mp3"
            final = os.path.join(output_dir, name)
            if os.path.exists(final):
                os.remove(final)
            os.rename(part, final)
            files.extend(self._enforce_telegram_limit(final))

        return files

    def process_clean(self, filepath: str, title: str, output_dir: str) -> list:
        return self._export_single(filepath, title, output_dir, "")

    # ══════════════════════════════════════════════════════════════
    #   HELPERS
    # ══════════════════════════════════════════════════════════════

    def _trim_segment(self, filepath: str, start_ms: int, end_ms: int) -> str:
        trim_s = max(0, start_ms)
        trim_e = max(end_ms, trim_s + 500)

        start_s = trim_s / 1000.0
        dur_s = (trim_e - trim_s) / 1000.0
        fade_d = FADE_MS / 1000.0
        fade_out = max(0, dur_s - fade_d)

        temp = os.path.join(DOWNLOADS_DIR, f"seg_{uuid.uuid4().hex[:8]}.mp3")
        af = f"afade=t=in:st=0:d={fade_d},afade=t=out:st={fade_out}:d={fade_d}"

        # CRITICAL: -ss AFTER -i = frame-accurate seek (not keyframe-based)
        # Keyframe-based seek (-ss before -i) can be off by 1-2 seconds!
        cmd = [
            "ffmpeg", "-hide_banner", "-y",
            "-i", filepath,
            "-ss", str(start_s), "-t", str(dur_s),
            "-af", af,
            "-b:a", str(self.bitrate), temp
        ]
        try:
            subprocess.run(cmd, capture_output=True, check=True)
            return temp
        except Exception as e:
            logger.error(f"Segment extraction failed: {e}")
            return ""

    def _concat_parts(self, parts: list) -> str:
        list_path = os.path.join(DOWNLOADS_DIR, f"concat_{uuid.uuid4().hex[:6]}.txt")
        with open(list_path, "w", encoding="utf-8") as f:
            for p in parts:
                safe_p = os.path.abspath(p).replace("\\", "/")
                f.write(f"file '{safe_p}'\n")

        out = os.path.join(DOWNLOADS_DIR, f"merged_{uuid.uuid4().hex[:6]}.mp3")
        subprocess.run([
            "ffmpeg", "-hide_banner", "-y", "-f", "concat",
            "-safe", "0", "-i", list_path,
            "-c", "copy", out
        ], capture_output=True, check=True)

        for p in parts:
            if os.path.exists(p):
                os.remove(p)
        if os.path.exists(list_path):
            os.remove(list_path)

        return out if os.path.exists(out) else ""

    def _build_output(self, filepath: str, segments: list,
                       title: str, output_dir: str,
                       merged: bool, label: str) -> list:
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")

        if merged:
            parts = [self._trim_segment(filepath, s, e) for s, e in segments]
            parts = [p for p in parts if p]
            if not parts:
                return []

            name = f"{safe_title}_{label}_{date}.mp3" if safe_title \
                else f"{label}_{date}_{uuid.uuid4().hex[:6]}.mp3"
            path = os.path.join(output_dir, name)

            if len(parts) == 1:
                if os.path.exists(path):
                    os.remove(path)
                os.rename(parts[0], path)
            else:
                merged_path = self._concat_parts(parts)
                if merged_path:
                    if os.path.exists(path):
                        os.remove(path)
                    os.rename(merged_path, path)
                else:
                    return []

            return self._enforce_telegram_limit(path)
        else:
            files = []
            for i, (s, e) in enumerate(segments):
                part = self._trim_segment(filepath, s, e)
                if not part:
                    continue
                name = f"{safe_title}_{label}_{i+1}_{date}.mp3" if safe_title \
                    else f"{label}_{i+1}_{date}_{uuid.uuid4().hex[:6]}.mp3"
                final = os.path.join(output_dir, name)
                if os.path.exists(final):
                    os.remove(final)
                os.rename(part, final)
                files.extend(self._enforce_telegram_limit(final))
            return files

    def _export_single(self, filepath: str, title: str,
                        output_dir: str, label: str) -> list:
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")
        name = f"{safe_title}_{date}.mp3" if safe_title \
            else f"{label}_{date}_{uuid.uuid4().hex[:6]}.mp3"
        path = os.path.join(output_dir, name)

        subprocess.run([
            "ffmpeg", "-hide_banner", "-y",
            "-i", filepath,
            "-b:a", str(self.bitrate), path
        ], capture_output=True, check=True)
        return self._enforce_telegram_limit(path)

    def _enforce_telegram_limit(self, filepath: str) -> list:
        try:
            sz_mb = os.path.getsize(filepath) / 1048576
            if sz_mb <= 48.0:
                return [filepath]

            dur_ms = self._get_duration_ms(filepath)
            if dur_ms:
                dur_sec = dur_ms / 1000.0
                target_kbps = int((48.0 * 8 * 1024) / dur_sec)
                if target_kbps >= 16:
                    target_kbps = min(target_kbps, 64)
                    compressed = filepath.replace(".mp3", "_c.mp3")
                    subprocess.run([
                        "ffmpeg", "-hide_banner", "-y",
                        "-i", filepath,
                        "-b:a", f"{target_kbps}k", "-ac", "1",
                        compressed
                    ], capture_output=True, check=True)
                    new_sz = os.path.getsize(compressed) / 1048576
                    if new_sz <= 48.0:
                        os.remove(filepath)
                        os.rename(compressed, filepath)
                        return [filepath]
                    if os.path.exists(compressed):
                        os.remove(compressed)

            parts_n = int((sz_mb // 45.0) + 1)
            seg_time = int((dur_ms / 1000.0) / parts_n) + 1 if dur_ms else 1800

            base, ext = os.path.splitext(filepath)
            pattern = f"{base}_جزء%02d{ext}"
            subprocess.run([
                "ffmpeg", "-hide_banner", "-y",
                "-i", filepath, "-f", "segment",
                "-segment_time", str(seg_time),
                "-c", "copy", pattern
            ], capture_output=True, check=True)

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
        safe = ""
        for ch in text:
            if ch.isalnum() or ch in " _-" or "\u0600" <= ch <= "\u06FF":
                safe += ch
        return safe.strip()[:80]
