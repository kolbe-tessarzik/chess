import math
import pygame as pg # pyright: ignore[reportMissingImports]

BACKGROUND_COLOR = (32, 32, 36)
TEXT_COLOR = (230, 230, 230)
TRACK_COLOR = (90, 90, 98)
FILL_COLOR = (90, 160, 240)

ROW_HEIGHT = 40
LABEL_X = 20
TRACK_LEFT = 230
TRACK_RIGHT = 660
VALUE_X = 685
KNOB_RADIUS = 9

def format_value(value: int) -> str:
    for size, suffix in ((10**12, "T"), (10**9, "B"), (10**6, "M"), (10**3, "K")):
        if value >= size:
            return f"{value / size:.3g}{suffix}"
    return str(value)

class Slider:
    def __init__(self, label: str, min: int, max: int, value: int, log: bool = False):
        # log=True to activate logarithmic scale
        self.label = label
        self.min = min
        self.max = max
        self.value = value
        self.log = log

    def get_fraction(self) -> float:
        # how far is the knob on the track? (0-1)
        if self.log:
            return math.log(self.value / self.min) / math.log(self.max / self.min)
        return (self.value - self.min) / (self.max - self.min)

    def set_fraction(self, fraction: float) -> None:
        # first, saturate
        fraction = min(1.0, max(0.0, fraction))
        if self.log:
            value = self.min * (self.max / self.min) ** fraction
            value = float(f"{value:.1e}") # two significant digits, to keep the numbers readable
        else:
            value = self.min + (self.max - self.min) * fraction
        self.value = min(self.max, max(self.min, round(value)))

class SliderPanel:
    def __init__(self, rect: pg.Rect, sliders: list[Slider]):
        self.rect = rect
        self.sliders = sliders
        self.dragging: Slider | None = None
        self.font = pg.font.Font(None, 26)

    def handle_event(self, event: pg.event.Event) -> bool:
        """
        Return True if the event was for the panel, so the board should ignore it.
        """
        if event.type == pg.MOUSEBUTTONDOWN and self.rect.collidepoint(event.pos):
            row = (event.pos[1] - self.rect.top) // ROW_HEIGHT
            on_track = TRACK_LEFT - KNOB_RADIUS <= event.pos[0] - self.rect.left <= TRACK_RIGHT + KNOB_RADIUS
            if event.button == 1 and on_track and row < len(self.sliders):
                self.dragging = self.sliders[row]
                self.drag_to(event.pos[0])
            return True
        if event.type == pg.MOUSEMOTION and self.dragging:
            self.drag_to(event.pos[0])
            return True
        if event.type == pg.MOUSEBUTTONUP and event.button == 1 and self.dragging:
            self.dragging = None
            return True
        return False

    def drag_to(self, x: int) -> None:
        if self.dragging:
            self.dragging.set_fraction((x - self.rect.left - TRACK_LEFT) / (TRACK_RIGHT - TRACK_LEFT))

    def draw(self, screen: pg.Surface) -> None:
        pg.draw.rect(screen, BACKGROUND_COLOR, self.rect)
        for row, slider in enumerate(self.sliders):
            y = self.rect.top + row * ROW_HEIGHT + ROW_HEIGHT // 2
            left = self.rect.left + TRACK_LEFT
            right = self.rect.left + TRACK_RIGHT
            knob_x = round(left + slider.get_fraction() * (right - left))

            pg.draw.line(screen, TRACK_COLOR, (left, y), (right, y), 4)
            pg.draw.line(screen, FILL_COLOR, (left, y), (knob_x, y), 4)
            pg.draw.circle(screen, TEXT_COLOR, (knob_x, y), KNOB_RADIUS)

            label = self.font.render(slider.label, True, TEXT_COLOR)
            screen.blit(label, label.get_rect(midleft=(self.rect.left + LABEL_X, y)))
            value = self.font.render(format_value(slider.value), True, TEXT_COLOR)
            screen.blit(value, value.get_rect(midleft=(self.rect.left + VALUE_X, y)))
