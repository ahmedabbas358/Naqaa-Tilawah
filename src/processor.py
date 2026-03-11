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
             
        CHUNK_MS = 20 * 60 * 1000 # 20 minutes chunks to minimize overhead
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
                
                # Extract chunk at extreme low quality (16kHz Mono) for lightning-fast analysis
                cmd = [
                    "ffmpeg", "-hide_banner", "-y",
                    "-ss", str(start_s),
                    "-i", filepath,
                    "-t", str(dur_s),
                    "-ar", "16000",
                    "-ac", "1",
                    "-c:a", "pcm_s16le",
                    temp_path
                ]
                subprocess.run(cmd, capture_output=True, check=True)
                
                # Load the tiny lightweight WAV into Pydub 
                logger.info(f"Analyzing chunk {start_s}s to {start_s+dur_s}s...")
                chunk_audio = AudioSegment.from_file(temp_path)
                
                silence_thresh = chunk_audio.max_dBFS - 28
                # min_silence_len=1400 and max_dBFS threshold prevents noisy mosques from destroying silence flags
                chunk_segments = detect_nonsilent(chunk_audio, min_silence_len=1400, silence_thresh=silence_thresh)
                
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
        Group segments into Rak'ahs and intelligently identify Fatiha.
        Uses 8.0 second gaps to split Rak'ahs reliably, and handles fragmented Fatihas.
        """
        fatiha = []
        surah = []
        
        rakahs_segments = []
        current_rakah = []
        prev_e = 0
        
        for s, e in recitations:
            gap_sec = (s - prev_e) / 1000.0 if prev_e > 0 else float('inf')
            if gap_sec > 8.0:
                if current_rakah:
                    rakahs_segments.append(current_rakah)
                current_rakah = [(s, e)]
            else:
                current_rakah.append((s, e))
            prev_e = e
            
        if current_rakah:
            rakahs_segments.append(current_rakah)
            
        for i, r_segs in enumerate(rakahs_segments):
            if not r_segs:
                continue
                
            first_dur = (r_segs[0][1] - r_segs[0][0]) / 1000.0
            
            if first_dur <= 85.0 and len(r_segs) > 1:
                fatiha.append(r_segs[0])
                logger.info(f"  📗 Fatiha (Rakah {i+1}): {r_segs[0][0]/1000:.1f}s ({first_dur:.1f}s)")
                
                f_idx = 1
                while f_idx < len(r_segs):
                    cur_s, cur_e = r_segs[f_idx]
                    prev_s, prev_e = r_segs[f_idx-1]
                    gap = (cur_s - prev_e) / 1000.0
                    total_time = (cur_e - r_segs[0][0]) / 1000.0
                    
                    if gap < 2.0 and total_time < 50.0:
                        fatiha.append(r_segs[f_idx])
                        logger.info(f"  📗 Fatiha Fragment: {cur_s/1000:.1f}s ({gap:.1f}s gap)")
                        f_idx += 1
                    else:
                        break
                        
                for s, e in r_segs[f_idx:]:
                    surah.append((s, e))
                    logger.info(f"  📖 Surah (Rakah {i+1}): {s/1000:.1f}s-{(e-s)/1000:.1f}s")
            elif first_dur <= 85.0 and len(r_segs) == 1:
                fatiha.append(r_segs[0])
                logger.info(f"  📗 Fatiha (Stand-alone): {r_segs[0][0]/1000:.1f}s ({first_dur:.1f}s)")
            else:
                for s, e in r_segs:
                    surah.append((s, e))
                    logger.info(f"  📖 Surah (Merged Block): {s/1000:.1f}s-{(e-s)/1000:.1f}s")
            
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

        if self.remove_fatiha:
            keep = surah_segs if surah_segs else recitations
            logger.info("Removing Fatiha from merged recitation.")
        else:
            keep = recitations
            logger.info("Keeping Fatiha in merged recitation.")

        return self._build_output(filepath, keep, title, output_dir, merged, "تلاوة")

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

        fatiha_segs, surah_segs = self._identify_fatiha_surah(recitations)
        # Using the same gap-based logic but iterating through the unified identified lists
        
        rakahs_segments = []
        current_rakah = []
        prev_e = 0
        
        for s, e in recitations:
            gap_sec = (s - prev_e) / 1000.0 if prev_e > 0 else float('inf')
            
            if gap_sec > 14.0:
                if current_rakah:
                    rakahs_segments.append(current_rakah)
                current_rakah = [(s, e)]
            else:
                current_rakah.append((s, e))
                
            prev_e = e
            
        if current_rakah:
            rakahs_segments.append(current_rakah)
            
        rakahs = []
        for r_segs in rakahs_segments:
            if not r_segs: continue
            
            keep_segs = []
            for s, e in r_segs:
                 if self.remove_fatiha and (s, e) in fatiha_segs:
                     continue # Drop Fatiha
                 keep_segs.append((s, e))
                 
            if not keep_segs: continue
                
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
        """Compress or split files larger than 48MB to comply with Telegram's 50MB API limit safely."""
        try:
            sz_mb = os.path.getsize(filepath) / 1048576
            if sz_mb <= 48.0:
                return [filepath]
                
            dur_ms = self._get_audio_duration_ms(filepath)
            
            if dur_ms:
                dur_sec = dur_ms / 1000.0
                # Calculate required bitrate to fit in 48MB (48 * 8192 kbps = 393216 kilobits)
                target_kbps = int((48.0 * 8192) / dur_sec)
                
                # If target bitrate is 16kbps or higher, we can crush it into one file
                if target_kbps >= 16:
                    target_kbps = min(target_kbps, 64) # Cap max at 64k
                    logger.info(f"File {filepath} is {sz_mb:.1f}MB, compressing to {target_kbps}kbps to fit 50MB limit without splitting.")
                    
                    compressed_path = filepath.replace(".mp3", "_compressed.mp3")
                    cmd = [
                        "ffmpeg", "-hide_banner", "-y",
                        "-i", filepath,
                        "-b:a", f"{target_kbps}k",
                        "-ac", "1", # Mono saves space
                        compressed_path
                    ]
                    subprocess.run(cmd, capture_output=True, check=True)
                    
                    new_sz_mb = os.path.getsize(compressed_path) / 1048576
                    if new_sz_mb <= 48.0:
                        os.remove(filepath)
                        os.rename(compressed_path, filepath)
                        return [filepath]
                    else:
                        logger.warning(f"Compression failed to reach target size ({new_sz_mb:.1f}MB). Falling back to split.")
                        if os.path.exists(compressed_path):
                            os.remove(compressed_path)
            
            logger.info(f"File {filepath} is {sz_mb:.1f}MB, splitting for Telegram API limit...")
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
            chunked = sorted(glob.glob(f"{base}_جزء*{ext}"))
            if chunked:
                os.remove(filepath)
                return chunked
            return [filepath]
        except Exception as e:
            logger.error(f"Failed to split or compress large file: {e}")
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
