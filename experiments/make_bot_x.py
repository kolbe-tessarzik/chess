"""
Turn copies of bot.c and engine.c into bot_x.c and engine_x.c, where each idea is behind an #ifdef.
make_bot_x.py ../bot.c bot_x.c ../engine.c engine_x.c
"""
import sys
s = open(sys.argv[1]).read()

def r(a, b, count=1):
    global s
    assert s.count(a) == count, (s.count(a), a)
    s = s.replace(a, b)

r('#include "engine.c"\n#include <limits.h>\n', '''// Copy of bot.c for experiments: each idea is behind an #ifdef, and nothing changes with no flags set.
// run_matches.py compiles this once per idea.
#include "engine_x.c"
#include <limits.h>
#include <setjmp.h>
#include <string.h>
#include <time.h>
''')
r('#define NUM_TT_BITS 23', '#ifndef NUM_TT_BITS\n#define NUM_TT_BITS 23\n#endif')
r('''    uint8_t plys_left;
    enum Bound bound;
};
''', '''    uint8_t plys_left;
    enum Bound bound;
    uint8_t generation;
};

// ---- experiment support ----
// time limit: search_timed jumps out of the search when it runs out
static jmp_buf out_of_time;
static uint64_t deadline_ns = 0;
static uint64_t nodes = 0;
static inline void count_node(void)
{
    if (!(++nodes & 1023) && deadline_ns && clock_gettime_nsec_np(CLOCK_UPTIME_RAW) > deadline_ns)
    {
        longjmp(out_of_time, 1);
    }
}

// positions already on the board in this game, then the line being searched (REP)
static uint64_t seen[1024];
static int num_seen = 0;
static int extensions = 0;          // CHKEXT: extra plies used on the current line
static int after_null = 0;          // NULLMOVE: the last move was a pass
static uint8_t generation = 0;      // TTREPL: which search an entry came from
static int64_t history[12][64];     // HIST: how often a quiet move caused a cutoff

#ifdef TTPACK
// 16 bytes instead of 64
struct PackedEntry
{
    uint64_t zob_hash;
    int32_t score;
    uint32_t data; // from 6, to 6, piece 4, attacked piece + 1 4, exists 1, bound 2, plys_left 5, generation 4
};
#endif
// ----------------------------
''')
r('struct TTEntry tt[TT_LEN] = {0};', '''#ifdef TTPACK
struct PackedEntry tt[TT_LEN] = {0};

static struct TTEntry unpack(struct PackedEntry* packed)
{
    uint32_t d = packed->data;
    struct TTEntry entry = {0};
    entry.zob_hash = packed->zob_hash;
    entry.best.score = packed->score;
    entry.best.exists = (d >> 20) & 1;
    if (entry.best.exists)
    {
        entry.best.move = (struct Move){(d >> 12) & 15, 1ULL << (d & 63), 1ULL << ((d >> 6) & 63), (int8_t)((d >> 16) & 15) - 1};
    }
    entry.bound = (d >> 21) & 3;
    entry.plys_left = (d >> 23) & 31;
    entry.generation = d >> 28;
    return entry;
}

static void pack(struct PackedEntry* packed, struct TTEntry* entry)
{
    uint32_t d = 0;
    if (entry->best.exists)
    {
        struct Move* m = &entry->best.move;
        d = __builtin_ctzll(m->initial) | __builtin_ctzll(m->result) << 6 | m->i << 12 | (uint32_t)(m->attack_index + 1) << 16 | 1u << 20;
    }
    packed->zob_hash = entry->zob_hash;
    packed->score = entry->best.score;
    packed->data = d | (uint32_t)entry->bound << 21 | (uint32_t)(entry->plys_left & 31) << 23 | (uint32_t)entry->generation << 28;
}
#else
struct TTEntry tt[TT_LEN] = {0};
#endif''')

# ---- wrapper ----
r('''    uint64_t board_hash = zob_hash(board, color, parent_color);
    struct TTEntry *tt_entry = &tt[get_tt_index(board_hash)];
''', '''    count_node();
    uint64_t board_hash = zob_hash(board, color, parent_color);
#ifdef REP
    if (ply > 0)
    {
        for (int i = num_seen - 1; i >= 0; i--)
        {
            if (seen[i] == board_hash)
            {
                // this position already happened, so the game is heading for a draw
                *ret_move = (struct ScoredMove){{0, 0, 0, -1}, 0, 0};
                return;
            }
        }
    }
#endif
#ifdef TTPACK
    struct TTEntry unpacked = unpack(&tt[get_tt_index(board_hash)]);
    struct TTEntry *tt_entry = &unpacked;
#else
    struct TTEntry *tt_entry = &tt[get_tt_index(board_hash)];
#endif
''')
r('''    struct ScoredMove ply_killers[KILLERS_PER_PLY+1];
    uint8_t num_killers = 0;
''', '''    struct ScoredMove ply_killers[KILLERS_PER_PLY+1];
    uint8_t num_killers = 0;
#ifdef LEAF
    if (ply < ply_cap) // the moves aren't needed when we're about to finish captures
#endif
''')
r('''    minimax(board, ret_move, parent_color, color, score, alpha, beta, ply, stats, ply_killers, num_killers);
    tt_entry->zob_hash = board_hash;
''', '''#ifdef REP
    seen[num_seen++] = board_hash;
#endif
    minimax(board, ret_move, parent_color, color, score, alpha, beta, ply, stats, ply_killers, num_killers);
#ifdef REP
    num_seen--;
#endif
#ifdef TTREPL
    if (tt_entry->bound != NONE && tt_entry->zob_hash != board_hash && tt_entry->generation == generation && tt_entry->plys_left > ply_cap - ply)
    {
        return; // keep the deeper result
    }
    tt_entry->generation = generation;
#endif
    tt_entry->zob_hash = board_hash;
''')
r('''    else
    {
        tt_entry->bound = EXACT;
    }
}
''', '''    else
    {
        tt_entry->bound = EXACT;
    }
#ifdef TTPACK
    pack(&tt[get_tt_index(board_hash)], tt_entry);
#endif
}
''')

# ---- quiesce ----
r('''    uint8_t is_parent = color == parent_color;
    struct Coord king_pos''', '''    count_node();
    uint8_t is_parent = color == parent_color;
    struct Coord king_pos''')
r('''    uint64_t targets = in_check ? ~my_pieces : enemy_pieces;
''', '''    uint64_t targets = in_check ? ~my_pieces : enemy_pieces;
#ifdef PROMQ
    // also look at pawns about to promote
    uint64_t about_to_promote = board->by_piece[color*6+PAWN] & (color ? 0xFFULL << 8 : 0xFFULL << 48);
    targets |= (color ? about_to_promote >> 8 : about_to_promote << 8) & ~(my_pieces | enemy_pieces);
#endif
''')
r('''        if (!in_check)
        {
            int victim =''', '''#ifdef PROMQ
        if (!in_check && move.attack_index < 0 && move.i % 6 != PAWN)
        {
            continue; // a quiet move that happens to land on a promotion square
        }
        if (!in_check && move.attack_index >= 0)
#else
        if (!in_check)
#endif
        {
            int victim =''')

# ---- minimax ----
r('''void minimax(struct Board *board, struct ScoredMove* ret_move, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta, int ply, struct SearchStats *stats, struct ScoredMove *ply_killers, uint8_t num_killers)
{
''', '''// search one move deeper and return its score, with the usual mate decay
static int search_child(struct Board *board, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta, int ply, struct SearchStats *stats)
{
    struct ScoredMove ret;
    minimax_wrapper(board, &ret, parent_color, color, score, alpha, beta, ply, stats);
    return ret.score > MATE_SCORE ? ret.score - 1 : ret.score < -MATE_SCORE ? ret.score + 1 : ret.score;
}

void minimax(struct Board *board, struct ScoredMove* ret_move, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta, int ply, struct SearchStats *stats, struct ScoredMove *ply_killers, uint8_t num_killers)
{
    uint8_t is_parent = color == parent_color;
    int remaining = ply_cap - ply;
    int passed = after_null;
    after_null = 0;
''')
r('''    struct ScoredMove best_so_far = {{0, 0, 0, -1}, INT_MIN, 0};

    uint64_t my_pieces_inverted''', '''    struct ScoredMove best_so_far = {{0, 0, 0, -1}, INT_MIN, 0};

#ifdef LEAF
    // quiesce finds checkmate by itself; only stalemate exactly at the last ply is missed
    if (ply >= ply_cap)
    {
        record_leaf(stats, ply);
        best_so_far.score = quiesce(board, parent_color, color, score, alpha, beta);
        *ret_move = best_so_far;
        return;
    }
#endif

    // the bound this side is trying to beat, and whether it's far from a mate score
    int target = is_parent ? beta : alpha;
    uint8_t normal_target = target < MATE_SCORE && target > -MATE_SCORE;
    int skip_quiets = 0;
    int static_score = 0;
#ifdef FUTILITY
    if (!in_check && ply > 0 && remaining >= 1 && remaining <= 3)
    {
        static_score = score(board, parent_color);
        int margin = 120 * remaining;
        if (normal_target && (is_parent ? static_score - margin >= beta : static_score + margin <= alpha))
        {
            // so far ahead that a few plies won't change it
            best_so_far.score = static_score;
            *ret_move = best_so_far;
            return;
        }
        int floor = is_parent ? alpha : beta;
        if (remaining == 1 && floor < MATE_SCORE && floor > -MATE_SCORE)
        {
            // so far behind that a quiet move won't catch up
            skip_quiets = is_parent ? static_score + 150 <= alpha : static_score - 150 >= beta;
        }
    }
#endif
#ifdef NULLMOVE
    uint64_t my_big_pieces = board->by_piece[color*6+QUEEN] | board->by_piece[color*6+ROOK] | board->by_piece[color*6+BISHOP] | board->by_piece[color*6+KNIGHT];
    if (!in_check && !passed && ply > 0 && remaining >= 3 && normal_target && my_big_pieces)
    {
        // if passing the turn is still good enough, a real move will be too
        after_null = 1;
        struct ScoredMove ret;
        minimax_wrapper(board, &ret, parent_color, !color, score, is_parent ? beta - 1 : alpha, is_parent ? beta : alpha + 1, ply + 3, stats);
        after_null = 0;
        if (is_parent ? ret.score >= beta : ret.score <= alpha)
        {
            best_so_far.score = target;
            *ret_move = best_so_far;
            return;
        }
    }
#endif

    uint64_t my_pieces_inverted''')
a = s.index('    if (ply > soft_cap)\n'); b = s.index('    for (uint8_t i = 0; i < captures_found; i++)\n    {\n        struct Move move = captures[i];\n        captures_scored')
s = s[:a] + '''#ifdef SOFT_KEEP
    // past the soft cap, keep only the most promising moves (killers always stay)
    if (ply > ply_cap - SOFT_PLIES && !in_check && captures_found + quiet_moves_found + num_killers > SOFT_KEEP)
    {
        int values[220];
        int count = captures_found + quiet_moves_found;
        for (int i = 0; i < count; i++)
        {
            struct Move* move = i < captures_found ? &captures[i] : &quiet_moves[i - captures_found];
            struct Board after = make_temp_move(board, move);
            values[i] = score(&after, parent_color) * (is_parent ? 1 : -1);
            struct Coord landing = INDEX_TO_POS(__builtin_ctzll(move->result));
            if (square_attacked(&after, &landing, !color))
            {
                // the piece could be taken, at least by a pawn or in a trade
                values[i] -= square_attacked(&after, &landing, color) ? score_for_piece[move->i % 6] / 2 : score_for_piece[move->i % 6];
            }
        }
        int keep = SOFT_KEEP - num_killers;
        uint8_t kept[220] = {0};
        for (int k = 0; k < keep; k++)
        {
            int best = -1;
            for (int i = 0; i < count; i++)
            {
                if (!kept[i] && (best < 0 || values[i] > values[best]))
                {
                    best = i;
                }
            }
            kept[best] = 1;
        }
        int new_captures = 0;
        int new_quiets = 0;
        for (int i = 0; i < count; i++)
        {
            if (kept[i])
            {
                if (i < captures_found)
                {
                    captures[new_captures++] = captures[i];
                }
                else
                {
                    quiet_moves[new_quiets++] = quiet_moves[i - captures_found];
                }
            }
        }
        captures_found = new_captures;
        quiet_moves_found = new_quiets;
    }
#endif

''' + s[b:]
r('''            move = quiet_moves[i - captures_found];
        }
        struct Board test_board = make_temp_move(board, &move);
        struct ScoredMove ret;
        minimax_wrapper(&test_board, &ret, parent_color, !color, score, alpha, beta, ply + 1, stats);
        int move_score = ret.score;
        if (move_score > MATE_SCORE)
        {
            move_score -= 1;
        }
        else if (move_score < -MATE_SCORE)
        {
            move_score += 1;
        }
''', '''            if (skip_quiets)
            {
                break;
            }
            int q = i - captures_found;
#ifdef HIST
            int best = q;
            for (int j = q + 1; j < quiet_moves_found; j++)
            {
                if (history[quiet_moves[j].i][__builtin_ctzll(quiet_moves[j].result)] > history[quiet_moves[best].i][__builtin_ctzll(quiet_moves[best].result)])
                {
                    best = j;
                }
            }
            struct Move swap = quiet_moves[q];
            quiet_moves[q] = quiet_moves[best];
            quiet_moves[best] = swap;
#endif
            move = quiet_moves[q];
        }
        struct Board test_board = make_temp_move(board, &move);
        int next_ply = ply + 1;
        int extended = 0;
#ifdef CHKEXT
        if (ply > 0 && extensions < 3)
        {
            struct Coord enemy_king = INDEX_TO_POS(__builtin_ctzll(test_board.by_piece[(!color)*6+KING]));
            if (square_attacked(&test_board, &enemy_king, color))
            {
                next_ply = ply; // checks don't use up depth
                extended = 1;
                extensions++;
            }
        }
#endif
        int reduction = 0;
        int scout = 0;
        int order = i + num_killers; // 0 is the first move tried
#ifdef PVS
        scout = order > 0;
#endif
#ifdef LMR
        if (i >= captures_found && order >= 4 && remaining >= 3 && !in_check && !extended)
        {
            reduction = 1 + (order >= 12 && remaining >= 5);
            scout = 1;
        }
#endif
        int floor = is_parent ? alpha : beta;
        if (floor >= MATE_SCORE || floor <= -MATE_SCORE)
        {
            scout = 0;
            reduction = 0;
        }
        int move_score;
        int full = 1;
        if (scout)
        {
            // only ask "is this better than the best so far?", which is quicker to answer
            move_score = search_child(&test_board, parent_color, !color, score, is_parent ? alpha : beta - 1, is_parent ? alpha + 1 : beta, next_ply + reduction, stats);
            full = is_parent ? move_score > alpha : move_score < beta;
        }
        if (full)
        {
            move_score = search_child(&test_board, parent_color, !color, score, alpha, beta, next_ply, stats);
        }
        extensions -= extended;
''')
r('''                if (!is_equal_any(&best_so_far.move, killers[ply], KILLERS_PER_PLY))''', '''#ifdef HIST
                if (move.attack_index < 0)
                {
                    history[move.i][__builtin_ctzll(move.result)] += remaining * remaining;
                }
#endif
                if (!is_equal_any(&best_so_far.move, killers[ply], KILLERS_PER_PLY))''')
r('''    }

    *ret_move = best_so_far;
}

// uint64_t attack_masks''', '''    }

    if (!best_so_far.exists)
    {
        // every move was skipped (FUTILITY)
        best_so_far.score = is_parent ? static_score + 150 : static_score - 150;
    }
    *ret_move = best_so_far;
}

// uint64_t attack_masks''')

# ---- evaluation ----
r('''        // passed pawn logic to be implemented later
''', '''#ifdef PASSED
        // no enemy pawn ahead on this file or the ones beside it
        uint64_t ahead = color ? MASK_ROWS_BOTTOM_X(pos.y) : MASK_ROWS_TOP_X(pos.y);
        if (!(enemy_pawns & (side_files | ROOK_NS_PURE(pos.x)) & ahead))
        {
            static const int bonus[8] = {0, 5, 10, 20, 40, 70, 120, 0};
            ret += bonus[color ? pos.y : 7 - pos.y];
        }
#endif
''')
r('int pawn_structure_score(struct Board* board, enum Color color)\n', '''// squares in the rows above / below row y (y increases downward)
#define MASK_ROWS_TOP_X(y) ((y) == 0 ? 0ULL : UINT64_MAX << ((8 - (y)) * 8))
#define MASK_ROWS_BOTTOM_X(y) ((y) == 7 ? 0ULL : UINT64_MAX >> (((y) + 1) * 8))

int pawn_structure_score(struct Board* board, enum Color color)
''')
r('''    // bishop pair good b/c they get all square
''', '''#ifdef KSAFE
    if (board->by_piece[(!color)*6+QUEEN])
    {
        // pawns right in front of the king, and open files next to it
        uint64_t king = board->by_piece[color*6+KING];
        uint64_t near = king | ((king << 1) & ~0x0101010101010101ULL) | ((king >> 1) & ~0x8080808080808080ULL);
        uint64_t shield = color ? (near >> 8 | near >> 16) : (near << 8 | near << 16);
        ret += 8 * __builtin_popcountll(shield & board->by_piece[color*6+PAWN]);
        struct Coord king_pos = INDEX_TO_POS(__builtin_ctzll(king));
        for (int x = king_pos.x - 1; x <= king_pos.x + 1; x++)
        {
            if (x >= 0 && x < 8 && !(board->by_piece[color*6+PAWN] & ROOK_NS_PURE(x)))
            {
                ret -= 15;
            }
        }
    }
#endif
#ifdef MOBILITY
    for (int type = QUEEN; type <= ROOK; type++)
    {
        static const int weight[6] = {0, 0, 1, 4, 4, 2};
        uint64_t remaining = board->by_piece[color*6+type];
        while (remaining)
        {
            struct Coord pos;
            pop_lsb_pos(&remaining, &pos);
            uint64_t moves = 0;
            if (type == KNIGHT)
            {
                moves = get_all_knight_moves(&pos) & ~(color ? board->black_pieces : board->white_pieces);
            }
            if (type == ROOK || type == QUEEN)
            {
                moves |= get_all_rook_moves_obstacles(board, &pos, color);
            }
            if (type == BISHOP || type == QUEEN)
            {
                moves |= get_all_bishop_moves_obstacles(board, &pos, color);
            }
            ret += weight[type] * __builtin_popcountll(moves);
        }
    }
#endif

    // bishop pair good b/c they get all square
''')
r('''    for (int8_t x = 3; x <= 4; x++)
''', '''#ifndef CHEAPEVAL
    for (int8_t x = 3; x <= 4; x++)
''')
r('''    ret += !!(board->by_piece[(!color)*6+KING] & 0b''', '''#endif
    ret += !!(board->by_piece[(!color)*6+KING] & 0b''')

s += '''
// ---- experiment support ----
void new_game(void)
{
    memset(tt, 0, sizeof(tt));
    memset(killers, 0, sizeof(killers));
    memset(history, 0, sizeof(history));
}

// the positions so far in this game, oldest first; turns[i] is whose move it was
static void set_seen(struct Board* boards, uint8_t* turns, int count, enum Color color)
{
    num_seen = 0;
    for (int i = count > 100 ? count - 100 : 0; i < count; i++)
    {
        seen[num_seen++] = zob_hash(&boards[i], turns[i], color);
    }
}

// Search 1 ply deep, then 2, and so on until the time runs out. Uses the last search that finished.
// Returns the depth it reached.
int search_timed(struct Board* board, struct Move* ret, enum Color color, int max_depth, double ms, struct Board* boards, uint8_t* turns, int count, int* ret_score, uint64_t* ret_nodes)
{
    static int ready = 0;
    if (!ready)
    {
        init_zobrist();
        ready = 1;
    }
    set_seen(boards, turns, count, color);
    int base_seen = num_seen;
    generation = (generation + 1) & 15;
    nodes = 0;
    for (int p = 0; p < 12; p++)
    {
        for (int sq = 0; sq < 64; sq++)
        {
            history[p][sq] /= 8;
        }
    }
    uint64_t start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
    volatile int depth = 0;
    *ret = (struct Move){0, 0, 0, -1};
    *ret_score = 0;
    for (int d = 1; d <= max_depth; d++)
    {
        // always finish the first ply, so there is a move to play
        deadline_ns = d == 1 || ms <= 0 ? 0 : start + (uint64_t)(ms * 1e6);
        if (setjmp(out_of_time))
        {
            break;
        }
        ply_cap = d;
        extensions = 0;
        after_null = 0;
        num_seen = base_seen;
        struct ScoredMove found;
        struct SearchStats stats = {0, 0, 0};
        minimax_wrapper(board, &found, color, color, score_board_material, INT_MIN, INT_MAX, 0, &stats);
        *ret = found.move;
        *ret_score = found.score;
        depth = d;
        if (!found.exists || found.score > MATE_SCORE || found.score < -MATE_SCORE)
        {
            break;
        }
    }
    deadline_ns = 0;
    *ret_nodes = nodes;
    return depth;
}
'''

# ==== second round of ideas ====

# ---- speed ----
r("""void generate_moves(struct Board *board, enum Color color,""", """static int see(struct Board* board, struct Move* move);

void generate_moves(struct Board *board, enum Color color,""")
r("""                int8_t attack_index = -1;
                for (""", """                int8_t attack_index = -1;
#ifdef FASTGEN
                if (result & (color ? board->white_pieces : board->black_pieces)) // quiet moves have no victim to look for
#endif
                for (""")
r("""                if (is_equal_any(&move, skip, num_skip) || (type != KING && !check_move_known(board, &move, &work)))
                {
                    continue;
                }
""", """#ifdef FASTGEN
                // the piece can reach this square, so only the king's safety is left to check, and usually not even that
                if (is_equal_any(&move, skip, num_skip))
                {
                    continue;
                }
                if (type != KING && (in_check || (move.initial & (work.blocking_rook | work.blocking_bishop))))
                {
                    struct Board after = make_temp_move(board, &move);
                    if (square_attacked(&after, &king_pos, !color))
                    {
                        continue;
                    }
                }
#else
                if (is_equal_any(&move, skip, num_skip) || (type != KING && !check_move_known(board, &move, &work)))
                {
                    continue;
                }
#endif
""")
r("""    count_node();
    uint64_t board_hash = zob_hash(board, color, parent_color);
""", """    count_node();
#ifdef NOLEAFTT
    if (ply >= ply_cap)
    {
        // looking up the last ply may cost more than it saves
        record_leaf(stats, ply);
        *ret_move = (struct ScoredMove){{0, 0, 0, -1}, quiesce(board, parent_color, color, score, alpha, beta), 0};
        return;
    }
#endif
    uint64_t board_hash = zob_hash(board, color, parent_color);
""")
r("""void minimax(struct Board *board, struct ScoredMove* ret_move, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta, int ply, struct SearchStats *stats, struct ScoredMove *ply_killers, uint8_t num_killers);
""", """void minimax(struct Board *board, struct ScoredMove* ret_move, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta, int ply, struct SearchStats *stats, struct ScoredMove *ply_killers, uint8_t num_killers);
int quiesce(struct Board* board, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta);
""")
r("""        no_action_score = score(board, parent_color);
""", """#ifdef LAZYQ
        // if material alone is far outside the window, skip the slow positional scoring
        int material = 0;
        for (int i = 0; i < 12; i++)
        {
            int total = __builtin_popcountll(board->by_piece[i]) * score_for_piece[i % 6];
            material += (i / 6) == parent_color ? total : -total;
        }
        if (is_parent ? material - 400 >= beta : material + 400 <= alpha)
        {
            return material;
        }
#endif
        no_action_score = score(board, parent_color);
#ifdef TEMPO
        no_action_score += is_parent ? 10 : -10; // having the move is worth a little
#endif
""")

# ---- search ----
r("""    struct ScoredMove ply_killers[KILLERS_PER_PLY+1];
    uint8_t num_killers = 0;
""", """#ifdef IIR
    if (!pass_in_move.exists && ply > 0 && ply_cap - ply >= 4)
    {
        ply++; // no stored move to try first, so this is probably not an important line
    }
#endif
    struct ScoredMove ply_killers[KILLERS_PER_PLY+1];
    uint8_t num_killers = 0;
""")
r("""            struct Coord target_pos = INDEX_TO_POS(__builtin_ctzll(move.result));
            if (score_for_piece[move.i % 6] > victim + 50 && square_attacked(board, &target_pos, !color))
""", """            struct Coord target_pos = INDEX_TO_POS(__builtin_ctzll(move.result));
#ifdef SEE
            if ((score_for_piece[move.i % 6] > victim || move.i % 6 == KING) && see(board, &move) < 0)
#else
            if (score_for_piece[move.i % 6] > victim + 50 && square_attacked(board, &target_pos, !color))
#endif
""")
r("""        captures_scored[i] = (struct ScoredMove){.move = move, .score = simple_score(&move), .exists = 1};
""", """        captures_scored[i] = (struct ScoredMove){.move = move, .score = simple_score(&move), .exists = 1};
#ifdef SEE
        if (score_for_piece[move.i % 6] > score_for_piece[move.attack_index % 6] && see(board, &move) < 0)
        {
            captures_scored[i].score -= 100000; // loses material, so try the other captures first
        }
#endif
""")
r("""#define QUIET_MARGIN 200
""", """// every piece of either color that attacks a square, given which squares are occupied
static uint64_t attackers_to(struct Board* board, struct Coord* pos, uint64_t occupied)
{
    uint64_t* p = board->by_piece;
    uint64_t square = MASK_POS(pos);
    uint64_t rooks = p[WHITE_ROOK] | p[BLACK_ROOK] | p[WHITE_QUEEN] | p[BLACK_QUEEN];
    uint64_t bishops = p[WHITE_BISHOP] | p[BLACK_BISHOP] | p[WHITE_QUEEN] | p[BLACK_QUEEN];
    uint64_t ret = get_all_knight_moves(pos) & (p[WHITE_KNIGHT] | p[BLACK_KNIGHT]);
    // a white pawn attacks this square if a black pawn standing here would attack it
    ret |= get_all_pawn_attacks(pos, BLACK) & p[WHITE_PAWN];
    ret |= get_all_pawn_attacks(pos, WHITE) & p[BLACK_PAWN];
    ret |= (line_attacks(occupied, square, ROOK_NS_PURE(pos->x) & ~square) | line_attacks(occupied, square, ROOK_EW_PURE(pos->y) & ~square)) & rooks;
    ret |= (line_attacks(occupied, square, bishop_nesw_pure(pos) & ~square) | line_attacks(occupied, square, bishop_nwse_pure(pos) & ~square)) & bishops;
    for (int color = 0; color < 2; color++)
    {
        struct Coord king = INDEX_TO_POS(__builtin_ctzll(p[color*6+KING]));
        if (KING_PURE(king, *pos))
        {
            ret |= p[color*6+KING];
        }
    }
    return ret & occupied & ~square;
}

// static exchange evaluation: what a capture wins or loses if both sides keep recapturing with their cheapest piece
static int see(struct Board* board, struct Move* move)
{
    static const int value[6] = {100, 20000, 900, 320, 330, 500};
    static const int cheapest[6] = {PAWN, BISHOP, KNIGHT, ROOK, QUEEN, KING};
    struct Coord pos = INDEX_TO_POS(__builtin_ctzll(move->result));
    uint64_t occupied = board->white_pieces | board->black_pieces;
    uint64_t from = move->initial;
    int side = move->i / 6;
    int type = move->i % 6;
    int gain[33];
    int d = 0;
    gain[0] = move->attack_index < 0 ? 0 : value[move->attack_index % 6];
    while (from && d < 32)
    {
        d++;
        gain[d] = value[type] - gain[d-1];
        if (gain[d] < 0 && -gain[d-1] < 0)
        {
            break;
        }
        occupied &= ~from;
        side = !side;
        uint64_t attackers = attackers_to(board, &pos, occupied);
        from = 0;
        for (int i = 0; i < 6 && !from; i++)
        {
            type = cheapest[i];
            from = attackers & board->by_piece[side*6+type];
            from &= -from;
        }
    }
    while (--d)
    {
        gain[d-1] = -(-gain[d-1] > gain[d] ? -gain[d-1] : gain[d]);
    }
    return gain[0];
}

#define QUIET_MARGIN 200
""")
r("""            int q = i - captures_found;
""", """            int q = i - captures_found;
#ifdef LMP
            if (remaining <= 3 && ply > 0 && !in_check && best_so_far.exists && normal_target && q >= 4 + 3 * remaining * remaining)
            {
                break; // close to the end, the last quiet moves are rarely worth trying
            }
#endif
""")
r("""            reduction = 1 + (order >= 12 && remaining >= 5);
""", """            reduction = 1 + (order >= 12 && remaining >= 5);
#ifdef LMRMORE
            reduction = 1 + (order >= 8) + (order >= 16) + (remaining >= 7);
            if (reduction > remaining - 2)
            {
                reduction = remaining - 2;
            }
#endif
""")
r("""        minimax_wrapper(board, &found, color, color, score_board_material, INT_MIN, INT_MAX, 0, &stats);
        *ret = found.move;
""", """#ifdef ASPIRE
        // guess that the score will be close to the last one, and search again if it isn't
        int guess = *ret_score;
        int narrow = d >= 4 && guess < 10000 && guess > -10000;
        if (narrow)
        {
            minimax_wrapper(board, &found, color, color, score_board_material, guess - 40, guess + 40, 0, &stats);
        }
        if (!narrow || found.score <= guess - 40 || found.score >= guess + 40)
#endif
        minimax_wrapper(board, &found, color, color, score_board_material, INT_MIN, INT_MAX, 0, &stats);
        *ret = found.move;
""")

r("""is_parent ? beta : alpha + 1, ply + 3, stats);""", """is_parent ? beta : alpha + 1, ply + 3
#ifdef NULLMORE
                        + (remaining >= 6) // trust the pass more when there is depth to spare
#endif
                        , stats);""")
r("""        int reduction = 0;
        int scout = 0;
""", """#ifdef ONEREPLY
        if (num_moves == 1 && ply > 0 && extensions < 3 && !extended)
        {
            next_ply = ply; // a forced reply doesn't use up depth
            extended = 1;
            extensions++;
        }
#endif
        int reduction = 0;
        int scout = 0;
""")

# ---- evaluation ----
r("""            ret += bonus[color ? pos.y : 7 - pos.y];
""", """            int rank = color ? pos.y : 7 - pos.y;
            ret += bonus[rank];
#ifdef PASSED2
            struct Coord front = {pos.x, pos.y + (color ? 1 : -1)};
            if ((color ? board->white_pieces : board->black_pieces) & MASK_POS(&front))
            {
                ret -= bonus[rank] / 3; // an enemy piece is in the way
            }
            if (get_all_pawn_attacks(&pos, !color) & my_pawns)
            {
                ret += bonus[rank] / 4; // guarded by another pawn
            }
            if (!board->by_piece[(!color)*6+QUEEN] && rank >= 3)
            {
                // in endgames, kings should be near the pawn
                struct Coord mine = INDEX_TO_POS(__builtin_ctzll(board->by_piece[color*6+KING]));
                struct Coord theirs = INDEX_TO_POS(__builtin_ctzll(board->by_piece[(!color)*6+KING]));
                int my_distance = MAX(abs(mine.x - front.x), abs(mine.y - front.y));
                int their_distance = MAX(abs(theirs.x - front.x), abs(theirs.y - front.y));
                ret += (their_distance * 2 - my_distance) * (rank - 1);
            }
#endif
""")
r("""// squares in the rows above / below row y""", """#ifndef MAX
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#endif
// squares in the rows above / below row y""")
r("""    ret += apply_pos_reward(board, color*6+KNIGHT, knights_by_ring, 3);
    ret += apply_pos_reward(board, color*6+BISHOP, bishops_active, 2);
    ret += apply_pos_reward(board, color*6+PAWN, pawns_in_center[color], 2);
""", """#ifdef PST
    ret += piece_square_score(board, color);
#else
    ret += apply_pos_reward(board, color*6+KNIGHT, knights_by_ring, 3);
    ret += apply_pos_reward(board, color*6+BISHOP, bishops_active, 2);
    ret += apply_pos_reward(board, color*6+PAWN, pawns_in_center[color], 2);
#endif
""")
r("""    if (board->by_piece[(!color)*6+QUEEN])
    {
        ret += apply_pos_reward(board, color*6+KING, king_sheltered[color], 1);
    }
    else
    {
        ret += apply_pos_reward(board, color*6+KING, king_active, 2);
    }
""", """#ifndef PST
    if (board->by_piece[(!color)*6+QUEEN])
    {
        ret += apply_pos_reward(board, color*6+KING, king_sheltered[color], 1);
    }
    else
    {
        ret += apply_pos_reward(board, color*6+KING, king_active, 2);
    }
#endif
#ifdef THREATS
    // enemy pieces attacked by my pawns
    uint64_t pawns = board->by_piece[color*6+PAWN];
    uint64_t pawn_attacks = color ? ((pawns >> 7) & ~0x0101010101010101ULL) | ((pawns >> 9) & ~0x8080808080808080ULL)
                                  : ((pawns << 9) & ~0x0101010101010101ULL) | ((pawns << 7) & ~0x8080808080808080ULL);
    uint64_t enemy = color ? board->white_pieces : board->black_pieces;
    ret += 25 * __builtin_popcountll(pawn_attacks & enemy & ~board->by_piece[(!color)*6+PAWN] & ~board->by_piece[(!color)*6+KING]);
#endif
#ifdef KZONE
    if (board->by_piece[color*6+QUEEN])
    {
        // my pieces aiming at the squares around the enemy king
        struct Coord enemy_king = INDEX_TO_POS(__builtin_ctzll(board->by_piece[(!color)*6+KING]));
        uint64_t zone = get_all_king_moves(&enemy_king);
        for (int type = QUEEN; type <= ROOK; type++)
        {
            static const int weight[6] = {0, 0, 8, 4, 4, 6};
            uint64_t remaining = board->by_piece[color*6+type];
            while (remaining)
            {
                struct Coord pos;
                pop_lsb_pos(&remaining, &pos);
                uint64_t moves = type == KNIGHT ? get_all_knight_moves(&pos) : 0;
                if (type == ROOK || type == QUEEN)
                {
                    moves |= get_all_rook_moves_obstacles(board, &pos, color);
                }
                if (type == BISHOP || type == QUEEN)
                {
                    moves |= get_all_bishop_moves_obstacles(board, &pos, color);
                }
                ret += weight[type] * __builtin_popcountll(moves & zone);
            }
        }
    }
#endif
""")
PST = {
"PAWN": "0 0 0 0 0 0 0 0  50 50 50 50 50 50 50 50  10 10 20 30 30 20 10 10  5 5 10 25 25 10 5 5  0 0 0 20 20 0 0 0  5 -5 -10 0 0 -10 -5 5  5 10 10 -20 -20 10 10 5  0 0 0 0 0 0 0 0",
"KING": "-30 -40 -40 -50 -50 -40 -40 -30  -30 -40 -40 -50 -50 -40 -40 -30  -30 -40 -40 -50 -50 -40 -40 -30  -30 -40 -40 -50 -50 -40 -40 -30  -20 -30 -30 -40 -40 -30 -30 -20  -10 -20 -20 -20 -20 -20 -20 -10  20 20 0 0 0 0 20 20  20 30 10 0 0 10 30 20",
"QUEEN": "-20 -10 -10 -5 -5 -10 -10 -20  -10 0 0 0 0 0 0 -10  -10 0 5 5 5 5 0 -10  -5 0 5 5 5 5 0 -5  0 0 5 5 5 5 0 -5  -10 5 5 5 5 5 0 -10  -10 0 5 0 0 0 0 -10  -20 -10 -10 -5 -5 -10 -10 -20",
"BISHOP": "-20 -10 -10 -10 -10 -10 -10 -20  -10 0 0 0 0 0 0 -10  -10 0 5 10 10 5 0 -10  -10 5 5 10 10 5 5 -10  -10 0 10 10 10 10 0 -10  -10 10 10 10 10 10 10 -10  -10 5 0 0 0 0 5 -10  -20 -10 -10 -10 -10 -10 -10 -20",
"KNIGHT": "-50 -40 -30 -30 -30 -30 -40 -50  -40 -20 0 0 0 0 -20 -40  -30 0 10 15 15 10 0 -30  -30 5 15 20 20 15 5 -30  -30 0 15 20 20 15 0 -30  -30 5 10 15 15 10 5 -30  -40 -20 0 5 5 0 -20 -40  -50 -40 -30 -30 -30 -30 -40 -50",
"ROOK": "0 0 0 0 0 0 0 0  5 10 10 10 10 10 10 5  -5 0 0 0 0 0 0 -5  -5 0 0 0 0 0 0 -5  -5 0 0 0 0 0 0 -5  -5 0 0 0 0 0 0 -5  -5 0 0 0 0 0 0 -5  0 0 0 5 5 0 0 0",
"KING_END": "-50 -40 -30 -20 -20 -30 -40 -50  -30 -20 -10 0 0 -10 -20 -30  -30 -10 20 30 30 20 -10 -30  -30 -10 30 40 40 30 -10 -30  -30 -10 30 40 40 30 -10 -30  -30 -10 20 30 30 20 -10 -30  -30 -30 0 0 0 0 -30 -30  -50 -30 -30 -30 -30 -30 -30 -50",
}
assert all(len(v.split()) == 64 for v in PST.values())
rows = lambda v: ",\n        ".join(", ".join(v.split()[i:i+8]) for i in range(0, 64, 8))
tables = ",\n".join(f"    [{k}] = {{\n        {rows(v)}}}" for k, v in PST.items() if k != "KING_END")
r("""int extra_positional_score(struct Board* board, enum Color color)
""", f"""#ifdef PST
// a bonus for each piece on each square, seen from white's side with a8 first (the "simplified evaluation function")
static const int piece_square[6][64] = {{
{tables}
}};
static const int king_endgame[64] = {{
        {rows(PST["KING_END"])}}};

int piece_square_score(struct Board* board, enum Color color)
{{
    int ret = 0;
    int flip = color ? 56 : 0;
    for (int type = 0; type < 6; type++)
    {{
        if (type == KING)
        {{
            continue;
        }}
        uint64_t remaining = board->by_piece[color*6+type];
        while (remaining)
        {{
            ret += piece_square[type][63 - (pop_lsb(&remaining) ^ flip)];
        }}
    }}
    // slide from the middlegame king table to the endgame one as pieces come off
    uint64_t* p = board->by_piece;
    int phase = __builtin_popcountll(p[WHITE_KNIGHT] | p[BLACK_KNIGHT] | p[WHITE_BISHOP] | p[BLACK_BISHOP])
              + 2 * __builtin_popcountll(p[WHITE_ROOK] | p[BLACK_ROOK]) + 4 * __builtin_popcountll(p[WHITE_QUEEN] | p[BLACK_QUEEN]);
    phase = phase > 24 ? 24 : phase;
    int king = 63 - (__builtin_ctzll(p[color*6+KING]) ^ flip);
    return ret + (piece_square[KING][king] * phase + king_endgame[king] * (24 - phase)) / 24;
}}
#endif

int extra_positional_score(struct Board* board, enum Color color)
""")
open(sys.argv[2], 'w').write(s)

# ---- engine.c: check each kind of line once instead of twice ----
s = open(sys.argv[3]).read()
r('#include "engine.h"\n', '#include "../engine.h"\n')
r("""uint8_t square_attacked(struct Board *board, struct Coord *test_pos, enum Color attacker_color)
{
""", """uint8_t square_attacked(struct Board *board, struct Coord *test_pos, enum Color attacker_color)
{
#ifdef FASTATT
    uint64_t* pieces = &board->by_piece[attacker_color * 6];
    if ((pieces[KNIGHT] & get_all_knight_moves(test_pos)) || (pieces[PAWN] & get_all_pawn_attacks(test_pos, !attacker_color)))
    {
        return 1;
    }
    // only trace lines that have a rook, bishop, or queen somewhere on them
    uint64_t straight = pieces[ROOK] | pieces[QUEEN];
    if ((straight & get_all_rook_moves_pure(test_pos)) && (straight & get_all_rook_moves_obstacles(board, test_pos, !attacker_color)))
    {
        return 1;
    }
    uint64_t diagonal = pieces[BISHOP] | pieces[QUEEN];
    if ((diagonal & get_all_bishop_moves_pure(test_pos)) && (diagonal & get_all_bishop_moves_obstacles(board, test_pos, !attacker_color)))
    {
        return 1;
    }
    if (pieces[KING])
    {
        struct Coord king = INDEX_TO_POS(__builtin_ctzll(pieces[KING]));
        return KING_PURE(king, *test_pos);
    }
    return 0;
#endif
""")
open(sys.argv[4], 'w').write(s)
