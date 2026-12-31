"""
Lets lichess-bot (https://github.com/lichess-bot-devs/lichess-bot) play using this project's bot.

This runs inside lichess-bot, not on its own. Add these lines to the end of lichess-bot's homemade.py:

    import sys
    sys.path.append("/path/to/this/folder")
    from lichess_engine import ChessBot

Then, under "engine" in its config.yml, set protocol to "homemade" and name to "ChessBot".
"""
import contextlib
import ctypes
import logging
import random
from pathlib import Path

import chess
from chess.engine import Limit, PlayResult
from lib.engine_wrapper import MinimalEngine # part of lichess-bot

PROJECT = Path(__file__).resolve().parent

# engine.py loads its library from the current folder, which is lichess-bot's when this runs
with contextlib.chdir(PROJECT):
    import engine
    from openings import PROGRAMMED_MOVES, hash_board, make_engine_move

# bot.py isn't used because it needs pygame
lib = ctypes.CDLL(str(PROJECT / "bot.dylib"))
lib.get_move.argtypes = [ctypes.POINTER(engine.Board), ctypes.POINTER(engine.Move), ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_uint8)]
lib.get_move.restype = None

logger = logging.getLogger(__name__)

PLY_CAP = 20

# (seconds available for this move, budget), using the first row there is enough time for.
# A search can't be stopped early, so these leave room for slow positions.
BUDGETS = [
    (3.0, 13),
    (0.8, 11),
    (0.2, 9),
    (0.0, 7),
]

# in the same order as engine.PieceType
PIECE_TYPES = (chess.PAWN, chess.KING, chess.QUEEN, chess.BISHOP, chess.KNIGHT, chess.ROOK)

def to_engine_color(color: chess.Color) -> engine.Color:
    return engine.Color.WHITE if color == chess.WHITE else engine.Color.BLACK

def to_engine_board(board: chess.Board) -> engine.Board:
    # python-chess starts counting at a1 and the engine at h1, so each row is mirrored
    by_piece = tuple(
        chess.flip_horizontal(board.pieces_mask(piece_type, color))
        for color in (chess.WHITE, chess.BLACK)
        for piece_type in PIECE_TYPES
    )
    castling_rights = 0
    for color in (chess.WHITE, chess.BLACK):
        shift = to_engine_color(color) * 2
        castling_rights |= board.has_queenside_castling_rights(color) << shift
        castling_rights |= board.has_kingside_castling_rights(color) << (shift + 1)
    return engine.Board(
        by_piece=by_piece,
        white_pieces=chess.flip_horizontal(board.occupied_co[chess.WHITE]),
        black_pieces=chess.flip_horizontal(board.occupied_co[chess.BLACK]),
        castling_rights=castling_rights,
    )

def to_chess_move(board: chess.Board, initial: int, result: int) -> chess.Move | None:
    """
    Convert a move from the engine's masks. Returns None for the empty move the bot gives when it finds nothing.
    """
    if not initial or not result:
        return None
    from_square, to_square = (chess.lsb(chess.flip_horizontal(mask)) for mask in (initial, result))
    # the engine always promotes to a queen
    promotes = board.piece_type_at(from_square) == chess.PAWN and chess.square_rank(to_square) in (0, 7)
    return chess.Move(from_square, to_square, promotion=chess.QUEEN if promotes else None)

def book_move(board: chess.Board, engine_board: engine.Board) -> chess.Move | None:
    color = to_engine_color(board.turn)
    # the hash doesn't include whose turn it is, so skip moves that aren't legal for this side
    choices = {move: weight for move, weight in PROGRAMMED_MOVES.get(hash_board(engine_board), {}).items() if make_engine_move(engine_board, move, color)}
    if not choices:
        return None
    initial, result = random.choices(list(choices.keys()), weights=list(choices.values()), k=1)[0]
    return to_chess_move(board, engine.pos_to_mask(initial), engine.pos_to_mask(result))

def search_move(board: chess.Board, engine_board: engine.Board, budget: int) -> chess.Move | None:
    move = engine.Move()
    never_abort = ctypes.c_uint8(0)
    lib.get_move(ctypes.byref(engine_board), ctypes.byref(move), to_engine_color(board.turn), PLY_CAP, budget, ctypes.byref(never_abort))
    return to_chess_move(board, move.initial, move.result)

def pick_budget(turn: chess.Color, limit: Limit) -> int:
    if limit.time is not None:
        # a fixed time per move, used for the first move and in correspondence games
        available = limit.time
    else:
        clock, increment = (limit.white_clock, limit.white_inc) if turn == chess.WHITE else (limit.black_clock, limit.black_inc)
        if clock is None:
            return BUDGETS[0][1]
        # plan for 40 more moves, but never count on more than a quarter of what is left
        available = min(clock / 40 + 0.8 * (increment or 0), clock / 4)
    return next((budget for seconds, budget in BUDGETS if available >= seconds), BUDGETS[-1][1])

class ChessBot(MinimalEngine):
    def search(self, board: chess.Board, time_limit: Limit, ponder: bool, draw_offered: bool, root_moves) -> PlayResult:
        # root_moves is a list only when lichess-bot has narrowed the choices using an endgame tablebase
        allowed = root_moves if isinstance(root_moves, list) else list(board.legal_moves)
        engine_board = to_engine_board(board)

        move = book_move(board, engine_board)
        if move not in allowed:
            budget = pick_budget(board.turn, time_limit)
            move = search_move(board, engine_board, budget)
            logger.info(f"Searched with budget {budget}: {move}")
        if move not in allowed:
            # Expected when the only legal moves are en passant, which the bot doesn't know about
            logger.warning(f"No usable move from the bot ({move}) in {board.fen()}, so picking one at random")
            move = random.choice(allowed)
        return PlayResult(move, None)
