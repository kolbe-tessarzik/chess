"""
Rules test: compare the C move generator with rules.py, which is itself checked against published totals.
Run from any folder: python3 experiments/perft_test.py
To test bot_x.c instead, add its switches: perft_test.py FASTGEN FASTATT
"""
import ctypes
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rules import START, Position, perft

# name: (FEN, published totals for depths 1, 2, 3)
POSITIONS = {
    "start": (START, (20, 400, 8902)),
    "castling and pins": ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", (48, 2039, 97862)),
    "rook endgame": ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", (14, 191, 2812)),
    "promotions": ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", (6, 264, 9467)),
    "castling lost": ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", (44, 1486, 62379)),
    "middlegame": ("r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10", (46, 2079, 89890)),
}

class Board(ctypes.Structure):
    _fields_ = [("by_piece", ctypes.c_uint64 * 12), ("white_pieces", ctypes.c_uint64), ("black_pieces", ctypes.c_uint64), ("castling_rights", ctypes.c_uint8)]

def to_c_board(position):
    board = Board()
    for sq, piece in enumerate(position.squares):
        if piece:
            bit = 1 << (sq // 8 * 8 + 7 - sq % 8)
            board.by_piece["PKQBNRpkqbnr".index(piece)] |= bit
            if piece.isupper():
                board.white_pieces |= bit
            else:
                board.black_pieces |= bit
    board.castling_rights = sum(1 << "QKqk".index(right) for right in position.castling)
    return board

def reference(args):
    fen, depth, simple = args
    return perft(Position(fen), depth, simple)

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        library = f"{folder}/perft.dylib"
        subprocess.run(["clang", "-w", "-dynamiclib", "-O3", "-arch", "arm64", *(["-DBOT_X"] if sys.argv[1:] else []), *(f"-D{flag}" for flag in sys.argv[1:]), "-o", library, str(HERE / "perft.c")], check=True)
        lib = ctypes.CDLL(library)
    lib.perft.argtypes = [ctypes.POINTER(Board), ctypes.c_int, ctypes.c_int]
    lib.perft.restype = ctypes.c_uint64

    jobs = [(name, depth) for name in POSITIONS for depth in (1, 2, 3)]
    with ProcessPoolExecutor(5) as pool:
        full = list(pool.map(reference, [(POSITIONS[name][0], depth, False) for name, depth in jobs]))
        simple = list(pool.map(reference, [(POSITIONS[name][0], depth, True) for name, depth in jobs]))
    failures = 0
    for (name, depth), full_count, simple_count in zip(jobs, full, simple):
        position = Position(POSITIONS[name][0])
        c_count = lib.perft(ctypes.byref(to_c_board(position)), int(not position.white), depth)
        published = POSITIONS[name][1][depth - 1]
        ok = full_count == published and c_count == simple_count
        failures += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name:18} depth {depth}: published {published:6}, rules.py {full_count:6} | without ep/underpromotion: rules.py {simple_count:6}, C {c_count:6}")
    print("All passed" if not failures else f"{failures} FAILED")
    sys.exit(bool(failures))
