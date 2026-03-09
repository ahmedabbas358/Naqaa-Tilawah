"""Quick debug script to test FFmpeg silence detection on a file."""
import subprocess
import sys
import os

if len(sys.argv) < 2:
    print("Usage: python debug_ffmpeg.py <audio_file_path>")
    sys.exit(1)

filepath = sys.argv[1]
print(f"Testing file: {filepath}")
print(f"File exists: {os.path.exists(filepath)}")
print(f"File size: {os.path.getsize(filepath) / (1024*1024):.1f} MB")

# Run FFmpeg with different thresholds
for thresh in [-50, -45, -40, -35, -30, -25, -20]:
    command = [
        "ffmpeg", "-i", filepath,
        "-af", f"silencedetect=noise={thresh}dB:d=3",
        "-f", "null", "-"
    ]
    result = subprocess.run(command, stderr=subprocess.PIPE, stdout=subprocess.PIPE, text=True, errors='replace')
    
    import re
    starts = re.findall(r"silence_start: ([\d\.]+)", result.stderr)
    print(f"  Threshold {thresh}dB, min_dur=3s => {len(starts)} silences found")
    
    if len(starts) > 0 and len(starts) <= 10:
        ends = re.findall(r"silence_end: ([\d\.]+)", result.stderr)
        for s, e in zip(starts, ends):
            print(f"    Silence: {float(s):.1f}s - {float(e):.1f}s (duration: {float(e)-float(s):.1f}s)")

# Also check if ffmpeg can read the file at all
print("\n--- FFmpeg probe ---")
probe_cmd = ["ffprobe", "-i", filepath, "-show_format", "-v", "quiet"]
probe_result = subprocess.run(probe_cmd, stderr=subprocess.PIPE, stdout=subprocess.PIPE, text=True, errors='replace')
print(probe_result.stdout[:500] if probe_result.stdout else "No output from ffprobe")
if probe_result.stderr:
    print(f"Probe stderr: {probe_result.stderr[:300]}")
