"""
Play every idea in variants.py against the current bot at equal time per move, then play the best ones combined.
run_matches.py <output folder> <lanes> <minutes for single ideas> <minutes for the combination> [ms per move] [round file]
Each lane is one process using one core.
"""
import json
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import importlib
from variants import HERE, build, summary

folder = Path(sys.argv[1]).resolve()
folder.mkdir(parents=True, exist_ok=True)
lanes = int(sys.argv[2])
single_seconds, combo_seconds = float(sys.argv[3]) * 60, float(sys.argv[4]) * 60
ms = float(sys.argv[5]) if len(sys.argv) > 5 else 40
ideas = importlib.import_module(sys.argv[6] if len(sys.argv) > 6 else "variants")
VARIANTS = ideas.VARIANTS
# switches that are already on in the version the ideas play against
BASE = getattr(ideas, "BASE", "").split()

def switches(names):
    """The base switches plus those of the named ideas; a switch starting with "-" is turned off."""
    flags = [flag for name in names for flag in VARIANTS[name][0].split()]
    return " ".join([flag for flag in BASE if "-" + flag not in flags] + [flag for flag in flags if not flag.startswith("-")])

BATCH = 3 # openings per process; each is played from both sides
lock = threading.Lock()
results = {}

def show(names):
    for name in sorted(names, key=lambda name: -summary(*results[name]["wdl"])[0]):
        entry = results[name]
        score, z, (low, middle, high) = summary(*entry["wdl"])
        count = max(sum(entry["wdl"]), 1)
        print(f"{name:12} {sum(entry['wdl']):4} games  +{entry['wdl'][0]} ={entry['wdl'][1]} -{entry['wdl'][2]}  {score:6.1%}  Elo {middle:+5.0f} ({low:+.0f} to {high:+.0f})  z {z:+.1f}  depth {entry['depth'][0] / count:.2f} vs {entry['depth'][1] / count:.2f}  {entry['reasons']}", flush=True)

def run(names, seconds, ms_per_move, drop):
    stop_at = time.time() + seconds
    active = set(names)

    def lane():
        while time.time() < stop_at:
            with lock:
                for name in list(active):
                    entry = results[name]
                    z = summary(*entry["wdl"])[1]
                    if drop and sum(entry["wdl"]) >= 100 and (z < -2.5 or z > 4.5):
                        active.discard(name)
                        print(f"settled early: {name}", flush=True)
                if not active:
                    return
                name = min(active, key=lambda name: results[name]["started"])
                entry = results[name]
                numbers = [str(entry["order"][(entry["started"] + i) % len(entry["order"])]) for i in range(BATCH)]
                entry["started"] += BATCH
            process = subprocess.Popen([str(folder / "match"), entry["library"], str(folder / "base.dylib"), str(ms_per_move), str(HERE / "openings.txt")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            killer = threading.Timer(max(stop_at - time.time(), 0) + 5, process.kill)
            killer.start()
            output, _ = process.communicate("\n".join(numbers) + "\n")
            killer.cancel()
            if process.returncode not in (0, -9):
                print(f"CRASH {name}: exit {process.returncode} on openings {numbers}: {output[-300:]}", flush=True)
            with lock:
                for line in output.splitlines():
                    parts = line.split()
                    if len(parts) != 6:
                        continue
                    entry["wdl"][1 - int(parts[1])] += 1
                    entry["reasons"][parts[2]] = entry["reasons"].get(parts[2], 0) + 1
                    entry["depth"][0] += float(parts[4])
                    entry["depth"][1] += float(parts[5])
                (folder / "results.json").write_text(json.dumps({name: {k: v for k, v in entry.items() if k != "order"} for name, entry in results.items()}, indent=1))

    threads = [threading.Thread(target=lane) for _ in range(lanes)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

def add(name, flags):
    order = list(range(sum(1 for _ in open(HERE / "openings.txt"))))
    random.Random(1).shuffle(order)
    results[name] = {"flags": flags, "library": build(folder, name, flags), "wdl": [0, 0, 0], "reasons": {}, "depth": [0, 0], "started": 0, "order": order}

build(folder, "base", " ".join(BASE))
subprocess.run(["clang", "-w", "-O3", "-arch", "arm64", "-o", str(folder / "match"), str(HERE / "match.c")], check=True)
with ThreadPoolExecutor(lanes) as pool:
    list(pool.map(lambda item: add(item[0], switches([item[0]])), VARIANTS.items()))

print(f"Single ideas: {ms:.0f} ms per move, {lanes} lanes", flush=True)
run(list(VARIANTS), single_seconds, ms, True)
show(VARIANTS)

# combine everything that looks better by more than one standard error; only one soft cap can be on
picked = [name for name in VARIANTS if summary(*results[name]["wdl"])[1] > 1]
soft = sorted((name for name in picked if name.startswith("soft")), key=lambda name: summary(*results[name]["wdl"])[0])
picked = [name for name in picked if name not in soft[:-1]]
if picked and combo_seconds:
    print(f"\nCombination at {ms * 2.5:.0f} ms per move: {', '.join(picked)}", flush=True)
    add("combined", switches(picked))
    run(["combined"], combo_seconds, ms * 2.5, False)
    show(["combined"])
