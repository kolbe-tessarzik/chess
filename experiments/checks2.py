"""Checks for the second round, to run before its matches: checks2.py <last round's combined.dylib>"""
import ctypes as C
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from gauntlet import Board, Move, U, from_line, to_c_board
from ideas2 import BASE, VARIANTS
from perft_test import POSITIONS
from rules import Position
from variants import HERE, build

LINES = open(HERE / "openings.txt").read().splitlines()
folder = Path(tempfile.mkdtemp())
failures = []

def check(name, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name} {detail}", flush=True)
    if not ok:
        failures.append(name)

def flags_for(name):
    extra = VARIANTS[name][0].split()
    return " ".join([flag for flag in BASE.split() if "-" + flag not in extra] + [flag for flag in extra if flag[0] != "-"])

def load(path):
    lib = C.CDLL(str(path))
    lib.search_timed.argtypes = [C.POINTER(Board), C.POINTER(Move), C.c_int, C.c_int, C.c_double, C.c_void_p, C.c_void_p, C.c_int, C.POINTER(C.c_int), C.POINTER(U)]
    return lib

def searches(lib, depth, lines):
    found = []
    for line in lines:
        position = from_line(line)
        move, score, nodes = Move(), C.c_int(), U()
        lib.new_game()
        lib.search_timed(to_c_board(position), move, int(not position.white), depth, 0, None, None, 0, score, nodes)
        found.append((move.initial, move.result, score.value, nodes.value))
    return found

names = ["base", *VARIANTS]
with ThreadPoolExecutor(5) as pool:
    libs = dict(zip(names, pool.map(lambda name: load(build(folder, name, BASE if name == "base" else flags_for(name))), names)))
    expected = pool.submit(searches, libs["base"], 8, LINES[::9])
    others = {name: pool.submit(searches, libs[name], 8, LINES[::9]) for name in ("fast-attack", "fast-gen")}
    old = pool.submit(searches, load(sys.argv[1]), 8, LINES[::9])
    see = pool.submit(lambda: subprocess.run(["sh", "-c", f"clang -w -O2 -DSEE -o {folder}/see {HERE}/see_test.c && {folder}/see"], stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True))
    moves = pool.submit(lambda: subprocess.run([sys.executable, str(HERE / "perft_test.py"), "FASTGEN", "FASTATT"], capture_output=True, text=True))
    check("base plays like last round's combination", old.result() == expected.result())
    for name, job in others.items():
        check(f"{name} finds the same moves, scores and node counts", job.result() == expected.result())
    check("exchange values", see.result().returncode == 0, "\n" + see.result().stderr)
    check("rules with fast-gen and fast-attack", moves.result().returncode == 0, moves.result().stdout.splitlines()[-1] if moves.result().stdout else moves.result().stderr[-300:])

def flipped(position):
    """The same position with the colors swapped and the board turned upside down."""
    new = position.copy()
    new.squares = [piece.swapcase() if piece else None for y in range(7, -1, -1) for piece in position.squares[y * 8:y * 8 + 8]]
    new.castling = position.castling.swapcase()
    new.white = not position.white
    return new

positions = [from_line(line) for line in LINES[::4]] + [Position(fen) for fen, _ in POSITIONS.values()]
for name in ("base", "square-tables", "king-attack", "passed-more", "threats"):
    score = libs[name].score_board_material
    bad = [p.fen() for p in positions if score(C.byref(to_c_board(p)), 0) != score(C.byref(to_c_board(flipped(p))), 1)]
    check(f"{name} scores both colors alike", not bad, f"({len(positions)} positions) {bad[:1] or ''}")
print("All passed" if not failures else f"FAILED: {failures}")
sys.exit(bool(failures))
