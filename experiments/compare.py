"""
Play two compiled bots against each other and estimate the Elo difference.
compare.py <old dylib> <new dylib> <cores> [--games N] [--budget N] [--ply-cap N] [--seed N]

Each core plays one game at a time, in its own process, and each search uses a single thread.
Every opening is played twice, with colors swapped. A positive Elo means the new bot is stronger.

Both libraries need get_move(board, move, color, ply cap, budget), from commit 97cacf5 or later.
The abort flag added in commit 9e5a93a is passed too, and older libraries ignore it.
Both bots get the same budget, not the same time, so check the average time per move as well as the Elo.
The bots don't know about en passant or underpromotion, so games are played without them.
"""
import argparse
import ctypes
import math
import multiprocessing
import os
import queue
import random
import shutil
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

from rules import Position
from variants import elo

HERE = Path(__file__).resolve().parent
OPENINGS = HERE / "openings.txt"
PIECES = "PKQBNRpkqbnr" # in the same order as enum Piece in engine.h
MAX_PLIES = 400
MIN_PAIRS = 20 # the range isn't reliable with fewer pairs of games than this
OLD, NEW = 0, 1

# These match engine.py, which isn't imported because it loads engine.dylib from the current folder.
class Board(ctypes.Structure):
    _fields_ = [("by_piece", ctypes.c_uint64 * 12), ("white_pieces", ctypes.c_uint64), ("black_pieces", ctypes.c_uint64), ("castling_rights", ctypes.c_uint8)]

class Move(ctypes.Structure):
    _fields_ = [("i", ctypes.c_uint8), ("initial", ctypes.c_uint64), ("result", ctypes.c_uint64), ("attack_index", ctypes.c_int8)]

# The engine counts squares from h1 and rules.py from a1, so "square ^ 7" converts either way.

def to_board(position):
    masks = [0] * 12
    for square, piece in enumerate(position.squares):
        if piece:
            masks[PIECES.index(piece)] |= 1 << (square ^ 7)
    rights = sum(1 << bit for bit, right in enumerate("QKqk") if right in position.castling)
    return Board(tuple(masks), sum(masks[:6]), sum(masks[6:]), rights)

def read_opening(line):
    *masks, rights, turn = map(int, line.split())
    position = Position()
    position.squares = [next((piece for piece, mask in zip(PIECES, masks) if mask >> (square ^ 7) & 1), None) for square in range(64)]
    position.castling = "".join(right for bit, right in enumerate("QKqk") if rights >> bit & 1)
    position.white = not turn
    return position

def play_move(position, move):
    position = position.play(move)
    position.ep = None # the bots don't support en passant
    return position

def legal_moves(position):
    return [move for move in position.legal_moves() if move[2] in ("", "q")]

def make_openings(count, seed):
    """
    Return different start positions. When the file runs out, use it again with random moves added.
    """
    rng = random.Random(seed)
    book = [read_opening(line) for line in OPENINGS.read_text().splitlines()]
    rng.shuffle(book)
    openings, seen = [], set()
    while len(openings) < count:
        position = book[len(openings) % len(book)]
        for _ in range(2 * (len(openings) // len(book))):
            moves = legal_moves(position)
            if not moves:
                break
            position = play_move(position, rng.choice(moves))
        if position.key() not in seen and legal_moves(position):
            seen.add(position.key())
            openings.append(position)
    return openings

def draw_reason(position, times_seen):
    if times_seen >= 3:
        return "repetition"
    if position.halfmoves >= 100:
        return "50-move"
    others = [piece for piece in position.squares if piece and piece not in "Kk"]
    if not others or (len(others) == 1 and others[0] in "BNbn"):
        return "material"
    return None

def play_game(paths, position, white, ply_cap, budget):
    """
    Return the winner (OLD, NEW or None), the reason, and the seconds and moves used by each bot.
    """
    bots = []
    for path in paths:
        get_move = ctypes.CDLL(path).get_move
        get_move.argtypes = [ctypes.POINTER(Board), ctypes.POINTER(Move), ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_uint8)]
        get_move.restype = None
        bots.append(get_move)
    seconds, moves_made = [0.0, 0.0], [0, 0]
    seen = Counter()
    for _ in range(MAX_PLIES):
        mover = white if position.white else 1 - white
        legal = legal_moves(position)
        if not legal:
            if position.in_check():
                return 1 - mover, "checkmate", seconds, moves_made
            return None, "stalemate", seconds, moves_made
        seen[position.key()] += 1
        reason = draw_reason(position, seen[position.key()])
        if reason:
            return None, reason, seconds, moves_made

        board, choice = to_board(position), Move()
        started = time.perf_counter()
        bots[mover](ctypes.byref(board), ctypes.byref(choice), 0 if position.white else 1, ply_cap, budget, ctypes.byref(ctypes.c_uint8(0)))
        seconds[mover] += time.perf_counter() - started
        moves_made[mover] += 1

        start, target = ((mask.bit_length() - 1) ^ 7 if mask else None for mask in (choice.initial, choice.result))
        move = next((move for move in legal if move[:2] == (start, target)), None)
        if move is None:
            # the bot gives an empty or illegal move, so it can't continue
            return 1 - mover, f"no legal move from {'new' if mover == NEW else 'old'}", seconds, moves_made
        position = play_move(position, move)
    return None, "too long", seconds, moves_made

def game_process(connection, *game):
    # the bots print after every move
    null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    try:
        connection.send(play_game(*game))
    except KeyboardInterrupt:
        pass

def estimate(pairs):
    """
    Return the new bot's score and Elo as (low, middle, high), with a 95% range.
    The two games of an opening are related, so the error comes from the spread between pairs.
    """
    n = len(pairs)
    score = sum(pairs) / n
    variance = sum((pair - score) ** 2 for pair in pairs) / max(n - 1, 1)
    error = max(math.sqrt(variance), 0.1) / math.sqrt(n) # the minimum avoids false certainty when results are all alike
    return score, tuple(elo(score + z * error) for z in (-1.96, 0, 1.96))

def positive(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value

def parse_args():
    parser = argparse.ArgumentParser(description="Play two compiled bots against each other and estimate the Elo difference.")
    parser.add_argument("old", type=Path, help="path to the old bot's dylib")
    parser.add_argument("new", type=Path, help="path to the new bot's dylib")
    parser.add_argument("cores", type=positive, help="games to play at once, one per core")
    parser.add_argument("--games", type=positive, default=176, help="total games, rounded up to an even number (default %(default)s)")
    parser.add_argument("--budget", type=positive, default=10, help="search budget for both bots (default %(default)s; the game uses 13)")
    parser.add_argument("--ply-cap", type=positive, default=20, help="deepest search for both bots, up to 20 (default %(default)s)")
    parser.add_argument("--seed", type=int, default=1, help="changes the order of the openings and any random moves (default %(default)s)")
    args = parser.parse_args()
    for path in (args.old, args.new):
        if not path.is_file():
            parser.error(f"no such file: {path}")
    if args.cores > os.cpu_count():
        parser.error(f"this computer has {os.cpu_count()} cores")
    if args.ply_cap > 20:
        parser.error("--ply-cap can be at most 20 (MAX_PLY_CAP in bot.c)")
    if args.budget > 100:
        parser.error("--budget can be at most 100")
    return args

def main():
    args = parse_args()
    openings = make_openings((args.games + 1) // 2, args.seed)
    total = 2 * len(openings)
    waiting = queue.Queue()
    for number in range(len(openings)):
        for white in (NEW, OLD):
            waiting.put((number, white))
    finished = queue.Queue()
    stopping = threading.Event()

    def lane(paths):
        while not stopping.is_set():
            try:
                number, white = waiting.get_nowait()
            except queue.Empty:
                return
            receiver, sender = multiprocessing.Pipe(duplex=False)
            # a new process for each game, so nothing the bots remember carries over
            process = multiprocessing.Process(target=game_process, args=(sender, paths, openings[number], white, args.ply_cap, args.budget), daemon=True)
            process.start()
            sender.close()
            try:
                result = receiver.recv()
            except EOFError:
                result = None # it crashed
            process.join()
            finished.put((number, white, result, process.exitcode))

    scores, wdl, reasons = {}, [0, 0, 0], Counter()
    seconds, moves_made = [0.0, 0.0], [0, 0]
    pairs = []
    started = time.time()

    def report():
        if not pairs:
            return f"{sum(wdl)}/{total} games"
        score, (low, middle, high) = estimate(pairs)
        return f"{sum(wdl)}/{total} games  new +{wdl[0]} ={wdl[1]} -{wdl[2]}  {score:.1%}  Elo {round(middle):+d} ({round(low):+d} to {round(high):+d})"

    print(f"{total} games, {args.cores} at a time, budget {args.budget}, ply cap {args.ply_cap}\nold: {args.old}\nnew: {args.new}", flush=True)
    # play copies, so recompiling during the match changes nothing, and the same file can play itself
    with tempfile.TemporaryDirectory() as folder:
        paths = [str(Path(folder) / name) for name in ("old.dylib", "new.dylib")]
        shutil.copy(args.old, paths[OLD])
        shutil.copy(args.new, paths[NEW])
        threads = [threading.Thread(target=lane, args=(paths,), daemon=True) for _ in range(args.cores)]
        for thread in threads:
            thread.start()
        try:
            while sum(wdl) < total:
                number, white, result, exit_code = finished.get()
                if result is None:
                    raise SystemExit(f"A game crashed (exit code {exit_code}): opening {number}, {openings[number].fen()}, {'new' if white == NEW else 'old'} bot as White. Were both libraries built with the current get_move?")
                winner, reason, game_seconds, game_moves = result
                wdl[1 if winner is None else 0 if winner == NEW else 2] += 1
                reasons[reason] += 1
                for bot in (OLD, NEW):
                    seconds[bot] += game_seconds[bot]
                    moves_made[bot] += game_moves[bot]
                score = 0.5 if winner is None else float(winner == NEW)
                if number in scores:
                    pairs.append((scores.pop(number) + score) / 2)
                else:
                    scores[number] = score
                left = (time.time() - started) / sum(wdl) * (total - sum(wdl))
                print(f"{report()}  about {left / 60:.1f} min left", flush=True)
        except KeyboardInterrupt:
            print("\nStopped early", flush=True)
        finally:
            stopping.set()
            for process in multiprocessing.active_children():
                process.terminate()

    print(f"\nResult: {report()}")
    if scores:
        print(f"The score and Elo leave out {len(scores)} games whose color-swapped partner didn't finish.")
    print("Endings: " + ", ".join(f"{reason} {count}" for reason, count in reasons.most_common()))
    if all(moves_made):
        print("Average time per move: " + ", ".join(f"{name} {1000 * seconds[bot] / moves_made[bot]:.0f} ms" for name, bot in (("old", OLD), ("new", NEW))))
    if len(pairs) < MIN_PAIRS:
        print(f"Too few games to judge; play at least {2 * MIN_PAIRS}.")
    else:
        low, _, high = estimate(pairs)[1]
        print("The new bot is stronger." if low > 0 else "The new bot is weaker." if high < 0 else "Too close to call; more games would narrow the range.")

if __name__ == "__main__":
    main()
