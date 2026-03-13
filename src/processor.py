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
import onnxruntime
import soundfile as sf
import numpy as np
import urllib.request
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
    #   SILERO VAD — Millisecond-accurate voice activity detection
    # ══════════════════════════════════════════════════════════════

    def _detect_speech_vad(self, filepath: str) -> list:
        """
        Uses Silero VAD (ONNX) to find exact speech boundaries.
        Returns: [{"start_ms": 1200, "end_ms": 4500}, ...]
        """
        vad_model_path = os.path.join(DOWNLOADS_DIR, "silero_vad.onnx")
        if not os.path.exists(vad_model_path):
            logger.info("  Downloading Silero VAD model...")
            url = "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx"
            try:
                urllib.request.urlretrieve(url, vad_model_path)
            except Exception as e:
                logger.error(f"  Failed to download VAD model: {e}")
                return []

        # Convert to 16kHz mono WAV for VAD
        wav_path = os.path.join(DOWNLOADS_DIR, f"vad_{uuid.uuid4().hex[:8]}.wav")
        try:
            subprocess.run([
                "ffmpeg", "-hide_banner", "-y", "-i", filepath,
                "-ar", "16000", "-ac", "1", "-f", "wav", wav_path
            ], capture_output=True, check=True)
            
            data, samplerate = sf.read(wav_path)
        except Exception as e:
            logger.error(f"  VAD audio conversion failed: {e}")
            if os.path.exists(wav_path): os.remove(wav_path)
            return []

        # Initialize ONNX Runtime
        opts = onnxruntime.SessionOptions()
        opts.log_severity_level = 4
        sess = onnxruntime.InferenceSession(vad_model_path, providers=['CPUExecutionProvider'])
        
        # VAD Parameters
        window_size_samples = 512 # 32ms window
        threshold = 0.5
        min_silence_duration_ms = 400
        min_speech_duration_ms = 250
        
        min_silence_samples = min_silence_duration_ms * (samplerate / 1000)
        min_speech_samples = min_speech_duration_ms * (samplerate / 1000)

        # Loop through audio chunks
        # Silero VAD v4 requires a single 'state' tensor instead of 'h' and 'c'
        state = np.zeros((2, 1, 128), dtype=np.float32)

        speech_segments = []
        triggered = False
        start_samples = 0
        end_samples = 0

        logger.info(f"  Analyzing VAD for {len(data)/samplerate:.1f}s of audio...")

        for i in range(0, len(data) - window_size_samples, window_size_samples):
            chunk = data[i: i + window_size_samples]
            if len(chunk) < window_size_samples:
                break
                
            ort_inputs = {
                'input': np.expand_dims(chunk, axis=0).astype(np.float32),
                'sr': np.array(samplerate, dtype=np.int64),
                'state': state
            }
            ort_outs = sess.run(None, ort_inputs)
            prob = ort_outs[0][0][0]
            state = ort_outs[1]

            if prob >= threshold and not triggered:
                start_samples = i
                triggered = True
            elif prob < threshold - 0.15 and triggered:
                end_samples = i
                
                if end_samples - start_samples > min_speech_samples:
                    # Found a valid speech segment
                    
                    # Merge if too close to previous segment
                    if len(speech_segments) > 0 and (start_samples - speech_segments[-1]["end_samp"]) < min_silence_samples:
                        speech_segments[-1]["end_samp"] = end_samples
                        speech_segments[-1]["end_ms"] = int(end_samples * 1000 / samplerate)
                    else:
                        speech_segments.append({
                            "start_samp": start_samples,
                            "end_samp": end_samples,
                            "start_ms": int(start_samples * 1000 / samplerate),
                            "end_ms": int(end_samples * 1000 / samplerate)
                        })
                triggered = False

        if triggered:
            # Reached end while triggered
            end_samples = len(data)
            if end_samples - start_samples > min_speech_samples:
                if len(speech_segments) > 0 and (start_samples - speech_segments[-1]["end_samp"]) < min_silence_samples:
                    speech_segments[-1]["end_samp"] = end_samples
                    speech_segments[-1]["end_ms"] = int(end_samples * 1000 / samplerate)
                else:
                    speech_segments.append({
                        "start_samp": start_samples,
                        "end_samp": end_samples,
                        "start_ms": int(start_samples * 1000 / samplerate),
                        "end_ms": int(end_samples * 1000 / samplerate)
                    })

        if os.path.exists(wav_path):
            os.remove(wav_path)
            
        logger.info(f"  VAD detected {len(speech_segments)} distinct speech segments")
        return speech_segments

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
        VAD-BASED pipeline for prayer audio segmentation.
        
        Uses Silero VAD for millisecond-perfect acoustic boundaries.
        Uses Whisper ONLY to map text onto those rigid VAD boundaries.
        Cuts are made exclusively at VAD boundaries.
        
        Returns: (fatiha_segments, surah_segments, full_segments)
        """
        # === STEP 1: Get VAD Acoustic Boundaries ===
        logger.info("=== STEP 1: VAD ACOUSTIC MAPPING ===")
        vad_segments = self._detect_speech_vad(filepath)
        
        if not vad_segments:
            logger.warning("  VAD returned no segments, falling back...")
            return self._run_fallback_pipeline(filepath, total_ms)
            
        for s in vad_segments:
            s["text"] = ""
            s["words"] = []

        # === STEP 2: Get Whisper Transcription ===
        logger.info("=== STEP 2: WHISPER TEXT TRANSCRIPTION ===")
        chunk_duration_ms = 10 * 60 * 1000
        all_words = []

        for chunk_start in range(0, int(total_ms), chunk_duration_ms):
            chunk_end = min(chunk_start + chunk_duration_ms, int(total_ms))
            logger.info(f"  Transcribing chunk {chunk_start/1000:.0f}-{chunk_end/1000:.0f}s...")
            # We still use _transcribe_dual to fetch word lists
            result = self._transcribe_dual(filepath, chunk_start, chunk_end)
            offset = chunk_start / 1000.0
            for w in result["words"]:
                w["start"] = w.get("start", 0) + offset
                w["end"] = w.get("end", 0) + offset
                all_words.append(w)

        if not all_words:
            logger.warning("  No text transcription, falling back...")
            return self._run_fallback_pipeline(filepath, total_ms)

        # === STEP 3: Align Text to VAD ===
        logger.info("=== STEP 3: TEXT-TO-VAD ALIGNMENT ===")
        for w in all_words:
            w_mid = (w["start"] + w["end"]) / 2 * 1000
            
            # Find best segment matching this word's midpoint
            best_idx = -1
            min_dist = 9999999
            
            for idx, s in enumerate(vad_segments):
                if s["start_ms"] <= w_mid <= s["end_ms"]:
                    best_idx = idx
                    break
                
                # If outside, find closest
                dist = min(abs(s["start_ms"] - w_mid), abs(s["end_ms"] - w_mid))
                if dist < min_dist:
                    min_dist = dist
                    best_idx = idx

            if best_idx != -1:
                vad_segments[best_idx]["words"].append(w.get("word", ""))

        # Join words
        for s in vad_segments:
            s["text"] = " ".join(s["words"])

        # === STEP 4: Classify VAD Segments ===
        logger.info("=== STEP 4: VAD SEGMENT CLASSIFICATION ===")

        FATIHA_KEYWORDS = ["الحمد", "رب العالمين", "مالك يوم", "اياك نعبد", "الصراط المستقيم", "المغضوب", "الضالين"]
        
        for idx, seg in enumerate(vad_segments):
            text = seg.get("text", "")
            if not text:
                seg["_type"] = "silence" 
                continue
                
            n_text = normalize_arabic(text)
            
            # Sliding window of +/- 3 segments (~10 seconds of speech context) to overcome tiny VAD breaths
            context_text = " ".join([s.get("text", "") for s in vad_segments[max(0, idx-3):min(len(vad_segments), idx+4)]])
            n_context = normalize_arabic(context_text)
            
            has_fatiha_local = sum(1 for kw in FATIHA_KEYWORDS if normalize_arabic(kw) in n_text)
            has_fatiha_context = sum(1 for kw in FATIHA_KEYWORDS if normalize_arabic(kw) in n_context)
            
            has_dhaallin = any(normalize_arabic(m) in n_text for m in FATIHA_END_WORDS)
            has_amin = any(normalize_arabic(m) in n_text for m in AMIN_WORDS)
            
            has_takbeer = False
            if "الله" in n_text and "اكبر" in n_text:
                has_takbeer = True
            elif any(normalize_arabic(m) in n_text for m in TAKBEER_WORD_1) and any(normalize_arabic(m) in n_text for m in TAKBEER_WORD_2):
                has_takbeer = True
            elif "الله" in n_text and len(n_text.split()) < 3:
                has_takbeer = True
            
            if has_fatiha_local >= 1 and has_fatiha_context >= 2:
                seg["_type"] = "fatiha"
            elif has_dhaallin:
                seg["_type"] = "fatiha_end"
            elif has_amin and len(text.strip().split()) < 5:
                seg["_type"] = "amin"
            elif has_takbeer and len(text.strip().split()) < 5:
                seg["_type"] = "takbeer"
            elif has_takbeer and has_fatiha_local == 0:
                seg["_type"] = "mixed_takbeer"
            else:
                seg["_type"] = "surah"

            dur = (seg["end_ms"] - seg["start_ms"]) / 1000.0
            logger.info(f"  [{seg['_type']:>12}] {seg['start_ms']/1000:.1f}-{seg['end_ms']/1000:.1f}s ({dur:.1f}s) {text[:50]}")

        # === STEP 5: Extract Rakah boundaries ===
        logger.info("=== STEP 5: VAD-BOUNDARY EXTRACTION ===")

        all_fatiha = []
        all_surah = []
        all_full = []
        all_segments = vad_segments # Map for logic portability

        i = 0
        rakah_num = 0
        while i < len(all_segments):
            seg = all_segments[i]
            
            if seg["_type"] in ("fatiha", "fatiha_end"):
                rakah_num += 1
                logger.info(f"  --- Rakah {rakah_num} ---")
                
                fatiha_start_ms = seg["start_ms"]
                
                # Advance through fatiha block
                j = i
                while j < len(all_segments) and all_segments[j]["_type"] in ("fatiha", "fatiha_end", "amin"):
                    j += 1
                
                # The start of the surah is EXACTLY the start of the first surah segment
                surah_start_idx = -1
                for k_start in range(j, min(len(all_segments), j + 10)):
                    if all_segments[k_start]["_type"] == "surah":
                        surah_start_idx = k_start
                        break
                
                if surah_start_idx != -1:
                    surah_start_ms = all_segments[surah_start_idx]["start_ms"]
                else:
                    # Fallback
                    surah_start_ms = all_segments[j-1]["end_ms"] if j > 0 else 0

                # Now find the END of the Surah
                # It is the END of the LAST surah segment before the next Takbeer
                surah_end_idx = -1
                takbeer_found = False
                for k in range(surah_start_idx if surah_start_idx != -1 else j, len(all_segments)):
                    if all_segments[k]["_type"] in ("takbeer", "mixed_takbeer", "fatiha", "fatiha_end"):
                        takbeer_found = True
                        break
                    if all_segments[k]["_type"] == "surah":
                        surah_end_idx = k
                
                if surah_end_idx != -1:
                    surah_end_ms = all_segments[surah_end_idx]["end_ms"]
                elif takbeer_found:
                    surah_end_ms = all_segments[k]["start_ms"]
                else:
                    surah_end_ms = total_ms

                # Find precise Fatiha start (after previous Takbeer)
                if rakah_num > 1 and len(all_surah) > 0:
                     fatiha_start_ms = all_surah[-1][1]
                     for k_back in range(i-1, -1, -1):
                         if all_segments[k_back]["_type"] in ("takbeer", "mixed_takbeer"):
                             # Cut exactly at the end of the previous takbeer segment
                             fatiha_start_ms = all_segments[k_back]["end_ms"]
                             break
                else:
                     fatiha_start_ms = all_segments[i]["start_ms"]

                # Add a tiny 100ms margin to VAD boundaries to capture breath tails safely
                surah_start_ms -= 100
                surah_end_ms += 100

                if surah_end_ms - surah_start_ms >= 3000:
                    all_fatiha.append((fatiha_start_ms, surah_start_ms))
                    all_surah.append((surah_start_ms, surah_end_ms))
                    all_full.append((fatiha_start_ms, surah_end_ms))
                    
                    logger.info(f"  FATIHA: {fatiha_start_ms/1000:.1f} - {surah_start_ms/1000:.1f}s "
                                f"({(surah_start_ms-fatiha_start_ms)/1000:.0f}s)")
                    logger.info(f"  SURAH:  {surah_start_ms/1000:.1f} - {surah_end_ms/1000:.1f}s "
                                f"({(surah_end_ms-surah_start_ms)/1000:.0f}s)")
                else:
                    logger.warning(f"  Skipping Rakah {rakah_num}: surah too short")

                i = k if takbeer_found else len(all_segments)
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
