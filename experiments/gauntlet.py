"""
Estimate the bot's rating by playing engines whose ratings are published.
gauntlet.py <bot.dylib> <output folder> <engines.json> <lanes> <minutes>

A library built from bot_x.c plays on the same clock as its opponents, using all of its thinking time.
The committed version has no clock, so it plays with the sliders at their old maximum: 20 plies, a budget of 10^12, and no per-node limit.
Each side gets 60 s plus 0.5 s per move. rules.py referees with the full rules, so opponents may play en passant.
engines.json: {name: {"path": ..., "rating": ..., "options": {...}}}
"""
import ctypes as C
import json
import math
import multiprocessing as mp
import os
import queue
import random
import subprocess
import sys
import threading
import time
from pathlib import Path
from rules import Position, uci
from variants import HERE

MAX_PLY, BUDGET = 20, 10 ** 12
BASE, INCREMENT = 60.0, 0.5
LAST_START = 300 # seconds before the end when no new games start, so that long games aren't thrown away
U = C.c_uint64
class Board(C.Structure):
    _fields_ = [("by_piece", U * 12), ("white", U), ("black", U), ("castling", C.c_uint8)]
class Move(C.Structure):
    _fields_ = [("i", C.c_uint8), ("initial", U), ("result", U), ("attack_index", C.c_int8)]

def to_c_board(position):
    board = Board()
    for sq, piece in enumerate(position.squares):
        if piece:
            bit = 1 << (sq // 8 * 8 + 7 - sq % 8)
            board.by_piece["PKQBNRpkqbnr".index(piece)] |= bit
            if piece.isupper():
                board.white |= bit
            else:
                board.black |= bit
    board.castling = sum(1 << "QKqk".index(right) for right in position.castling)
    return board

def from_line(line):
    p = [int(x) for x in line.split()]
    position = Position("8/8/8/8/8/8/8/8 w - - 0 1")
    for i in range(12):
        for bit in range(64):
            if p[i] >> bit & 1:
                position.squares[bit // 8 * 8 + 7 - bit % 8] = "PKQBNRpkqbnr"[i]
    position.castling = "".join(right for right in "KQkq" if p[12] >> "QKqk".index(right) & 1)
    position.white = not p[13]
    return position

class Engine:
    def __init__(self, spec, folder):
        env = dict(os.environ, DOTNET_BUNDLE_EXTRACT_BASE_DIR=str(folder / "dotnet"))
        command = ["sandbox-exec", "-f", spec["sandbox"], spec["path"]]
        self.process = subprocess.Popen(command, cwd=str(Path(spec["path"]).parent), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        self.lines = queue.Queue()
        threading.Thread(target=self.read, daemon=True).start()
        self.send("uci")
        self.wait("uciok")
        for name, value in spec.get("options", {}).items():
            self.send(f"setoption name {name} value {value}")
        self.send("ucinewgame")
        self.send("isready")
        self.wait("readyok")
    def read(self):
        for line in self.process.stdout:
            self.lines.put(line.strip())
        self.lines.put(None)
    def send(self, text):
        self.process.stdin.write(text + "\n")
        self.process.stdin.flush()
    def wait(self, prefix, timeout=90):
        end = time.time() + timeout
        while True:
            line = self.lines.get(timeout=max(end - time.time(), 0.01))
            if line is None:
                raise RuntimeError("engine quit")
            if line.startswith(prefix):
                return line
    def close(self):
        self.process.kill()
        self.process.wait()

def play_game(args):
    """Play one game; returns the bot's score (1, 0.5, 0) and details."""
    bot_path, name, spec, line, bot_white, folder = args
    lib = C.CDLL(bot_path)
    timed = hasattr(lib, "search_timed")
    if timed:
        lib.search_timed.argtypes = [C.POINTER(Board), C.POINTER(Move), C.c_int, C.c_int, C.c_double, C.POINTER(Board), C.POINTER(C.c_uint8), C.c_int, C.POINTER(C.c_int), C.POINTER(U)]
    else:
        lib.get_move.argtypes = [C.POINTER(Board), C.POINTER(Move), C.c_int, C.c_int, C.c_int64, C.c_int64]
    boards, turns = [], []
    bot_clock = BASE
    position = from_line(line)
    start_fen, played = position.fen(), []
    seen = {}
    clock = BASE
    bot_times = []
    engine = Engine(spec, folder)
    try:
        for _ in range(400):
            legal = {uci(move): move for move in position.legal_moves()}
            bot_turn = position.white == bot_white
            seen[position.key()] = seen.get(position.key(), 0) + 1
            if not legal:
                result, reason = ((0 if bot_turn else 1), "mate") if position.in_check() else (0.5, "stalemate")
                break
            material = "".join(p for p in position.squares if p).upper().replace("K", "")
            if seen[position.key()] >= 3 or position.halfmoves >= 100 or material in ("", "N", "B"):
                result, reason = 0.5, "repetition" if seen[position.key()] >= 3 else "50-move" if position.halfmoves >= 100 else "material"
                break
            boards.append(to_c_board(position))
            turns.append(int(not position.white))
            begin = time.time()
            if bot_turn and timed: # uses about 1/25 of the remaining time per move
                move = Move()
                limit = min(bot_clock / 25 + INCREMENT * 0.8, bot_clock * 0.5)
                lib.search_timed(boards[-1], move, turns[-1], MAX_PLY, limit * 1000, (Board * len(boards))(*boards), (C.c_uint8 * len(turns))(*turns), len(boards), C.c_int(), U())
            elif bot_turn:
                move = Move()
                lib.get_move(to_c_board(position), move, int(not position.white), MAX_PLY, BUDGET, BUDGET)
            if bot_turn:
                bot_times.append(time.time() - begin)
                bot_clock += INCREMENT - bot_times[-1]
                if timed and bot_clock - INCREMENT < 0:
                    result, reason = 0, "bot ran out of time"
                    break
                sq = lambda bit: "hgfedcba"[(bit.bit_length() - 1) % 8] + str((bit.bit_length() - 1) // 8 + 1)
                text = sq(move.initial) + sq(move.result) if move.initial else "none"
                text = text + "q" if text + "q" in legal else text
                if text not in legal:
                    result, reason = 0, f"bot played {text}"
                    break
            else:
                engine.send(f"position fen {start_fen}" + (" moves " + " ".join(played) if played else ""))
                ms, inc = int(clock * 1000), int(INCREMENT * 1000)
                engine.send(f"go wtime {ms} btime {ms} winc {inc} binc {inc}")
                text = engine.wait("bestmove").split()[1].lower() # MinimalChess writes promotions like f7f8Q
                clock = max(clock - (time.time() - begin), 0.05) + INCREMENT
                if text not in legal:
                    return name, None, f"opponent played {text} in {position.fen()}", len(played), 0, 0
            played.append(text)
            position = position.play(legal[text])
        else:
            result, reason = 0.5, "too long"
        return name, result, reason, len(played), sum(bot_times) / max(len(bot_times), 1), max(bot_times or [0])
    except Exception as error:
        return name, None, f"error: {error!r}", len(played), 0, 0
    finally:
        engine.close()

def estimate(games):
    """The rating that best explains the results, with a 95% range."""
    def expected(rating, opponent):
        return 1 / (1 + 10 ** ((opponent - rating) / 400))
    def fit(shift):
        low, high = 0, 4000
        while high - low > 0.5:
            middle = (low + high) / 2
            if sum(expected(middle, opponent) for opponent, _ in games) < sum(result for _, result in games) + shift:
                low = middle
            else:
                high = middle
        return low
    middle = fit(0)
    variance = sum((result - expected(middle, opponent)) ** 2 for opponent, result in games)
    spread = 1.96 * math.sqrt(max(variance, 0.25))
    return fit(-spread), middle, fit(spread)

if __name__ == "__main__":
    bot_path, folder, engines, lanes, minutes = sys.argv[1], Path(sys.argv[2]).resolve(), json.load(open(sys.argv[3])), int(sys.argv[4]), float(sys.argv[5])
    folder.mkdir(parents=True, exist_ok=True)
    os.dup2(os.open(os.devnull, os.O_WRONLY), 3) # the bot prints from C; workers send that nowhere
    openings = open(HERE / "openings.txt").read().splitlines()
    random.Random(7).shuffle(openings)
    stop_at = time.time() + minutes * 60
    tally = {name: [] for name in engines}
    started = {name: 0 for name in engines}
    log = open(folder / "gauntlet.log", "a", buffering=1)

    def pick():
        # once each, both sides; then whichever is most informative: close to the bot's estimated rating, few games so far
        games = [(engines[name]["rating"], result) for name in engines for result in tally[name]]
        fresh = [name for name in engines if started[name] < 2]
        if fresh:
            return min(fresh, key=lambda name: (started[name], abs(engines[name]["rating"] - 1900)))
        middle = estimate(games)[1] if games else 1900
        return min(engines, key=lambda name: (started[name] + 1) * (1 + (abs(engines[name]["rating"] - middle) / 200) ** 2))

    with mp.get_context("spawn").Pool(lanes, initializer=os.dup2, initargs=(os.open(os.devnull, os.O_WRONLY), 1), maxtasksperchild=1) as pool:
        running = []
        while True:
            for job in [job for job in running if job.ready()]:
                running.remove(job)
                name, result, reason, plies, average, slowest = job.get()
                if result is not None:
                    tally[name].append(result)
                log.write(f"{name} {result} {reason} | {plies} plies, bot {average:.2f}s average, {slowest:.1f}s slowest\n")
            if time.time() > stop_at or (not running and time.time() > stop_at - LAST_START):
                break
            while len(running) < lanes and time.time() < stop_at - LAST_START:
                name = pick()
                number = started[name]
                started[name] += 1
                opening = openings[(sum(started.values()) // 2 * 5 + number // 2) % len(openings)]
                running.append(pool.apply_async(play_game, ((bot_path, name, engines[name], opening, number % 2 == 0, folder),)))
            time.sleep(0.2)
        pool.terminate()
    subprocess.run(["pkill", "-P", str(os.getpid())], check=False)
    for name in sorted(engines, key=lambda name: engines[name]["rating"]):
        results = tally[name]
        print(f"{name:20} rated {engines[name]['rating']}: +{results.count(1)} ={results.count(0.5)} -{results.count(0)}")
    games = [(engines[name]["rating"], result) for name in engines for result in tally[name]]
    if games:
        low, middle, high = estimate(games)
        print(f"{len(games)} games: about {middle:.0f} (95% range {low:.0f} to {high:.0f})")
