"""The ideas being tested, and the compiler flags that switch each one on."""
import math
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
VARIANTS = {
    "leaf":     ("LEAF", "don't list every move at the last ply, just before finishing captures"),
    "tt-pack":  ("TTPACK", "16-byte table entries instead of 64"),
    "tt-small": ("NUM_TT_BITS=20", "2^20 table entries instead of 2^23"),
    "tt-keep":  ("TTREPL", "keep deeper table entries during a search (P6)"),
    "null":     ("NULLMOVE", "null-move pruning: skip lines where even passing is good enough"),
    "lmr":      ("LMR", "late move reductions (P5)"),
    "pvs":      ("PVS", "search later moves with a narrow window first"),
    "history":  ("HIST", "order quiet moves by how often they caused cutoffs"),
    "futility": ("FUTILITY", "skip hopeless or already-won lines near the last ply"),
    "check-ext": ("CHKEXT", "checks don't use up depth"),
    "soft-3":   ("SOFT_KEEP=3 SOFT_PLIES=2", "soft cap as sketched in bot.c: keep 3 moves on the last ply"),
    "soft-8":   ("SOFT_KEEP=8 SOFT_PLIES=4", "gentler soft cap: keep 8 moves on the last three plies"),
    "promo-q":  ("PROMQ", "include promotions when finishing captures"),
    "repeat":   ("REP", "score repeated positions as draws (part of Q9)"),
    "passed":   ("PASSED", "bonus for passed pawns"),
    "king-safe": ("KSAFE", "pawn shield and open files near the king"),
    "mobility": ("MOBILITY", "bonus for squares each piece can reach"),
    "cheap-eval": ("CHEAPEVAL", "drop the slow central-control and king-square terms"),
}

def build(folder, name, flags):
    path = Path(folder) / f"{name}.dylib"
    subprocess.run(["clang", "-w", "-dynamiclib", "-O3", "-arch", "arm64", *(f"-D{flag}" for flag in flags.split()), "-o", str(path), str(HERE / "bot_x.c")], check=True)
    return str(path)

def elo(score):
    score = min(max(score, 0.001), 0.999)
    return -400 * math.log10(1 / score - 1)

def summary(wins, draws, losses):
    """Return the score, how many standard errors it is from even, and Elo as (low, middle, high) with a 95% range."""
    n = wins + draws + losses
    if not n:
        return 0.5, 0.0, (0, 0, 0)
    score = (wins + draws / 2) / n
    error = max(math.sqrt((wins * (1 - score) ** 2 + draws * (0.5 - score) ** 2 + losses * score ** 2) / n), 0.15) / math.sqrt(n)
    return score, (score - 0.5) / error, (elo(score - 1.96 * error), elo(score), elo(score + 1.96 * error))
