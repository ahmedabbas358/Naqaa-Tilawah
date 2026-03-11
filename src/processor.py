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
from pydub.silence import detect_nonsilent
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
        Find all non-silent segments dynamically matching Pydub's extremely accurate behavior.
        To avoid OOM limits on Railway (max 500MB RAM), this function streams the audio
        in safe 5-minute chunks, runs Pydub locally on each chunk, and aggregates them!
        """
        duration_ms = self._get_audio_duration_ms(filepath)
        if not duration_ms:
             logger.warning("ffprobe failed")
             return []
             
        CHUNK_MS = 5 * 60 * 1000 # 5 minutes
        all_loud_segments = []
        
        # We need a temp dir to be safe
        import shutil
        temp_dir = os.path.join(DOWNLOADS_DIR, f"chunks_{uuid.uuid4().hex[:8]}")
        os.makedirs(temp_dir, exist_ok=True)
        
        try:
            for start_t in range(0, int(duration_ms), CHUNK_MS):
                end_t = min(start_t + CHUNK_MS, int(duration_ms))
                start_s = start_t / 1000.0
                dur_s = (end_t - start_t) / 1000.0
                
                temp_path = os.path.join(temp_dir, f"chunk_{start_t}.wav")
                
                # Extract 5-min chunk
                cmd = [
                    "ffmpeg", "-hide_banner", "-y",
                    "-ss", str(start_s),
                    "-i", filepath,
                    "-t", str(dur_s),
                    "-c", "pcm_s16le",
                    temp_path
                ]
                subprocess.run(cmd, capture_output=True, check=True)
                
                # Load exactly 5 minutes into Pydub (~50MB max RAM) and analyze
                chunk_audio = AudioSegment.from_file(temp_path)
                
                silence_thresh = chunk_audio.dBFS - 12
                # min_silence_len=1200 keeps breaks between Surahs clean
                chunk_segments = detect_nonsilent(chunk_audio, min_silence_len=1000, silence_thresh=silence_thresh)
                
                for s, e in chunk_segments:
                    all_loud_segments.append((s + start_t, e + start_t))
                    
                if os.path.exists(temp_path):
                    os.remove(temp_path)
        except Exception as e:
            logger.error(f"Chunked Find Segments Failed: {e}")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
                    
        if not all_loud_segments:
            return []
            
        merged_segments = []
        current_s, current_e = all_loud_segments[0]
        
        for s, e in all_loud_segments[1:]:
            # if segments are extremely close (less than 1 sec apart between chunks)
            # they are the same segment split by our loop.
            if s - current_e < 1200:
                current_e = max(current_e, e)
            else:
                merged_segments.append((current_s, current_e))
                current_s, current_e = s, e
                
        merged_segments.append((current_s, current_e))
        
        logger.info(f"Found {len(merged_segments)} segments via Chunked Pydub")
        
        return merged_segments
            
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
        Smart heuristic to identify Fatiha vs Surah in noisy recordings without relying on parity.
        Prevents repeating Fatiha bugs in long 10-hour Taraweeh recordings.
        """
        fatiha = []
        surah = []
        prev_e = 0

        for i, (s, e) in enumerate(recitations):
            dur_sec = (e - s) / 1000.0
            gap_sec = (s - prev_e) / 1000.0 if i > 0 else float('inf')
            
            if dur_sec > 85.0:
                # Heuristic 1: If duration is massive (> 85s), it's definitely reciting Surah 
                # (or a merged Fatiha+Surah block). Keep it.
                surah.append((s, e))
                logger.info(f"  📖 Surah (Long/Merged): {s/1000:.1f}s-{e/1000:.1f}s ({dur_sec:.1f}s) | gap: {gap_sec:.1f}s")
            elif gap_sec > 14.0:
                # Heuristic 2: Large gap (> 14s) means Ruku/Sujud happened. 
                # This is a new Rak'ah and since duration <= 85s it's Fatiha.
                fatiha.append((s, e))
                logger.info(f"  📗 Fatiha (New Rakah): {s/1000:.1f}s-{e/1000:.1f}s ({dur_sec:.1f}s) | gap: {gap_sec:.1f}s")
            else:
                # Heuristic 3: It's short, but the gap is small (< 14s).
                # This is a continuation of the previous recitation in the same Rak'ah.
                surah.append((s, e))
                logger.info(f"  📖 Surah (Continuation): {s/1000:.1f}s-{e/1000:.1f}s ({dur_sec:.1f}s) | gap: {gap_sec:.1f}s")

            prev_e = e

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

        # Group segments into rakahs based on silence gaps
        rakahs_segments = []
        current_rakah = []
        prev_e = 0
        
        for s, e in recitations:
            gap_sec = (s - prev_e) / 1000.0 if prev_e > 0 else float('inf')
            
            if gap_sec > 14.0:
                # Start of a new Rakah
                if current_rakah:
                    rakahs_segments.append(current_rakah)
                current_rakah = [(s, e)]
            else:
                # Continuation of current Rakah
                current_rakah.append((s, e))
                
            prev_e = e
            
        if current_rakah:
            rakahs_segments.append(current_rakah)
            
        rakahs = []
        for r_segs in rakahs_segments:
            if not r_segs:
                continue
                
            if self.remove_fatiha:
                dur_first = (r_segs[0][1] - r_segs[0][0]) / 1000.0
                if dur_first <= 85.0:
                    keep_segs = r_segs[1:]
                else:
                    keep_segs = r_segs
            else:
                keep_segs = r_segs
                
            if not keep_segs:
                continue
                
            start_ms = keep_segs[0][0]
            end_ms = keep_segs[-1][1]
            rak = self._trim_segment_from_file(filepath, start_ms, end_ms)
            if rak:
                rakahs.append(rak)

        if not rakahs:
            return self._export_single(filepath, title, output_dir, "ركعة")

        # Export each rakah
        files = []
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")

        for i, rak in enumerate(rakahs):
            if not rak: continue
            name = f"{safe_title}_الركعة_{i+1}_{date}.mp3" if safe_title \
                else f"الركعة_{i+1}_{date}_{uuid.uuid4().hex[:6]}.mp3"
            path = os.path.join(output_dir, name)
            if os.path.exists(path):
                os.remove(path)
            os.rename(rak, path)
            sz = os.path.getsize(path) / 1048576
            logger.info(f"Exported: {name} ({sz:.1f}MB)")
            files.extend(self._enforce_telegram_limit(path))

        return files

    def process_clean(self, filepath: str, title: str, output_dir: str) -> list:
        """Just normalize and export."""
        return self._export_single(filepath, title, output_dir, "")

    # ══════════════════════════════════════════
    #             HELPERS
    # ══════════════════════════════════════════

    def _enforce_telegram_limit(self, filepath: str) -> list:
        """Splits files larger than 48MB to comply with Telegram's 50MB API limit safely."""
        try:
            sz_mb = os.path.getsize(filepath) / 1048576
            if sz_mb <= 48.0:
                return [filepath]
                
            logger.info(f"File {filepath} is {sz_mb:.1f}MB, splitting for Telegram API limit...")
            
            dur_ms = self._get_audio_duration_ms(filepath)
            if not dur_ms:
                seg_time = 1800 # fallback 30m
            else:
                parts = int((sz_mb // 45.0) + 1)
                seg_time = int((dur_ms / 1000.0) / parts) + 1
                
            base, ext = os.path.splitext(filepath)
            pattern = f"{base}_جزء%02d{ext}"
            
            cmd = [
                "ffmpeg", "-hide_banner", "-y",
                "-i", filepath,
                "-f", "segment",
                "-segment_time", str(seg_time),
                "-c", "copy",
                pattern
            ]
            subprocess.run(cmd, capture_output=True, check=True)
            
            import glob
            # Match strictly files generated like  _جزء00.mp3
            chunked = sorted(glob.glob(f"{base}_جزء*{ext}"))
            if chunked:
                os.remove(filepath)
                return chunked
            return [filepath]
        except Exception as e:
            logger.error(f"Failed to split large file: {e}")
            return [filepath]

    def _trim_segment_from_file(self, filepath: str, start_ms: int, end_ms: int) -> str:
        """Extract a segment by slicing via ffmpeg locally, returning the mp3 temp path."""
        trimmed_start_ms = max(0, min(start_ms + EDGE_TRIM_MS, end_ms - 1000))
        trimmed_end_ms = max(end_ms - EDGE_TRIM_MS, trimmed_start_ms + 1000)
        
        start_s = trimmed_start_ms / 1000.0
        dur_s = (trimmed_end_ms - trimmed_start_ms) / 1000.0
        fade_out_st = dur_s - (FADE_MS / 1000.0)
        fade_d = FADE_MS / 1000.0
        
        temp_path = os.path.join(DOWNLOADS_DIR, f"seg_{uuid.uuid4().hex[:8]}.mp3")
        
        af_filter = f"afade=t=in:st=0:d={fade_d},afade=t=out:st={fade_out_st}:d={fade_d}"
        
        cmd = [
            "ffmpeg", "-hide_banner", "-y",
            "-ss", str(start_s),
            "-i", filepath,
            "-t", str(dur_s),
            "-af", af_filter,
            "-b:a", str(self.bitrate),
            temp_path
        ]
        
        try:
            subprocess.run(cmd, capture_output=True, check=True)
            return temp_path
        except Exception as e:
            logger.error(f"FFMPEG slice failed: {e}")
            return ""

    def _build_output(self, filepath: str, segments: list,
                       title: str, output_dir: str,
                       merged: bool, label: str) -> list:
        """Build output files using pure ffmpeg to avoid RAM exhaustion."""
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")

        if merged:
            # Merge all segments using ffmpeg concat demuxer
            parts = [self._trim_segment_from_file(filepath, s, e) for s, e in segments]
            parts = [p for p in parts if p]
            if not parts:
                return []

            name = f"{safe_title}_{label}_{date}.mp3" if safe_title \
                else f"{label}_{date}_{uuid.uuid4().hex[:6]}.mp3"
            path = os.path.join(output_dir, name)
            
            gap_path = os.path.join(DOWNLOADS_DIR, "gap_2s.mp3")
            if not os.path.exists(gap_path):
                subprocess.run([
                    "ffmpeg", "-hide_banner", "-y", "-f", "lavfi",
                    "-i", "anullsrc=r=44100:cl=stereo", "-t", str(MERGE_GAP_MS/1000.0),
                    "-b:a", str(self.bitrate), gap_path
                ], capture_output=True, check=True)
                
            list_path = os.path.join(DOWNLOADS_DIR, f"concat_{uuid.uuid4().hex[:6]}.txt")
            with open(list_path, "w", encoding="utf-8") as f:
                for i, p in enumerate(parts):
                    # For windows safety, replace backslashes in path
                    safe_p = os.path.abspath(p).replace("\\", "/")
                    f.write(f"file '{safe_p}'\n")
                    if i < len(parts) - 1:
                        safe_g = os.path.abspath(gap_path).replace("\\", "/")
                        f.write(f"file '{safe_g}'\n")
                        
            subprocess.run([
                "ffmpeg", "-hide_banner", "-y", "-f", "concat",
                "-safe", "0", "-i", list_path,
                "-c", "copy", path
            ], capture_output=True, check=True)
            
            for p in parts:
                if os.path.exists(p): os.remove(p)
            if os.path.exists(list_path): os.remove(list_path)

            sz = os.path.getsize(path) / 1048576
            logger.info(f"Merged: {name} (size: {sz:.1f}MB)")
            return self._enforce_telegram_limit(path)
        else:
            files = []
            for i, (s, e) in enumerate(segments):
                part = self._trim_segment_from_file(filepath, s, e)
                if not part: continue
                name = f"{safe_title}_{label}_{i+1}_{date}.mp3" if safe_title \
                    else f"{label}_{i+1}_{date}_{uuid.uuid4().hex[:6]}.mp3"
                final_path = os.path.join(output_dir, name)
                if os.path.exists(final_path): os.remove(final_path)
                os.rename(part, final_path)
                files.extend(self._enforce_telegram_limit(final_path))
            return files

    def _export_single(self, filepath: str, title: str,
                        output_dir: str, label: str) -> list:
        """Export full audio as single file (Memory safe logic)"""
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")
        name = f"{safe_title}_{date}.mp3" if safe_title \
            else f"{label}_{date}_{uuid.uuid4().hex[:6]}.mp3"
        path = os.path.join(output_dir, name)
        
        cmd = [
            "ffmpeg", "-hide_banner", "-y",
            "-i", filepath,
            "-b:a", str(self.bitrate),
            path
        ]
        subprocess.run(cmd, capture_output=True, check=True)
        return self._enforce_telegram_limit(path)

    @staticmethod
    def _safe(text: str) -> str:
        safe = ""
        for ch in text:
            if ch.isalnum() or ch in " _-" or "\u0600" <= ch <= "\u06FF":
                safe += ch
        return safe.strip()[:80]
