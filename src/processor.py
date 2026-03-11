"""
Smart Prayer Audio Processor — Ultra-Smart Contextual Engine v5.0

Changes from v4 (The Breakthrough Algorithm):
  - v4 had a flaw where it tagged short Fatiha fragments (bounded by long pauses) as Takbeers
    causing false Rakah boundaries.
  - v5 introduces Contextual Gap Analysis: A short segment (<4.5s) is ONLY tagged as a Takbeer
    if it is bounded by a MASSIVE silence gap (>4.2s) which proves it's standalone (like Ruku/Sujud).
  - v5 keeps ALL adjacent recitation fragments separate (no arbitrary merging), preserving the
    natural pauses between Ayahs. It only groups them mathematically during output generation.
  - v5 features a Multi-Pass elapsed-time Fatiha locator. Fatiha duration varies, so it hunts for
    the exact structural boundary (the pause between Fatiha and Surah) by trying strict, medium,
    and lenient gap thresholds based on elapsed time.

Architecture:
  Phase 1: DETECT — Chunked pydub silence detection with max_dBFS threshold (400ms precision)
  Phase 2: CLASSIFY — Contextual Gap Analysis (Takbeer vs Recitation)
  Phase 3: PARSE — State Machine counts Takbeers for structural Rakah boundaries
  Phase 4: FATIHA — Multi-pass search for the Fatiha-Surah structural gap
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

EDGE_TRIM_MS = 150            # Very gentle edge trim
FADE_MS = 200                 # Subtle fade in/out
CHUNK_DURATION_MS = 15 * 60 * 1000  # 15-minute analysis chunks for RAM safety


class PrayerProcessor:
    def __init__(self, settings: dict = None):
        s = settings or {}
        self.quality = s.get("quality", "high")
        self.remove_fatiha = s.get("remove_fatiha", True)
        self.output_format = "mp3"
        self.bitrate = QUALITY_PRESETS.get(self.quality, QUALITY_PRESETS["high"])["bitrate"]

    # ══════════════════════════════════════════════════════════════
    #   PHASE 1: DETECT — Find all non-silent fragments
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
        Phase 1: Find all non-silent fragments with high precision.
        - min_silence_len=500ms to catch standard pauses between ayah pairs
        - silence_thresh = max_dBFS - 15 (peak relative loudness)
        """
        duration_ms = self._get_audio_duration_ms(filepath)
        if not duration_ms:
            logger.warning("ffprobe failed to get duration")
            return []

        logger.info(f"=== PHASE 1: DETECT (duration: {duration_ms/1000:.1f}s) ===")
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
                    "-ss", str(start_s), "-i", filepath,
                    "-t", str(dur_s), "-ar", "16000", "-ac", "1",
                    "-c:a", "pcm_s16le", temp_path
                ]
                subprocess.run(cmd, capture_output=True, check=True)

                chunk_audio = AudioSegment.from_file(temp_path)

                thresh = chunk_audio.max_dBFS - 15
                logger.info(f"  Chunk {start_s:.0f}-{start_s+dur_s:.0f}s: "
                           f"max_dBFS={chunk_audio.max_dBFS:.1f}, thresh={thresh:.1f}")

                chunk_segs = detect_nonsilent(
                    chunk_audio,
                    min_silence_len=500,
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
            
        # Clean micro-pauses within a word (<300ms gap) just as a safety net
        merged = []
        cur_s, cur_e = all_segments[0]
        for s, e in all_segments[1:]:
            if s - cur_e < 300:
                cur_e = max(cur_e, e)
            else:
                merged.append((cur_s, cur_e))
                cur_s, cur_e = s, e
        merged.append((cur_s, cur_e))

        logger.info(f"  Fragments detected: {len(merged)}")
        return merged

    # ══════════════════════════════════════════════════════════════
    #   PHASE 2: CLASSIFY — Smart Contextual Tagging
    # ══════════════════════════════════════════════════════════════

    def _classify_segments(self, raw_segments: list) -> list:
        """
        Phase 2: Contextual Gap Analysis
        A Takbeer is short (< 4.5s) AND isolated by massive structural silences (> 4.2s).
        An Ayah fragment might be short, but it's close to other Ayahs (gap < 4.2s).
        """
        logger.info(f"=== PHASE 2: CONTEXTUAL CLASSIFICATION ===")
        tagged = []
        
        for i, (s, e) in enumerate(raw_segments):
            dur = (e - s) / 1000.0
            
            # Find closest adjacent silence gaps
            gap_before = (s - raw_segments[i-1][1]) / 1000.0 if i > 0 else 999.0
            gap_after = (raw_segments[i+1][0] - e) / 1000.0 if i < len(raw_segments)-1 else 999.0
            
            max_adj_gap = max(gap_before, gap_after)
            
            # Ultra-smart logic
            if dur <= 4.5 and max_adj_gap > 4.2:
                seg_type = "TAKBEER"
                emoji = "🔔"
            else:
                seg_type = "RECITATION"
                emoji = "📖"
                
            tagged.append({
                "type": seg_type, 
                "start": s, 
                "end": e, 
                "dur": dur, 
                "max_gap": max_adj_gap
            })
            
            logger.info(f"  {emoji} {seg_type}: {s/1000:.1f}-{e/1000:.1f}s "
                       f"(dur={dur:.1f}s, max_adj_gap={max_adj_gap:.1f}s)")
                       
        return tagged

    # ══════════════════════════════════════════════════════════════
    #   PHASE 3: PARSE — State Machine for Rakahs
    # ══════════════════════════════════════════════════════════════

    def _parse_rakahs(self, tagged: list) -> list:
        """
        Phase 3: Group RECITATION segments into Rakahs by counting Takbeers.
        At least 2 Takbeers (Sujud/Qiyam/etc) confirm a new Rakah boundary.
        Notice we drop Takbeers completely here — we only want the pure recitation.
        """
        logger.info(f"=== PHASE 3: STRUCTURAL RAKAH MAPPING ===")
        rakahs = []
        current_rakah_recs = []
        takbeer_streak = 0
        
        for item in tagged:
            if item["type"] == "TAKBEER":
                takbeer_streak += 1
            else:
                # We hit a RECITATION segment
                if takbeer_streak >= 2:
                    if current_rakah_recs:
                        rakahs.append(current_rakah_recs)
                        logger.info(f"  🔄 Rakah {len(rakahs)} bounded! "
                                   f"({len(current_rakah_recs)} fragments)")
                    current_rakah_recs = []
                    logger.info(f"  🆕 New Rakah identified! (Trigger: {takbeer_streak} Takbeers)")
                
                current_rakah_recs.append(item)
                takbeer_streak = 0
                
        if current_rakah_recs:
            rakahs.append(current_rakah_recs)
            logger.info(f"  🔄 Rakah {len(rakahs)} bounded! ({len(current_rakah_recs)} fragments)")
            
        return rakahs

    # ══════════════════════════════════════════════════════════════
    #   PHASE 4: FATIHA — Multi-pass search for Fatiha boundary
    # ══════════════════════════════════════════════════════════════

    def _find_fatiha_boundary(self, r_recs: list) -> int:
        """Find the index where Fatiha ends and Surah begins."""
        if len(r_recs) <= 1:
            return -1
            
        r_start = r_recs[0]["start"]
        
        # Pass 1: Strict (wait 18s, need massive 1.8s gap)
        for i in range(len(r_recs)-1):
            curr = r_recs[i]
            nxt = r_recs[i+1]
            elapsed = (curr["end"] - r_start) / 1000.0
            gap = (nxt["start"] - curr["end"]) / 1000.0
            if elapsed >= 18.0 and gap >= 1.8:
                logger.info(f"      ↳ Found Boundary (Pass 1): elapsed {elapsed:.1f}s, gap {gap:.1f}s at frag {i+1}")
                return i
                
        # Pass 2: Medium (wait 25s, need 1.4s gap)
        for i in range(len(r_recs)-1):
            curr = r_recs[i]
            nxt = r_recs[i+1]
            elapsed = (curr["end"] - r_start) / 1000.0
            gap = (nxt["start"] - curr["end"]) / 1000.0
            if elapsed >= 25.0 and gap >= 1.4:
                logger.info(f"      ↳ Found Boundary (Pass 2): elapsed {elapsed:.1f}s, gap {gap:.1f}s at frag {i+1}")
                return i
                
        # Pass 3: Lenient (wait 30s, need 1.0s gap)
        for i in range(len(r_recs)-1):
            curr = r_recs[i]
            nxt = r_recs[i+1]
            elapsed = (curr["end"] - r_start) / 1000.0
            gap = (nxt["start"] - curr["end"]) / 1000.0
            if elapsed >= 30.0 and gap >= 1.0:
                logger.info(f"      ↳ Found Boundary (Pass 3): elapsed {elapsed:.1f}s, gap {gap:.1f}s at frag {i+1}")
                return i
                
        return -1

    def _split_fatiha_surah(self, rakahs: list) -> tuple:
        """
        Phase 4: Split Fatiha and Surah for each Rakah.
        Resulting spans represent continuous blocks [start_ms, end_ms] 
        preserving the original natural pauses inside the block.
        """
        logger.info(f"=== PHASE 4: FATIHA-SURAH PARTITION ===")
        all_fatiha_spans = []
        all_surah_spans = []
        all_recitation_spans = []

        for i, r_recs in enumerate(rakahs):
            if not r_recs:
                continue
                
            # Full Rakah continuous span
            r_span = {"start": r_recs[0]["start"], "end": r_recs[-1]["end"]}
            all_recitation_spans.append(r_span)
            
            boundary_idx = self._find_fatiha_boundary(r_recs)
            
            if boundary_idx == -1:
                total_elapsed = (r_recs[-1]["end"] - r_recs[0]["start"]) / 1000.0
                if total_elapsed < 70.0:
                    logger.info(f"  📗 Rak {i+1}: No boundary found (<70s) → ALL FATIHA")
                    all_fatiha_spans.append(r_span)
                else:
                    logger.info(f"  📖 Rak {i+1}: No boundary found (>70s) → ALL SURAH (merged)")
                    all_surah_spans.append(r_span)
                continue
                
            # Split fragments
            fatiha_frags = r_recs[:boundary_idx+1]
            surah_start_idx = boundary_idx + 1
            
            # Automatically drop 'Ameen' if it exists right after Fatiha
            if surah_start_idx < len(r_recs):
                potential_ameen = r_recs[surah_start_idx]
                if potential_ameen["dur"] <= 3.5:
                    logger.info(f"      ↳ Dropping 'Ameen' ({potential_ameen['dur']:.1f}s)")
                    surah_start_idx += 1
                    
            surah_frags = r_recs[surah_start_idx:]
            
            # Map fragments back to continuous time spans
            if fatiha_frags:
                all_fatiha_spans.append({"start": fatiha_frags[0]["start"], "end": fatiha_frags[-1]["end"]})
                logger.info(f"  📗 FATIHA (Rak {i+1}): {len(fatiha_frags)} frags")
                
            if surah_frags:
                all_surah_spans.append({"start": surah_frags[0]["start"], "end": surah_frags[-1]["end"]})
                logger.info(f"  📖 SURAH  (Rak {i+1}): {len(surah_frags)} frags")

        return all_fatiha_spans, all_surah_spans, all_recitation_spans

    # ══════════════════════════════════════════════════════════════
    #                    PROCESSING MODES
    # ══════════════════════════════════════════════════════════════

    def _run_pipeline(self, filepath: str) -> tuple:
        """Run the full 4-phase Ultra-Smart pipeline."""
        raw_segs = self._find_segments(filepath)
        if not raw_segs:
            return [], [], []

        tagged = self._classify_segments(raw_segs)
        rakahs = self._parse_rakahs(tagged)
        f_spans, s_spans, r_spans = self._split_fatiha_surah(rakahs)
        
        # Convert dict format to pure tuples (start_ms, end_ms) for exporters
        fatiha = [(x["start"], x["end"]) for x in f_spans]
        surah = [(x["start"], x["end"]) for x in s_spans]
        all_recs = [(x["start"], x["end"]) for x in r_spans]

        return fatiha, surah, all_recs

    def process_recitation_only(self, filepath: str, title: str,
                                  output_dir: str, merged: bool = True) -> list:
        """📖 Merged/Separate: Extract pure recitation."""
        fatiha, surah, all_recs = self._run_pipeline(filepath)

        if not all_recs:
            logger.warning("No recitation segments found")
            return self._export_single(filepath, title, output_dir, "تلاوة")

        if self.remove_fatiha:
            keep = surah if surah else all_recs
        else:
            keep = all_recs

        return self._build_output(filepath, keep, title, output_dir, merged, "تلاوة")

    def process_full_auto(self, filepath: str, title: str,
                           output_dir: str, merged: bool = True) -> list:
        """Auto mode."""
        fatiha, surah, all_recs = self._run_pipeline(filepath)

        if not all_recs:
            return self._export_single(filepath, title, output_dir, "تلاوة")

        if self.remove_fatiha:
            keep = surah if surah else all_recs
        else:
            keep = all_recs

        return self._build_output(filepath, keep, title, output_dir, merged, "تلاوة")

    def process_split_rakahs(self, filepath: str, title: str,
                               output_dir: str) -> list:
        """✂️ Split into separate Rakah files."""
        fatiha, surah, all_recs = self._run_pipeline(filepath)

        if not all_recs:
            return self._export_single(filepath, title, output_dir, "ركعة")

        if self.remove_fatiha:
            keep = surah if surah else all_recs
        else:
            keep = all_recs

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
        """🔇 Clean: Just export."""
        return self._export_single(filepath, title, output_dir, "")

    # ══════════════════════════════════════════════════════════════
    #                       HELPERS
    # ══════════════════════════════════════════════════════════════

    def _trim_segment(self, filepath: str, start_ms: int, end_ms: int) -> str:
        """Extract a single time span via ffmpeg."""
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
        """Concatenate multiple audio parts seamlessly."""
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
        """Sanitize for filenames."""
        safe = ""
        for ch in text:
            if ch.isalnum() or ch in " _-" or "\u0600" <= ch <= "\u06FF":
                safe += ch
        return safe.strip()[:80]
