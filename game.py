import time
import pygame as pg # pyright: ignore[reportMissingImports]
from board import Board, Game, Color, Player
import bot
import engine
from evalbar import EvalBar
from sliders import ROW_HEIGHT, Slider, SliderPanel

EVAL_BAR_WIDTH = 40
BOARD_RECT = pg.Rect(EVAL_BAR_WIDTH, 0, 800, 800)

class HumanPlayer(Player):
    def __init__(self, color: Color):
        super().__init__(color)
        self.move: tuple[tuple[int, int], tuple[int, int]] | None = None

    def owns_piece_at(self, board: Board, square: tuple[int, int]) -> bool:
        mask = engine.pos_to_mask(square)
        return any(
            board.by_piece[i] & mask
            for i in range(12)
            if engine.color_of(i) == self.color
        )

    def click(self, pos: tuple[int, int], board: Board) -> None:
        """
        Handle a click event at the pixel position, measured from the board's top left corner. Only call when it is this player's turn.
        """
        square = (pos[0] // 100, pos[1] // 100)
        if self.selected_square == square:
            print(f"Deselected {square}")
            self.selected_square = None
        elif self.move:
            return
        elif self.owns_piece_at(board, square):
            # Also switches the selection if another piece was already selected
            print(f"Selected {square}")
            self.selected_square = square
        elif self.selected_square is not None:
            print(f"Picked move: {self.selected_square} to {square}")
            self.move = (self.selected_square, square)
            self.selected_square = None

    def get_move(self, board: Board) -> tuple[tuple[int, int], tuple[int, int]] | None:
        if self.move:
            move = self.move
            self.move = None
            return move
        return None

if __name__ == "__main__":

    pg.font.init()

    ponderer = bot.Ponderer(Color.WHITE)

    player1 = HumanPlayer(Color.WHITE)
    player2 = bot.Bot(Color.BLACK)
    game = Game(players=(player1, player2), callbacks={engine.Color.WHITE: ponderer.get_move, engine.Color.BLACK: ponderer.abort})

    ply_slider = Slider("Ply cap", 1, 20, player2.ply_cap)
    budget_slider = Slider("Budget", 1, 20, player2.budget)
    sliders = [ply_slider, budget_slider]
    panel = SliderPanel(pg.Rect(0, BOARD_RECT.bottom, BOARD_RECT.right, ROW_HEIGHT * len(sliders)), sliders)

    eval_bar = EvalBar(pg.Rect(0, 0, EVAL_BAR_WIDTH, BOARD_RECT.height))

    screen = pg.display.set_mode((BOARD_RECT.right, panel.rect.bottom))
    board_screen = screen.subsurface(BOARD_RECT)

    clock = pg.time.Clock()

    running = True
    while running:
        for event in pg.event.get():
            if panel.handle_event(event):
                continue
            match event.type:
                case pg.QUIT:
                    running = False
                case pg.MOUSEBUTTONDOWN:
                    print(game.turn)
                    print(game.players[game.turn])
                    if isinstance(game.players[game.turn], HumanPlayer) and BOARD_RECT.collidepoint(event.pos):
                        game.players[game.turn].click((event.pos[0] - BOARD_RECT.left, event.pos[1] - BOARD_RECT.top), game.board) # pyright: ignore[reportAttributeAccessIssue]
                case _:
                    pass

        for player in game.players.values():
            if isinstance(player, bot.Bot):
                player.ply_cap = ply_slider.value
                player.budget = budget_slider.value

        game.update()
        game.draw(board_screen)
        eval_bar.score = player2.white_score
        eval_bar.draw(screen)
        panel.draw(screen)
        pg.display.flip()
        if game.winner is not None:
            time.sleep(3)
            break

        clock.tick(60)
