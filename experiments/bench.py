"""Search a few openings to a fixed depth with one variant: bench.py <name or 'base'> <depth> [every nth opening] [first opening]"""
import ctypes as C
import sys
import tempfile
import time
from variants import HERE, VARIANTS, build
name, depth = sys.argv[1], int(sys.argv[2])
step = int(sys.argv[3]) if len(sys.argv) > 3 else 8
first = int(sys.argv[4]) if len(sys.argv) > 4 else 0
U = C.c_uint64
class Board(C.Structure):
    _fields_ = [("by_piece", U * 12), ("white", U), ("black", U), ("castling", C.c_uint8)]
class Move(C.Structure):
    _fields_ = [("i", C.c_uint8), ("initial", U), ("result", U), ("attack_index", C.c_int8)]
with tempfile.TemporaryDirectory() as folder:
    lib = C.CDLL(build(folder, name, VARIANTS[name][0] if name != "base" else ""))
lib.search_timed.argtypes = [C.POINTER(Board), C.POINTER(Move), C.c_int, C.c_int, C.c_double, C.c_void_p, C.c_void_p, C.c_int, C.POINTER(C.c_int), C.POINTER(U)]
total_nodes, times, moves = 0, [], []
for line in list(open(HERE / "openings.txt"))[first::step]:
    p = [int(x) for x in line.split()]
    board = Board((U * 12)(*p[:12]), sum(p[:6]), sum(p[6:12]), p[12])
    move, score, nodes = Move(), C.c_int(), U()
    lib.new_game()
    start = time.time()
    lib.search_timed(board, move, p[13], depth, 0, None, None, 0, score, nodes)
    times.append(time.time() - start)
    total_nodes += nodes.value
    sq = lambda bit: "hgfedcba"[(bit.bit_length() - 1) % 8] + str((bit.bit_length() - 1) // 8 + 1)
    moves.append(f"{sq(move.initial)}{sq(move.result)}:{score.value}")
print(f"{name:10} depth {depth}: {sum(times):6.2f}s, fastest {min(times):.2f}s, slowest {max(times):.2f}s, {total_nodes / 1e6:6.2f}M nodes, {total_nodes / sum(times) / 1e6:.2f}M/s  {' '.join(moves[:7])}")
