"""Write openings.txt: the bot's opening lines after 6, 8 and 10 half-moves, as start positions for matches."""
import os
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
import engine
from openings import OPENING_LINES, make_engine_move

seen = set()
lines = []
for plies in (6, 8, 10):
    for _, moves in OPENING_LINES:
        moves = moves.split()
        if len(moves) < plies:
            continue
        board = engine.INITIAL_SETUP.copy()
        for ply, name in enumerate(moves[:plies]):
            move = tuple((ord(name[i]) - ord("a"), 8 - int(name[i + 1])) for i in (0, 2))
            engine.make_move(board, make_engine_move(board, move, ply % 2))
        key = (*board.by_piece, board.castling_rights, plies % 2)
        if key not in seen:
            seen.add(key)
            lines.append(" ".join(map(str, key)))
Path(__file__).with_name("openings.txt").write_text("\n".join(lines) + "\n")
print(len(lines), "openings")
