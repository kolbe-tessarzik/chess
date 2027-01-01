"""
Make training data by having the bot play itself. Each worker is one process playing one game at a time.
selfplay.py [--hours 8] [--workers 4] [--ms 5] [--out folder]
Ctrl-C stops early and keeps every finished game. Running it again adds new files.
The record format is described in selfplay.c.
"""
import argparse
import secrets
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
# the tested improvements, plus a small table (4 MB per worker), which is plenty for a few ms per move
FLAGS = "LEAF NULLMOVE LMR HIST FUTILITY CHKEXT REP PASSED KSAFE MOBILITY FASTATT FASTGEN ASPIRE LAZYQ TTPACK NUM_TT_BITS=18"
RECORD_SIZE = 36
MIN_FREE_BYTES = 3 * 10**9

parser = argparse.ArgumentParser()
parser.add_argument("--hours", type=float, default=8)
parser.add_argument("--workers", type=int, default=4, help="games at once, one core each")
parser.add_argument("--ms", type=float, default=5, help="thinking time per move")
parser.add_argument("--out", type=Path, default=HERE.parent / "selfplay_data")
args = parser.parse_args()

args.out.mkdir(parents=True, exist_ok=True)
run = time.strftime("%Y%m%d-%H%M%S")
files = [args.out / f"{run}-{i}.bin" for i in range(args.workers)]

def count_positions():
    return sum(file.stat().st_size for file in files if file.exists()) // RECORD_SIZE

with tempfile.TemporaryDirectory() as folder:
    program = Path(folder) / "selfplay"
    subprocess.run(["clang", "-w", "-O3", "-arch", "arm64", *(f"-D{flag}" for flag in FLAGS.split()), "-o", str(program), str(HERE / "selfplay.c")], check=True)
    # low priority, so the computer stays usable; caffeinate stops it from sleeping while a worker runs
    workers = [subprocess.Popen(["caffeinate", "-i", "nice", "-n", "10", str(program), str(file), str(args.ms), str(secrets.randbits(63))]) for file in files]
    started = time.time()
    next_report = started + 10
    try:
        while time.time() < started + args.hours * 3600:
            time.sleep(min(1, max(0, started + args.hours * 3600 - time.time())))
            if any(worker.poll() is not None for worker in workers):
                print("A worker stopped unexpectedly, so stopping the rest.")
                break
            if shutil.disk_usage(args.out).free < MIN_FREE_BYTES:
                print("The disk is almost full, so stopping.")
                break
            if time.time() >= next_report:
                next_report += 60
                total = count_positions()
                print(f"{(time.time() - started) / 60:6.1f} min  {total:,} positions  {total / (time.time() - started):.0f}/s", flush=True)
    except KeyboardInterrupt:
        print("Stopping.")
    finally:
        for worker in workers:
            worker.terminate()
        for worker in workers:
            worker.wait()
print(f"Saved {count_positions():,} positions in {args.out}")
