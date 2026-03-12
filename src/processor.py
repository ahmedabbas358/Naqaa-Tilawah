"""
Smart Prayer Audio Processor — v8.0 (Hybrid AI + Silence Detection)

Architecture:
  Phase 1: ffmpeg silencedetect for MACRO structure (find Ruku/Sujud gaps > 4s)
  Phase 2: Groq Whisper AI transcribes audio chunks
  Phase 3: HYBRID analysis:
           - Use silence gaps as structural skeleton
           - Use AI text to CONFIRM gap classification:
             * Silence + Takbeer before/after = Rakah boundary
             * Silence without Takbeer = internal (Ruku/Sujud)
           - Use AI text to find Fatiha end precisely
  Phase 4: Cut audio at determined timestamps

Key fixes over v7:
  - "سمع الله لمن حمده" removed from Takbeer markers (it's Tasmi', not a boundary)
  - Hybrid silence+AI for Rakah boundaries instead of text-only
  - Smarter Fatiha detection using text markers + silence fallback
  - Proper handling when GROQ_API_KEY is missing
"""

import logging
import os
import re
import uuid
import glob
import json
import subprocess
from datetime import datetime
from config import QUALITY_PRESETS, DOWNLOADS_DIR

logger = logging.getLogger(__name__)

EDGE_TRIM_MS = 100
FADE_MS = 150

# ═══════════════════════════════════════════════
#   TEXT MARKERS for prayer structure detection
# ═══════════════════════════════════════════════

# Fatiha START markers (beginning of recitation)
FATIHA_START_MARKERS = [
    "بسم الله الرحمن الرحيم",
    "الحمد لله رب العالمين",
]

# Fatiha END markers (last verse = "ولا الضالين")
FATIHA_END_MARKERS = [
    "ولا الضالين",
    "ولضالين",
    "غير المغضوب عليهم ولا الضالين",
    "الضالين",
]

# ONLY real Takbeer — NOT "سمع الله لمن حمده" (that's Tasmi', happens WITHIN a Rakah)
TAKBEER_MARKERS = [
    "الله اكبر",
    "الله أكبر",
]

# Markers that indicate we're inside a Rakah (NOT a boundary)
INTERNAL_MARKERS = [
    "سمع الله لمن حمده",
    "ربنا ولك الحمد",
    "سبحان ربي العظيم",
    "سبحان ربي الاعلى",
    "سبحان ربي الأعلى",
]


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


class PrayerProcessor:
    def __init__(self, settings: dict = None):
        s = settings or {}
        self.quality = s.get("quality", "high")
        self.remove_fatiha = s.get("remove_fatiha", True)
        self.output_format = "mp3"
        self.bitrate = QUALITY_PRESETS.get(self.quality, QUALITY_PRESETS["high"])["bitrate"]

    # ══════════════════════════════════════════════════════════════
    #   GROQ WHISPER AI — Arabic transcription with timestamps
    # ══════════════════════════════════════════════════════════════

    def _transcribe_segment(self, filepath: str, start_ms: int = 0,
                              end_ms: int = 0) -> list:
        """
        Transcribe a segment of audio using Groq Whisper API.
        Returns list of segments: [{"text": "...", "start": 0.0, "end": 2.5}, ...]
        """
        api_key = os.environ.get("GROQ_API_KEY", "").strip()
        if not api_key:
            return []

        temp_path = os.path.join(DOWNLOADS_DIR, f"whisper_{uuid.uuid4().hex[:8]}.mp3")

        try:
            if start_ms > 0 or end_ms > 0:
                cmd = ["ffmpeg", "-hide_banner", "-y",
                       "-ss", str(start_ms / 1000.0),
                       "-i", filepath]
                if end_ms > 0:
                    cmd += ["-t", str((end_ms - start_ms) / 1000.0)]
                cmd += ["-b:a", "64k", "-ac", "1", "-ar", "16000", temp_path]
                subprocess.run(cmd, capture_output=True, check=True)
                audio_path = temp_path
            else:
                audio_path = filepath

            import requests

            with open(audio_path, "rb") as f:
                files = {"file": ("audio.mp3", f, "audio/mpeg")}
                data = {
                    "model": "whisper-large-v3",
                    "language": "ar",
                    "response_format": "verbose_json",
                    "timestamp_granularities[]": "segment",
                    "prompt": "بسم الله الرحمن الرحيم الحمد لله رب العالمين الرحمن الرحيم مالك يوم الدين الله أكبر"
                }
                headers = {
                    "Authorization": f"Bearer {api_key}",
                }

                resp = requests.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    headers=headers,
                    files=files,
                    data=data,
                    timeout=120
                )

                if resp.status_code != 200:
                    logger.warning(f"  Groq API HTTP {resp.status_code}: {resp.text[:300]}")
                    return []

                result = resp.json()

            segments = result.get("segments", [])
            logger.info(f"  🤖 Whisper: {len(segments)} segments transcribed")

            for seg in segments[:5]:
                logger.info(f"     [{seg.get('start', 0):.1f}-{seg.get('end', 0):.1f}s] "
                           f"{seg.get('text', '')[:80]}")

            return segments

        except Exception as e:
            logger.warning(f"  Whisper transcription failed: {e}")
            return []
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    # ══════════════════════════════════════════════════════════════
    #   TEXT ANALYSIS HELPERS
    # ══════════════════════════════════════════════════════════════

    def _find_fatiha_end_in_transcript(self, segments: list) -> float:
        """Find the timestamp where Fatiha ends (including Amin if present)."""
        for i, seg in enumerate(segments):
            text = seg.get("text", "")
            end_time = seg.get("end", 0)
            norm_text = normalize_arabic(text)

            is_fatiha_end = False
            for marker in FATIHA_END_MARKERS:
                if normalize_arabic(marker) in norm_text:
                    is_fatiha_end = True
                    break
                    
            if is_fatiha_end:
                logger.info(f"  🎯 Found Fatiha end verse at {end_time:.1f}s")
                final_end_time = end_time
                
                # Look ahead a few segments for "Amin"
                for j in range(i, min(len(segments), i + 4)):
                    ahead_text = normalize_arabic(segments[j].get("text", ""))
                    words = ahead_text.split()
                    if any("امين" in w for w in words):
                        final_end_time = segments[j].get("end", 0)
                        logger.info(f"  🎯 Found 'Amin' at {final_end_time:.1f}s")
                        break
                        
                return final_end_time

        return -1

    def _classify_segment_text(self, text: str) -> str:
        """
        Classify a transcript segment's text.
        Returns: 'takbeer', 'internal', 'fatiha_start', 'fatiha_end', or 'recitation'
        """
        norm = normalize_arabic(text)

        # Check Takbeer (ONLY "الله أكبر")
        for marker in TAKBEER_MARKERS:
            nm = normalize_arabic(marker)
            if nm in norm:
                # Make sure it's primarily a takbeer (short text)
                # If the segment has lots of other text, it's recitation containing the phrase
                if len(norm.strip()) < 30:
                    return "takbeer"

        # Check internal prayer markers (Tasmi', Tasbih)
        for marker in INTERNAL_MARKERS:
            nm = normalize_arabic(marker)
            if nm in norm:
                return "internal"

        # Check Fatiha end
        for marker in FATIHA_END_MARKERS:
            nm = normalize_arabic(marker)
            if nm in norm:
                return "fatiha_end"

        # Check Fatiha start
        for marker in FATIHA_START_MARKERS:
            nm = normalize_arabic(marker)
            if nm in norm:
                return "fatiha_start"

        return "recitation"

    def _find_takbeers_in_transcript(self, segments: list) -> list:
        """Find Takbeer positions that are actual Rakah boundaries."""
        positions = []
        for seg in segments:
            text = seg.get("text", "")
            cls = self._classify_segment_text(text)
            if cls == "takbeer":
                positions.append({
                    "start": seg.get("start", 0),
                    "end": seg.get("end", 0),
                    "text": text.strip()
                })
        return positions

    # ══════════════════════════════════════════════════════════════
    #   PHASE 1: SILENCE DETECTION (ffmpeg)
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

    def _silences_to_blocks(self, silences: list, total_ms: int) -> list:
        """Convert silence gaps to sound blocks."""
        if not silences:
            return [(0, total_ms)]

        blocks = []
        if silences[0]["start_ms"] > 500:
            blocks.append((0, silences[0]["start_ms"]))

        for i in range(len(silences) - 1):
            block_start = silences[i]["end_ms"]
            block_end = silences[i + 1]["start_ms"]
            if block_end - block_start > 500:
                blocks.append((block_start, block_end))

        if total_ms - silences[-1]["end_ms"] > 500:
            blocks.append((silences[-1]["end_ms"], total_ms))

        return blocks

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
            return self._run_hybrid_pipeline(filepath, total_ms)
        else:
            return self._run_fallback_pipeline(filepath, total_ms)

    def _run_hybrid_pipeline(self, filepath: str, total_ms: int) -> tuple:
        """
        HYBRID pipeline: silence detection + AI text confirmation.

        Strategy:
        1. Find ALL silences > 3s (structural skeleton)
        2. Transcribe the audio with Whisper
        3. For each silence gap, check if Takbeer text appears near it
           - Silence + preceding/following Takbeer = Rakah boundary
           - Silence without Takbeer = internal (Ruku/Sujud) — SKIP
        4. Within each Rakah, use AI text to find exact Fatiha end
        """
        # === STEP 1: Find silences ===
        logger.info("=== STEP 1: SILENCE DETECTION ===")
        silences = self._detect_silences(filepath, min_dur=3.0, noise_db=-35)
        if not silences:
            silences = self._detect_silences(filepath, min_dur=2.5, noise_db=-30)
        if not silences:
            silences = self._detect_silences(filepath, min_dur=2.0, noise_db=-25)

        for s in silences:
            logger.info(f"  Silence: {s['start_ms']/1000:.1f}-{s['end_ms']/1000:.1f}s "
                       f"(dur={s['dur_ms']/1000:.1f}s)")

        # === STEP 2: AI TRANSCRIPTION ===
        logger.info("=== STEP 2: AI TRANSCRIPTION ===")
        chunk_duration_ms = 10 * 60 * 1000  # 10 minutes
        all_segments = []

        for chunk_start in range(0, int(total_ms), chunk_duration_ms):
            chunk_end = min(chunk_start + chunk_duration_ms, int(total_ms))
            logger.info(f"  Transcribing chunk {chunk_start/1000:.0f}-{chunk_end/1000:.0f}s...")

            segments = self._transcribe_segment(filepath, chunk_start, chunk_end)

            for seg in segments:
                seg["start"] = seg.get("start", 0) + chunk_start / 1000.0
                seg["end"] = seg.get("end", 0) + chunk_start / 1000.0
                all_segments.append(seg)

        if not all_segments:
            logger.warning("  AI transcription returned no segments, falling back...")
            return self._run_fallback_pipeline(filepath, total_ms)

        logger.info(f"  Total segments: {len(all_segments)}")

        # === STEP 3: CLASSIFY SILENCES using AI text ===
        logger.info("=== STEP 3: HYBRID RAKAH DETECTION ===")

        # Build a text timeline: for each second, what text is there?
        rakah_boundaries = []  # List of (boundary_start_ms, boundary_end_ms)

        for sil in silences:
            sil_start_s = sil["start_ms"] / 1000.0
            sil_end_s = sil["end_ms"] / 1000.0
            sil_dur_s = sil["dur_ms"] / 1000.0

            # Look for Takbeer in segments near this silence (within 5s before/after)
            has_takbeer_before = False
            has_takbeer_after = False
            has_internal_marker = False

            for seg in all_segments:
                seg_start = seg.get("start", 0)
                seg_end = seg.get("end", 0)
                cls = self._classify_segment_text(seg.get("text", ""))

                # Check 5s window before silence
                if seg_end >= sil_start_s - 5 and seg_end <= sil_start_s + 1:
                    if cls == "takbeer":
                        has_takbeer_before = True
                    if cls == "internal":
                        has_internal_marker = True

                # Check 5s window after silence
                if seg_start >= sil_end_s - 1 and seg_start <= sil_end_s + 5:
                    if cls == "takbeer":
                        has_takbeer_after = True
                    if cls == "internal":
                        has_internal_marker = True

            # Decision logic:
            is_boundary = False
            cut_start = sil["start_ms"]
            cut_end = sil["end_ms"]

            if has_internal_marker and not (has_takbeer_before or has_takbeer_after):
                # This is Ruku/Sujud — NOT a boundary
                logger.info(f"  Silence at {sil_start_s:.1f}s: INTERNAL (Ruku/Sujud)")
            elif has_takbeer_before or has_takbeer_after:
                if sil_dur_s >= 4.0:
                    is_boundary = True
                    # Find exact Takbeer boundaries to trim them out of the audio
                    if has_takbeer_before:
                        # Cut right BEFORE the preceding Takbeer so it's EXCLUDED from the first rakah
                        for seg in all_segments:
                            if seg.get("end", 0) >= sil_start_s - 5 and seg.get("end", 0) <= sil_start_s + 1:
                                if self._classify_segment_text(seg.get("text", "")) == "takbeer":
                                    cut_start = int(seg.get("start", 0) * 1000)
                    if has_takbeer_after:
                        # Cut right AFTER the trailing Takbeer so it's EXCLUDED from the next rakah
                        for seg in all_segments:
                            if seg.get("start", 0) >= sil_end_s - 1 and seg.get("start", 0) <= sil_end_s + 5:
                                if self._classify_segment_text(seg.get("text", "")) == "takbeer":
                                    cut_end = int(seg.get("end", 0) * 1000)

                    logger.info(f"  Silence at {sil_start_s:.1f}s: ✅ RAKAH BOUNDARY "
                               f"(Takbeer + {sil_dur_s:.1f}s silence) | Trimmed: {cut_start/1000:.1f}s-{cut_end/1000:.1f}s")
                else:
                    logger.info(f"  Silence at {sil_start_s:.1f}s: Short Takbeer gap ({sil_dur_s:.1f}s) — skip")
            elif sil_dur_s >= 15.0:
                is_boundary = True
                logger.info(f"  Silence at {sil_start_s:.1f}s: ✅ LONG BOUNDARY "
                           f"({sil_dur_s:.1f}s — likely Tashahhud/Salam)")
            else:
                logger.info(f"  Silence at {sil_start_s:.1f}s: Unknown ({sil_dur_s:.1f}s) — skip")

            if is_boundary:
                rakah_boundaries.append((cut_start, cut_end))

        # Build Rakahs from boundaries
        rakahs = []
        last_end = 0

        for bnd_start, bnd_end in rakah_boundaries:
            if bnd_start - last_end > 10000:  # Rakah must be > 10s
                rakahs.append({
                    "start_ms": last_end,
                    "end_ms": bnd_start,
                    "segments": [s for s in all_segments
                                 if s["start"] >= last_end / 1000.0
                                 and s["end"] <= bnd_start / 1000.0]
                })
            last_end = bnd_end

        # Last Rakah
        if int(total_ms) - last_end > 10000:
            rakahs.append({
                "start_ms": last_end,
                "end_ms": int(total_ms),
                "segments": [s for s in all_segments
                             if s["start"] >= last_end / 1000.0]
            })

        logger.info(f"  Total Rakahs detected: {len(rakahs)}")
        for i, r in enumerate(rakahs):
            dur = (r["end_ms"] - r["start_ms"]) / 1000.0
            logger.info(f"    Rak {i+1}: {r['start_ms']/1000:.1f}-{r['end_ms']/1000:.1f}s ({dur:.0f}s)")

        if not rakahs:
            rakahs = [{"start_ms": 0, "end_ms": int(total_ms), "segments": all_segments}]

        # === STEP 4: FATIHA DETECTION within each Rakah ===
        logger.info("=== STEP 4: FATIHA DETECTION ===")
        all_fatiha = []
        all_surah = []
        all_full = []

        for i, rakah in enumerate(rakahs):
            r_start = rakah["start_ms"]
            r_end = rakah["end_ms"]
            r_dur = (r_end - r_start) / 1000.0
            all_full.append((r_start, r_end))

            # Try AI-based Fatiha detection first
            fatiha_end_s = self._find_fatiha_end_in_transcript(rakah["segments"])

            if fatiha_end_s > 0:
                fatiha_end_ms = int(fatiha_end_s * 1000)

                # Find the NEXT silence after Fatiha end marker (the pause between Fatiha and Surah)
                # This is more accurate than a fixed 2s buffer
                next_silence_end = fatiha_end_ms
                for sil in silences:
                    if sil["start_ms"] >= fatiha_end_ms - 500 and sil["start_ms"] <= fatiha_end_ms + 5000:
                        next_silence_end = sil["end_ms"]
                        logger.info(f"  Found pause after Fatiha at {sil['end_ms']/1000:.1f}s")
                        break

                if next_silence_end == fatiha_end_ms:
                    # No silence found, add a small buffer
                    next_silence_end = min(fatiha_end_ms + 1500, r_end)

                all_fatiha.append((r_start, next_silence_end))
                if next_silence_end < r_end - 5000:  # Surah must be > 5s
                    all_surah.append((next_silence_end, r_end))
                    logger.info(f"  📗 FATIHA (Rak {i+1}): {r_start/1000:.1f}-{next_silence_end/1000:.1f}s")
                    logger.info(f"  📖 SURAH  (Rak {i+1}): {next_silence_end/1000:.1f}-{r_end/1000:.1f}s")
                else:
                    logger.info(f"  📗 Rak {i+1}: ALL FATIHA (very short surah)")
            else:
                # Fallback: use silence detection to find Fatiha boundary
                fatiha_split = self._find_fatiha_split_ffmpeg(filepath, r_start, r_end)
                if fatiha_split > 0:
                    all_fatiha.append((r_start, fatiha_split))
                    all_surah.append((fatiha_split, r_end))
                    logger.info(f"  📗 FATIHA (Rak {i+1}) [fallback]: {r_start/1000:.1f}-{fatiha_split/1000:.1f}s")
                    logger.info(f"  📖 SURAH  (Rak {i+1}) [fallback]: {fatiha_split/1000:.1f}-{r_end/1000:.1f}s")
                else:
                    if r_dur < 60:
                        logger.info(f"  📗 Rak {i+1}: Short ({r_dur:.0f}s) → FATIHA only")
                        all_fatiha.append((r_start, r_end))
                    else:
                        logger.info(f"  📖 Rak {i+1}: No Fatiha marker → ALL SURAH")
                        all_surah.append((r_start, r_end))

        return all_fatiha, all_surah, all_full

    def _run_fallback_pipeline(self, filepath: str, total_ms: int) -> tuple:
        """Fallback pipeline using only ffmpeg silencedetect (no AI)."""
        logger.info("=== FALLBACK: ffmpeg silencedetect pipeline ===")

        silences = self._detect_silences(filepath, min_dur=3.0, noise_db=-35)
        if not silences:
            silences = self._detect_silences(filepath, min_dur=3.0, noise_db=-30)
        if not silences:
            silences = self._detect_silences(filepath, min_dur=2.5, noise_db=-25)

        sil_tuples = [(s["start_ms"], s["end_ms"]) for s in silences]
        blocks = self._silences_to_blocks(silences, int(total_ms))
        logger.info(f"  Sound blocks: {len(blocks)}")

        if not blocks:
            return [], [], []

        # Estimate rakahs from duration (A typical rakah is 1-3 minutes)
        minutes = total_ms / 60000
        if minutes < 1.5:
            expected_rakahs = 1
        elif minutes < 4.0:
            # 2 to 3 mins is typically a 2-rakah prayer (e.g Fajr or short recording)
            expected_rakahs = 2
        elif minutes < 10.0:
            expected_rakahs = 4
        else:
            expected_rakahs = max(1, int(minutes / 2.5))

        max_boundaries = expected_rakahs - 1
        logger.info(f"  Expected {expected_rakahs} rakahs → looking for {max_boundaries} boundaries")

        if max_boundaries <= 0 or not silences:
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
        # Margin is how close to the edges we allow a boundary (e.g 10s minimum)
        margin = 10000
        candidates = [s for s in silences
                      if s["start_ms"] > margin and s["end_ms"] < total_ms - margin]

        candidates.sort(key=lambda s: (s["dur_ms"], s.get("depth", 0)), reverse=True)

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
        # This is the pause between Fatiha and Surah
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

        cmd = [
            "ffmpeg", "-hide_banner", "-y",
            "-ss", str(start_s), "-i", filepath,
            "-t", str(dur_s), "-af", af,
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
