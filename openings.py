import hashlib
import engine
from engine import Board, Move

PROGRAMMED_MOVES = {}

# More openings, as (weight, moves). Each move is the square moved from, then the square moved to; castling is the king's move.
# When several lines share a position, the bot picks between their next moves in proportion to the weights.
OPENING_LINES = [
    # 1. e4 e5
    (40, "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7 f1e1 b7b5 a4b3 d7d6 c2c3 e8g8 h2h3 c6a5 b3c2 c7c5"), # Ruy Lopez, closed
    (15, "e2e4 e7e5 g1f3 b8c6 f1b5 g8f6 e1g1 f6e4 d2d4 e4d6 b5c6 d7c6 d4e5 d6f5 d1d8 e8d8"),                     # Ruy Lopez, Berlin
    (30, "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 c2c3 g8f6 d2d3 d7d6 e1g1 e8g8"),                                         # Italian
    (15, "e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 d2d3 f8e7 e1g1 e8g8 f1e1 d7d6"),                                         # Two Knights, quiet
    (5,  "e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 f3g5 d7d5 e4d5 c6a5 c4b5 c7c6 d5c6 b7c6 b5e2 h7h6 g5f3 e5e4 f3e5"),       # Two Knights, 4. Ng5
    (15, "e2e4 e7e5 g1f3 b8c6 d2d4 e5d4 f3d4 g8f6 d4c6 b7c6 e4e5 d8e7 d1e2 f6d5"),                               # Scotch
    (10, "e2e4 e7e5 g1f3 b8c6 b1c3 g8f6 f1b5 f8b4 e1g1 e8g8 d2d3 d7d6"),                                         # Four Knights
    (5,  "e2e4 e7e5 b1c3 g8f6 f2f4 d7d5 f4e5 f6e4 g1f3 f8e7"),                                                   # Vienna
    (5,  "e2e4 e7e5 f1c4 g8f6 d2d3 b8c6 g1f3 f8e7"),                                                             # Bishop's Opening
    (2,  "e2e4 e7e5 f2f4 e5f4 g1f3 g7g5 h2h4 g5g4 f3e5 g8f6"),                                                   # King's Gambit
    (1,  "e2e4 e7e5 d2d4 e5d4 d1d4 b8c6 d4e3 g8f6"),                                                             # Center Game

    # 1. e4, other replies
    (40, "e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6 c1e3 e7e5 d4b3 c8e6"),                               # Sicilian, Najdorf
    (10, "e2e4 c7c5 c2c3 g8f6 e4e5 f6d5 d2d4 c5d4 g1f3 b8c6"),                                                   # Sicilian, Alapin
    (10, "e2e4 c7c5 b1c3 b8c6 g2g3 g7g6 f1g2 f8g7 d2d3 d7d6"),                                                   # Sicilian, closed
    (20, "e2e4 e7e6 d2d4 d7d5 b1c3 g8f6 c1g5 f8e7 e4e5 f6d7 g5e7 d8e7"),                                         # French, classical
    (10, "e2e4 e7e6 d2d4 d7d5 e4e5 c7c5 c2c3 b8c6 g1f3 d8b6"),                                                   # French, advance
    (3,  "e2e4 e7e6 d2d4 d7d5 e4d5 e6d5 g1f3 g8f6 f1d3 f8d6"),                                                   # French, exchange
    (20, "e2e4 c7c6 d2d4 d7d5 b1c3 d5e4 c3e4 c8f5 e4g3 f5g6 h2h4 h7h6 g1f3 b8d7"),                               # Caro-Kann, classical
    (10, "e2e4 c7c6 d2d4 d7d5 e4e5 c8f5 g1f3 e7e6 f1e2 c6c5"),                                                   # Caro-Kann, advance
    (3,  "e2e4 c7c6 d2d4 d7d5 e4d5 c6d5 f1d3 b8c6 c2c3 g8f6 c1f4 c8g4"),                                         # Caro-Kann, exchange

    # 1. d4
    (40, "d2d4 d7d5 c2c4 e7e6 b1c3 g8f6 c1g5 f8e7 e2e3 e8g8 g1f3 h7h6 g5h4 b7b6"),                               # Queen's Gambit Declined
    (15, "d2d4 d7d5 c2c4 e7e6 b1c3 g8f6 c4d5 e6d5 c1g5 f8e7 e2e3 c7c6"),                                         # Queen's Gambit Declined, exchange
    (25, "d2d4 d7d5 c2c4 c7c6 g1f3 g8f6 b1c3 d5c4 a2a4 c8f5 e2e3 e7e6 f1c4 f8b4"),                               # Slav
    (15, "d2d4 d7d5 c2c4 d5c4 g1f3 g8f6 e2e3 e7e6 f1c4 c7c5 e1g1 a7a6"),                                         # Queen's Gambit Accepted
    (15, "d2d4 d7d5 c1f4 g8f6 e2e3 c7c5 c2c3 b8c6 b1d2 e7e6 g1f3 f8d6"),                                         # London
    (10, "d2d4 d7d5 g1f3 g8f6 c2c4 e7e6 b1c3 f8e7"),                                                             # Queen's Gambit Declined, 2. Nf3
    (30, "d2d4 g8f6 c2c4 e7e6 b1c3 f8b4 e2e3 e8g8 f1d3 d7d5 g1f3 c7c5"),                                         # Nimzo-Indian
    (15, "d2d4 g8f6 c2c4 e7e6 g1f3 b7b6 g2g3 c8b7 f1g2 f8e7 e1g1 e8g8"),                                         # Queen's Indian
    (25, "d2d4 g8f6 c2c4 g7g6 b1c3 f8g7 e2e4 d7d6 g1f3 e8g8 f1e2 e7e5 e1g1 b8c6 d4d5 c6e7"),                     # King's Indian
    (5,  "d2d4 g8f6 c1f4 d7d5 e2e3 c7c5"),                                                                       # London, 1... Nf6
    (5,  "d2d4 g8f6 g1f3 d7d5 c2c4 e7e6"),                                                                       # 2. Nf3, 1... Nf6

    # other first moves
    (20, "c2c4 e7e5 b1c3 g8f6 g1f3 b8c6 g2g3 d7d5 c4d5 f6d5 f1g2 d5b6"),                                         # English
    (20, "g1f3 d7d5 d2d4 g8f6 c2c4 e7e6 b1c3 f8e7"),                                                             # Reti, into the Queen's Gambit
    (5,  "g1f3 d7d5 g2g3 g8f6 f1g2 e7e6 e1g1 f8e7 d2d3 e8g8"),                                                   # King's Indian Attack
    (1,  "b2b3 e7e5 c1b2 b8c6 e2e3 d7d5"),                                                                       # Larsen
    (1,  "g2g3 d7d5 f1g2 g8f6"),                                                                                 # Benko
    (1,  "f2f4 d7d5 g1f3 g8f6"),                                                                                 # Bird
]

def hash_board(board: Board) -> int:
    board_attr_str = f"{list(board.by_piece)}"
    return int.from_bytes(hashlib.sha256(board_attr_str.encode("utf-8")).digest(), byteorder="big")

def make_engine_move(board: Board, move: tuple[tuple[int, int], tuple[int, int]], color: int) -> Move | None:
    """
    Return the engine's version of a move, or None if that color can't legally play it here.
    """
    initial, result = (engine.pos_to_mask(square) for square in move)
    i = next((p for p in range(12) if engine.color_of(p) == color and board.by_piece[p] & initial), None)
    if i is None:
        return None
    attack_index = next((p for p in range(12) if engine.color_of(p) != color and board.by_piece[p] & result), -1)
    engine_move = Move(i=i, initial=initial, result=result, attack_index=attack_index)
    return engine_move if engine.check_move(board, engine_move) else None

def add_opening(weight: int, moves: str) -> None:
    """
    Play through an opening, adding every move in it to PROGRAMMED_MOVES.
    """
    current_board = engine.INITIAL_SETUP.copy()
    for ply, name in enumerate(moves.split()):
        # "e2e4" -> ((4, 6), (4, 4))
        initial, result = ((ord(name[i]) - ord("a"), 8 - int(name[i + 1])) for i in (0, 2))
        move = (initial, result)
        engine_move = make_engine_move(current_board, move, ply % 2)
        if engine_move is None:
            raise ValueError(f"Illegal move {name} in opening: {moves}")
        choices = PROGRAMMED_MOVES.setdefault(hash_board(current_board), {})
        choices[move] = choices.get(move, 0) + weight
        engine.make_move(current_board, engine_move)

for opening_weight, opening_moves in OPENING_LINES:
    add_opening(opening_weight, opening_moves)
