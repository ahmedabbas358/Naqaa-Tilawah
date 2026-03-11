"""
Smart Prayer Audio Processor — State-Machine Recitation Engine v3.0

Architecture:
  Phase 1: DETECT — Use pydub chunked silence detection to find ALL non-silent segments.
  Phase 2: CLASSIFY — Tag each segment as TAKBEER (<4s) or RECITATION (>=4s).
  Phase 3: PARSE — State Machine walks the timeline chronologically:
     - Counts TAKBEER events between RECITATIONs.
     - If >= 2 Takbeers seen → Rak'ah boundary (Imam did Ruku+Sujud).
     - If 1 Takbeer + gap > 8s → Rak'ah boundary.
     - If 0 Takbeers + gap > 15s → Rak'ah boundary (silent Ruku).
  Phase 4: FATIHA — First recitation(s) in each Rak'ah, up to ~90s combined duration.
  Phase 5: OUTPUT — Export based on mode (merged/separate/rakahs/clean).

This is a complete rewrite fixing all known bugs from v1/v2.
"""

import logging
import os
import uuid
import glob
import shutil
import subprocess
import re
from datetime import datetime
from pydub import AudioSegment
from pydub.silence import detect_nonsilent
from config import QUALITY_PRESETS, DOWNLOADS_DIR

logger = logging.getLogger(__name__)

# ══════════════════════════════════════════════════════════════
#                       CONSTANTS
# ══════════════════════════════════════════════════════════════

TAKBEER_MAX_MS = 4000       # Segments < 4s = Takbeer/noise
MERGE_GAP_MS = 2000         # 2s silence between merged segments
EDGE_TRIM_MS = 200          # Gentle 200ms edge trim (was 800ms — that destroyed audio!)
FADE_MS = 250               # Subtle fade in/out
FATIHA_MAX_DURATION_S = 90  # Fatiha is at most ~90 seconds (slow reciters)
CHUNK_DURATION_MS = 15 * 60 * 1000  # 15-minute analysis chunks for RAM safety


class PrayerProcessor:
    def __init__(self, settings: dict = None):
        s = settings or {}
        self.quality = s.get("quality", "high")
        self.remove_fatiha = s.get("remove_fatiha", True)
        self.output_format = "mp3"
        self.bitrate = QUALITY_PRESETS.get(self.quality, QUALITY_PRESETS["high"])["bitrate"]

    # ══════════════════════════════════════════════════════════════
    #   PHASE 1: DETECT — Find all non-silent segments via Pydub
    # ══════════════════════════════════════════════════════════════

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
        Find all non-silent segments using chunked Pydub analysis.
        
        Strategy:
        - Extract 15-min WAV chunks at 16kHz mono (tiny RAM footprint).
        - Run pydub detect_nonsilent on each chunk.
        - Merge segments that were split by chunk boundaries.
        
        Tuning:
        - min_silence_len=700ms: Catches real pauses between Fatiha/Surah
          without merging Takbeers into recitations. Research shows 500-1000ms
          is optimal for Quran recitation pauses.
        - silence_thresh=dBFS-16: Standard robust threshold.
        - seek_step=10: Faster analysis with minimal accuracy loss.
        """
        duration_ms = self._get_audio_duration_ms(filepath)
        if not duration_ms:
            logger.warning("ffprobe failed to get duration")
            return []

        all_segments = []
        temp_dir = os.path.join(DOWNLOADS_DIR, f"chunks_{uuid.uuid4().hex[:8]}")
        os.makedirs(temp_dir, exist_ok=True)

        try:
            for start_t in range(0, int(duration_ms), CHUNK_DURATION_MS):
                end_t = min(start_t + CHUNK_DURATION_MS, int(duration_ms))
                start_s = start_t / 1000.0
                dur_s = (end_t - start_t) / 1000.0

                temp_path = os.path.join(temp_dir, f"chunk_{start_t}.wav")

                # Extract chunk at 16kHz mono for minimal RAM usage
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

                logger.info(f"Analyzing chunk {start_s:.0f}s to {start_s + dur_s:.0f}s...")
                chunk_audio = AudioSegment.from_file(temp_path)

                # Use average dBFS - 16 as threshold (robust for most mosque recordings)
                silence_thresh = chunk_audio.dBFS - 16
                chunk_segments = detect_nonsilent(
                    chunk_audio,
                    min_silence_len=700,
                    silence_thresh=silence_thresh,
                    seek_step=10
                )

                # Offset segments to absolute timeline
                for s, e in chunk_segments:
                    all_segments.append((s + start_t, e + start_t))

                # Clean up chunk immediately
                if os.path.exists(temp_path):
                    os.remove(temp_path)

        except Exception as e:
            logger.error(f"Chunked segment detection failed: {e}")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

        if not all_segments:
            return []

        # Merge segments split by chunk boundaries (< 1.5s gap = same segment)
        merged = []
        cur_s, cur_e = all_segments[0]
        for s, e in all_segments[1:]:
            if s - cur_e < 1500:
                cur_e = max(cur_e, e)
            else:
                merged.append((cur_s, cur_e))
                cur_s, cur_e = s, e
        merged.append((cur_s, cur_e))

        logger.info(f"Phase 1 DETECT: Found {len(merged)} raw segments")
        for i, (s, e) in enumerate(merged):
            dur = (e - s) / 1000.0
            logger.info(f"  Seg {i+1}: {s/1000:.1f}s — {e/1000:.1f}s ({dur:.1f}s)")

        return merged

    # ══════════════════════════════════════════════════════════════
    #   PHASE 2: CLASSIFY — Tag segments as TAKBEER or RECITATION
    # ══════════════════════════════════════════════════════════════

    def _classify_segments(self, segments: list) -> list:
        """
        Classify each segment chronologically.
        TAKBEER: < 4 seconds (Allahu Akbar, Sami'Allahu liman hamidah, Ameen)
        RECITATION: >= 4 seconds (Fatiha, Surah, Du'a)
        """
        timeline = []
        rec_count = 0
        tak_count = 0

        for s, e in segments:
            dur_ms = e - s
            if dur_ms < TAKBEER_MAX_MS:
                timeline.append({"type": "TAKBEER", "start": s, "end": e, "dur": dur_ms})
                tak_count += 1
            else:
                timeline.append({"type": "RECITATION", "start": s, "end": e, "dur": dur_ms})
                rec_count += 1

        logger.info(f"Phase 2 CLASSIFY: {rec_count} recitations, {tak_count} takbeerat")
        return timeline

    # ══════════════════════════════════════════════════════════════
    #   PHASE 3: PARSE — State Machine to identify Rak'ah boundaries
    # ══════════════════════════════════════════════════════════════

    def _parse_rakahs(self, timeline: list) -> list:
        """
        State Machine Parser:
        Walks through the chronological timeline and groups RECITATIONs into Rak'ahs.
        
        Rak'ah Boundary Rules (in priority order):
        1. >= 2 Takbeers between recitations → New Rak'ah (Ruku + Sujud confirmed)
        2. 1 Takbeer + gap > 8s → New Rak'ah (single audible Takbeer + silent movements)
        3. 0 Takbeers + gap > 15s → New Rak'ah (all movements were silent/not captured)
        
        Returns: list of Rak'ahs, where each Rak'ah is a list of (start_ms, end_ms) tuples.
        """
        rakahs = []
        current_rakah = []
        takbeers_since_last_rec = 0
        last_rec_end = 0

        for item in timeline:
            if item["type"] == "TAKBEER":
                takbeers_since_last_rec += 1
                continue

            # It's a RECITATION
            s, e = item["start"], item["end"]
            gap_sec = (s - last_rec_end) / 1000.0 if last_rec_end > 0 else float('inf')

            is_new_rakah = False
            reason = ""

            if last_rec_end == 0:
                is_new_rakah = True
                reason = "First Recitation"
            elif takbeers_since_last_rec >= 2:
                is_new_rakah = True
                reason = f"{takbeers_since_last_rec} Takbeers"
            elif takbeers_since_last_rec == 1 and gap_sec > 8.0:
                is_new_rakah = True
                reason = f"1 Takbeer + {gap_sec:.1f}s gap"
            elif takbeers_since_last_rec == 0 and gap_sec > 15.0:
                is_new_rakah = True
                reason = f"Silent gap {gap_sec:.1f}s"

            if is_new_rakah:
                if current_rakah:
                    rakahs.append(current_rakah)
                current_rakah = [(s, e)]
                if reason != "First Recitation":
                    logger.info(f"  🔄 New Rak'ah #{len(rakahs)+1} at {s/1000:.1f}s ({reason})")
            else:
                current_rakah.append((s, e))

            takbeers_since_last_rec = 0
            last_rec_end = e

        if current_rakah:
            rakahs.append(current_rakah)

        logger.info(f"Phase 3 PARSE: Found {len(rakahs)} Rak'ahs")
        return rakahs

    # ══════════════════════════════════════════════════════════════
    #   PHASE 4: FATIHA — Identify Fatiha within each Rak'ah
    # ══════════════════════════════════════════════════════════════

    def _split_fatiha_surah(self, rakahs: list) -> tuple:
        """
        For each Rak'ah, identify which segments are Fatiha and which are Surah.
        
        Algorithm:
        - The first segment(s) in a Rak'ah are Fatiha.
        - If the first segment is short (< FATIHA_MAX_DURATION_S) and the gap
          to the next segment is small (< 3.0s — just a breath), they are
          both part of Fatiha (fragmented by Imam's breathing).
        - Once accumulated Fatiha duration exceeds FATIHA_MAX_DURATION_S,
          OR the gap to the next segment is large, the rest is Surah.
        
        Returns: (fatiha_segments, surah_segments, all_recitations)
        """
        all_fatiha = []
        all_surah = []
        all_recitations = []

        for i, r_segs in enumerate(rakahs):
            if not r_segs:
                continue

            # Collect all recitations
            for s, e in r_segs:
                all_recitations.append((s, e))

            # If only 1 segment in this Rak'ah, it could be either
            if len(r_segs) == 1:
                dur_s = (r_segs[0][1] - r_segs[0][0]) / 1000.0
                if dur_s <= FATIHA_MAX_DURATION_S:
                    # Short single segment = likely just Fatiha (no Surah captured)
                    all_fatiha.append(r_segs[0])
                    logger.info(f"  📗 Fatiha (solo, Rak'ah {i+1}): {dur_s:.1f}s")
                else:
                    # Long single segment = Fatiha+Surah merged (can't separate)
                    all_surah.append(r_segs[0])
                    logger.info(f"  📖 Merged Block (Rak'ah {i+1}): {dur_s:.1f}s")
                continue

            # Multiple segments: first one(s) are Fatiha
            fatiha_end_idx = 1  # At least the first segment is Fatiha
            fatiha_dur = (r_segs[0][1] - r_segs[0][0]) / 1000.0

            # Re-glue fragmented Fatiha: if gap < 3s and total < 90s
            while fatiha_end_idx < len(r_segs):
                gap = (r_segs[fatiha_end_idx][0] - r_segs[fatiha_end_idx - 1][1]) / 1000.0
                next_dur = (r_segs[fatiha_end_idx][1] - r_segs[fatiha_end_idx][0]) / 1000.0

                if gap <= 3.0 and fatiha_dur + next_dur <= FATIHA_MAX_DURATION_S:
                    fatiha_dur += next_dur
                    fatiha_end_idx += 1
                else:
                    break

            # Tag Fatiha segments
            for s, e in r_segs[:fatiha_end_idx]:
                all_fatiha.append((s, e))
                logger.info(f"  📗 Fatiha (Rak'ah {i+1}): {s/1000:.1f}s-{e/1000:.1f}s ({(e-s)/1000:.1f}s)")

            # Tag Surah segments
            for s, e in r_segs[fatiha_end_idx:]:
                all_surah.append((s, e))
                logger.info(f"  📖 Surah (Rak'ah {i+1}): {s/1000:.1f}s-{e/1000:.1f}s ({(e-s)/1000:.1f}s)")

        logger.info(f"Phase 4 FATIHA: {len(all_fatiha)} Fatiha segs, {len(all_surah)} Surah segs")
        return all_fatiha, all_surah, all_recitations

    # ══════════════════════════════════════════════════════════════
    #                    PROCESSING MODES
    # ══════════════════════════════════════════════════════════════

    def _run_pipeline(self, filepath: str) -> tuple:
        """Run the full 4-phase pipeline. Returns (fatiha, surah, all_recitations, rakahs, timeline)."""
        segments = self._find_segments(filepath)
        if not segments:
            return [], [], [], [], []

        timeline = self._classify_segments(segments)
        rakahs = self._parse_rakahs(timeline)
        fatiha, surah, all_recs = self._split_fatiha_surah(rakahs)

        return fatiha, surah, all_recs, rakahs, timeline

    def process_recitation_only(self, filepath: str, title: str,
                                  output_dir: str, merged: bool = True) -> list:
        """
        📖 Mode: Merged/Separate Recitation
        Extract Surah recitations only. Removes Takbeers, silences, and optionally Fatiha.
        merged=True → one combined file. merged=False → each Surah as separate file.
        """
        fatiha, surah, all_recs, rakahs, timeline = self._run_pipeline(filepath)

        if not all_recs:
            logger.warning("No recitation segments found — returning full audio")
            return self._export_single(filepath, title, output_dir, "تلاوة")

        if self.remove_fatiha:
            keep = surah if surah else all_recs
            logger.info(f"Mode: Recitation Only — Fatiha REMOVED ({len(keep)} segments)")
        else:
            keep = all_recs
            logger.info(f"Mode: Recitation Only — Fatiha KEPT ({len(keep)} segments)")

        return self._build_output(filepath, keep, title, output_dir, merged, "تلاوة")

    def process_full_auto(self, filepath: str, title: str,
                           output_dir: str, merged: bool = True) -> list:
        """
        Auto mode: same as recitation_only but with 'ركعة' label.
        """
        fatiha, surah, all_recs, rakahs, timeline = self._run_pipeline(filepath)

        if not all_recs:
            return self._export_single(filepath, title, output_dir, "ركعة")

        if self.remove_fatiha:
            keep = surah if surah else all_recs
        else:
            keep = all_recs

        return self._build_output(filepath, keep, title, output_dir, merged, "ركعة")

    def process_split_rakahs(self, filepath: str, title: str,
                               output_dir: str) -> list:
        """
        ✂️ Mode: Split Rak'ahs
        Output one file per Rak'ah. If remove_fatiha=True, each Rak'ah file
        contains only its Surah portion. Otherwise, contains Fatiha+Surah.
        """
        fatiha, surah, all_recs, rakahs, timeline = self._run_pipeline(filepath)

        if not all_recs:
            return self._export_single(filepath, title, output_dir, "ركعة")

        fatiha_set = set(fatiha)  # For O(1) lookup

        rakah_files = []
        for r_segs in rakahs:
            if not r_segs:
                continue

            # Filter out Fatiha if needed
            if self.remove_fatiha:
                keep_segs = [(s, e) for s, e in r_segs if (s, e) not in fatiha_set]
            else:
                keep_segs = r_segs

            if not keep_segs:
                continue

            # Export from first kept segment start to last kept segment end
            start_ms = keep_segs[0][0]
            end_ms = keep_segs[-1][1]
            rak_path = self._trim_segment_from_file(filepath, start_ms, end_ms)
            if rak_path:
                rakah_files.append(rak_path)

        if not rakah_files:
            return self._export_single(filepath, title, output_dir, "ركعة")

        # Name and export each Rak'ah
        files = []
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")

        for i, rak_path in enumerate(rakah_files):
            name = f"{safe_title}_الركعة_{i+1}_{date}.mp3" if safe_title \
                else f"الركعة_{i+1}_{date}_{uuid.uuid4().hex[:6]}.mp3"
            final_path = os.path.join(output_dir, name)
            if os.path.exists(final_path):
                os.remove(final_path)
            os.rename(rak_path, final_path)
            sz = os.path.getsize(final_path) / 1048576
            logger.info(f"Exported Rak'ah {i+1}: {name} ({sz:.1f}MB)")
            files.extend(self._enforce_telegram_limit(final_path))

        return files

    def process_clean(self, filepath: str, title: str, output_dir: str) -> list:
        """🔇 Mode: Clean — Just normalize and export the full audio."""
        return self._export_single(filepath, title, output_dir, "")

    # ══════════════════════════════════════════════════════════════
    #                       HELPERS
    # ══════════════════════════════════════════════════════════════

    def _trim_segment_from_file(self, filepath: str, start_ms: int, end_ms: int) -> str:
        """Extract a segment via ffmpeg with gentle edge trimming and fades."""
        # Very gentle edge trim: 200ms (was 800ms which destroyed audio)
        trimmed_start = max(0, min(start_ms + EDGE_TRIM_MS, end_ms - 1000))
        trimmed_end = max(end_ms - EDGE_TRIM_MS, trimmed_start + 1000)

        start_s = trimmed_start / 1000.0
        dur_s = (trimmed_end - trimmed_start) / 1000.0
        fade_d = FADE_MS / 1000.0
        fade_out_st = max(0, dur_s - fade_d)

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
            logger.error(f"FFMPEG segment extraction failed: {e}")
            return ""

    def _build_output(self, filepath: str, segments: list,
                       title: str, output_dir: str,
                       merged: bool, label: str) -> list:
        """Build output files. Merged mode concatenates with 2s gaps."""
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")

        if merged:
            # Extract each segment individually
            parts = [self._trim_segment_from_file(filepath, s, e) for s, e in segments]
            parts = [p for p in parts if p]
            if not parts:
                return []

            name = f"{safe_title}_{label}_{date}.mp3" if safe_title \
                else f"{label}_{date}_{uuid.uuid4().hex[:6]}.mp3"
            path = os.path.join(output_dir, name)

            # Create 2s silence gap file
            gap_path = os.path.join(DOWNLOADS_DIR, "gap_2s.mp3")
            if not os.path.exists(gap_path):
                subprocess.run([
                    "ffmpeg", "-hide_banner", "-y", "-f", "lavfi",
                    "-i", "anullsrc=r=44100:cl=stereo", "-t", str(MERGE_GAP_MS / 1000.0),
                    "-b:a", str(self.bitrate), gap_path
                ], capture_output=True, check=True)

            # Build concat list
            list_path = os.path.join(DOWNLOADS_DIR, f"concat_{uuid.uuid4().hex[:6]}.txt")
            with open(list_path, "w", encoding="utf-8") as f:
                for i, p in enumerate(parts):
                    safe_p = os.path.abspath(p).replace("\\", "/")
                    f.write(f"file '{safe_p}'\n")
                    if i < len(parts) - 1:
                        safe_g = os.path.abspath(gap_path).replace("\\", "/")
                        f.write(f"file '{safe_g}'\n")

            # Concatenate — using re-encode for reliability across different segments
            subprocess.run([
                "ffmpeg", "-hide_banner", "-y", "-f", "concat",
                "-safe", "0", "-i", list_path,
                "-b:a", str(self.bitrate), path
            ], capture_output=True, check=True)

            # Cleanup temp files
            for p in parts:
                if os.path.exists(p):
                    os.remove(p)
            if os.path.exists(list_path):
                os.remove(list_path)

            sz = os.path.getsize(path) / 1048576
            logger.info(f"Merged output: {name} ({sz:.1f}MB)")
            return self._enforce_telegram_limit(path)
        else:
            # Separate mode: one file per segment
            files = []
            for i, (s, e) in enumerate(segments):
                part = self._trim_segment_from_file(filepath, s, e)
                if not part:
                    continue
                name = f"{safe_title}_{label}_{i+1}_{date}.mp3" if safe_title \
                    else f"{label}_{i+1}_{date}_{uuid.uuid4().hex[:6]}.mp3"
                final_path = os.path.join(output_dir, name)
                if os.path.exists(final_path):
                    os.remove(final_path)
                os.rename(part, final_path)
                files.extend(self._enforce_telegram_limit(final_path))
            return files

    def _export_single(self, filepath: str, title: str,
                        output_dir: str, label: str) -> list:
        """Export full audio as a single file."""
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

    def _enforce_telegram_limit(self, filepath: str) -> list:
        """
        Handle Telegram's 50MB file size limit.
        Strategy: Try compression first, fall back to splitting.
        """
        try:
            sz_mb = os.path.getsize(filepath) / 1048576
            if sz_mb <= 48.0:
                return [filepath]

            dur_ms = self._get_audio_duration_ms(filepath)

            # Try dynamic compression first
            if dur_ms:
                dur_sec = dur_ms / 1000.0
                # Target: 48MB = 48 * 8 * 1024 = 393216 kilobits
                target_kbps = int((48.0 * 8 * 1024) / dur_sec)

                if target_kbps >= 16:
                    target_kbps = min(target_kbps, 64)
                    logger.info(f"Compressing {sz_mb:.1f}MB to {target_kbps}kbps mono...")

                    compressed_path = filepath.replace(".mp3", "_compressed.mp3")
                    cmd = [
                        "ffmpeg", "-hide_banner", "-y",
                        "-i", filepath,
                        "-b:a", f"{target_kbps}k",
                        "-ac", "1",
                        compressed_path
                    ]
                    subprocess.run(cmd, capture_output=True, check=True)

                    new_sz = os.path.getsize(compressed_path) / 1048576
                    if new_sz <= 48.0:
                        os.remove(filepath)
                        os.rename(compressed_path, filepath)
                        logger.info(f"Compression succeeded: {new_sz:.1f}MB")
                        return [filepath]
                    else:
                        logger.warning(f"Compression insufficient ({new_sz:.1f}MB). Splitting.")
                        if os.path.exists(compressed_path):
                            os.remove(compressed_path)

            # Fall back: split into parts
            logger.info(f"Splitting {sz_mb:.1f}MB file for Telegram limit...")
            if not dur_ms:
                seg_time = 1800
            else:
                parts_count = int((sz_mb // 45.0) + 1)
                seg_time = int((dur_ms / 1000.0) / parts_count) + 1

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
        """Sanitize text for filenames."""
        safe = ""
        for ch in text:
            if ch.isalnum() or ch in " _-" or "\u0600" <= ch <= "\u06FF":
                safe += ch
        return safe.strip()[:80]
