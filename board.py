from __future__ import annotations
from pathlib import Path
import engine
from engine import Board, Color

import pygame as pg # pyright: ignore[reportMissingImports]
from typing import Any, Callable, Self

ASSET_PATH = Path("assets") / "image"

# (light square, dark square)
SQUARE_COLORS = ((240, 25, 55), (0, 0, 0))

GLOW_RADIUS = 10

# Colors are RGB; strength is the opacity of the brightest part, from 0 to 1
SELECTED_COLOR = (255, 225, 130)
SELECTED_STRENGTH = 1.0
LAST_MOVE_COLOR = (120, 215, 255)
LAST_MOVE_SQUARE_STRENGTH = 0.3
LAST_MOVE_PIECE_STRENGTH = 0.5

# How far the glow on the square the last piece moved from reaches in from the square's edges
EDGE_GLOW_WIDTH = 35

def make_glow(piece: pg.Surface, color: tuple[int, int, int], strength: float) -> pg.Surface:
    """
    Return a soft halo in the shape of the piece, GLOW_RADIUS pixels larger on every side.
    """
    size = (piece.get_width() + 2*GLOW_RADIUS, piece.get_height() + 2*GLOW_RADIUS)
    silhouette = pg.mask.from_surface(piece)
    glow = pg.Surface(size, pg.SRCALPHA)
    # Paint from the outside in, so each smaller, brighter layer replaces the one before it
    for radius in range(GLOW_RADIUS, 0, -1):
        layer = pg.mask.Mask(size)
        for angle in range(0, 360, 10):
            offset = pg.Vector2(radius, 0).rotate(angle)
            layer.draw(silhouette, (GLOW_RADIUS + round(offset.x), GLOW_RADIUS + round(offset.y)))
        alpha = round(255 * strength * (1 - (radius - 1) / GLOW_RADIUS) ** 1.5)
        layer.to_surface(glow, setcolor=(*color, alpha), unsetcolor=None)
    return glow

def make_edge_glow(color: tuple[int, int, int], strength: float) -> pg.Surface:
    """
    Return a square-sized glow, brightest along the edges and fading to a clear middle.
    """
    glow = pg.Surface((100, 100), pg.SRCALPHA)
    fades = [max(0, 1 - min(i, 99 - i) / EDGE_GLOW_WIDTH) ** 2 for i in range(100)]
    for y in range(100):
        for x in range(100):
            # Combine both directions like overlapping lights, which rounds off the corners
            fade = 1 - (1 - fades[x]) * (1 - fades[y])
            glow.set_at((x, y), (*color, round(255 * strength * fade)))
    return glow

class Player:
    def __init__(self, color: Color):
        self.color = color
        # square whose piece glows while this player is choosing a move
        self.selected_square: tuple[int, int] | None = None

    def get_move(self, board: Board) -> tuple[tuple[int, int], tuple[int, int]] | None:
        raise NotImplementedError("This method should be implemented by subclasses")

    def __repr__(self):
        return f"Player({"black" if self.color.value else "white"})"

class Game:
    def __init__(self, players: tuple[Player, Player], callbacks: dict[engine.Color, Callable[[Board], Any]] = {}):
        self.board = engine.INITIAL_SETUP.copy()
        self.turn = int(Color.WHITE.value)
        self.players = {
            Color.WHITE.value: players[0],
            Color.BLACK.value: players[1],
        }
        self.callbacks = {key.value: value for key, value in callbacks.items()}
        self.board_surf = pg.Surface((800, 800))
        self.redraw = True
        self.winner = None
        # (from, to) squares of the most recent move, highlighted when drawing
        self.last_move: tuple[tuple[int, int], tuple[int, int]] | None = None
        self.drawn_selection: tuple[int, int] | None = None
        self.surf_for_piece: dict[int, str | pg.Surface] = {
            0 : "white_pawn.png",
            1 : "white_king.png",
            2 : "white_queen.png",
            3 : "white_bishop.png",
            4 : "white_knight.png",
            5 : "white_rook.png",
            6 : "black_pawn.png",
            7 : "black_king.png",
            8 : "black_queen.png",
            9 : "black_bishop.png",
            10: "black_knight.png",
            11: "black_rook.png",
        }

    def update(self):
        player = self.players[self.turn]
        move = player.get_move(self.board)
        if move:
            old_pos, new_pos = move

            old_pos_mask = engine.pos_to_mask(old_pos)
            new_pos_mask = engine.pos_to_mask(new_pos)
            attack_index = -1
            i = None
            # have to get correct piece index
            for piece_index in range(12):
                if (engine.color_of(piece_index) == self.turn) and self.board.by_piece[piece_index] & old_pos_mask:
                    print(f"{piece_index=}")
                    i = piece_index
                    continue
                if (engine.color_of(piece_index) != self.turn) and (self.board.by_piece[piece_index] & new_pos_mask):
                    attack_index = piece_index
            if i is None:
                # bad move; no piece
                print("bad move, no piece")
                return

            c_move = engine.Move(initial=old_pos_mask, result=new_pos_mask, i=i, attack_index=attack_index)
            if engine.check_move(self.board, c_move):
                engine.make_move(self.board, c_move)
                self.last_move = (old_pos, new_pos)
                self.turn = int(not self.turn)
                if self.callbacks.get(self.turn) is not None:
                    self.callbacks[self.turn](self.board)
                self.redraw = True

    def draw_squares(self, screen: pg.Surface):
        w = screen.get_width()
        h = screen.get_height()
        for y in range(8):
            for x in range(8):
                color = SQUARE_COLORS[(x + y) % 2]
                pg.draw.rect(screen, color, (x * w/8, y * h/8, w/8, h/8))

    def draw(self, screen: pg.Surface):
        selection = self.players[self.turn].selected_square
        if selection != self.drawn_selection:
            self.drawn_selection = selection
            self.redraw = True
        if self.redraw:
            self.draw_squares(self.board_surf)
            moved_from, moved_to = self.last_move or (None, None)
            if moved_from is not None:
                edge_glow = make_edge_glow(LAST_MOVE_COLOR, LAST_MOVE_SQUARE_STRENGTH)
                self.board_surf.blit(edge_glow, (moved_from[0]*100, moved_from[1]*100))
            for i in range(12):
                if type(self.surf_for_piece[i]) == str:
                    self.surf_for_piece[i] = pg.image.load(ASSET_PATH / self.surf_for_piece[i])
                remaining = self.board.by_piece[i]
                while remaining:
                    lsb = remaining & -remaining
                    bit_index = (lsb - 1).bit_length()
                    pos = (7 - (bit_index % 8), 7 - (bit_index // 8))

                    glow = None
                    if pos == self.drawn_selection:
                        glow = make_glow(self.surf_for_piece[i], SELECTED_COLOR, SELECTED_STRENGTH) # pyright: ignore[reportArgumentType]
                    elif pos == moved_to:
                        glow = make_glow(self.surf_for_piece[i], LAST_MOVE_COLOR, LAST_MOVE_PIECE_STRENGTH) # pyright: ignore[reportArgumentType]
                    if glow is not None:
                        self.board_surf.blit(glow, glow.get_rect(center=(pos[0]*100+50, pos[1]*100+50)))
                    self.board_surf.blit(self.surf_for_piece[i], (pos[0]*100+50-self.surf_for_piece[i].get_width()//2, pos[1]*100+50-self.surf_for_piece[i].get_height()//2)) # pyright: ignore[reportAttributeAccessIssue]
                    remaining &= remaining - 1
            self.redraw = False
        screen.blit(self.board_surf, (0, 0))
