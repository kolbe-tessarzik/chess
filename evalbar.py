import math
import pygame as pg # pyright: ignore[reportMissingImports]

WHITE_COLOR = (235, 235, 235)
BLACK_COLOR = (45, 45, 50)
MIDDLE_COLOR = (240, 25, 55)

SCORE_SCALE = 200 # centipawns; same as in position_data.py, where this score means about a 73% expected result
MATE_SCORE = 2**31 - 1 - 1000 # must match bot.c
SLIDE_SPEED = 0.12 # how much of the remaining distance the bar moves each frame

def get_white_share(score: int) -> float:
    # how much of the bar is white? (0-1)
    if abs(score) > MATE_SCORE:
        return 1.0 if score > 0 else 0.0
    return 0.5 + 0.5 * math.tanh(score / SCORE_SCALE / 2) # same as a sigmoid, but can't overflow

def format_score(score: int) -> str:
    if abs(score) > MATE_SCORE:
        return f"M{(2**31 - abs(score)) // 2}"
    return f"{abs(score) / 100:.1f}"

class EvalBar:
    def __init__(self, rect: pg.Rect):
        self.rect = rect
        self.score = 0 # centipawns, positive when white is ahead
        self.share = 0.5 # what's drawn now; slides toward the score's share
        self.font = pg.font.Font(None, 22)

    def draw(self, screen: pg.Surface) -> None:
        self.share += (get_white_share(self.score) - self.share) * SLIDE_SPEED
        white_height = round(self.rect.height * self.share)
        pg.draw.rect(screen, BLACK_COLOR, self.rect)
        pg.draw.rect(screen, WHITE_COLOR, (self.rect.left, self.rect.bottom - white_height, self.rect.width, white_height))
        pg.draw.line(screen, MIDDLE_COLOR, (self.rect.left, self.rect.centery), (self.rect.right - 1, self.rect.centery), 2)

        # the number goes at the end of whoever is ahead
        white_ahead = self.score >= 0
        text = self.font.render(format_score(self.score), True, BLACK_COLOR if white_ahead else WHITE_COLOR)
        if white_ahead:
            text_rect = text.get_rect(midbottom=(self.rect.centerx, self.rect.bottom - 6))
        else:
            text_rect = text.get_rect(midtop=(self.rect.centerx, self.rect.top + 6))
        screen.blit(text, text_rect)
