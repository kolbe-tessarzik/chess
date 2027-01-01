"""
Reads the self-play files made by experiments/selfplay.py and turns them into training batches.
The record format is described in experiments/selfplay.c.

Material is subtracted from the targets, so the network only learns the rest. To score a position, for the side to move:
    centipawns = material + SCORE_SCALE * network output
"""
from functools import cache
from pathlib import Path
import torch

DATA_FOLDER = Path(__file__).resolve().parent / "selfplay_data"
RECORD_SIZE = 36
VALIDATION_EVERY = 20  # one game in this many is only used for validation
SCORE_SCALE = 200      # a score this high, in centipawns, means about a 73% expected result
RESULT_WEIGHT = 0.3    # how much of the target is the game's result instead of the search score
PIECE_VALUES = torch.tensor([100., 0, 900, 320, 330, 500])  # must match score_for_piece in bot.c

def _read_int16(records, start):
    return records[:, start:start + 2].contiguous().view(torch.int16).squeeze(1)

@cache
def load_records(folder=DATA_FOLDER):
    """Return (training records, validation records), each a uint8 tensor of shape (positions, 36)."""
    parts = []
    for path in sorted(Path(folder).glob("*.bin")):
        count = path.stat().st_size // RECORD_SIZE  # ignores a half-written record at the end
        if count:
            parts.append(torch.from_file(str(path), size=count * RECORD_SIZE, dtype=torch.uint8).view(-1, RECORD_SIZE))
    if not parts:
        raise FileNotFoundError(f"no self-play data in {folder}; run experiments/selfplay.py first")
    records = torch.cat(parts)
    # split by whole games, because positions from the same game are too similar
    game = records[:, 24:28].contiguous().view(torch.int32).squeeze(1)
    validation = game % VALIDATION_EVERY == VALIDATION_EVERY - 1
    return records[~validation], records[validation]

def decode(records):
    """
    Turn records into ((to_move, not_to_move), targets), with shapes ((N, 768), (N, 768)) and (N, 1).

    Each input describes the board from one player's side. Feature number:
        (0 if the piece is that player's, else 6) * 64 + piece type * 64 + square
    Piece types are in the order of enum PieceType. Squares are bit numbers in struct Board,
    with the ranks flipped for black (square ^ 56), so both players see themselves at the bottom.
    """
    n = len(records)
    occupied = ((records[:, :8, None] >> torch.arange(8, dtype=torch.uint8)) & 1).reshape(n, 64).bool()
    packed = records[:, 8:24]
    pieces = torch.stack((packed & 15, packed >> 4), dim=2).reshape(n, 32).long()

    # the pieces are listed in the same order as the occupied squares
    row, square = occupied.nonzero(as_tuple=True)
    piece = pieces[row, (occupied.cumsum(1) - 1)[row, square]]
    color, kind = piece // 6, piece % 6

    to_move = records[:, 33].long()
    inputs = []
    for player in (to_move, 1 - to_move):
        player = player[row]
        feature = ((color != player) * 6 + kind) * 64 + (square ^ (player * 56))
        vectors = torch.zeros(n, 768)
        vectors[row, feature] = 1
        inputs.append(vectors)

    score = _read_int16(records, 28).double()
    result = (records[:, 32].view(torch.int8).double() + 1) / 2  # loss 0, draw 0.5, win 1
    signs = torch.where(color == to_move[row], 1., -1.)
    material = torch.zeros(n).index_add(0, row, signs * PIECE_VALUES[kind])

    # Blend the score and result into a chance of winning, turn that back into a score, then subtract material.
    # Working out the chance of losing separately, in float64, stays accurate when the winner is clear.
    win = (1 - RESULT_WEIGHT) * torch.sigmoid(score / SCORE_SCALE) + RESULT_WEIGHT * result
    lose = (1 - RESULT_WEIGHT) * torch.sigmoid(-score / SCORE_SCALE) + RESULT_WEIGHT * (1 - result)
    targets = torch.sigmoid(win.log() - lose.log() - material / SCORE_SCALE)
    return tuple(inputs), targets.float().unsqueeze(1)

def get_position_vectors(batch_size, validation=False, folder=DATA_FOLDER):
    """Return a random batch as ((to_move, not_to_move), targets). The files are read on the first call."""
    records = load_records(folder)[validation]
    if not len(records):
        raise ValueError("no validation games yet; generate more self-play data")
    return decode(records[torch.randint(len(records), (batch_size,))])
