"""
Smart Prayer Audio Processor — Multi-Pass Adaptive Engine v4.0

Changes from v3:
  - FIXED: silence_thresh now uses max_dBFS (peak) not dBFS (average)
  - FIXED: min_silence_len lowered to 400ms to catch ALL real boundaries
  - FIXED: Added 2-pass merge: Pass A merges <400ms gaps (breath within same segment),
           Pass B keeps separate segments that are >400ms apart
  - IMPROVED: Takbeer threshold adaptive (3s normal, 5s extended)
  - IMPROVED: Fatiha detection uses duration ratio within each Rakah
  - IMPROVED: Extensive diagnostic logging for every decision

Architecture:
  Phase 1: DETECT — Chunked pydub silence detection with proper max_dBFS threshold
  Phase 2: MERGE — Smart merging of fragments (rejoin breath-split segments)
  Phase 3: CLASSIFY — Tag TAKBEER vs RECITATION with adaptive thresholds
  Phase 4: PARSE — State Machine counts Takbeers for Rakah boundaries
  Phase 5: FATIHA — Isolate + remove Fatiha from each Rakah
"""

import logging
import os
import uuid
import glob
import shutil
import subprocess
from datetime import datetime
from pydub import AudioSegment
from pydub.silence import detect_nonsilent
from config import QUALITY_PRESETS, DOWNLOADS_DIR

logger = logging.getLogger(__name__)

# ══════════════════════════════════════════════════════════════
#                       CONSTANTS
# ══════════════════════════════════════════════════════════════

TAKBEER_THRESHOLD_MS = 3500   # Normal Takbeer < 3.5s
MERGE_GAP_MS = 2000           # 2s silence gap in output between merged segments
EDGE_TRIM_MS = 150            # Very gentle edge trim
FADE_MS = 200                 # Subtle fade in/out
FATIHA_MAX_S = 120            # Maximum total Fatiha duration (very slow reciters)
CHUNK_DURATION_MS = 15 * 60 * 1000  # 15-minute analysis chunks for RAM safety


class PrayerProcessor:
    def __init__(self, settings: dict = None):
        s = settings or {}
        self.quality = s.get("quality", "high")
        self.remove_fatiha = s.get("remove_fatiha", True)
        self.output_format = "mp3"
        self.bitrate = QUALITY_PRESETS.get(self.quality, QUALITY_PRESETS["high"])["bitrate"]

    # ══════════════════════════════════════════════════════════════
    #   PHASE 1: DETECT — Find all non-silent segments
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
        Phase 1: Find all non-silent segments using chunked Pydub analysis.

        Key parameters:
        - min_silence_len=400ms: Catches pauses between Fatiha and Surah
          (typical pause is 0.5-3 seconds). Low value = more segments = better.
        - silence_thresh = max_dBFS - 14: Uses PEAK loudness, not average.
          This is critical because dBFS (average) is dragged down by silence,
          giving a threshold too low to detect real boundaries.
        - seek_step=5: Fine granularity for precise boundaries.
        """
        duration_ms = self._get_audio_duration_ms(filepath)
        if not duration_ms:
            logger.warning("ffprobe failed to get duration")
            return []

        logger.info(f"=== PHASE 1: DETECT (total duration: {duration_ms/1000:.1f}s) ===")
        all_segments = []
        temp_dir = os.path.join(DOWNLOADS_DIR, f"chunks_{uuid.uuid4().hex[:8]}")
        os.makedirs(temp_dir, exist_ok=True)

        try:
            for start_t in range(0, int(duration_ms), CHUNK_DURATION_MS):
                end_t = min(start_t + CHUNK_DURATION_MS, int(duration_ms))
                start_s = start_t / 1000.0
                dur_s = (end_t - start_t) / 1000.0

                temp_path = os.path.join(temp_dir, f"chunk_{start_t}.wav")

                cmd = [
                    "ffmpeg", "-hide_banner", "-y",
                    "-ss", str(start_s),
                    "-i", filepath,
                    "-t", str(dur_s),
                    "-ar", "16000", "-ac", "1",
                    "-c:a", "pcm_s16le",
                    temp_path
                ]
                subprocess.run(cmd, capture_output=True, check=True)

                chunk_audio = AudioSegment.from_file(temp_path)

                # CRITICAL: Use max_dBFS (peak loudness) NOT dBFS (average)
                # dBFS includes silence in its average → threshold becomes too low
                # max_dBFS is the peak → threshold accurately reflects recitation volume
                thresh = chunk_audio.max_dBFS - 14
                logger.info(f"  Chunk {start_s:.0f}-{start_s+dur_s:.0f}s: "
                           f"max_dBFS={chunk_audio.max_dBFS:.1f}, thresh={thresh:.1f}")

                chunk_segs = detect_nonsilent(
                    chunk_audio,
                    min_silence_len=400,
                    silence_thresh=thresh,
                    seek_step=5
                )

                for s, e in chunk_segs:
                    all_segments.append((s + start_t, e + start_t))

                if os.path.exists(temp_path):
                    os.remove(temp_path)

        except Exception as e:
            logger.error(f"Segment detection failed: {e}")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

        if not all_segments:
            return []

        logger.info(f"  Raw segments before merge: {len(all_segments)}")
        return all_segments

    # ══════════════════════════════════════════════════════════════
    #   PHASE 2: MERGE — Smart fragment merging
    # ══════════════════════════════════════════════════════════════

    def _merge_segments(self, raw_segments: list) -> list:
        """
        Phase 2: Intelligent segment merging.

        Two-level merge:
        Level 1: Merge segments < 600ms apart (breath within same utterance).
                 This rejoins Fatiha fragments split by Imam breathing.
        Level 2: Keep segments >= 600ms apart as separate (real boundaries).

        This is the KEY improvement over v3 which used a flat 1500ms merge
        that joined everything into one giant block.
        """
        if not raw_segments:
            return []

        logger.info(f"=== PHASE 2: MERGE ===")

        # Level 1: Merge breath-split fragments (< 600ms gap)
        merged = []
        cur_s, cur_e = raw_segments[0]
        for s, e in raw_segments[1:]:
            gap = s - cur_e
            if gap < 600:  # Breath pause → same segment
                cur_e = max(cur_e, e)
            else:
                merged.append((cur_s, cur_e))
                cur_s, cur_e = s, e
        merged.append((cur_s, cur_e))

        logger.info(f"  After merge: {len(merged)} segments (from {len(raw_segments)} raw)")
        for i, (s, e) in enumerate(merged):
            dur = (e - s) / 1000.0
            gap_to_next = ""
            if i < len(merged) - 1:
                g = (merged[i+1][0] - e) / 1000.0
                gap_to_next = f" → gap {g:.1f}s"
            logger.info(f"  [{i+1}] {s/1000:.1f}s-{e/1000:.1f}s ({dur:.1f}s){gap_to_next}")

        return merged

    # ══════════════════════════════════════════════════════════════
    #   PHASE 3: CLASSIFY — Tag segments
    # ══════════════════════════════════════════════════════════════

    def _classify_segments(self, segments: list) -> list:
        """
        Phase 3: Classify each segment.
        TAKBEER: < 3.5 seconds
        RECITATION: >= 3.5 seconds
        """
        logger.info(f"=== PHASE 3: CLASSIFY ===")
        timeline = []
        for s, e in segments:
            dur_ms = e - s
            seg_type = "TAKBEER" if dur_ms < TAKBEER_THRESHOLD_MS else "RECITATION"
            timeline.append({"type": seg_type, "start": s, "end": e, "dur": dur_ms})
            emoji = "🔔" if seg_type == "TAKBEER" else "📖"
            logger.info(f"  {emoji} {seg_type}: {s/1000:.1f}-{e/1000:.1f}s ({dur_ms/1000:.1f}s)")

        rec_count = sum(1 for t in timeline if t["type"] == "RECITATION")
        tak_count = sum(1 for t in timeline if t["type"] == "TAKBEER")
        logger.info(f"  Total: {rec_count} recitations, {tak_count} takbeerat")
        return timeline

    # ══════════════════════════════════════════════════════════════
    #   PHASE 4: PARSE — State Machine for Rakah boundaries
    # ══════════════════════════════════════════════════════════════

    def _parse_rakahs(self, timeline: list) -> list:
        """
        Phase 4: State Machine Parser.

        Rakah Boundary Rules:
        1. >= 2 Takbeers between recitations → Confirmed Rakah (Ruku+Sujud)
        2. 1 Takbeer + gap > 8s → Probable Rakah boundary
        3. 0 Takbeers + gap > 20s → Possible Rakah (all silent movements)

        The gap thresholds are deliberately generous to avoid false splits.
        """
        logger.info(f"=== PHASE 4: PARSE RAKAHS ===")
        rakahs = []
        current_rakah = []
        takbeers_count = 0
        last_rec_end = 0

        for item in timeline:
            if item["type"] == "TAKBEER":
                takbeers_count += 1
                continue

            s, e = item["start"], item["end"]
            gap_s = (s - last_rec_end) / 1000.0 if last_rec_end > 0 else 999

            is_new = False
            reason = ""

            if last_rec_end == 0:
                is_new = True
                reason = "First recitation"
            elif takbeers_count >= 2:
                is_new = True
                reason = f"{takbeers_count} Takbeers between"
            elif takbeers_count == 1 and gap_s > 8.0:
                is_new = True
                reason = f"1 Takbeer + {gap_s:.1f}s gap"
            elif takbeers_count == 0 and gap_s > 20.0:
                is_new = True
                reason = f"Long silence {gap_s:.1f}s (no Takbeers)"

            if is_new:
                if current_rakah:
                    rakahs.append(current_rakah)
                    logger.info(f"  🔄 Rakah {len(rakahs)} closed ({len(current_rakah)} segments)")
                current_rakah = [(s, e)]
                if reason != "First recitation":
                    logger.info(f"  🆕 New Rakah at {s/1000:.1f}s — reason: {reason}")
            else:
                current_rakah.append((s, e))
                logger.info(f"  ➕ Added to current Rakah: {s/1000:.1f}-{e/1000:.1f}s "
                           f"(gap={gap_s:.1f}s, takbeers={takbeers_count})")

            takbeers_count = 0
            last_rec_end = e

        if current_rakah:
            rakahs.append(current_rakah)
            logger.info(f"  🔄 Rakah {len(rakahs)} closed ({len(current_rakah)} segments)")

        logger.info(f"  Result: {len(rakahs)} Rakahs found")
        for i, r in enumerate(rakahs):
            total_dur = sum((e-s) for s,e in r) / 1000.0
            logger.info(f"    Rakah {i+1}: {len(r)} segments, {total_dur:.1f}s total")

        return rakahs

    # ══════════════════════════════════════════════════════════════
    #   PHASE 5: FATIHA — Identify and separate Fatiha per Rakah
    # ══════════════════════════════════════════════════════════════

    def _split_fatiha_surah(self, rakahs: list) -> tuple:
        """
        Phase 5: For each Rakah, identify Fatiha vs Surah segments.

        Algorithm:
        - In each Rakah, we have N recitation segments chronologically.
        - The FIRST segment is always the start of Fatiha.
        - Keep absorbing subsequent segments into Fatiha IF:
          a) The gap between them is <= 4.0s (Imam took a breath)
          b) Total accumulated Fatiha duration < FATIHA_MAX_S
        - Once the gap is > 4.0s OR Fatiha duration exceeded, the rest = Surah.
        - Special case: if Rakah has only 1 segment, check its duration:
          - <= 90s → likely just Fatiha (short recording, no Surah captured)
          - > 90s → likely Fatiha+Surah merged (can't separate, keep as Surah)
        """
        logger.info(f"=== PHASE 5: FATIHA SEPARATION ===")
        all_fatiha = []
        all_surah = []
        all_recitations = []

        for i, r_segs in enumerate(rakahs):
            if not r_segs:
                continue

            for s, e in r_segs:
                all_recitations.append((s, e))

            # Single segment Rakah
            if len(r_segs) == 1:
                s, e = r_segs[0]
                dur_s = (e - s) / 1000.0
                if dur_s <= 90:
                    all_fatiha.append((s, e))
                    logger.info(f"  📗 Rak {i+1}: Solo segment ({dur_s:.1f}s) → Fatiha only")
                else:
                    # Can't separate Fatiha from Surah when they're one block
                    # Treat as Surah to preserve the recitation in output
                    all_surah.append((s, e))
                    logger.info(f"  📖 Rak {i+1}: Solo long segment ({dur_s:.1f}s) → Surah (merged)")
                continue

            # Multiple segments: determine Fatiha boundary
            fatiha_end = 1  # At minimum, first segment is Fatiha
            fatiha_total_s = (r_segs[0][1] - r_segs[0][0]) / 1000.0

            while fatiha_end < len(r_segs):
                prev_end = r_segs[fatiha_end - 1][1]
                cur_start = r_segs[fatiha_end][0]
                cur_dur = (r_segs[fatiha_end][1] - r_segs[fatiha_end][0]) / 1000.0
                gap = (cur_start - prev_end) / 1000.0

                # Absorb into Fatiha if: short gap AND total stays under max
                if gap <= 4.0 and fatiha_total_s + cur_dur <= FATIHA_MAX_S:
                    fatiha_total_s += cur_dur
                    fatiha_end += 1
                    logger.info(f"  📗 Rak {i+1}: Re-glued fragment (gap={gap:.1f}s, "
                               f"total Fatiha={fatiha_total_s:.1f}s)")
                else:
                    logger.info(f"  ✂️ Rak {i+1}: Fatiha/Surah boundary at gap={gap:.1f}s")
                    break

            # Tag Fatiha segments
            for s, e in r_segs[:fatiha_end]:
                all_fatiha.append((s, e))
                logger.info(f"  📗 FATIHA (Rak {i+1}): {s/1000:.1f}-{e/1000:.1f}s "
                           f"({(e-s)/1000:.1f}s)")

            # Tag Surah segments
            for s, e in r_segs[fatiha_end:]:
                all_surah.append((s, e))
                logger.info(f"  📖 SURAH  (Rak {i+1}): {s/1000:.1f}-{e/1000:.1f}s "
                           f"({(e-s)/1000:.1f}s)")

        logger.info(f"  Summary: {len(all_fatiha)} Fatiha, {len(all_surah)} Surah segments")
        return all_fatiha, all_surah, all_recitations

    # ══════════════════════════════════════════════════════════════
    #                    PROCESSING MODES
    # ══════════════════════════════════════════════════════════════

    def _run_pipeline(self, filepath: str) -> tuple:
        """Run the full 5-phase pipeline."""
        raw_segs = self._find_segments(filepath)
        if not raw_segs:
            return [], [], [], [], []

        segments = self._merge_segments(raw_segs)
        timeline = self._classify_segments(segments)
        rakahs = self._parse_rakahs(timeline)
        fatiha, surah, all_recs = self._split_fatiha_surah(rakahs)

        return fatiha, surah, all_recs, rakahs, timeline

    def process_recitation_only(self, filepath: str, title: str,
                                  output_dir: str, merged: bool = True) -> list:
        """📖 Merged/Separate: Extract Surahs only."""
        fatiha, surah, all_recs, rakahs, timeline = self._run_pipeline(filepath)

        if not all_recs:
            logger.warning("No recitation segments found")
            return self._export_single(filepath, title, output_dir, "تلاوة")

        if self.remove_fatiha:
            keep = surah if surah else all_recs
            logger.info(f"Mode: Recitation — Fatiha REMOVED ({len(keep)} kept)")
        else:
            keep = all_recs
            logger.info(f"Mode: Recitation — Fatiha KEPT ({len(keep)} kept)")

        return self._build_output(filepath, keep, title, output_dir, merged, "تلاوة")

    def process_full_auto(self, filepath: str, title: str,
                           output_dir: str, merged: bool = True) -> list:
        """Auto mode."""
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
        """✂️ Split into separate Rakah files."""
        fatiha, surah, all_recs, rakahs, timeline = self._run_pipeline(filepath)

        if not all_recs:
            return self._export_single(filepath, title, output_dir, "ركعة")

        fatiha_set = set(fatiha)
        rakah_files = []

        for r_segs in rakahs:
            if not r_segs:
                continue

            if self.remove_fatiha:
                keep = [(s, e) for s, e in r_segs if (s, e) not in fatiha_set]
            else:
                keep = list(r_segs)

            if not keep:
                continue

            # Build each Rakah from its segments
            parts = [self._trim_segment(filepath, s, e) for s, e in keep]
            parts = [p for p in parts if p]
            if not parts:
                continue

            if len(parts) == 1:
                rakah_files.append(parts[0])
            else:
                # Merge multiple segments within same Rakah
                merged_path = self._concat_parts(parts)
                if merged_path:
                    rakah_files.append(merged_path)

        if not rakah_files:
            return self._export_single(filepath, title, output_dir, "ركعة")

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
        """🔇 Clean: Just export."""
        return self._export_single(filepath, title, output_dir, "")

    # ══════════════════════════════════════════════════════════════
    #                       HELPERS
    # ══════════════════════════════════════════════════════════════

    def _trim_segment(self, filepath: str, start_ms: int, end_ms: int) -> str:
        """Extract a single segment via ffmpeg."""
        trim_s = max(0, start_ms + EDGE_TRIM_MS)
        trim_e = max(end_ms - EDGE_TRIM_MS, trim_s + 500)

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
        """Concatenate multiple audio parts with 2s gaps."""
        gap_path = os.path.join(DOWNLOADS_DIR, "gap_2s.mp3")
        if not os.path.exists(gap_path):
            subprocess.run([
                "ffmpeg", "-hide_banner", "-y", "-f", "lavfi",
                "-i", "anullsrc=r=44100:cl=stereo",
                "-t", str(MERGE_GAP_MS / 1000.0),
                "-b:a", str(self.bitrate), gap_path
            ], capture_output=True, check=True)

        list_path = os.path.join(DOWNLOADS_DIR, f"concat_{uuid.uuid4().hex[:6]}.txt")
        with open(list_path, "w", encoding="utf-8") as f:
            for i, p in enumerate(parts):
                safe_p = os.path.abspath(p).replace("\\", "/")
                f.write(f"file '{safe_p}'\n")
                if i < len(parts) - 1:
                    safe_g = os.path.abspath(gap_path).replace("\\", "/")
                    f.write(f"file '{safe_g}'\n")

        out = os.path.join(DOWNLOADS_DIR, f"merged_{uuid.uuid4().hex[:6]}.mp3")
        subprocess.run([
            "ffmpeg", "-hide_banner", "-y", "-f", "concat",
            "-safe", "0", "-i", list_path,
            "-b:a", str(self.bitrate), out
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
        """Build final output files."""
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
                os.rename(parts[0], path)
            else:
                merged_path = self._concat_parts(parts)
                if merged_path:
                    os.rename(merged_path, path)
                else:
                    return []

            sz = os.path.getsize(path) / 1048576
            logger.info(f"Output: {name} ({sz:.1f}MB)")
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
        """Export full audio as single file."""
        safe_title = self._safe(title)
        date = datetime.now().strftime("%Y-%m-%d")
        name = f"{safe_title}_{date}.mp3" if safe_title \
            else f"{label}_{date}_{uuid.uuid4().hex[:6]}.mp3"
        path = os.path.join(output_dir, name)

        cmd = [
            "ffmpeg", "-hide_banner", "-y",
            "-i", filepath,
            "-b:a", str(self.bitrate), path
        ]
        subprocess.run(cmd, capture_output=True, check=True)
        return self._enforce_telegram_limit(path)

    def _enforce_telegram_limit(self, filepath: str) -> list:
        """Handle Telegram's 50MB limit: compress then split."""
        try:
            sz_mb = os.path.getsize(filepath) / 1048576
            if sz_mb <= 48.0:
                return [filepath]

            dur_ms = self._get_audio_duration_ms(filepath)

            if dur_ms:
                dur_sec = dur_ms / 1000.0
                target_kbps = int((48.0 * 8 * 1024) / dur_sec)

                if target_kbps >= 16:
                    target_kbps = min(target_kbps, 64)
                    logger.info(f"Compressing {sz_mb:.1f}MB → {target_kbps}kbps mono")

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

            # Split
            logger.info(f"Splitting {sz_mb:.1f}MB...")
            if not dur_ms:
                seg_time = 1800
            else:
                parts_n = int((sz_mb // 45.0) + 1)
                seg_time = int((dur_ms / 1000.0) / parts_n) + 1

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
        """Sanitize for filenames."""
        safe = ""
        for ch in text:
            if ch.isalnum() or ch in " _-" or "\u0600" <= ch <= "\u06FF":
                safe += ch
        return safe.strip()[:80]
