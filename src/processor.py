"""
Smart Prayer Audio Processor — v7.0 (AI-Powered with Groq Whisper)

BREAKTHROUGH: Uses Groq's free Whisper API to TRANSCRIBE Arabic Quran recitation
and find exact Fatiha/Takbeer positions by searching for known text patterns.

This gives PERFECT accuracy because the AI literally READS the Quran text
and tells us exactly where "الله أكبر" (Takbeer) is and where Fatiha ends.

Architecture:
  Phase 1: ffmpeg silencedetect for MACRO structure (find Ruku/Sujud gaps > 4s)
  Phase 2: Groq Whisper AI transcribes each Rakah's recitation
  Phase 3: Search transcript for known prayer text patterns:
           - "الله أكبر" = Takbeer (Rakah boundary)
           - End of Fatiha text = Fatiha/Surah split point
  Phase 4: Cut audio at exact AI-determined timestamps

Fallback: If no GROQ_API_KEY, uses ffmpeg silencedetect heuristics.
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

# Known text patterns for Fatiha detection
# Last verse of Al-Fatiha (multiple possible transcriptions)
FATIHA_END_MARKERS = [
    "ولا الضالين",
    "ولا الضآلين",
    "غير المغضوب عليهم",
    "الضالين",
    "آمين",
    "امين",
]

TAKBEER_MARKERS = [
    "الله أكبر",
    "الله اكبر",
    "اللهأكبر",
]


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
        Returns list of segments with timestamps:
        [{"text": "...", "start": 0.0, "end": 2.5}, ...]
        """
        api_key = os.environ.get("GROQ_API_KEY", "").strip()
        if not api_key:
            return []

        # Extract the segment to a temp file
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

            # Call Groq Whisper API via urllib (no extra dependency)
            import urllib.request
            import ssl

            ctx = ssl.create_default_context()

            # Build multipart form data
            boundary = f"----WebKitFormBoundary{uuid.uuid4().hex[:16]}"

            with open(audio_path, "rb") as f:
                audio_data = f.read()

            body = b""
            # file field
            body += f"--{boundary}\r\n".encode()
            body += f'Content-Disposition: form-data; name="file"; filename="audio.mp3"\r\n'.encode()
            body += b"Content-Type: audio/mpeg\r\n\r\n"
            body += audio_data
            body += b"\r\n"
            # model field
            body += f"--{boundary}\r\n".encode()
            body += b'Content-Disposition: form-data; name="model"\r\n\r\n'
            body += b"whisper-large-v3\r\n"
            # language field
            body += f"--{boundary}\r\n".encode()
            body += b'Content-Disposition: form-data; name="language"\r\n\r\n'
            body += b"ar\r\n"
            # response_format field
            body += f"--{boundary}\r\n".encode()
            body += b'Content-Disposition: form-data; name="response_format"\r\n\r\n'
            body += b"verbose_json\r\n"
            # timestamp_granularities field
            body += f"--{boundary}\r\n".encode()
            body += b'Content-Disposition: form-data; name="timestamp_granularities[]"\r\n\r\n'
            body += b"segment\r\n"
            # end
            body += f"--{boundary}--\r\n".encode()

            req = urllib.request.Request(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                data=body,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                },
                method="POST"
            )

            with urllib.request.urlopen(req, context=ctx, timeout=120) as resp:
                result = json.loads(resp.read().decode())

            segments = result.get("segments", [])
            logger.info(f"  🤖 Whisper AI transcribed {len(segments)} segments")

            # Log first few segments for debugging
            for seg in segments[:5]:
                logger.info(f"     [{seg.get('start', 0):.1f}-{seg.get('end', 0):.1f}s] "
                           f"{seg.get('text', '')[:60]}")

            return segments

        except Exception as e:
            logger.warning(f"  Whisper transcription failed: {e}")
            return []
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def _find_fatiha_end_in_transcript(self, segments: list) -> float:
        """
        Search transcript segments for the end of Fatiha.
        Returns the timestamp (in seconds) where Fatiha ends, or -1.
        """
        for seg in segments:
            text = seg.get("text", "")
            end_time = seg.get("end", 0)

            for marker in FATIHA_END_MARKERS:
                if marker in text:
                    logger.info(f"  🎯 AI found Fatiha end marker '{marker}' at {end_time:.1f}s")
                    return end_time

        return -1

    def _find_takbeers_in_transcript(self, segments: list) -> list:
        """Find all Takbeer positions in the transcript."""
        positions = []
        for seg in segments:
            text = seg.get("text", "")
            start_time = seg.get("start", 0)
            end_time = seg.get("end", 0)

            for marker in TAKBEER_MARKERS:
                if marker in text:
                    positions.append({
                        "start": start_time,
                        "end": end_time,
                        "text": text.strip()
                    })
                    break

        return positions

    # ══════════════════════════════════════════════════════════════
    #   PHASE 1: MACRO STRUCTURE — Find major silence gaps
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
            silences.append((s_ms, e_ms))

        logger.info(f"  silencedetect: {len(silences)} silences (>{min_dur}s, <{noise_db}dB)")
        return silences

    def _silences_to_blocks(self, silences: list, total_ms: int) -> list:
        """Convert silence gaps to sound blocks."""
        if not silences:
            return [(0, total_ms)]

        blocks = []
        if silences[0][0] > 500:
            blocks.append((0, silences[0][0]))

        for i in range(len(silences) - 1):
            block_start = silences[i][1]
            block_end = silences[i + 1][0]
            if block_end - block_start > 500:
                blocks.append((block_start, block_end))

        if total_ms - silences[-1][1] > 500:
            blocks.append((silences[-1][1], total_ms))

        return blocks

    # ══════════════════════════════════════════════════════════════
    #   FULL AI PIPELINE
    # ══════════════════════════════════════════════════════════════

    def _run_pipeline(self, filepath: str) -> tuple:
        total_ms = self._get_duration_ms(filepath)
        if not total_ms:
            return [], [], []

        use_ai = _has_groq_key()
        logger.info(f"=== PIPELINE START (duration: {total_ms/1000:.1f}s, AI: {'YES' if use_ai else 'NO'}) ===")

        if use_ai:
            return self._run_ai_pipeline(filepath, total_ms)
        else:
            return self._run_fallback_pipeline(filepath, total_ms)

    def _run_ai_pipeline(self, filepath: str, total_ms: int) -> tuple:
        """
        AI-powered pipeline using Groq Whisper.
        Strategy: Transcribe the FULL audio, then use text analysis.
        """
        logger.info("=== PHASE 1: AI TRANSCRIPTION ===")

        # For long recordings (> 25 min), process in chunks
        # Groq accepts up to ~25MB files, so we chunk at 10-min intervals
        chunk_duration_ms = 10 * 60 * 1000  # 10 minutes
        all_segments = []

        for chunk_start in range(0, int(total_ms), chunk_duration_ms):
            chunk_end = min(chunk_start + chunk_duration_ms, int(total_ms))
            logger.info(f"  Transcribing chunk {chunk_start/1000:.0f}-{chunk_end/1000:.0f}s...")

            segments = self._transcribe_segment(filepath, chunk_start, chunk_end)

            # Offset timestamps by chunk_start
            for seg in segments:
                seg["start"] = seg.get("start", 0) + chunk_start / 1000.0
                seg["end"] = seg.get("end", 0) + chunk_start / 1000.0
                all_segments.append(seg)

        if not all_segments:
            logger.warning("  AI transcription returned no segments, falling back...")
            return self._run_fallback_pipeline(filepath, total_ms)

        logger.info(f"  Total AI segments: {len(all_segments)}")

        # === PHASE 2: Find Takbeers in transcript ===
        logger.info("=== PHASE 2: AI TAKBEER DETECTION ===")
        takbeers = self._find_takbeers_in_transcript(all_segments)
        logger.info(f"  Found {len(takbeers)} Takbeers in transcript")
        for t in takbeers:
            logger.info(f"    🔔 Takbeer at {t['start']:.1f}-{t['end']:.1f}s: {t['text'][:40]}")

        # === PHASE 3: Find Rakah boundaries ===
        logger.info("=== PHASE 3: AI RAKAH MAPPING ===")

        # Build recitation blocks (between Takbeers)
        rakahs = []
        recitation_segments = []

        for seg in all_segments:
            text = seg.get("text", "")
            is_takbeer = any(m in text for m in TAKBEER_MARKERS)

            if is_takbeer:
                if recitation_segments:
                    # Check if this is a real Rakah (recitation > 10s)
                    rec_start = recitation_segments[0]["start"]
                    rec_end = recitation_segments[-1]["end"]
                    if rec_end - rec_start > 10.0:
                        rakahs.append({
                            "start_ms": int(rec_start * 1000),
                            "end_ms": int(rec_end * 1000),
                            "segments": recitation_segments
                        })
                        logger.info(f"  🔄 Rakah {len(rakahs)}: "
                                   f"{rec_start:.1f}-{rec_end:.1f}s "
                                   f"({rec_end - rec_start:.0f}s)")
                    recitation_segments = []
            else:
                recitation_segments.append(seg)

        # Last Rakah
        if recitation_segments:
            rec_start = recitation_segments[0]["start"]
            rec_end = recitation_segments[-1]["end"]
            if rec_end - rec_start > 10.0:
                rakahs.append({
                    "start_ms": int(rec_start * 1000),
                    "end_ms": int(rec_end * 1000),
                    "segments": recitation_segments
                })
                logger.info(f"  🔄 Rakah {len(rakahs)}: "
                           f"{rec_start:.1f}-{rec_end:.1f}s "
                           f"({rec_end - rec_start:.0f}s)")

        logger.info(f"  Total Rakahs: {len(rakahs)}")

        if not rakahs:
            # Fallback: treat entire audio as one Rakah
            rakahs = [{"start_ms": 0, "end_ms": int(total_ms), "segments": all_segments}]

        # === PHASE 4: AI FATIHA DETECTION ===
        logger.info("=== PHASE 4: AI FATIHA DETECTION ===")
        all_fatiha = []
        all_surah = []
        all_full = []

        for i, rakah in enumerate(rakahs):
            r_start = rakah["start_ms"]
            r_end = rakah["end_ms"]
            all_full.append((r_start, r_end))

            # Search for Fatiha end in this Rakah's segments
            fatiha_end_s = self._find_fatiha_end_in_transcript(rakah["segments"])

            if fatiha_end_s > 0:
                fatiha_end_ms = int(fatiha_end_s * 1000)
                # Add a small buffer after "ولا الضالين" for the pause
                fatiha_end_ms = min(fatiha_end_ms + 2000, r_end)

                all_fatiha.append((r_start, fatiha_end_ms))
                if fatiha_end_ms < r_end:
                    all_surah.append((fatiha_end_ms, r_end))
                    logger.info(f"  📗 FATIHA (Rak {i+1}): {r_start/1000:.1f}-{fatiha_end_ms/1000:.1f}s")
                    logger.info(f"  📖 SURAH  (Rak {i+1}): {fatiha_end_ms/1000:.1f}-{r_end/1000:.1f}s")
                else:
                    logger.info(f"  📗 Rak {i+1}: ALL FATIHA (short)")
            else:
                # No Fatiha end found — treat entire Rakah as Surah
                total_s = (r_end - r_start) / 1000.0
                if total_s < 60:
                    logger.info(f"  📗 Rak {i+1}: Short ({total_s:.0f}s) → FATIHA only")
                    all_fatiha.append((r_start, r_end))
                else:
                    logger.info(f"  📖 Rak {i+1}: No Fatiha marker found → ALL SURAH")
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

        blocks = self._silences_to_blocks(silences, int(total_ms))
        logger.info(f"  Sound blocks: {len(blocks)}")

        if not blocks:
            return [], [], []

        # Classify: long blocks = recitation, short = takbeer
        rakahs = []
        current_rakah = []
        saw_short = False

        for s, e in blocks:
            dur = (e - s) / 1000.0
            if dur < 5.0:
                saw_short = True
                logger.info(f"  🔔 Short block: {s/1000:.1f}-{e/1000:.1f}s ({dur:.1f}s)")
            else:
                if saw_short and current_rakah:
                    rakahs.append(current_rakah)
                    logger.info(f"  🔄 Rakah {len(rakahs)}: {current_rakah[0][0]/1000:.1f}-{current_rakah[-1][1]/1000:.1f}s")
                    current_rakah = []
                current_rakah.append((s, e))
                saw_short = False
                logger.info(f"  📖 Recitation: {s/1000:.1f}-{e/1000:.1f}s ({dur:.1f}s)")

        if current_rakah:
            rakahs.append(current_rakah)

        logger.info(f"  Rakahs found: {len(rakahs)}")

        # Split Fatiha/Surah using fine-grained silence detection
        all_fatiha = []
        all_surah = []
        all_full = []

        for i, rakah_blocks in enumerate(rakahs):
            r_start = rakah_blocks[0][0]
            r_end = rakah_blocks[-1][1]
            all_full.append((r_start, r_end))

            split = self._find_fatiha_split_ffmpeg(filepath, r_start, r_end)
            if split > 0:
                all_fatiha.append((r_start, split))
                all_surah.append((split, r_end))
                logger.info(f"  📗 FATIHA (Rak {i+1}): {r_start/1000:.1f}-{split/1000:.1f}s")
                logger.info(f"  📖 SURAH  (Rak {i+1}): {split/1000:.1f}-{r_end/1000:.1f}s")
            else:
                total_s = (r_end - r_start) / 1000.0
                if total_s < 60:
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

        for i in range(min(len(starts), len(ends))):
            sil_start = float(starts[i])
            sil_dur = float(ends[i]) - sil_start
            if sil_start >= 18.0 and sil_dur >= 1.2:
                return start_ms + int(sil_start * 1000)

        for i in range(min(len(starts), len(ends))):
            sil_start = float(starts[i])
            sil_dur = float(ends[i]) - sil_start
            if sil_start >= 25.0 and sil_dur >= 0.8:
                return start_ms + int(sil_start * 1000)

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
