"""
Smart Prayer Audio Processor — Recitation Extraction Engine.
Version: 2.1.0 — Improved takbeer filtering + long recording support.
Instead of trying to find "rakah boundaries" (which fails because
ruku/sujud silences look like between-rakah silences), this engine
takes a fundamentally different approach:

APPROACH:
  1. Use pydub.silence.detect_nonsilent() to find ALL loud segments
  2. Classify each segment by duration:
     - < 3 seconds  → takbeer / noise → DISCARD
     - 3-10 seconds → du'a or short recitation → optional
     - > 10 seconds → Quran recitation (Fatiha or Surah)
  3. Among the long segments, they alternate: Fatiha, Surah, Fatiha, Surah...
     because each rakah starts with Fatiha then a Surah.
  4. For "recitation only": keep only Surah segments (even-numbered)
  5. Merge all kept segments with 2-second gaps → one clean output file

This ALWAYS works because:
  - pydub detect_nonsilent is Python-native (no FFmpeg threshold issues)
  - The alternating pattern (Fatiha→Surah→Fatiha→Surah) is fundamental
    to Islamic prayer and never changes
  - We don't need to know how many rakahs there are
"""

import logging
import os
import uuid
from datetime import datetime
from pydub import AudioSegment
from pydub.silence import detect_nonsilent, detect_silence
from pydub.effects import normalize
from config import QUALITY_PRESETS

logger = logging.getLogger(__name__)

# Classification thresholds (in milliseconds)
MIN_SEGMENT_MS = 4000       # Segments shorter than this = takbeer/noise (was 3000)
MIN_RECITATION_MS = 10000   # Segments longer than this = Quran recitation
FATIHA_MAX_MS = 75000       # Fatiha is at most ~75 seconds
MERGE_GAP_MS = 2000         # 2 second silence between merged segments
EDGE_TRIM_MS = 800          # Trim from edges to remove takbeer bleed (was 500)
FADE_MS = 300               # Fade in/out for clean transitions


class PrayerProcessor:
    def __init__(self, settings: dict = None):
        s = settings or {}
        self.quality = s.get("quality", "high")
        self.remove_fatiha = s.get("remove_fatiha", True)
        self.output_format = "mp3"
        self.bitrate = QUALITY_PRESETS.get(self.quality, QUALITY_PRESETS["high"])["bitrate"]

    # ══════════════════════════════════════════
    #      CORE: Find Non-Silent Segments
    # ══════════════════════════════════════════

    def _find_segments(self, audio: AudioSegment) -> list:
        """
        Find all non-silent segments using pydub (pure Python, reliable).
        
        Uses adaptive silence threshold based on audio loudness.
        Uses short min_silence_len (400ms) to properly separate takbeers
        from adjacent recitation.
        
        Returns list of (start_ms, end_ms) tuples for loud segments.
        """
        avg_dbfs = audio.dBFS
        logger.info(f"Audio: {len(audio)/1000:.0f}s, avg={avg_dbfs:.1f}dBFS")

        # Silence threshold: 15 dB below average loudness
        silence_thresh = avg_dbfs - 15

        # Try to find segments — adjust threshold if too strict/lenient
        # Only try twice to speed up and reduce memory usage
        for adjust in [0, 6]:
            thresh = silence_thresh + adjust
            logger.info(f"Detecting silence strictly (thresh={thresh:.0f}dBFS)")
            segments = detect_nonsilent(
                audio,
                min_silence_len=500,      # 500ms — short enough to catch takbeer gaps
                silence_thresh=thresh,
                seek_step=50,             # 50ms precision (saves CPU compared to 25ms)
            )
            logger.info(f"  thresh={thresh:.0f}dBFS → {len(segments)} segments")
            if 3 <= len(segments) <= 500:
                break

        if not segments:
            logger.warning("No segments found")
            return []

        logger.info(f"Found {len(segments)} segments:")
        for i, (s, e) in enumerate(segments):
            dur = (e - s) / 1000
            label = "🔇" if dur < 3 else ("📖" if dur > 10 else "📌")
            logger.info(f"  {label} Seg {i+1}: {s/1000:.1f}s-{e/1000:.1f}s ({dur:.1f}s)")

        return segments

    def _classify_segments(self, segments: list) -> dict:
        """
        Classify segments by duration.
        
        Returns dict with:
          - "takbeerat": short segments (< 3s) — discard
          - "recitations": long segments (> 10s) — Fatiha or Surah
          - "medium": medium segments (3-10s) — du'a or transitions
        """
        result = {"takbeerat": [], "recitations": [], "medium": []}

        for s, e in segments:
            dur = e - s
            if dur < MIN_SEGMENT_MS:
                result["takbeerat"].append((s, e))
            elif dur >= MIN_RECITATION_MS:
                result["recitations"].append((s, e))
            else:
                result["medium"].append((s, e))

        logger.info(f"Classification: {len(result['recitations'])} recitations, "
                     f"{len(result['medium'])} medium, {len(result['takbeerat'])} takbeerat")

        return result

    def _identify_fatiha_surah(self, recitations: list) -> tuple:
        """
        Among recitation segments, identify Fatiha vs Surah.
        
        Pattern: segments alternate Fatiha→Surah→Fatiha→Surah...
        because each rakah starts with Fatiha then a Surah.
        
        The FIRST recitation in the recording is Fatiha (rakah 1).
        
        Returns: (fatiha_list, surah_list)
        """
        fatiha = []
        surah = []

        for i, seg in enumerate(recitations):
            if i % 2 == 0:
                fatiha.append(seg)
                logger.info(f"  📗 Fatiha: {seg[0]/1000:.1f}s-{seg[1]/1000:.1f}s "
                            f"({(seg[1]-seg[0])/1000:.1f}s)")
            else:
                surah.append(seg)
                logger.info(f"  📖 Surah:  {seg[0]/1000:.1f}s-{seg[1]/1000:.1f}s "
                            f"({(seg[1]-seg[0])/1000:.1f}s)")

        return fatiha, surah

    # ══════════════════════════════════════════
    #          PROCESSING MODES
    # ══════════════════════════════════════════

    def process_recitation_only(self, audio: AudioSegment, title: str,
                                  output_dir: str, merged: bool = True) -> list:
        """
        Extract only Surah recitations (remove Fatiha, takbeerat, silences).
        
        If merged=True: merge all Surah segments into ONE file.
        If merged=False: each Surah segment as a separate file.
        """
        segments = self._find_segments(audio)
        classified = self._classify_segments(segments)
        recitations = classified["recitations"]

        if not recitations:
            logger.warning("No recitation segments found — returning cleaned full audio")
            return self._export_single(audio, title, output_dir, "تلاوة")

        fatiha_segs, surah_segs = self._identify_fatiha_surah(recitations)

        if not surah_segs:
            # Only found Fatiha? Maybe the entire audio is one recitation.
            # Return all recitations as-is
            logger.info("No Surah segments identified — keeping all recitations")
            surah_segs = recitations

        return self._build_output(audio, surah_segs, title, output_dir, merged, "تلاوة")

    def process_full_auto(self, audio: AudioSegment, title: str,
                           output_dir: str, merged: bool = True) -> list:
        """
        Auto mode: split rakahs, optionally remove Fatiha.
        Each rakah = Fatiha segment + Surah segment.
        
        If remove_fatiha: output only Surah parts.
        Else: output Fatiha + Surah parts for each rakah.
        """
        segments = self._find_segments(audio)
        classified = self._classify_segments(segments)
        recitations = classified["recitations"]

        if not recitations:
            return self._export_single(audio, title, output_dir, "ركعة")

        fatiha_segs, surah_segs = self._identify_fatiha_surah(recitations)

        if self.remove_fatiha:
            keep = surah_segs if surah_segs else recitations
        else:
            keep = recitations  # Keep everything

        return self._build_output(audio, keep, title, output_dir, merged, "ركعة")

    def process_split_rakahs(self, audio: AudioSegment, title: str,
                               output_dir: str) -> list:
        """
        Split into rakahs. Each rakah = Fatiha + Surah (paired).
        Output one file per rakah.
        """
        segments = self._find_segments(audio)
        classified = self._classify_segments(segments)
        recitations = classified["recitations"]

        if not recitations:
            return self._export_single(audio, title, output_dir, "ركعة")

        # Pair consecutive recitations: (Fatiha, Surah) per rakah
        rakahs = []
        for i in range(0, len(recitations) - 1, 2):
            fatiha_seg = recitations[i]
            surah_seg = recitations[i + 1]

            if self.remove_fatiha:
                rak = self._trim_segment(audio, surah_seg[0], surah_seg[1])
            else:
                # Keep both but trim edges of the combined range
                rak = self._trim_segment(audio, fatiha_seg[0], surah_seg[1])

            rakahs.append(rak)

        # Handle odd last segment (incomplete rakah)
        if len(recitations) % 2 == 1:
            last = recitations[-1]
            rakahs.append(self._trim_segment(audio, last[0], last[1]))

        if not rakahs:
            return self._export_single(audio, title, output_dir, "ركعة")

        # Export each rakah
        files = []
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")

        for i, rak in enumerate(rakahs):
            rak = normalize(rak)
            name = f"{safe_title}_الركعة_{i+1}_{date}.mp3" if safe_title \
                else f"الركعة_{i+1}_{date}_{uuid.uuid4().hex[:6]}.mp3"
            path = os.path.join(output_dir, name)
            rak.export(path, format=self.output_format, bitrate=self.bitrate)
            sz = os.path.getsize(path) / 1048576
            logger.info(f"Exported: {name} ({len(rak)/1000:.0f}s, {sz:.1f}MB)")
            files.append(path)

        return files

    def process_clean(self, audio: AudioSegment, title: str, output_dir: str) -> list:
        """Just normalize and export."""
        return self._export_single(audio, title, output_dir, "")

    # ══════════════════════════════════════════
    #             HELPERS
    # ══════════════════════════════════════════

    def _trim_segment(self, audio: AudioSegment, start: int, end: int) -> AudioSegment:
        """Extract a segment with edge trimming and fade to remove takbeer bleed."""
        # Trim EDGE_TRIM_MS from both edges (removes partial takbeer sounds)
        trimmed_start = min(start + EDGE_TRIM_MS, end - 1000)
        trimmed_end = max(end - EDGE_TRIM_MS, trimmed_start + 1000)
        part = audio[trimmed_start:trimmed_end]
        # Smooth transitions
        part = part.fade_in(FADE_MS).fade_out(FADE_MS)
        return part

    def _build_output(self, audio: AudioSegment, segments: list,
                       title: str, output_dir: str,
                       merged: bool, label: str) -> list:
        """Build output files from selected segments with clean edges."""
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")
        gap = AudioSegment.silent(duration=MERGE_GAP_MS)

        if merged:
            # Merge all segments into one file
            parts = [self._trim_segment(audio, s, e) for s, e in segments]
            if not parts:
                return []

            combined = parts[0]
            for p in parts[1:]:
                combined += gap + p

            combined = normalize(combined)
            name = f"{safe_title}_{label}_{date}.mp3" if safe_title \
                else f"{label}_{date}_{uuid.uuid4().hex[:6]}.mp3"
            path = os.path.join(output_dir, name)
            combined.export(path, format=self.output_format, bitrate=self.bitrate)
            sz = os.path.getsize(path) / 1048576
            logger.info(f"Merged: {name} ({len(combined)/1000:.0f}s, {sz:.1f}MB)")
            return [path]
        else:
            # Separate files
            files = []
            for i, (s, e) in enumerate(segments):
                part = normalize(self._trim_segment(audio, s, e))
                name = f"{safe_title}_{label}_{i+1}_{date}.mp3" if safe_title \
                    else f"{label}_{i+1}_{date}_{uuid.uuid4().hex[:6]}.mp3"
                path = os.path.join(output_dir, name)
                part.export(path, format=self.output_format, bitrate=self.bitrate)
                files.append(path)
            return files

    def _export_single(self, audio: AudioSegment, title: str,
                        output_dir: str, label: str) -> list:
        """Export full audio as single file."""
        audio = normalize(audio)
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")
        name = f"{safe_title}_{date}.mp3" if safe_title \
            else f"{label}_{date}_{uuid.uuid4().hex[:6]}.mp3"
        path = os.path.join(output_dir, name)
        audio.export(path, format=self.output_format, bitrate=self.bitrate)
        return [path]

    @staticmethod
    def _safe(text: str) -> str:
        safe = ""
        for ch in text:
            if ch.isalnum() or ch in " _-" or "\u0600" <= ch <= "\u06FF":
                safe += ch
        return safe.strip()[:80]
