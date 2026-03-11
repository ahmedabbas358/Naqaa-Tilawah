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
import subprocess
import re
from pydub import AudioSegment
from pydub.effects import normalize
from config import QUALITY_PRESETS, DOWNLOADS_DIR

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

    # ══════════════════════════════════════════
    #      CORE: Find Non-Silent Segments (FFMPEG)
    # ══════════════════════════════════════════

    def _get_audio_duration_ms(self, filepath: str) -> float:
        """Get audio duration in milliseconds using ffprobe."""
        cmd = [
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration", "-of",
            "default=noprint_wrappers=1:nokey=1", filepath
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=True)
            return float(res.stdout.strip()) * 1000
        except Exception as e:
            logger.error(f"Duration ffprobe failed: {e}")
            return 0

    def _find_segments(self, filepath: str) -> list:
        """
        Find all non-silent segments using ffmpeg silencedetect (uses Almost 0 RAM!).
        
        Returns list of (start_ms, end_ms) tuples for loud segments.
        """
        duration_ms = self._get_audio_duration_ms(filepath)
        if not duration_ms:
             # Fallback to loading via pydub if ffprobe fails
             logger.warning("ffprobe failed, loading full file into memory to find duration")
             duration_ms = len(AudioSegment.from_file(filepath))
             
        # -35dB for 0.5s is a good robust threshold for silence in mosques
        # If the recording is very quiet, this might need fallback logic, but -35dB is standard
        # We try -35dB first, if it finds no segments, we could try -30dB, etc.
        silence_thresholds = ["-35dB", "-25dB"]
        
        for thresh in silence_thresholds:
            cmd = [
                "ffmpeg", "-hide_banner", "-i", filepath,
                "-af", f"silencedetect=noise={thresh}:d=0.5",
                "-f", "null", "-"
            ]
            
            logger.info(f"Running ffmpeg silencedetect with threshold {thresh}")
            res = subprocess.run(cmd, capture_output=True, text=True)
            
            # Parse the stderr output which contains silencedetect tags like:
            # [silencedetect @ 0x...] silence_start: 35.7
            # [silencedetect @ 0x...] silence_end: 37.2 | silence_duration: 1.5
            
            silence_starts = []
            silence_ends = []
            
            for line in res.stderr.split('\n'):
                if "silence_start" in line:
                    match = re.search(r"silence_start:\s*([\d.]+)", line)
                    if match: echo = float(match.group(1)); silence_starts.append(echo * 1000)
                elif "silence_end" in line:
                    match = re.search(r"silence_end:\s*([\d.]+)", line)
                    if match: echo = float(match.group(1)); silence_ends.append(echo * 1000)
            
            # Now invert the silences to get non-silent segments (loud parts)
            # A loud segment is naturally between a silence_end and the next silence_start
            
            loud_segments = []
            current_start = 0.0
            
            for s_start, s_end in zip(silence_starts, silence_ends):
                if s_start > current_start:
                    loud_segments.append((current_start, s_start))
                current_start = s_end
                
            # Handle the last loud segment after the last silence
            if current_start < duration_ms - 200:
                loud_segments.append((current_start, duration_ms))

            # Filter out tiny noise blips (< 200ms) that might arise from edge cases
            merged_segments = []
            for s, e in loud_segments:
                if e - s > 200:
                     merged_segments.append((s, e))

            if len(merged_segments) >= 3:
                segments = merged_segments
                break
            else:
                logger.warning(f"Found too few segments ({len(merged_segments)}) with {thresh}, trying next.")
                segments = merged_segments

        if not segments:
            logger.warning("No segments found by ffmpeg")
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

    def process_recitation_only(self, filepath: str, title: str,
                                  output_dir: str, merged: bool = True) -> list:
        """
        Extract only Surah recitations (remove Fatiha, takbeerat, silences).
        
        If merged=True: merge all Surah segments into ONE file.
        If merged=False: each Surah segment as a separate file.
        """
        segments = self._find_segments(filepath)
        classified = self._classify_segments(segments)
        recitations = classified["recitations"]

        if not recitations:
            logger.warning("No recitation segments found — returning cleaned full audio")
            return self._export_single(filepath, title, output_dir, "تلاوة")

        fatiha_segs, surah_segs = self._identify_fatiha_surah(recitations)

        if not surah_segs:
            # Only found Fatiha? Maybe the entire audio is one recitation.
            # Return all recitations as-is
            logger.info("No Surah segments identified — keeping all recitations")
            surah_segs = recitations

        return self._build_output(filepath, surah_segs, title, output_dir, merged, "تلاوة")

    def process_full_auto(self, filepath: str, title: str,
                           output_dir: str, merged: bool = True) -> list:
        """
        Auto mode: split rakahs, optionally remove Fatiha.
        Each rakah = Fatiha segment + Surah segment.
        
        If remove_fatiha: output only Surah parts.
        Else: output Fatiha + Surah parts for each rakah.
        """
        segments = self._find_segments(filepath)
        classified = self._classify_segments(segments)
        recitations = classified["recitations"]

        if not recitations:
            return self._export_single(filepath, title, output_dir, "ركعة")

        fatiha_segs, surah_segs = self._identify_fatiha_surah(recitations)

        if self.remove_fatiha:
            keep = surah_segs if surah_segs else recitations
        else:
            keep = recitations  # Keep everything

        return self._build_output(filepath, keep, title, output_dir, merged, "ركعة")

    def process_split_rakahs(self, filepath: str, title: str,
                               output_dir: str) -> list:
        """
        Split into rakahs. Each rakah = Fatiha + Surah (paired).
        Output one file per rakah.
        """
        segments = self._find_segments(filepath)
        classified = self._classify_segments(segments)
        recitations = classified["recitations"]

        if not recitations:
            return self._export_single(filepath, title, output_dir, "ركعة")

        # Pair consecutive recitations: (Fatiha, Surah) per rakah
        rakahs = []
        for i in range(0, len(recitations) - 1, 2):
            fatiha_seg = recitations[i]
            surah_seg = recitations[i + 1]

            if self.remove_fatiha:
                rak = self._trim_segment_from_file(filepath, surah_seg[0], surah_seg[1])
            else:
                # Keep both but trim edges of the combined range
                rak = self._trim_segment_from_file(filepath, fatiha_seg[0], surah_seg[1])

            rakahs.append(rak)

        # Handle odd last segment (incomplete rakah)
        if len(recitations) % 2 == 1:
            last = recitations[-1]
            rakahs.append(self._trim_segment_from_file(filepath, last[0], last[1]))

        if not rakahs:
            return self._export_single(filepath, title, output_dir, "ركعة")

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

    def process_clean(self, filepath: str, title: str, output_dir: str) -> list:
        """Just normalize and export."""
        return self._export_single(filepath, title, output_dir, "")

    # ══════════════════════════════════════════
    #             HELPERS
    # ══════════════════════════════════════════

    def _trim_segment_from_file(self, filepath: str, start_ms: int, end_ms: int) -> AudioSegment:
        """Extract a segment by slicing via ffmpeg locally, then load it (Memory Efficient)."""
        trimmed_start_ms = max(0, min(start_ms + EDGE_TRIM_MS, end_ms - 1000))
        trimmed_end_ms = max(end_ms - EDGE_TRIM_MS, trimmed_start_ms + 1000)
        
        start_s = trimmed_start_ms / 1000.0
        dur_s = (trimmed_end_ms - trimmed_start_ms) / 1000.0
        
        temp_path = os.path.join(DOWNLOADS_DIR, f"{uuid.uuid4().hex}.wav")
        # Extremely fast copy subset without re-encoding to minimize RAM usage
        # We extract to WAV because pydub loads WAV super safely and fast
        cmd = [
            "ffmpeg", "-hide_banner", "-y",
            "-ss", str(start_s),
            "-i", filepath,
            "-t", str(dur_s),
            "-c", "pcm_s16le", # Safe standard PCM
            temp_path
        ]
        
        try:
            subprocess.run(cmd, capture_output=True, check=True)
            part = AudioSegment.from_file(temp_path)
            part = part.fade_in(FADE_MS).fade_out(FADE_MS)
            return part
        finally:
             if os.path.exists(temp_path):
                 os.remove(temp_path)

    def _build_output(self, filepath: str, segments: list,
                       title: str, output_dir: str,
                       merged: bool, label: str) -> list:
        """Build output files from selected segments with clean edges."""
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")
        gap = AudioSegment.silent(duration=MERGE_GAP_MS)

        if merged:
            # Merge all segments into one file
            parts = [self._trim_segment_from_file(filepath, s, e) for s, e in segments]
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
                part = normalize(self._trim_segment_from_file(filepath, s, e))
                name = f"{safe_title}_{label}_{i+1}_{date}.mp3" if safe_title \
                    else f"{label}_{i+1}_{date}_{uuid.uuid4().hex[:6]}.mp3"
                path = os.path.join(output_dir, name)
                part.export(path, format=self.output_format, bitrate=self.bitrate)
                files.append(path)
            return files

    def _export_single(self, filepath: str, title: str,
                        output_dir: str, label: str) -> list:
        """Export full audio as single file (Memory safe logic)"""
        audio = AudioSegment.from_file(filepath)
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
