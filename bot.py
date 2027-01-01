import time
import ctypes
from engine import Board, Move
import engine
import board
from openings import PROGRAMMED_MOVES, hash_board, make_engine_move
import random
import threading

lib = ctypes.CDLL('./bot.dylib')
lib.get_move.argtypes = [ctypes.POINTER(Board), ctypes.POINTER(Move), ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_uint8)]
lib.get_move.restype = None
lib.get_scored_move.argtypes = [ctypes.POINTER(Board), ctypes.POINTER(Move), ctypes.POINTER(ctypes.c_int), ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_uint8)]
lib.get_scored_move.restype = None

class Bot(board.Player):
    def __init__(self, color: engine.Color):
        super().__init__(color)
        self.ply_cap = 20
        self.budget = 11
        self.time_soft_cap = 1 # seconds
        self.started_at: float | None = None
        self.should_abort = ctypes.c_uint8(0)

        self.thread_task: tuple[Board, int, int, int] | None = None
        self.move = None
        self.white_score = 0 # latest search score in centipawns, positive when white is ahead

        threading.Thread(target=self.thread_worker, daemon=True).start()

    def search(self, board: Board, color: int, ply_cap: int, budget: int, abort_flag: ctypes.c_uint8):
        # an aborted search leaves the score unchanged
        score = ctypes.c_int(self.white_score if color == engine.Color.WHITE else -self.white_score)
        lib.get_scored_move(ctypes.byref(board), ctypes.byref(self.move), ctypes.byref(score), color, ply_cap, budget, ctypes.byref(abort_flag))
        self.white_score = score.value if color == engine.Color.WHITE else -score.value

    def thread_worker(self):
        while True:
            if self.thread_task is not None and self.move is not None:
                self.should_abort.value = 0
                board, color, ply_cap, budget = self.thread_task
                timer = threading.Timer(self.time_soft_cap, lambda: setattr(self.should_abort, "value", 1))
                timer.start()

                self.search(board, color, ply_cap, 9, ctypes.c_uint8(0))
                while budget <= 25 and not self.should_abort.value:
                    print(f"Calculating at budget of {budget}")
                    self.search(board, color, ply_cap, budget, self.should_abort)
                    budget += 2
                self.thread_task = None
                timer.cancel()
            time.sleep(0.01)

    def get_move(self, board: Board):
        if self.thread_task is None:
            if self.move is None:
                print(list(board.by_piece))
                hashed = hash_board(board)
                print(type(hashed))
                print(f"Board hash: {hashed}")
                # the hash doesn't include whose turn it is, so skip moves that aren't legal for this bot
                choices = {move: weight for move, weight in PROGRAMMED_MOVES.get(hashed, {}).items() if make_engine_move(board, move, self.color)}
                if choices:
                    print("Using programmed move")
                    return random.choices(list(choices.keys()), weights=list(choices.values()), k=1)[0]
                self.start = time.time()
                self.move = Move()
                self.thread_task = (board, int(self.color), self.ply_cap, self.budget)
            else:
                ret = []
                for masked_pos in (self.move.initial, self.move.result):
                    lsb = masked_pos & -masked_pos
                    bit_index = (lsb - 1).bit_length()
                    pos = (7 - (bit_index % 8), 7 - (bit_index // 8))
                    ret.append(pos)
                print(f"Total calculation time: {time.time() - self.start}")
                self.move = None
                return tuple(ret)
        else:
            # waiting on thread
            return None

class Ponderer(Bot):
    def __init__(self, color: engine.Color):
        super().__init__(color)
        self.time_soft_cap = 3
        self.board_copy = None

    def get_move(self, board):
        # stop any old search, and give the new one its own flag
        self.abort()
        self.should_abort = ctypes.c_uint8(0)
        threading.Thread(target=self.ponder, args=(board.copy(), self.should_abort), daemon=True).start()

    def ponder(self, board, flag):
        # quickly predict this player's move with budget of 9
        guess = Move()
        lib.get_move(ctypes.byref(board), ctypes.byref(guess), int(self.color), self.ply_cap, 9, ctypes.byref(flag))
        if flag.value or not guess.initial:
            return
        engine.make_move(board, guess)

        # search the other side's reply until this player moves
        reply = Move()
        for budget in range(self.budget, 21, 2):
            lib.get_move(ctypes.byref(board), ctypes.byref(reply), int(not self.color), self.ply_cap, budget, ctypes.byref(flag))
            if flag.value:
                return

    def abort(self, *args):
        self.should_abort.value = 1
