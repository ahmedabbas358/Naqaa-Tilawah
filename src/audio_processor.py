"""
Prayer Audio Processor — Simple, Reliable, Production-Ready.

Strategy:
  1. Load audio with pydub (well-tested, no numpy quirks)
  2. Estimate expected number of rakahs from total duration
  3. Scan for energy dips using a simple sliding window
  4. Pick only the TOP N deepest dips as rakah boundaries
  5. This prevents over-cutting by design

This approach is deliberately conservative:
  - Only as many cuts as expected rakahs
  - Prefers deeper, longer dips over shallow ones
  - Works with noisy recordings (mosque AC, crowd)
"""

import logging
import os
import uuid
from datetime import datetime
from pydub import AudioSegment
from pydub.effects import normalize
from config import QUALITY_PRESETS

logger = logging.getLogger(__name__)


class AudioProcessor:
    def __init__(self, settings: dict = None):
        s = settings or {}
        self.quality = s.get("quality", "high")
        self.remove_fatiha = s.get("remove_fatiha", True)
        self.silence_gap = s.get("silence_gap", 0.5)
        self.output_format = "mp3"
        self.bitrate = QUALITY_PRESETS.get(self.quality, QUALITY_PRESETS["high"])["bitrate"]

    # ═══════════════════════════════════════════════════
    #         ENERGY DIP DETECTION (Simple & Reliable)
    # ═══════════════════════════════════════════════════

    def _get_energy_profile(self, audio: AudioSegment, window_ms: int = 2000) -> list:
        """
        Compute average loudness (dBFS) for each window.
        Returns list of (center_ms, dbfs) tuples.
        """
        profile = []
        step = window_ms // 2  # 50% overlap
        duration = len(audio)
        pos = 0
        while pos + window_ms <= duration:
            chunk = audio[pos:pos + window_ms]
            dbfs = chunk.dBFS if chunk.dBFS > -100 else -100
            center = pos + window_ms // 2
            profile.append((center, dbfs))
            pos += step
        return profile

    def _find_dips(self, profile: list, min_dip_duration_ms: int = 4000) -> list:
        """
        Find energy dips (low-energy periods) in the profile.
        A dip is a contiguous region significantly quieter than the average.

        Returns: list of dicts with start_ms, end_ms, depth (how much below average)
        """
        if not profile:
            return []

        # Calculate average energy (excluding very quiet parts which are silence)
        energies = [e for _, e in profile if e > -80]
        if not energies:
            return []

        avg_energy = sum(energies) / len(energies)
        # A dip must be at least 12dB below average
        dip_threshold = avg_energy - 12

        logger.info(f"Energy: avg={avg_energy:.1f}dBFS, dip_thresh={dip_threshold:.1f}dBFS")

        # Find contiguous regions below threshold
        dips = []
        in_dip = False
        dip_start = 0
        dip_energies = []

        for center_ms, dbfs in profile:
            if dbfs < dip_threshold:
                if not in_dip:
                    dip_start = center_ms
                    dip_energies = []
                    in_dip = True
                dip_energies.append(dbfs)
            else:
                if in_dip:
                    dip_end = center_ms
                    dip_duration = dip_end - dip_start
                    if dip_duration >= min_dip_duration_ms:
                        avg_dip = sum(dip_energies) / len(dip_energies)
                        depth = avg_energy - avg_dip  # How much quieter
                        dips.append({
                            "start": dip_start,
                            "end": dip_end,
                            "duration": dip_duration,
                            "depth": depth,
                        })
                    in_dip = False

        # Handle dip at end of audio
        if in_dip:
            dip_end = profile[-1][0]
            dip_duration = dip_end - dip_start
            if dip_duration >= min_dip_duration_ms:
                avg_dip = sum(dip_energies) / len(dip_energies)
                depth = avg_energy - avg_dip
                dips.append({
                    "start": dip_start,
                    "end": dip_end,
                    "duration": dip_duration,
                    "depth": depth,
                })

        logger.info(f"Found {len(dips)} energy dips")
        for i, d in enumerate(dips):
            logger.info(f"  Dip {i+1}: {d['start']/1000:.0f}s-{d['end']/1000:.0f}s "
                        f"(dur={d['duration']/1000:.1f}s, depth={d['depth']:.1f}dB)")
        return dips

    def _estimate_rakahs(self, duration_ms: int) -> int:
        """
        Estimate how many rakahs based on total duration.
        Very conservative — prevents over-splitting.
        """
        minutes = duration_ms / 60000
        if minutes < 5:
            return 1
        elif minutes < 15:
            return 2
        elif minutes < 30:
            return 4
        elif minutes < 50:
            return 6
        elif minutes < 80:
            return 8
        elif minutes < 120:
            return 10
        else:
            return int(minutes / 8)  # ~8 min per rakah for long recordings

    def _select_top_boundaries(self, dips: list, max_boundaries: int,
                                total_duration_ms: int) -> list:
        """
        Select the top N dips as rakah boundaries.
        The number of boundaries = rakahs - 1.

        Selection criteria:
        1. Deeper dips are preferred (stronger signal)
        2. Dips must be at least 30 seconds from edges
        3. Dips must be spaced at least 30 seconds apart
        """
        n = max_boundaries
        if n <= 0 or not dips:
            return []

        # Filter out edge dips
        margin = 30000  # 30 seconds from edges
        candidates = [d for d in dips
                      if d["start"] > margin and d["end"] < total_duration_ms - margin]

        if not candidates:
            return []

        # Sort by depth (deepest first) then by duration
        candidates.sort(key=lambda d: (d["depth"], d["duration"]), reverse=True)

        # Greedily select top N, ensuring they're spaced apart
        selected = []
        for d in candidates:
            if len(selected) >= n:
                break
            mid = (d["start"] + d["end"]) / 2
            too_close = any(abs(mid - (s["start"] + s["end"]) / 2) < 30000 for s in selected)
            if not too_close:
                selected.append(d)

        # Sort by position
        selected.sort(key=lambda d: d["start"])
        logger.info(f"Selected {len(selected)} boundaries (from {len(dips)} dips, max={n})")
        return selected

    # ═══════════════════════════════════════════════════
    #                FATIHA REMOVAL
    # ═══════════════════════════════════════════════════

    def _remove_fatiha(self, audio: AudioSegment) -> AudioSegment:
        """
        Remove Al-Fatiha from the beginning of a rakah segment.

        Fatiha is typically 25-60 seconds. After it, the imam pauses
        briefly (0.5-2 seconds) before the next Surah.

        We look for the first energy dip between 20-70 seconds.
        """
        if len(audio) < 30000:  # Too short
            return audio

        # Get energy profile of the first 80 seconds only
        first_part = audio[:80000] if len(audio) > 80000 else audio
        profile = self._get_energy_profile(first_part, window_ms=1000)

        energies = [e for _, e in profile if e > -80]
        if not energies:
            return audio

        avg_e = sum(energies) / len(energies)
        # Fatiha pause is a brief dip (shorter than a rakah boundary)
        pause_thresh = avg_e - 8

        # Find the first dip between 20-70 seconds
        in_dip = False
        dip_end_ms = 0

        for center_ms, dbfs in profile:
            if center_ms < 20000:
                continue
            if center_ms > 70000:
                break
            if dbfs < pause_thresh:
                if not in_dip:
                    in_dip = True
            else:
                if in_dip:
                    dip_end_ms = center_ms
                    break

        if dip_end_ms > 0:
            logger.info(f"Fatiha removed: cut at {dip_end_ms/1000:.1f}s")
            return audio[dip_end_ms:]
        else:
            logger.info("No Fatiha pause detected, keeping full audio")
            return audio

    # ═══════════════════════════════════════════════════
    #                  EXPORT
    # ═══════════════════════════════════════════════════

    def _export(self, audio: AudioSegment, path: str):
        audio = normalize(audio)
        audio.export(path, format=self.output_format, bitrate=self.bitrate)
        logger.info(f"Exported: {os.path.basename(path)} ({os.path.getsize(path)/1048576:.1f} MB)")

    # ═══════════════════════════════════════════════════
    #              PROCESSING MODES
    # ═══════════════════════════════════════════════════

    def process_full_auto(self, filepath: str, output_dir: str, title: str = "") -> list:
        """
        Full auto:
        1. Split into rakahs (conservative, top-N only)
        2. Remove Fatiha from each if enabled
        3. Normalize and export as MP3
        """
        logger.info(f"[AUTO] {os.path.basename(filepath)} | title='{title}'")
        audio = AudioSegment.from_file(filepath)
        total = len(audio)
        logger.info(f"Duration: {total/60000:.1f} min")

        rakahs = self._split_rakahs(audio)

        files = []
        safe_title = self._safe_filename(title) if title else ""
        date = datetime.now().strftime("%Y-%m-%d")

        for i, rak in enumerate(rakahs):
            if self.remove_fatiha:
                rak = self._remove_fatiha(rak)

            if safe_title:
                name = f"{safe_title}_الركعة_{i+1}_{date}.mp3"
            else:
                name = f"الركعة_{i+1}_{date}_{uuid.uuid4().hex[:6]}.mp3"

            path = os.path.join(output_dir, name)
            self._export(rak, path)
            files.append(path)

        return files

    def process_split_only(self, filepath: str, output_dir: str, title: str = "") -> list:
        """Split into rakahs only, no Fatiha removal."""
        logger.info(f"[SPLIT] {os.path.basename(filepath)}")
        audio = AudioSegment.from_file(filepath)
        rakahs = self._split_rakahs(audio)

        files = []
        safe_title = self._safe_filename(title) if title else ""
        date = datetime.now().strftime("%Y-%m-%d")

        for i, rak in enumerate(rakahs):
            if safe_title:
                name = f"{safe_title}_الركعة_{i+1}_{date}.mp3"
            else:
                name = f"الركعة_{i+1}_{date}_{uuid.uuid4().hex[:6]}.mp3"
            path = os.path.join(output_dir, name)
            self._export(rak, path)
            files.append(path)
        return files

    def process_recitation_only(self, filepath: str, output_dir: str, title: str = "") -> list:
        """Extract recitation: split rakahs → remove Fatiha (forced) → compress silences."""
        logger.info(f"[RECITATION] {os.path.basename(filepath)}")
        audio = AudioSegment.from_file(filepath)
        rakahs = self._split_rakahs(audio)

        files = []
        safe_title = self._safe_filename(title) if title else ""
        date = datetime.now().strftime("%Y-%m-%d")

        for i, rak in enumerate(rakahs):
            # Force remove Fatiha
            rak = self._remove_fatiha(rak)
            # Compress internal silences
            rak = self._compress_silences(rak)

            if safe_title:
                name = f"{safe_title}_تلاوة_{i+1}_{date}.mp3"
            else:
                name = f"تلاوة_{i+1}_{date}_{uuid.uuid4().hex[:6]}.mp3"
            path = os.path.join(output_dir, name)
            self._export(rak, path)
            files.append(path)
        return files

    def process_clean_only(self, filepath: str, output_dir: str, title: str = "") -> list:
        """Just normalize and export."""
        logger.info(f"[CLEAN] {os.path.basename(filepath)}")
        audio = AudioSegment.from_file(filepath)
        safe_title = self._safe_filename(title) if title else ""
        date = datetime.now().strftime("%Y-%m-%d")

        if safe_title:
            name = f"{safe_title}_{date}.mp3"
        else:
            name = f"clean_{date}_{uuid.uuid4().hex[:6]}.mp3"
        path = os.path.join(output_dir, name)
        self._export(audio, path)
        return [path]

    # ═══════════════════════════════════════════════════
    #                 INTERNALS
    # ═══════════════════════════════════════════════════

    def _split_rakahs(self, audio: AudioSegment) -> list:
        """Split audio into rakahs using conservative top-N dip selection."""
        total = len(audio)
        estimated = self._estimate_rakahs(total)
        max_boundaries = estimated - 1

        logger.info(f"Estimated {estimated} rakahs → looking for {max_boundaries} boundaries")

        if max_boundaries <= 0:
            return [audio]

        # Get energy profile
        profile = self._get_energy_profile(audio, window_ms=2000)
        dips = self._find_dips(profile, min_dip_duration_ms=3000)
        boundaries = self._select_top_boundaries(dips, max_boundaries, total)

        if not boundaries:
            logger.warning("No boundaries found → returning as single chunk")
            return [audio]

        # Split at boundary midpoints
        rakahs = []
        last_end = 0
        for b in boundaries:
            mid = int((b["start"] + b["end"]) / 2)
            rak = audio[last_end:b["start"]]
            if len(rak) > 5000:
                rakahs.append(rak)
            last_end = b["end"]

        # Tail
        tail = audio[last_end:]
        if len(tail) > 5000:
            rakahs.append(tail)

        if not rakahs:
            return [audio]

        logger.info(f"Split into {len(rakahs)} rakahs: "
                     + ", ".join(f"{len(r)/1000:.0f}s" for r in rakahs))
        return rakahs

    def _compress_silences(self, audio: AudioSegment) -> AudioSegment:
        """Remove long silences inside a segment for recitation-only mode."""
        profile = self._get_energy_profile(audio, window_ms=1000)
        dips = self._find_dips(profile, min_dip_duration_ms=1500)

        if not dips:
            return audio

        gap = AudioSegment.silent(duration=int(self.silence_gap * 1000))
        chunks = []
        last_end = 0

        for d in dips:
            chunk = audio[last_end:d["start"]]
            if len(chunk) > 200:
                chunks.append(chunk)
            last_end = d["end"]

        tail = audio[last_end:]
        if len(tail) > 200:
            chunks.append(tail)

        if not chunks:
            return audio

        result = chunks[0]
        for c in chunks[1:]:
            result += gap + c

        logger.info(f"Compressed: {len(audio)/1000:.0f}s → {len(result)/1000:.0f}s")
        return result

    @staticmethod
    def _safe_filename(text: str) -> str:
        """Make a safe filename from arbitrary text."""
        # Keep Arabic, alphanumeric, spaces, underscores
        safe = ""
        for ch in text:
            if ch.isalnum() or ch in (' ', '_', '-') or '\u0600' <= ch <= '\u06FF':
                safe += ch
        return safe.strip()[:80] or "prayer"
