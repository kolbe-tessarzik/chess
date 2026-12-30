# Chess to-do list

Each list is in rough priority order, based on the code as of December 26, 2026.

**Size:** S = a few lines in one place, M = a function or two, L = several files or a redesign.

**Evidence:** "Measured" and "Confirmed" mean it was tested on a copy of this code. Anything else is a judgment call.

## Where to start

1. Commit the current work, so there is a clean version to return to.
2. Q1 and Q2: tests, and a build script that reports failures. They protect everything after them.
3. Q3 and Q4: game endings and castling, the most visible bugs.
4. P1 to P3: about 5.6x faster together, for little code.
5. Q5 to Q7: use that speed to play better.

## Tested improvements

From matches against the current bot on December 28, 2026, with equal time per move. In priority order. The code for each is in `experiments/bot_x.c`, behind the switch named in parentheses, and the full results are in `experiments/results.txt`.

Together, T2 to T11 scored 90% over 398 games, about +386 Elo (344 to 438). Gains against an older version of the same bot are usually larger than gains against other opponents.

Against engines with published ratings, on a clock of 60 s + 0.5 s per move, the current bot rated about 1700 and the version with T2 to T11 about 2330 (CCRL scale, about 90 either way).

- [ ] **T1. Add the time limit first (M).** This is Q10. Every match used it on both sides, so the results below assume it. Its own gain was not measured. See `search_timed`.

Clear gains on their own (108 to 114 games each):

- [ ] **T2. Don't list every move at the last ply (S, `LEAF`).** Measured: +63 Elo (18 to 110), and 1.5x faster to the same depth with the same moves.
  - `minimax` lists all moves, then `quiesce` lists them again. Go straight to `quiesce`. The cost is missing a stalemate exactly at the last ply.
- [ ] **T3. Score repeated positions as draws (M, `REP`).** Measured: +82 Elo (36 to 130). Part of Q9.
  - All 12 of the bot's draws against rated engines were by repetition.
- [x] **T4. Reward passed pawns (S, `PASSED`).** Measured: +75 Elo (30 to 123). Fills in the "to be implemented later" spot in `pawn_structure_score`.
- [ ] **T5. Late move reductions (M, `LMR`).** Measured: +65 Elo (22 to 109), searching about 1.8 plies deeper. This is P5, using depth instead of budget.
- [ ] **T6. Reward mobility (S, `MOBILITY`).** Measured: +49 Elo (5 to 94). Counts the squares each piece can reach.

Proven in the second round, where taking either one out of T2 to T11 made the bot clearly weaker:

- [ ] **T9. Futility pruning (M, `FUTILITY`).** Measured: removing it cost 87 Elo (30 to 149). Near the last ply, skip lines that are hopeless or already won.
- [x] **T10. History ordering (S, `HIST`).** Measured: removing it cost 83 Elo (26 to 146). Try quiet moves that caused cutoffs before.

From the second round, on top of T2 to T11:

- [ ] **T12. Faster attack checks and move generation (M, `FASTATT` and `FASTGEN`).** Measured: 1.25x faster together, with identical moves and scores.
  - In `square_attacked`, trace each kind of line once instead of again for the queen. In `generate_moves`, only test king safety, because the piece's moves are already known.
- [ ] **T13. Narrow window and lazy scoring (S, `ASPIRE` and `LAZYQ`).** Measured: +40 Elo (13 to 67) together over 400 games. Not proven separately.
  - Start each deeper search expecting a score near the last one, and search again if it isn't. When finishing captures, skip positional scoring if material alone decides. The first needs T1.

Probably help, but not proven on their own. They were part of the combination, and removing each one looked slightly worse in the second round:

- [ ] **T7. King safety (S, `KSAFE`).** Measured: +45 Elo (-1 to 93); removing it cost 36 (-16 to 90). Pawns in front of the king, and open files near it.
- [ ] **T8. Null-move pruning (M, `NULLMOVE`).** Measured: +39 Elo (-10 to 89); removing it cost 31 (-21 to 85). If passing the turn is still good enough, skip the line.
- [ ] **T11. Check extensions (S, `CHKEXT`).** Measured: +28 Elo (-17 to 74); removing it cost 19 (-33 to 73). Checks don't use up depth, at most three per line.

## Performance

- [x] **P1. Try "killer" moves first (S).** Measured: 2.8x faster on top of P2 and P3.
  - Quiet moves are searched in the order they are generated. Remember the last two quiet moves that caused a cutoff at each ply, and try those before other quiet moves.
  - Change: `minimax` in `bot.c`, where `alpha >= beta`. Size the array for the largest `max_ply`.
- [x] **P2. Only test king safety when it can matter (S).** Measured: 1.8x faster.
  - The bot runs the full `check_move` on every move it generates, which recomputes the piece's moves and copies the board.
  - A non-king move can only expose the king if the king is already in check, or the piece starts on a line with the king. Skip the test otherwise. King moves are already checked by `check_king_move_threats`.
  - Watch out: en passant (Q8) removes two pieces from a row, so always test it.
- [x] **P3. Order captures by victim first (S).** Measured: 1.1x faster.
  - `simple_score` uses victim minus attacker, so a queen taking a rook (-400) ranks below a pawn taking a pawn (0). Use `victim * 16 - attacker`.
  - Promotions without a capture are treated as quiet moves. Put them with the captures.
- [x] **P4. Faster sliding-piece attacks (M).** Measured: 1.4x faster. Slider code took about half of the profile samples (with inlining turned off, so treat that as approximate).
  - Replace `linear_ns` and `rook_component_ew` with lookup tables ("magic bitboards").
  - Replacing only the `mask_rows_left` and `mask_rows_right` loops gave no measurable gain.
- [ ] **P5. Spend less on unlikely moves (M).** Every move currently gets an equal share of the budget.
  - Give late quiet moves a smaller share, and search again with the full share if one looks good ("late move reductions").
  - Do this after P1, because it relies on good ordering. It changes which moves the bot picks, so test it with Q5.
- [ ] **P6. Smarter transposition table (M).** New entries always replace old ones, so small searches can overwrite valuable results.
  - Keep the entry with the larger budget unless it is from an older search.
  - A table four times larger was slower in short tests, partly from memory setup. Test again with long searches.
- [ ] **P7. Search on several cores (L).** Threads can share one transposition table ("Lazy SMP").
  - Leave this until the single-threaded search is settled. Shared data, including the table and P1's killer moves, must be made thread-safe.
- [ ] **P8. Small savings (M).** Update the Zobrist hash with each move instead of recomputing it (`zob_hash` was about 2% of samples), and undo moves instead of copying the 120-byte board. Measure before keeping either.

## Quality

### Foundations

- [ ] **Q1. Add rules tests (M).** There are none in the project.
  - Use "perft": count all legal move sequences to a given depth and compare with published totals. The starting position should give 20, 400, 8,902, and 197,281. `check_move` already matches all four.
  - Add positions with castling, en passant, and promotion. The start position does not reach them this early.
- [x] **Q2. Make `compile.sh` stop on errors (S).** Confirmed: with broken code it still prints "Done" and reports success, so the game silently runs the old library. Add `set -e` at the top.

### Bugs and rules

- [ ] **Q3. End the game on checkmate and stalemate (M).** Confirmed: `game.winner` is never set. If the bot is mated, it returns an empty move and the game keeps asking it for another.
  - Add an engine function that reports whether a side has any legal move and whether it is in check.
- [x] **Q4. Fix castling (S to M).** Two confirmed problems:
  - The bot never castles, because its move generator does not include it.
  - Legal queenside castling is refused when only the b-file square is attacked. That square must be empty, but it may be attacked. `check_move` uses one mask for both tests; it needs two.

### Playing strength

- [ ] **Q5. Add a bot-versus-bot match script (M).** Play old against new from many starting positions, with colors swapped. Without it, there is no good way to tell whether Q6, Q7, or P5 helped.
- [x] **Q6. Finish captures before scoring (M).** The search can stop in the middle of an exchange and count a piece as won just before it is recaptured.
  - At the end of a line, keep searching captures until the position is quiet ("quiescence search"). Let the side to move decline to capture, and search all moves when in check.
- [x] **Q7. Improve the evaluation (M).** It counts material, central control, and a little about the enemy king.
  - Confirmed: moving a knight from b1 to a3 leaves the starting score unchanged, so the bot has little sense of development.
  - Start with piece-square tables (a bonus for each piece on each square). Then add king safety, passed pawns, and doubled pawns.
  - Central control is only counted for the bot's own side. Subtract the opponent's too.
- [ ] **Q8. Add en passant (M).** Confirmed missing for both players.
  - The board must store the en passant square. Update `struct Board`, the Python `Board` class and its `copy()`, and the Zobrist hash together, or the C and Python layouts will not match.
- [ ] **Q9. Recognize draws (M).** Add threefold repetition, the fifty-move rule, and insufficient material. Otherwise the bot can repeat moves while winning.
  - The bot needs the game's position history. The transposition table does not know about it, so check for repetition before using a stored score.
- [ ] **Q10. Use a time limit instead of a fixed budget (M).** Confirmed at the default settings: about 4 to 5 seconds in an opening and a middlegame, but 0.1 seconds in a rook ending, where it reached the 10-ply limit.
  - Quick win: raise `max_ply`, so endgame speed turns into deeper searches.
  - Then search repeatedly with a growing budget until time runs out ("iterative deepening"). In tests this was not faster by itself; the benefit is predictable move times.
- [ ] **Q11. Add an opening book and some variety (S to M).** Only two positions are programmed, and the bot always plays the same way. Add more openings, and choose randomly between equally good ones.

### Interface

- [x] **Q12. Run the bot on a background thread (M).** The window freezes while the bot thinks, and clicks made during that time are handled afterward.
  - `ctypes` lets other Python threads run during the C call, so a normal thread is enough.
  - Give the bot copies of the board and slider values, run one search at a time, and ignore board clicks while it thinks.
- [ ] **Q13. Improve play for the human (M).** In rough order: show legal moves, highlight check, show the result, restart, undo, choose a side, flip the board.
- [ ] **Q14. Let the player choose a promotion piece (M).** Pawns always become queens. `struct Move` needs a promotion field, and the Python `Move` class must match.

### Upkeep

- [ ] **Q15. Tidy the project (S).**
  - Remove `botwip.c`, `unmake_move`, and the commented-out functions if they are no longer needed.
  - Remove or switch off the debug prints in `game.py`, `board.py`, `bot.py`, and `check_move`.
  - Add a README with setup steps, and a `requirements.txt` for `pygame`.
  - Load libraries and images relative to the source files, so the game can start from any folder.
  - Consider removing the `.dylib` files from Git. They are built files, and `compile.sh` only targets Apple silicon.

## Questions you might have

**How were the speeds measured?** Full bot searches on six positions (one opening, two middlegames, three endings) with a budget of 300 million, taking the best of three runs. P2, P3, and P1 were added in that order, and total time fell from 1.54 to 0.28 seconds. The gain varied from 2x to 7.7x by position.

**Will P1 to P3 change how the bot plays?** They are meant to find the same moves sooner, and they did in all six positions. Small differences are possible elsewhere, because search order affects what the transposition table holds.

**Does faster mean stronger?** Only if the time is spent on deeper search. Raise the budget and `max_ply` after a speedup. Q6 and Q7 fix mistakes that depth alone may not.

**Why not start with magic bitboards?** P1 to P3 are smaller changes with measured gains. P1 also skips whole branches, while P4 only makes each step cheaper.

**Are compiler flags an easy win?** Not here. `-mcpu=native` was only about 2% faster, which is close to noise, and `-O3` is already on.

**Should I rewrite `minimax` as negamax?** It is optional and would not be faster by itself. It would first need an evaluation where one side's score is exactly the negative of the other's (see Q7). Also, `-INT_MIN` overflows in C, so use a smaller limit.

**What about a neural network evaluation?** Not yet. It needs training data, a fast search, and a way to measure strength. Q5 to Q7 come first.

**How do I know a change is safe?** For speed changes, compare the chosen moves before and after on fixed positions. For rules changes, run the Q1 tests. For strength changes, play a match with Q5.
