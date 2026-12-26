import time
import pygame as pg # pyright: ignore[reportMissingImports]
from board import Board, Game, Color, Player
import bot
import engine
from sliders import ROW_HEIGHT, Slider, SliderPanel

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
        Handle a click event at the pixel position. Only call when it is this player's turn.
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

    player1 = HumanPlayer(Color.WHITE)
    player2 = bot.Bot(Color.BLACK)
    game = Game(players=(player1, player2))


    ply_slider = Slider("Max ply", 1, 20, player2.max_ply)
    budget_slider = Slider("Budget", 10**4, 10**12, player2.budget, log=True)
    node_budget_slider = Slider("Max budget per node", 10**3, 10**12, player2.max_budget_per_node, log=True)
    sliders = [ply_slider, budget_slider, node_budget_slider]
    panel = SliderPanel(pg.Rect(0, 800, 800, ROW_HEIGHT * len(sliders)), sliders)

    screen = pg.display.set_mode((800, panel.rect.bottom))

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
                    if isinstance(game.players[game.turn], HumanPlayer):
                        game.players[game.turn].click(event.pos, game.board) # pyright: ignore[reportAttributeAccessIssue]
                case _:
                    pass

        for player in game.players.values():
            if isinstance(player, bot.Bot):
                player.max_ply = ply_slider.value
                player.budget = budget_slider.value
                player.max_budget_per_node = node_budget_slider.value

        game.update()
        game.draw(screen)
        panel.draw(screen)
        pg.display.flip()
        if game.winner is not None:
            time.sleep(3)
            break

        clock.tick(60)
