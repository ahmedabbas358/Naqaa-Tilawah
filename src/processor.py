"""
Smart Prayer Audio Processor — Ultra-Smart Contextual Engine v5.1

Changes from v5.0:
  - CRITICAL BUG FIX: v5.0 fragmented the audio into tiny 0.1-1.5s micro-segments 
    and erroneously tagged them ALL as Takbeers. This wrecked Rakah boundary mapping.
  - FIX 1: Restored Pre-Merge phase. We now aggressively merge fragments separated by < 800ms 
    silence, rebuilding complete continuous Ayahs before classifying.
  - FIX 2: Loudness Threshold adjusted to max_dBFS - 18 (less sensitive to noise).
  - FIX 3: Takbeer duration limit dropped from 4.5s to 3.2s. 
  - Result: Only TRUE isolated Takbeers (Allahu Akbar) trigger the Rakah parser.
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
CHUNK_DURATION_MS = 15 * 60 * 1000  # 15-minute chunks


class PrayerProcessor:
    def __init__(self, settings: dict = None):
        s = settings or {}
        self.quality = s.get("quality", "high")
        self.remove_fatiha = s.get("remove_fatiha", True)
        self.output_format = "mp3"
        self.bitrate = QUALITY_PRESETS.get(self.quality, QUALITY_PRESETS["high"])["bitrate"]

    # ══════════════════════════════════════════════════════════════
    #   PHASE 1: DETECT & MERGE — Intelligent Ayah Reconstruction
    # ══════════════════════════════════════════════════════════════

    def _get_audio_duration_ms(self, filepath: str) -> float:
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
        duration_ms = self._get_audio_duration_ms(filepath)
        if not duration_ms:
            return []

        logger.info(f"=== PHASE 1: DETECT & MERGE (duration: {duration_ms/1000:.1f}s) ===")
        raw_segments = []
        temp_dir = os.path.join(DOWNLOADS_DIR, f"chunks_{uuid.uuid4().hex[:8]}")
        os.makedirs(temp_dir, exist_ok=True)

        try:
            for start_t in range(0, int(duration_ms), CHUNK_DURATION_MS):
                end_t = min(start_t + CHUNK_DURATION_MS, int(duration_ms))
                start_s = start_t / 1000.0
                dur_s = (end_t - start_t) / 1000.0
                temp_path = os.path.join(temp_dir, f"chunk_{start_t}.wav")

                subprocess.run([
                    "ffmpeg", "-hide_banner", "-y",
                    "-ss", str(start_s), "-i", filepath,
                    "-t", str(dur_s), "-ar", "16000", "-ac", "1",
                    "-c:a", "pcm_s16le", temp_path
                ], capture_output=True, check=True)

                chunk = AudioSegment.from_file(temp_path)

                # Lower sensitivity to avoid detecting every background noise
                thresh = chunk.max_dBFS - 18
                logger.info(f"  Chunk {start_s:.0f}-{start_s+dur_s:.0f}s: max_dBFS={chunk.max_dBFS:.1f}, thresh={thresh:.1f}")

                segs = detect_nonsilent(chunk, min_silence_len=500, silence_thresh=thresh, seek_step=5)
                for s, e in segs:
                    raw_segments.append((s + start_t, e + start_t))

                if os.path.exists(temp_path):
                    os.remove(temp_path)

        except Exception as e:
            logger.error(f"Detection failed: {e}")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

        if not raw_segments:
            return []
            
        # CRITICAL FIX: Merge micro-fragments back into solid Ayahs!
        # If segments are < 900ms apart, they belong to the same utterance
        merged = []
        cur_s, cur_e = raw_segments[0]
        for s, e in raw_segments[1:]:
            gap = s - cur_e
            if gap < 900:
                cur_e = max(cur_e, e)
            else:
                merged.append((cur_s, cur_e))
                cur_s, cur_e = s, e
        merged.append((cur_s, cur_e))

        logger.info(f"  Fragments: {len(raw_segments)} raw merged down to {len(merged)} solid blocks")
        return merged

    # ══════════════════════════════════════════════════════════════
    #   PHASE 2: CLASSIFY — Smart Contextual Tagging
    # ══════════════════════════════════════════════════════════════

    def _classify_segments(self, reconstructed_segments: list) -> list:
        """
        Phase 2: Contextual Gap Analysis
        After merging close fragments, what remains are solid blocks.
        A Takbeer is short (<= 3.2s) AND isolated by massive structural silences (> 4.8s).
        Anything else is Recitation block.
        """
        logger.info(f"=== PHASE 2: CONTEXTUAL CLASSIFICATION ===")
        tagged = []
        
        for i, (s, e) in enumerate(reconstructed_segments):
            dur = (e - s) / 1000.0
            
            gap_before = (s - reconstructed_segments[i-1][1]) / 1000.0 if i > 0 else 999.0
            gap_after = (reconstructed_segments[i+1][0] - e) / 1000.0 if i < len(reconstructed_segments)-1 else 999.0
            
            max_adj_gap = max(gap_before, gap_after)
            
            # Ultra-smart logic (stricter Takbeer definitions)
            if dur <= 3.2 and max_adj_gap > 4.8:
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
        logger.info(f"=== PHASE 3: STRUCTURAL RAKAH MAPPING ===")
        rakahs = []
        current_rakah_recs = []
        takbeer_streak = 0
        
        for item in tagged:
            if item["type"] == "TAKBEER":
                takbeer_streak += 1
            else:
                if takbeer_streak >= 2:
                    if current_rakah_recs:
                        rakahs.append(current_rakah_recs)
                        logger.info(f"  🔄 Rakah {len(rakahs)} bounded! "
                                   f"({len(current_rakah_recs)} blocks)")
                    current_rakah_recs = []
                    logger.info(f"  🆕 New Rakah identified! (Trigger: {takbeer_streak} Takbeers)")
                
                current_rakah_recs.append(item)
                takbeer_streak = 0
                
        if current_rakah_recs:
            rakahs.append(current_rakah_recs)
            logger.info(f"  🔄 Rakah {len(rakahs)} bounded! ({len(current_rakah_recs)} blocks)")
            
        return rakahs

    # ══════════════════════════════════════════════════════════════
    #   PHASE 4: FATIHA — Multi-pass search for Fatiha boundary
    # ══════════════════════════════════════════════════════════════

    def _find_fatiha_boundary(self, r_recs: list) -> int:
        if len(r_recs) <= 1:
            return -1
            
        r_start = r_recs[0]["start"]
        
        # Pass 1: Strict (wait 15s, need massive 2.5s gap)
        for i in range(len(r_recs)-1):
            curr = r_recs[i]
            nxt = r_recs[i+1]
            elapsed = (curr["end"] - r_start) / 1000.0
            gap = (nxt["start"] - curr["end"]) / 1000.0
            if elapsed >= 15.0 and gap >= 2.5:
                logger.info(f"      ↳ Found Boundary (Pass 1): elapsed {elapsed:.1f}s, gap {gap:.1f}s at block {i+1}")
                return i
                
        # Pass 2: Medium (wait 25s, need 1.8s gap)
        for i in range(len(r_recs)-1):
            curr, nxt = r_recs[i], r_recs[i+1]
            elapsed = (curr["end"] - r_start) / 1000.0
            gap = (nxt["start"] - curr["end"]) / 1000.0
            if elapsed >= 25.0 and gap >= 1.8:
                logger.info(f"      ↳ Found Boundary (Pass 2): elapsed {elapsed:.1f}s, gap {gap:.1f}s at block {i+1}")
                return i
                
        # Pass 3: Lenient (wait 35s, need 1.2s gap)
        for i in range(len(r_recs)-1):
            curr, nxt = r_recs[i], r_recs[i+1]
            elapsed = (curr["end"] - r_start) / 1000.0
            gap = (nxt["start"] - curr["end"]) / 1000.0
            if elapsed >= 35.0 and gap >= 1.2:
                logger.info(f"      ↳ Found Boundary (Pass 3): elapsed {elapsed:.1f}s, gap {gap:.1f}s at block {i+1}")
                return i
                
        return -1

    def _split_fatiha_surah(self, rakahs: list) -> tuple:
        logger.info(f"=== PHASE 4: FATIHA-SURAH PARTITION ===")
        all_fatiha_spans = []
        all_surah_spans = []
        all_recitation_spans = []

        for i, r_recs in enumerate(rakahs):
            if not r_recs:
                continue
                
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
                
            fatiha_frags = r_recs[:boundary_idx+1]
            surah_start_idx = boundary_idx + 1
            
            # Identify 'Ameen' and drop it 
            if surah_start_idx < len(r_recs):
                potential_ameen = r_recs[surah_start_idx]
                if potential_ameen["dur"] <= 3.8:
                    logger.info(f"      ↳ Dropping 'Ameen' ({potential_ameen['dur']:.1f}s)")
                    surah_start_idx += 1
                    
            surah_frags = r_recs[surah_start_idx:]
            
            if fatiha_frags:
                all_fatiha_spans.append({"start": fatiha_frags[0]["start"], "end": fatiha_frags[-1]["end"]})
                logger.info(f"  📗 FATIHA (Rak {i+1}): {len(fatiha_frags)} blocks")
                
            if surah_frags:
                all_surah_spans.append({"start": surah_frags[0]["start"], "end": surah_frags[-1]["end"]})
                logger.info(f"  📖 SURAH  (Rak {i+1}): {len(surah_frags)} blocks")

        return all_fatiha_spans, all_surah_spans, all_recitation_spans

    # ══════════════════════════════════════════════════════════════
    #                    PROCESSING MODES
    # ══════════════════════════════════════════════════════════════

    def _run_pipeline(self, filepath: str) -> tuple:
        raw_segs = self._find_segments(filepath)
        if not raw_segs:
            return [], [], []

        tagged = self._classify_segments(raw_segs)
        rakahs = self._parse_rakahs(tagged)
        f_spans, s_spans, r_spans = self._split_fatiha_surah(rakahs)
        
        fatiha = [(x["start"], x["end"]) for x in f_spans]
        surah = [(x["start"], x["end"]) for x in s_spans]
        all_recs = [(x["start"], x["end"]) for x in r_spans]

        return fatiha, surah, all_recs

    def process_recitation_only(self, filepath: str, title: str,
                                  output_dir: str, merged: bool = True) -> list:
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
        return self._export_single(filepath, title, output_dir, "")

    # ══════════════════════════════════════════════════════════════
    #                       HELPERS
    # ══════════════════════════════════════════════════════════════

    def _trim_segment(self, filepath: str, start_ms: int, end_ms: int) -> str:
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
        safe = ""
        for ch in text:
            if ch.isalnum() or ch in " _-" or "\u0600" <= ch <= "\u06FF":
                safe += ch
        return safe.strip()[:80]
