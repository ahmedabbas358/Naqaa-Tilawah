"""
Smart Prayer Audio Processor — v6.0 (ffmpeg silencedetect engine)

RADICAL REDESIGN: Previous versions (v3-v5.1) used pydub's detect_nonsilent which
fragments heavily compressed mosque recordings into hundreds of micro-segments.
This version uses ffmpeg's battle-tested silencedetect filter instead.

Algorithm:
  1. Run ffmpeg silencedetect to find ALL silence gaps > 3 seconds
  2. Everything between two silence gaps = one "sound block"
  3. Sound blocks > 15 seconds = RECITATION (Fatiha + Surah)
  4. Sound blocks < 5 seconds surrounded by silences = TAKBEER
  5. 2+ consecutive short blocks = Rakah transition boundary
  6. Within each Recitation block, find the biggest internal pause = Fatiha boundary
"""

import logging
import os
import re
import uuid
import glob
import subprocess
from datetime import datetime
from config import QUALITY_PRESETS, DOWNLOADS_DIR

logger = logging.getLogger(__name__)

EDGE_TRIM_MS = 100
FADE_MS = 150


class PrayerProcessor:
    def __init__(self, settings: dict = None):
        s = settings or {}
        self.quality = s.get("quality", "high")
        self.remove_fatiha = s.get("remove_fatiha", True)
        self.output_format = "mp3"
        self.bitrate = QUALITY_PRESETS.get(self.quality, QUALITY_PRESETS["high"])["bitrate"]

    # ══════════════════════════════════════════════════════════════
    #   CORE: ffmpeg silencedetect → structural blocks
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

    def _detect_silences(self, filepath: str, min_silence_sec: float = 3.0,
                          noise_db: int = -35) -> list:
        """
        Use ffmpeg silencedetect to find all silence periods.
        Returns list of (start_ms, end_ms) for each silence region.
        """
        cmd = [
            "ffmpeg", "-hide_banner", "-i", filepath,
            "-af", f"silencedetect=noise={noise_db}dB:d={min_silence_sec}",
            "-f", "null", "-"
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
            stderr = result.stderr
        except Exception as e:
            logger.error(f"silencedetect failed: {e}")
            return []

        silences = []
        # Parse ffmpeg output: silence_start: 12.345 | silence_end: 18.567 | silence_duration: 6.222
        starts = re.findall(r'silence_start:\s*([\d.]+)', stderr)
        ends = re.findall(r'silence_end:\s*([\d.]+)', stderr)

        for i in range(min(len(starts), len(ends))):
            s_ms = int(float(starts[i]) * 1000)
            e_ms = int(float(ends[i]) * 1000)
            silences.append((s_ms, e_ms))

        logger.info(f"  silencedetect found {len(silences)} silence regions (>{min_silence_sec}s, <{noise_db}dB)")
        return silences

    def _silences_to_sound_blocks(self, silences: list, total_duration_ms: int) -> list:
        """
        Convert silence regions into sound blocks (the inverse).
        Sound blocks are the audio segments between silences.
        """
        if not silences:
            return [(0, total_duration_ms)]

        blocks = []
        # Before first silence
        if silences[0][0] > 500:
            blocks.append((0, silences[0][0]))

        # Between silences
        for i in range(len(silences) - 1):
            block_start = silences[i][1]
            block_end = silences[i + 1][0]
            if block_end - block_start > 300:  # Ignore tiny gaps
                blocks.append((block_start, block_end))

        # After last silence
        if total_duration_ms - silences[-1][1] > 500:
            blocks.append((silences[-1][1], total_duration_ms))

        return blocks

    # ══════════════════════════════════════════════════════════════
    #   PHASE 2: Classify blocks as RECITATION or TAKBEER
    # ══════════════════════════════════════════════════════════════

    def _classify_blocks(self, blocks: list) -> list:
        """
        Short blocks (< 5s) = TAKBEER (Allahu Akbar, transitions)
        Long blocks (>= 5s) = RECITATION (Fatiha + Surah of a Rakah)
        """
        logger.info(f"=== PHASE 2: CLASSIFY {len(blocks)} sound blocks ===")
        tagged = []
        for s, e in blocks:
            dur = (e - s) / 1000.0
            if dur < 5.0:
                tag = "TAKBEER"
                emoji = "🔔"
            else:
                tag = "RECITATION"
                emoji = "📖"
            tagged.append({"type": tag, "start": s, "end": e, "dur": dur})
            logger.info(f"  {emoji} {tag}: {s/1000:.1f}-{e/1000:.1f}s ({dur:.1f}s)")
        return tagged

    # ══════════════════════════════════════════════════════════════
    #   PHASE 3: Group into Rakahs
    # ══════════════════════════════════════════════════════════════

    def _group_rakahs(self, tagged: list) -> list:
        """
        Each RECITATION block after a Takbeer sequence = new Rakah.
        Multiple consecutive RECITATION blocks without Takbeer = same Rakah.
        """
        logger.info(f"=== PHASE 3: GROUP RAKAHS ===")
        rakahs = []
        current_rakah = []
        saw_takbeer = False

        for item in tagged:
            if item["type"] == "TAKBEER":
                saw_takbeer = True
                continue

            # RECITATION block
            if saw_takbeer and current_rakah:
                # We had recitation, then Takbeer(s), now new recitation = new Rakah
                rakahs.append(current_rakah)
                logger.info(f"  🔄 Rakah {len(rakahs)} complete: "
                           f"{current_rakah[0]['start']/1000:.1f}-{current_rakah[-1]['end']/1000:.1f}s")
                current_rakah = []

            current_rakah.append(item)
            saw_takbeer = False

        if current_rakah:
            rakahs.append(current_rakah)
            logger.info(f"  🔄 Rakah {len(rakahs)} complete: "
                       f"{current_rakah[0]['start']/1000:.1f}-{current_rakah[-1]['end']/1000:.1f}s")

        logger.info(f"  Total Rakahs identified: {len(rakahs)}")
        return rakahs

    # ══════════════════════════════════════════════════════════════
    #   PHASE 4: Split Fatiha from Surah within each Rakah
    # ══════════════════════════════════════════════════════════════

    def _find_fatiha_split(self, filepath: str, rakah_start_ms: int,
                            rakah_end_ms: int) -> int:
        """
        Within a single Rakah's recitation span, find the Fatiha-Surah boundary.
        Uses a SECOND pass of silencedetect with shorter silence threshold (1.5s)
        to find internal pauses. The first significant pause after 20+ seconds
        of elapsed recitation = Fatiha boundary.
        """
        dur_s = (rakah_end_ms - rakah_start_ms) / 1000.0
        if dur_s < 30:
            # Too short to contain both Fatiha and Surah
            return -1

        # Extract just this Rakah's audio and run fine-grained silence detection
        cmd = [
            "ffmpeg", "-hide_banner",
            "-ss", str(rakah_start_ms / 1000.0),
            "-i", filepath,
            "-t", str(dur_s),
            "-af", "silencedetect=noise=-30dB:d=1.2",
            "-f", "null", "-"
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
            stderr = result.stderr
        except Exception:
            return -1

        starts = re.findall(r'silence_start:\s*([\d.]+)', stderr)
        ends = re.findall(r'silence_end:\s*([\d.]+)', stderr)

        # Find first silence that occurs after 20 seconds of recitation
        # and has a reasonable duration (> 1.2s)
        for i in range(min(len(starts), len(ends))):
            sil_start = float(starts[i])
            sil_end = float(ends[i])
            sil_dur = sil_end - sil_start

            if sil_start >= 18.0 and sil_dur >= 1.2:
                # This is likely the pause between Fatiha and Surah
                split_ms = rakah_start_ms + int(sil_start * 1000)
                logger.info(f"      ↳ Fatiha boundary at {sil_start:.1f}s "
                           f"(gap={sil_dur:.1f}s) → split at {split_ms/1000:.1f}s absolute")
                return split_ms

        # Pass 2: More lenient (wait 25s, need 0.8s gap)
        for i in range(min(len(starts), len(ends))):
            sil_start = float(starts[i])
            sil_end = float(ends[i])
            sil_dur = sil_end - sil_start

            if sil_start >= 25.0 and sil_dur >= 0.8:
                split_ms = rakah_start_ms + int(sil_start * 1000)
                logger.info(f"      ↳ Fatiha boundary (lenient) at {sil_start:.1f}s "
                           f"(gap={sil_dur:.1f}s) → split at {split_ms/1000:.1f}s absolute")
                return split_ms

        return -1

    def _partition_rakahs(self, filepath: str, rakahs: list) -> tuple:
        """
        Phase 4: For each Rakah, split into Fatiha and Surah spans.
        """
        logger.info(f"=== PHASE 4: FATIHA-SURAH PARTITION ===")
        all_fatiha = []
        all_surah = []
        all_full = []

        for i, rakah_blocks in enumerate(rakahs):
            r_start = rakah_blocks[0]["start"]
            r_end = rakah_blocks[-1]["end"]
            all_full.append((r_start, r_end))

            split_ms = self._find_fatiha_split(filepath, r_start, r_end)

            if split_ms == -1:
                total_s = (r_end - r_start) / 1000.0
                if total_s < 60:
                    logger.info(f"  📗 Rak {i+1}: Short ({total_s:.0f}s) → FATIHA only")
                    all_fatiha.append((r_start, r_end))
                else:
                    logger.info(f"  📖 Rak {i+1}: No split found → ALL SURAH")
                    all_surah.append((r_start, r_end))
            else:
                all_fatiha.append((r_start, split_ms))
                all_surah.append((split_ms, r_end))
                logger.info(f"  📗 FATIHA (Rak {i+1}): {r_start/1000:.1f}-{split_ms/1000:.1f}s")
                logger.info(f"  📖 SURAH  (Rak {i+1}): {split_ms/1000:.1f}-{r_end/1000:.1f}s")

        return all_fatiha, all_surah, all_full

    # ══════════════════════════════════════════════════════════════
    #   FULL PIPELINE
    # ══════════════════════════════════════════════════════════════

    def _run_pipeline(self, filepath: str) -> tuple:
        """Run the complete 4-phase pipeline."""
        total_ms = self._get_duration_ms(filepath)
        if not total_ms:
            return [], [], []

        logger.info(f"=== PHASE 1: SILENCE DETECTION (duration: {total_ms/1000:.1f}s) ===")

        # Step 1: Find all major silences (> 3s = Ruku/Sujud gaps)
        silences = self._detect_silences(filepath, min_silence_sec=3.0, noise_db=-35)

        if not silences:
            # Try with less strict noise threshold
            logger.info("  No silences at -35dB, trying -30dB...")
            silences = self._detect_silences(filepath, min_silence_sec=3.0, noise_db=-30)

        if not silences:
            logger.info("  No silences at -30dB, trying -25dB...")
            silences = self._detect_silences(filepath, min_silence_sec=2.5, noise_db=-25)

        # Step 2: Convert silences to sound blocks
        blocks = self._silences_to_sound_blocks(silences, int(total_ms))
        logger.info(f"  Sound blocks between silences: {len(blocks)}")

        if not blocks:
            return [], [], []

        # Step 3: Classify blocks
        tagged = self._classify_blocks(blocks)

        # Step 4: Group into Rakahs
        rakahs = self._group_rakahs(tagged)

        if not rakahs:
            return [], [], []

        # Step 5: Partition Fatiha/Surah
        fatiha, surah, full = self._partition_rakahs(filepath, rakahs)

        return fatiha, surah, full

    # ══════════════════════════════════════════════════════════════
    #   PROCESSING MODES (API for bot.py)
    # ══════════════════════════════════════════════════════════════

    def process_recitation_only(self, filepath: str, title: str,
                                  output_dir: str, merged: bool = True) -> list:
        """📖 Merged/Separate: Extract pure recitation (Surah only if remove_fatiha)."""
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
        """✂️ Split into separate Rakah files."""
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
        """🔇 Clean: Just export full audio."""
        return self._export_single(filepath, title, output_dir, "")

    # ══════════════════════════════════════════════════════════════
    #   HELPERS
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
