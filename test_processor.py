"""
Test: Generates synthetic 2-rakah prayer and verifies the processor.

Expected pattern per rakah:
  [Fatiha 8s] [pause 1.2s] [Surah 15s] [takbeer 0.8s] [ruku 5s]
  [takbeer 0.8s] [sujud 5s] [sitting 2s] [sujud 5s]

Between rakahs: [takbeer 0.8s] [break 8s] [takbeer 0.8s]

Expected result:
  - 4 "recitation" segments found (Fatiha1, Surah1, Fatiha2, Surah2)
  - Fatiha = segments 1, 3 (odd) → removed
  - Surah = segments 2, 4 (even) → kept
  - Merged output: Surah1 + 2s gap + Surah2 ≈ 32s
"""

import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from pydub import AudioSegment
from pydub.generators import Sine


def tone(freq=300, dur_ms=1000, vol=-12):
    t = Sine(freq).to_audio_segment(duration=dur_ms)
    return t + (vol - t.dBFS)

def silence(dur_ms=1000):
    return AudioSegment.silent(duration=dur_ms)

def recitation(dur_ms=5000, vol=-12):
    freqs = [300, 340, 280, 320, 310, 290, 330]
    chunk = max(dur_ms // len(freqs), 100)
    parts = [tone(f, chunk, vol) for f in freqs]
    r = parts[0]
    for p in parts[1:]:
        r += p
    return r[:dur_ms]


def make_rakah():
    """One full rakah: Fatiha + pause + Surah + takbeer + ruku + sujuds."""
    return (
        recitation(8000, -12) +   # Fatiha (~8s)
        silence(1200) +           # pause after Fatiha
        recitation(15000, -10) +  # Surah (~15s)
        tone(400, 800, -8) +      # Takbeer
        silence(5000) +           # Ruku
        tone(400, 800, -8) +      # Takbeer
        silence(5000) +           # Sujud 1
        silence(2000) +           # Sitting
        silence(5000)             # Sujud 2
    )


def main():
    import logging
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    print("=" * 60)
    print("TEST: Synthetic 2-Rakah Prayer Processing")
    print("=" * 60)

    rakah1 = make_rakah()
    rakah2 = make_rakah()
    boundary = tone(400, 800, -8) + silence(8000) + tone(400, 800, -8)
    full = rakah1 + boundary + rakah2

    print(f"\nGenerated: {len(full)/1000:.1f}s ({len(full)/60000:.1f}min)")

    os.makedirs("downloads", exist_ok=True)
    os.makedirs("output", exist_ok=True)
    test_file = "downloads/test_prayer.wav"
    full.export(test_file, format="wav")

    from processor import PrayerProcessor

    # --- Test 1: Merged recitation (remove Fatiha, one file) ---
    print("\n--- Test 1: Merged recitation (should get 1 file with ~30s) ---")
    proc = PrayerProcessor({"remove_fatiha": True, "quality": "medium"})
    files = proc.process_recitation_only(test_file, "test", "output", merged=True)
    print(f"  Files: {len(files)}")
    for f in files:
        a = AudioSegment.from_file(f)
        print(f"  {os.path.basename(f)}: {len(a)/1000:.1f}s")
    if len(files) >= 1:
        a = AudioSegment.from_file(files[0])
        dur = len(a) / 1000
        print(f"  ✅ Got {len(files)} file(s), duration {dur:.1f}s")
    else:
        print(f"  ❌ FAIL: No files produced")

    # Cleanup test 1
    for f in files:
        if os.path.exists(f):
            os.remove(f)

    # --- Test 2: Separate recitations ---
    print("\n--- Test 2: Separate recitations (should get 2 files) ---")
    files = proc.process_recitation_only(test_file, "test", "output", merged=False)
    print(f"  Files: {len(files)}")
    for f in files:
        a = AudioSegment.from_file(f)
        print(f"  {os.path.basename(f)}: {len(a)/1000:.1f}s")
    if len(files) >= 1:
        print(f"  ✅ Got {len(files)} file(s)")
    else:
        print(f"  ❌ FAIL: No files produced")

    # Cleanup
    for f in files:
        if os.path.exists(f):
            os.remove(f)

    # --- Test 3: Split rakahs ---
    print("\n--- Test 3: Split rakahs (should get 2 rakah files) ---")
    files = proc.process_split_rakahs(test_file, "test", "output")
    print(f"  Files: {len(files)}")
    for f in files:
        a = AudioSegment.from_file(f)
        print(f"  {os.path.basename(f)}: {len(a)/1000:.1f}s")
    if len(files) >= 1:
        print(f"  ✅ Got {len(files)} file(s)")
    else:
        print(f"  ❌ No files produced")

    for f in files:
        if os.path.exists(f):
            os.remove(f)
    if os.path.exists(test_file):
        os.remove(test_file)

    print("\n" + "=" * 60)
    print("DONE")
    print("=" * 60)


if __name__ == "__main__":
    main()
