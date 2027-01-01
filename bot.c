#include "engine.c"
#include <limits.h>
#ifdef NNUE
#include "network.c"
#endif

// const center_rook_mask = 0b0001100000011000000110001111111111111111000110000001100000011000;
// const center_pawn_mask = 0b
//                          00000000
//                          00000000
//                          00111100
//                          00111100
//                          00111100
//                          00111100
//                          00000000
//                          00000000

#define MATE_SCORE (INT_MAX - 1000)

struct ScoredMove
{
    struct Move move;
    int score;
    uint8_t exists;
};

struct SearchStats
{
    int shallowest_leaf;
    int deepest_leaf;
    int leaves;
};

enum Bound
{
    NONE,
    EXACT,
    LOWER,
    UPPER,
};

struct TTEntry
{
    uint64_t zob_hash;
    struct ScoredMove best;
    uint8_t plys_left;
    uint8_t budget_left;
    enum Bound bound;
    enum Color parent_color;
};

uint8_t is_move_equal(struct Move* a, struct Move* b)
{
    return (a->i == b->i) && (a->initial == b->initial) && (a->result == b->result) && (a->attack_index == b->attack_index);
}

static uint64_t zob_piece[12][64], zob_castling[16], zob_black_to_move, zob_black_is_parent;

#define NUM_TT_BITS 23
#define TT_LEN (1ULL << NUM_TT_BITS)
#define TT_MASK (TT_LEN - 1)
#define KILLERS_PER_PLY 2
#define MAX_PLY_CAP 20

#define CHEAP_MOVES 0
// how many plies deep to search before finishing captures; get_move sets this from the slider before each search
static int ply_cap = 8;

#define HISTORY_DECAY 8
int history[12][64]; // history table; saves how quiet moves have scored over time for ordering

struct TTEntry tt[TT_LEN] = {0};
struct ScoredMove killers[MAX_PLY_CAP+1][KILLERS_PER_PLY] = {0};
uint8_t pki[MAX_PLY_CAP+1] = {0}; // ply killer index

static uint64_t splitmix64(uint64_t *state)
{
    uint64_t z = (*state += 0x9E3779B97F4A7C15ULL);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

static void init_zobrist()
{
    uint64_t seed = 426767;

    for (int p = 0; p < 12; p++)
    {
        for (int sq = 0; sq < 64; sq++)
        {
            zob_piece[p][sq] = splitmix64(&seed);
        }
    }

    for (int i = 0; i < 16; i++)
    {
        zob_castling[i] = splitmix64(&seed);
    }

    zob_black_to_move   = splitmix64(&seed);
    zob_black_is_parent = splitmix64(&seed);
}

uint64_t zob_hash(struct Board* board, enum Color to_move, enum Color parent_color)
{
    uint64_t h = zob_castling[board->castling_rights & 0xF];   // start with the castling number
    if (to_move == BLACK)      h ^= zob_black_to_move;         // mix in whose turn it is
    // if (parent_color == BLACK) h ^= zob_black_is_parent;       // mix in which side the bot is

    for (int p = 0; p < 12; p++) {              // for each piece type
        uint64_t bits = board->by_piece[p];     // the squares it's on
        while (bits)
            h ^= zob_piece[p][pop_lsb(&bits)];  // mix in that piece/square's number
    }
    return h;
}

uint64_t get_tt_index(uint64_t zob_hash)
{
    return zob_hash & TT_MASK;
}

static void record_leaf(struct SearchStats *stats, int ply)
{
    if (stats->leaves == 0 || ply < stats->shallowest_leaf)
    {
        stats->shallowest_leaf = ply;
    }
    if (stats->leaves == 0 || ply > stats->deepest_leaf)
    {
        stats->deepest_leaf = ply;
    }
    stats->leaves++;
}

int score_for_piece[6] = {100, 0, 900, 320, 330, 500};

int simple_score(struct Move* move)
{
    // score moves quickly and efficiently to maximize a-b pruning
    if (move->attack_index < 0)
    {
        return INT_MIN + 1;
    }

    int attacker_score = score_for_piece[move->i % 6];
    int victim_score = score_for_piece[move->attack_index % 6];

    return victim_score * 16 - attacker_score;
}

uint8_t valid_endpoint(struct Board* board, struct Move* move)
{
    // checks whether a move "makes sense" - can't attack a piece that's not there, can't move on top of a piece without capturing
    return move->attack_index < 0 ? !((board->white_pieces | board->black_pieces) & move->result) : (board->by_piece[move->attack_index] & move->result) != 0;
}

uint8_t is_equal_any(struct Move* move, struct ScoredMove* moves, uint8_t num_moves)
{
    for (uint8_t i = 0; i < num_moves; i++)
    {
        if (moves[i].exists && is_move_equal(move, &moves[i].move))
        {
            return 1;
        }
    }
    return 0;
}

int quiesce(struct Board* board, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta);
void minimax(struct Board *board, struct ScoredMove* ret_move, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta, uint8_t ply, int8_t budget, struct SearchStats *stats, struct ScoredMove *ply_killers, uint8_t num_killers, uint8_t* abort_flag);

void minimax_wrapper(struct Board *board, struct ScoredMove* ret_move, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta, uint8_t ply, int8_t budget, struct SearchStats *stats, uint8_t* abort_flag)
{
    uint64_t board_hash = zob_hash(board, color, parent_color);
    struct TTEntry *tt_entry = &tt[get_tt_index(board_hash)];
    if (tt_entry->parent_color != parent_color)
    {
        // just flip the entry to my point of view
        tt_entry->best.score = -tt_entry->best.score;
        if (tt_entry->bound != EXACT)
        {
            tt_entry->bound = tt_entry->bound == LOWER ? UPPER : LOWER;
        }
        tt_entry->parent_color = parent_color;
    }

    struct ScoredMove pass_in_move = {{0, 0, 0, -1}, 0, 0};

    if (tt_entry->bound != NONE && tt_entry->zob_hash == board_hash && (ply > 0 || tt_entry->best.exists))
    {
        pass_in_move = tt_entry->best;
        // can check for forced mate as well, since that will never reach a higher magnitude score
        if ((tt_entry->best.score > MATE_SCORE || tt_entry->best.score < -MATE_SCORE) || (tt_entry->budget_left >= budget && (tt_entry->budget_left <= tt_entry->plys_left || tt_entry->plys_left >= (ply_cap - ply))))
        {
            if (tt_entry->bound == EXACT)
            {
                *ret_move = tt_entry->best;
                return;
            }
            else if (tt_entry->bound == LOWER && tt_entry->best.score >= beta)
            {
                *ret_move = tt_entry->best;
                return;
            }
            else if (tt_entry->bound == UPPER && tt_entry->best.score <= alpha)
            {
                *ret_move = tt_entry->best;
                return;
            }
        }
    }
    if (budget <= 0)
    {
        record_leaf(stats, ply);
        ret_move->score = quiesce(board, parent_color, color, score, alpha, beta);
        return;
    }
    struct ScoredMove ply_killers[KILLERS_PER_PLY+1];
    uint8_t num_killers = 0;
    for (int8_t i = -pass_in_move.exists; i < KILLERS_PER_PLY; i++)
    {
        struct ScoredMove current_move = i < 0 ? pass_in_move : killers[ply][i];
        // killers are shared by both colors when two bots play, so skip the other side's moves
        if (i < 0 || (current_move.move.i / 6 == color && (current_move.move.initial & board->by_piece[current_move.move.i]) && !is_equal_any(&current_move.move, ply_killers, num_killers) && valid_endpoint(board, &current_move.move) && check_move(board, &current_move.move)))
        {
            ply_killers[num_killers++] = current_move;
        }
    }

    minimax(board, ret_move, parent_color, color, score, alpha, beta, ply, budget, stats, ply_killers, num_killers, abort_flag);
    if (*abort_flag)
    {
        return;
    }
    tt_entry->zob_hash = board_hash;
    tt_entry->best = *ret_move;
    tt_entry->plys_left = ply_cap - ply;
    tt_entry->budget_left = budget;
    tt_entry->parent_color = parent_color;
    if (ret_move->score <= alpha)
    {
        tt_entry->bound = UPPER;
    }
    else if (ret_move->score >= beta)
    {
        tt_entry->bound = LOWER;
    }
    else
    {
        tt_entry->bound = EXACT;
    }
}

// get all legal moves (that land on a set of targets), skipping those already evaluated
void generate_moves(struct Board *board, enum Color color, uint8_t in_check, uint64_t targets, struct ScoredMove *skip, uint8_t num_skip, struct Move *captures, uint8_t *captures_found, struct Move *quiet_moves, uint8_t *quiet_moves_found)
{
    struct Coord king_pos = INDEX_TO_POS(__builtin_ctzll(board->by_piece[color*6+KING]));
    uint8_t enemy_start = (!color) * 6;
    struct PredoneWork work = {
        1,
        in_check,
        get_rook_blocking_mask(board, &king_pos, enemy_start),
        get_bishop_blocking_mask(board, &king_pos, enemy_start),
    };

    for (uint8_t board_index = color * 6; board_index < ((color * 6) + 6); board_index++)
    {
        uint64_t remaining = board->by_piece[board_index];

        while (remaining)
        {
            enum PieceType type = board_index % 6;
            struct Coord pos;
            pop_lsb_pos(&remaining, &pos);

            uint64_t mask;

            switch (type)
            {
                case ROOK:
                    mask = get_all_rook_moves_obstacles(board, &pos, color);
                    break;

                case BISHOP:
                    mask = get_all_bishop_moves_obstacles(board, &pos, color);
                    break;

                case QUEEN:
                    mask = get_all_rook_moves_obstacles(board, &pos, color) | get_all_bishop_moves_obstacles(board, &pos, color);
                    break;

                case PAWN:
                    mask = (get_all_pawn_attacks(&pos, color) & (color ? board->white_pieces : board->black_pieces)) | get_all_pawn_moves(board, &pos, color);
                    break;

                case KNIGHT:
                    mask = get_all_knight_moves(&pos);
                    break;

                case KING:
                    mask = check_king_move_threats(board, &pos, color) | get_castling_moves(board, color);
                    break;
            }

            mask &= targets;

            while (mask)
            {
                uint8_t target_bit = pop_lsb(&mask);
                uint64_t result = 1ULL << target_bit;
                int8_t attack_index = -1;
                for (uint8_t attacked_piece_type = (!color) * 6; attacked_piece_type < (((!color) * 6) + 6); attacked_piece_type++)
                {
                    if (result & board->by_piece[attacked_piece_type])
                    {
                        attack_index = attacked_piece_type;
                        break;
                    }
                }
                struct Move move = {board_index, MASK_POS(&pos), result, attack_index};
                if (is_equal_any(&move, skip, num_skip) || (type != KING && !check_move_known(board, &move, &work)))
                {
                    continue;
                }

                if (attack_index != -1)
                {
                    captures[(*captures_found)++] = move;
                }
                else
                {
                    quiet_moves[(*quiet_moves_found)++] = move;
                }
            }
        }
    }
}

#define QUIET_MARGIN 200
int quiesce(struct Board* board, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta)
{
    uint8_t is_parent = color == parent_color;
    struct Coord king_pos = INDEX_TO_POS(__builtin_ctzll(board->by_piece[color*6+KING]));
    uint8_t in_check = square_attacked(board, &king_pos, !color);
    int best = is_parent ? INT_MIN+1 : INT_MAX; // stays like this if it's checkmate
    int no_action_score;
    if (!in_check)
    {
        // don't "make" anybody capture if it's bad for them
#ifdef NNUE
        // the network scores for the side to move
        no_action_score = is_parent ? score_with_network(board, color) : -score_with_network(board, color);
#else
        no_action_score = score(board, parent_color);
#endif
        best = no_action_score; // best starts at this; it's the best we've seen so far
        if (is_parent && best > alpha)
        {
            alpha = best;
        }
        else if (!is_parent && best < beta)
        {
            beta = best;
        }
        if (alpha >= beta)
        {
            return best;
        }
    }

    uint64_t my_pieces = color ? board->black_pieces : board->white_pieces;
    uint64_t enemy_pieces = color ? board->white_pieces : board->black_pieces;

    // only look at captures, unless in check, in which case look at every possible move
    uint64_t targets = in_check ? ~my_pieces : enemy_pieces;
    struct Move captures[100];
    struct Move quiet_moves[100];
    uint8_t captures_found = 0;
    uint8_t quiet_moves_found = 0;

    generate_moves(board, color, in_check, targets, 0, 0, captures, &captures_found, quiet_moves, &quiet_moves_found);
    for (uint8_t i = 0; i < captures_found + quiet_moves_found; i++)
    {
        struct Move move;
        if (i < captures_found)
        {
            // most valuable victim first
            uint8_t best_index = i;
            for (uint8_t j = i + 1; j < captures_found; j++)
            {
                if (simple_score(&captures[j]) > simple_score(&captures[best_index]))
                {
                    best_index = j;
                }
            }
            move = captures[best_index];
            captures[best_index] = captures[i];
        }
        else
        {
            move = quiet_moves[i - captures_found];
        }

        if (!in_check)
        {
            int victim = score_for_piece[move.attack_index % 6];
            // now we need a lot of way to skip to save compute

            if (is_parent ? (no_action_score + victim + QUIET_MARGIN <= alpha) : (no_action_score - victim - QUIET_MARGIN >= beta))
            {
                // even if we took this piece for free (w/ +200 position points), it would still be worse than a move we've already found
                continue;
            }

            struct Coord target_pos = INDEX_TO_POS(__builtin_ctzll(move.result));
            if (score_for_piece[move.i % 6] > victim + 50 && square_attacked(board, &target_pos, !color))
            {
                // my piece is more valuable than this one, and it's defended
                continue;
            }
        }

        // Yay! Recursion!
        // Test the move with quiesence search again
        struct Board test_board = make_temp_move(board, &move);
        int move_score = quiesce(&test_board, parent_color, !color, score, alpha, beta);

        // the usual mate decay
        if (move_score > MATE_SCORE)
        {
            move_score -= 1;
        }
        else if (move_score < -MATE_SCORE)
        {
            move_score += 1;
        }
        if (is_parent ? move_score > best : move_score < best)
        {
            best = move_score;
        }
        if (is_parent && best > alpha)
        {
            alpha = best;
        }
        else if (!is_parent && best < beta)
        {
            beta = best;
        }
        if (alpha >= beta)
        {
            break;
        }
    }
    return best;
}

struct Move get_best_scored(struct ScoredMove* scored_moves, uint8_t i, uint8_t num_moves)
{
    struct ScoredMove best_so_far = {{0, 0, 0, -1}, 0, 0};
    uint8_t best_index = i;
    for (uint8_t j = i; j < num_moves; j++)
    {
        struct ScoredMove current = scored_moves[j];
        if (!best_so_far.exists || current.score > best_so_far.score)
        {
            best_so_far = current;
            best_index = j;
        }
    }
    scored_moves[best_index] = scored_moves[i]; // we don't have to set scored_moves[i] back because it won't be used

    return best_so_far.move;
}

void minimax(struct Board *board, struct ScoredMove* ret_move, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta, uint8_t ply, int8_t budget, struct SearchStats *stats, struct ScoredMove *ply_killers, uint8_t num_killers, uint8_t* abort_flag)
{
    struct ScoredMove best_so_far = {{0, 0, 0, -1}, INT_MIN+1, 0};

    if (ply >= ply_cap)
    {
        record_leaf(stats, ply);
        best_so_far.score = quiesce(board, parent_color, color, score, alpha, beta);
        *ret_move = best_so_far;
        return;
    }

    struct Coord king_pos = INDEX_TO_POS(__builtin_ctzll(board->by_piece[color*6+KING]));
    uint8_t in_check = square_attacked(board, &king_pos, !color);


    uint64_t my_pieces_inverted = ~(color ? board->black_pieces : board->white_pieces);

    struct Move captures[100];
    struct Move quiet_moves[220];
    uint8_t captures_found = 0;
    uint8_t quiet_moves_found = 0;

    generate_moves(board, color, in_check, my_pieces_inverted, ply_killers, num_killers, captures, &captures_found, quiet_moves, &quiet_moves_found);

    uint8_t num_moves = captures_found + quiet_moves_found + num_killers;

    if (!num_moves)
    {
        if (!in_check)
        {
            best_so_far.score = 0;
        }
        else
        {
            best_so_far.score = (color == parent_color) ? INT_MIN+1 : INT_MAX;
        }
        record_leaf(stats, ply);
        *ret_move = best_so_far;
        return;
    }

    struct ScoredMove captures_scored[100];
    struct ScoredMove quiets_scored[220];
    uint8_t quiets_initialized = 0;

    for (uint8_t i = 0; i < captures_found; i++)
    {
        struct Move move = captures[i];
        captures_scored[i] = (struct ScoredMove){.move = move, .score = simple_score(&move), .exists = 1};
    }

    uint8_t cheap_remaining = CHEAP_MOVES;

    for (int16_t i = -num_killers; i < (captures_found + quiet_moves_found); i++)
    {
        struct Move move;
        uint8_t cost;

        uint8_t is_quiet = i >= captures_found;

        if (i < 0)
        {
            move = ply_killers[i + num_killers].move;
            cost = 1;
        }
        else if (i < captures_found)
        {
            move = get_best_scored(captures_scored, i, captures_found);
            cost = 2;
        }
        else
        {
            if (!quiets_initialized)
            {
                for (uint8_t j = 0; j < quiet_moves_found; j++)
                {
                    struct Move move = quiet_moves[j];
                    quiets_scored[j] = (struct ScoredMove){.move = move, .score = history[move.i][__builtin_ctzll(move.result)], .exists = 1};
                }
                quiets_initialized = 1;
            }
            move = get_best_scored(quiets_scored, i - captures_found, quiet_moves_found);
            if (cheap_remaining > 0)
            {
                cost = 2;
                cheap_remaining--;
            }
            else
            {
                cost = 3;
            }
        }
        struct Board test_board = make_temp_move(board, &move);
        struct ScoredMove ret;
        minimax_wrapper(&test_board, &ret, parent_color, !color, score, alpha, beta, ply + 1, budget - cost, stats, abort_flag);
        if (*abort_flag)
        {
            return;
        }
        int move_score = ret.score;
        if (move_score > MATE_SCORE)
        {
            move_score -= 1;
        }
        else if (move_score < -MATE_SCORE)
        {
            move_score += 1;
        }

        if (!best_so_far.exists || ((color == parent_color) ? move_score > best_so_far.score : move_score < best_so_far.score))
        {
            best_so_far.move = move;
            best_so_far.score = move_score;
            best_so_far.exists = 1;
            if (color == parent_color)
            {
                if (move_score > alpha)
                {
                    alpha = move_score;
                }
            }
            else
            {
                if (move_score < beta)
                {
                    beta = move_score;
                }

            }
            if (alpha >= beta)
            {
                // search window has closed; don't bother

                // this move did well; save a high score in history
                if (is_quiet)
                {
                    uint8_t plys_left = ply_cap - ply;
                    history[move.i][__builtin_ctzll(move.result)] += plys_left * plys_left;
                }

                // also, this move caused a search cutoff, so store it as a killer (if it's not already stored)
                if (!is_equal_any(&best_so_far.move, killers[ply], KILLERS_PER_PLY))
                {
                    killers[ply][pki[ply]++] = best_so_far;
                    pki[ply] %= KILLERS_PER_PLY;
                }
                *ret_move = best_so_far;
                return;
            }
        }

    }

    *ret_move = best_so_far;
}

// uint64_t attack_masks(struct Board *board, enum Color attacker_color)
// {
//     uint8_t start = attacker_color * 6;
//     for (uint8_t storage_index = start; storage_index < start + 6; storage_index++)
//     {
//         uint64_t remaining = board->by_piece[storage_index];
//     }
// }

struct PositionalReward
{
    uint64_t mask;
    int score;
};

struct PositionalReward king_in_center = {0b1111111110000001100000011000000110000001100000011000000111111111, 1};
struct PositionalReward pawns_toward_end[2][3] = {
    {
        {0b11111111ULL << 48, 20},
        {0b11111111ULL << 40, 15},
        {0b11111111ULL << 32, 5},
    },
    {
        {0b11111111ULL << 8, 20},
        {0b11111111ULL << 16, 15},
        {0b11111111ULL << 24, 5},
    }
};
struct PositionalReward knights_near_center[4] = {

    {0b0000000000000000000000000001100000011000000000000000000000000000, 10},
    {0b0000000000000000000000000011110000111100000000000000000000000000, 5},
    {0b0000000000000000000000001111111111111111000000000000000000000000, 1},
    {0b1111111110000001100000011000000110000001100000011000000111111111, -1},
};

int apply_pos_reward(struct Board* board, enum Piece piece, struct PositionalReward* rewards, uint8_t num_rewards)
{
    int ret = 0;
    for (uint8_t i = 0; i < num_rewards; i++)
    {
        struct PositionalReward reward = rewards[i];
        uint64_t pieces = board->by_piece[piece];
        ret += reward.score * __builtin_popcountll(pieces & reward.mask);
    }
    return ret;
}

#define SQUARE(file, rank) (1ULL << (('h' - (file)) + ((rank) - 1) * 8))

// knights closer to the center are better, on edges are bad
struct PositionalReward knights_by_ring[3] = {
    {0x00003C3C3C3C0000ULL, 15},  // c3 to f6
    {0x007E7E7E7E7E7E00ULL, 5},   // b2 to g7 (stacks)
    {0xFF818181818181FFULL, -10}, // edge = bad
};

// bishops away from edge
struct PositionalReward bishops_active[2] = {
    {0x007E7E7E7E7E7E00ULL, 5},   // b2 to g7
    {0xFF818181818181FFULL, -10}, // edge = bad
};

// pawns like to be in the center
struct PositionalReward pawns_in_center[2][2] = {
    {
        {SQUARE('d', 4) | SQUARE('e', 4) | SQUARE('d', 5) | SQUARE('e', 5), 15},
        {SQUARE('d', 2) | SQUARE('e', 2), -10},
    },
    {
        {SQUARE('d', 4) | SQUARE('e', 4) | SQUARE('d', 5) | SQUARE('e', 5), 15},
        {SQUARE('d', 7) | SQUARE('e', 7), -10},
    }
};

// encourage rooks to be on the enemy's starting pawn rank
struct PositionalReward rooks_on_seventh[2][1] = {
    {{0xFFULL << 48, 20}},
    {{0xFFULL << 8, 20}},
};

// kings should hide in the corner when the queen is still on the board
struct PositionalReward king_sheltered[2][1] = {
    {{SQUARE('b', 1) | SQUARE('c', 1) | SQUARE('g', 1) | SQUARE('h', 1), 25}},
    {{SQUARE('b', 8) | SQUARE('c', 8) | SQUARE('g', 8) | SQUARE('h', 8), 25}},
};

// kings encouraged to be closer to the center when the queen is gone
struct PositionalReward king_active[2] = {
    {0x00003C3C3C3C0000ULL, 5}, // c3 to f6
    {0x007E7E7E7E7E7E00ULL, 5}, // b2 to g7 (adds to the one above)
};

int pawn_structure_score(struct Board* board, enum Color color)
{
    uint64_t my_pawns = board->by_piece[color*6+PAWN];
    uint64_t enemy_pawns = board->by_piece[(!color)*6+PAWN];
    int ret = 0;

    // punish doubled pawns
    for (uint8_t x = 0; x < 8; x++)
    {
        int count = __builtin_popcountll(my_pawns & ROOK_NS_PURE(x));
        if (count > 1)
        {
            ret -= 15 * (count - 1);
        }
    }

    uint64_t remaining = my_pawns;
    while (remaining)
    {
        struct Coord pos;
        pop_lsb_pos(&remaining, &pos);

        uint64_t side_files = 0ULL;
        if (pos.x > 0)
        {
            side_files |= ROOK_NS_PURE(pos.x - 1);
        }
        if (pos.x < 7)
        {
            side_files |= ROOK_NS_PURE(pos.x + 1);
        }

        // punish isolated pawns w/ no pawns to defend them on the sides
        if (!(my_pawns & side_files))
        {
            ret -= 10;
        }

        // reward passed pawns linearly based on how far down the board they are

        // build the mask of where there can be no enemy pawns;
        // each condition is 1 more than the typical math since the pawn's own rank isn't included
        uint64_t relevant_squares = (side_files | ROOK_NS_PURE(pos.x)) & (color ? UINT64_MAX >> (pos.y + 1)*8 : UINT64_MAX << (8 - pos.y)*8);
        if (!(enemy_pawns & relevant_squares))
        {
            uint8_t squares_from_start = color ? pos.y - 1 : 6 - pos.y;
            ret += (squares_from_start + 2) * 25;
        }
    }
    return ret;
}

// reward rooks on open files
int rook_file_score(struct Board* board, enum Color color)
{
    int ret = 0;
    uint64_t remaining = board->by_piece[color*6+ROOK];
    while (remaining)
    {
        struct Coord pos;
        pop_lsb_pos(&remaining, &pos);
        uint64_t file = ROOK_NS_PURE(pos.x);
        if (!(file & board->by_piece[color*6+PAWN]))
        {
            // this file definitely has none of my pawns, at least 10 centipawn reward
            // If it has none of the enemy's pawns, 20 centipawn reward
            ret += (file & board->by_piece[(!color)*6+PAWN]) ? 10 : 20;
        }
    }
    return ret;
}

int extra_positional_score(struct Board* board, enum Color color)
{
    int ret = 0;
    ret += apply_pos_reward(board, color*6+KNIGHT, knights_by_ring, 3);
    ret += apply_pos_reward(board, color*6+BISHOP, bishops_active, 2);
    ret += apply_pos_reward(board, color*6+PAWN, pawns_in_center[color], 2);
    ret += apply_pos_reward(board, color*6+ROOK, rooks_on_seventh[color], 1);
    ret += rook_file_score(board, color);
    ret += pawn_structure_score(board, color);

    if (board->by_piece[(!color)*6+QUEEN])
    {
        ret += apply_pos_reward(board, color*6+KING, king_sheltered[color], 1);
    }
    else
    {
        ret += apply_pos_reward(board, color*6+KING, king_active, 2);
    }

    // bishop pair good b/c they get all square
    if (__builtin_popcountll(board->by_piece[color*6+BISHOP]) >= 2)
    {
        ret += 30;
    }
    return ret;
}

int score_board_material(struct Board* board, enum Color color)
{
    int ret = 0;
    for (enum PieceType i = 0; i < 12; i++)
    {
        uint8_t num_pieces = __builtin_popcountll(board->by_piece[i]);
        uint16_t total_score = num_pieces * score_for_piece[i % 6];
        ret += (i / 6) == color ? total_score : -total_score;
    }

    for (int8_t x = 3; x <= 4; x++)
    {
        for (int8_t y = 3; y <= 4; y++)
        {
            struct Coord pos = {x, y};
            if (square_attacked(board, &pos, color))
            {
                ret += 20;
            }
            if (square_attacked(board, &pos, !color))
            {
                ret -= 20;
            }
        }
    }

    struct Coord king_pos = INDEX_TO_POS(__builtin_ctzll(board->by_piece[(!color)*6+KING]));
    ret -= __builtin_popcountll(check_king_move_threats(board, &king_pos, !color));

    ret += !!(board->by_piece[(!color)*6+KING] & 0b1111111110000001100000011000000110000001100000011000000111111111);

    // weak reward for pawns closer to the end of the board
    ret += apply_pos_reward(board, color*6+PAWN, pawns_toward_end[color], 3);
    ret -= apply_pos_reward(board, (!color)*6+PAWN, pawns_toward_end[!color], 3);

    // reward for knights near the center (replaced by knights_by_ring in extra_positional_score)
    // ret += apply_pos_reward(board, color*6+KNIGHT, knights_near_center, 4);
    // ret -= apply_pos_reward(board, (!color)*6+KNIGHT, knights_near_center, 4);

    // more positional rewards for both sides
    ret += extra_positional_score(board, color) - extra_positional_score(board, !color);

    return ret;
}

// Like get_move, but also returns the score in centipawns, where positive is good for color.
// If the search is aborted, ret and ret_score are left unchanged.
void get_scored_move(struct Board* board, struct Move* ret, int* ret_score, enum Color color, int new_ply_cap, int budget, uint8_t* abort_flag)
{
    ply_cap = new_ply_cap;

    static int ready = 0;
    if (!ready)
    {
        init_zobrist();
        ready = 1;
    }
    struct ScoredMove ret_scored;
    struct SearchStats stats = {0, 0, 0};
    // if (__builtin_popcountll(board->white_pieces | board->black_pieces) <= 10)
    // {
    //     depth = 6;
    // }
    // else
    // {
    //     depth = 6;
    // }
    for (uint8_t i = 0; i < 12; i++)
    {
        for (uint8_t j = 0; j < 64; j++)
        {
            history[i][j] /= HISTORY_DECAY;
        }
    }
    minimax_wrapper(board, &ret_scored, color, color, score_board_material, INT_MIN+1, INT_MAX, 0, budget, &stats, abort_flag);
    if (*abort_flag)
    {
        return;
    }
    printf("Leaf branch depth: shallowest=%d, deepest=%d plies (%d leaves)\n",
           stats.shallowest_leaf, stats.deepest_leaf, stats.leaves);
    if (ret_scored.score > MATE_SCORE)
    {
        printf("FORCED MATE: M%d\n", (INT_MAX - ret_scored.score + 1) / 2);
    }
    *ret = ret_scored.move;
    *ret_score = ret_scored.score;
}

void get_move(struct Board* board, struct Move* ret, enum Color color, int new_ply_cap, int budget, uint8_t* abort_flag)
{
    int score;
    get_scored_move(board, ret, &score, color, new_ply_cap, budget, abort_flag);
}
