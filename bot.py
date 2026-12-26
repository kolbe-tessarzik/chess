import time
import ctypes
from engine import Board, Move
import engine
import board
import hashlib

lib = ctypes.CDLL('./bot.dylib')
lib.get_move.argtypes = [ctypes.POINTER(Board), ctypes.POINTER(Move), ctypes.c_int, ctypes.c_int, ctypes.c_int64, ctypes.c_int64]
lib.get_move.restype = None

PROGRAMMED_MOVES = {
    41609694755551984646304236400224448862240988017400644902124609331478718027691: ((4, 1), (4, 3)),
    52127204148097384818743506169124636448311673576331801684401254315726860144677: ((3, 1), (3, 3)),
    # 10612230375832540098077809205455443407313057428193668101943964423916602719158: ((5, 0), (2, 3)), # this is the current move the bot selects; storing it to save wasted compute
}

class Bot(board.Player):
    def __init__(self, color: engine.Color):
        super().__init__(color)
        self.max_ply = 10
        self.budget = 50_000_000_000
        self.max_budget_per_node = 300_000_000

    def get_move(self, board: Board):
        board_attr_str = f"{list(board.by_piece)}"
        print(board_attr_str)
        hashed = int.from_bytes(hashlib.sha256(board_attr_str.encode("utf-8")).digest(), byteorder="big")
        print(type(hashed))
        print(f"Board hash: {hashed}")
        if PROGRAMMED_MOVES.get(hashed):
            print("Using programmed move")
            return PROGRAMMED_MOVES[hashed]
        start = time.time()
        move = Move()
        lib.get_move(ctypes.byref(board), ctypes.byref(move), int(self.color), self.max_ply, self.budget, self.max_budget_per_node)
        ret = []
        for masked_pos in (move.initial, move.result):
            lsb = masked_pos & -masked_pos
            bit_index = (lsb - 1).bit_length()
            pos = (7 - (bit_index % 8), 7 - (bit_index // 8))
            ret.append(pos)
        print(f"Total calculation time: {time.time() - start}")
        return tuple(ret)
