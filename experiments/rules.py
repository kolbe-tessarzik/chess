"""
A small, independent implementation of the rules of chess, including en passant and underpromotion.
Used to check the C move generator and to referee games against other engines.

Squares are numbered 0 (a1) to 63 (h8). Pieces are "PNBRQK" for white and "pnbrqk" for black.
"""
KNIGHT = [(1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2)]
DIAGONAL = [(1, 1), (1, -1), (-1, 1), (-1, -1)]
STRAIGHT = [(1, 0), (-1, 0), (0, 1), (0, -1)]
STEPS = {"n": KNIGHT, "b": DIAGONAL, "r": STRAIGHT, "q": DIAGONAL + STRAIGHT, "k": DIAGONAL + STRAIGHT}

def _targets(steps, sliding):
    ret = []
    for sq in range(64):
        rays = []
        for dx, dy in steps:
            ray = []
            x, y = sq % 8 + dx, sq // 8 + dy
            while 0 <= x < 8 and 0 <= y < 8:
                ray.append(y * 8 + x)
                if not sliding:
                    break
                x, y = x + dx, y + dy
            if ray:
                rays.append(ray)
        ret.append(rays)
    return ret

RAYS = {kind: _targets(steps, kind in "brq") for kind, steps in STEPS.items()}
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

def square_name(sq):
    return "abcdefgh"[sq % 8] + str(sq // 8 + 1)

class Position:
    def __init__(self, fen=START):
        placement, turn, castling, ep = fen.split()[:4]
        self.squares = [None] * 64
        for row, text in enumerate(placement.split("/")):
            x = 0
            for char in text:
                if char.isdigit():
                    x += int(char)
                else:
                    self.squares[(7 - row) * 8 + x] = char
                    x += 1
        self.white = turn == "w"
        self.castling = castling.replace("-", "")
        self.ep = None if ep == "-" else (ord(ep[0]) - 97) + (int(ep[1]) - 1) * 8
        self.halfmoves = 0

    def copy(self):
        new = Position.__new__(Position)
        new.squares, new.white, new.castling, new.ep, new.halfmoves = self.squares[:], self.white, self.castling, self.ep, self.halfmoves
        return new

    def fen(self):
        rows = []
        for y in range(7, -1, -1):
            row = "".join(p or "." for p in self.squares[y * 8:y * 8 + 8])
            for n in range(8, 0, -1):
                row = row.replace("." * n, str(n))
            rows.append(row)
        return f"{'/'.join(rows)} {'w' if self.white else 'b'} {self.castling or '-'} {square_name(self.ep) if self.ep is not None else '-'} {self.halfmoves} 1"

    def key(self):
        return tuple(self.squares), self.white, self.castling

    def attacked(self, sq, by_white):
        case = str.upper if by_white else str.lower
        for kinds, table in (("n", "n"), ("k", "k"), ("bq", "b"), ("rq", "r")):
            wanted = [case(k) for k in kinds]
            for ray in RAYS[table][sq]:
                for target in ray:
                    piece = self.squares[target]
                    if piece:
                        if piece in wanted:
                            return True
                        break
        x, y = sq % 8, sq // 8 + (-1 if by_white else 1)
        return 0 <= y < 8 and any(0 <= x + d < 8 and self.squares[y * 8 + x + d] == case("p") for d in (-1, 1))

    def in_check(self, white=None):
        white = self.white if white is None else white
        return self.attacked(self.squares.index("K" if white else "k"), not white)

    def pseudo_moves(self):
        for sq, piece in enumerate(self.squares):
            if not piece or piece.isupper() != self.white:
                continue
            kind = piece.lower()
            if kind == "p":
                step, start_row, last_row = (8, 1, 7) if self.white else (-8, 6, 0)
                found = []
                if not self.squares[sq + step]:
                    found.append(sq + step)
                    if sq // 8 == start_row and not self.squares[sq + 2 * step]:
                        found.append(sq + 2 * step)
                for d in (-1, 1):
                    if 0 <= sq % 8 + d < 8:
                        target = sq + step + d
                        victim = self.squares[target]
                        if (victim and victim.isupper() != self.white) or target == self.ep:
                            found.append(target)
                for target in found:
                    for promotion in ("qrbn" if target // 8 == last_row else ("",)):
                        yield sq, target, promotion
                continue
            for ray in RAYS[kind][sq]:
                for target in ray:
                    victim = self.squares[target]
                    if not victim or victim.isupper() != self.white:
                        yield sq, target, ""
                    if victim:
                        break
            if kind == "k":
                home = 4 if self.white else 60
                if sq == home and not self.in_check():
                    rook = "R" if self.white else "r"
                    if ("K" if self.white else "k") in self.castling and self.squares[home + 3] == rook and not any(self.squares[home + 1:home + 3]) and not self.attacked(home + 1, not self.white):
                        yield sq, home + 2, ""
                    if ("Q" if self.white else "q") in self.castling and self.squares[home - 4] == rook and not any(self.squares[home - 3:home]) and not self.attacked(home - 1, not self.white):
                        yield sq, home - 2, ""

    def play(self, move):
        """
        Return the position after a move, without checking that the move is legal.
        """
        start, target, promotion = move
        new = self.copy()
        squares = new.squares
        piece = squares[start]
        new.halfmoves = 0 if piece in "Pp" or squares[target] else self.halfmoves + 1
        if piece in "Pp" and target == self.ep:
            squares[target - 8 if self.white else target + 8] = None
        squares[start] = None
        squares[target] = piece if not promotion else (promotion.upper() if self.white else promotion)
        if piece in "Kk" and abs(target - start) == 2:
            rook_start, rook_target = (start + 3, start + 1) if target > start else (start - 4, start - 1)
            squares[rook_target], squares[rook_start] = squares[rook_start], None
        for sq, right in ((0, "Q"), (7, "K"), (56, "q"), (63, "k")):
            if sq in (start, target):
                new.castling = new.castling.replace(right, "")
        if piece in "Kk":
            for right in ("KQ" if self.white else "kq"):
                new.castling = new.castling.replace(right, "")
        new.ep = (start + target) // 2 if piece in "Pp" and abs(target - start) == 16 else None
        new.white = not self.white
        return new

    def legal_moves(self):
        return [move for move in self.pseudo_moves() if not self.play(move).in_check(self.white)]

def uci(move):
    return square_name(move[0]) + square_name(move[1]) + move[2]

def perft(position, depth, simple=False):
    """
    Count the legal move sequences of a given length. With simple=True, leave out en passant and
    underpromotion, which the C engine doesn't support.
    """
    if simple:
        position = position.copy()
        position.ep = None
    moves = [move for move in position.legal_moves() if not simple or move[2] in ("", "q")]
    if depth == 1:
        return len(moves)
    return sum(perft(position.play(move), depth - 1, simple) for move in moves)
