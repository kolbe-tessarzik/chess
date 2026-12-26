#include "engine.c"
#include <limits.h>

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

enum Bound {
    NONE,
    EXACT,
    LOWER,
    UPPER
};

struct TTEntry
{
    uint64_t zob_hash;
    struct ScoredMove best;
    uint8_t log2_budget;
    uint8_t plys_left;
    enum Bound bound;
};

uint8_t is_move_equal(struct Move* a, struct Move* b)
{
    return (a->i == b->i) && (a->initial == b->initial) && (a->result == b->result) && (a->attack_index == b->attack_index);
}

static uint64_t zob_piece[12][64], zob_castling[16], zob_black_to_move, zob_black_is_parent;

#define NUM_TT_BITS 20
#define TT_LEN (1ULL << NUM_TT_BITS)
#define TT_MASK (TT_LEN - 1)

// search limits; get_move sets these from the sliders before each search
static int max_ply = 10;
static int64_t max_budget_per_node = INT_MAX;

struct TTEntry tt[TT_LEN] = {0};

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
    if (parent_color == BLACK) h ^= zob_black_is_parent;       // mix in which side the bot is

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

uint64_t log2_budget(uint64_t budget)
{
    uint64_t ret = 0;
    while (budget >>= 1)
    {
        ret++;
    }
    return ret;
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
        return INT_MIN;
    }

    int attacker_score = score_for_piece[move->i % 6];
    int victim_score = score_for_piece[move->attack_index % 6];

    return victim_score - attacker_score;
}

void minimax(struct Board *board, struct ScoredMove* ret_move, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta, int64_t budget, int ply, struct SearchStats *stats, struct ScoredMove *tt_move);

void minimax_wrapper(struct Board *board, struct ScoredMove* ret_move, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta, int64_t budget, int ply, struct SearchStats *stats)
{
    uint64_t board_hash = zob_hash(board, color, parent_color);
    struct TTEntry *tt_entry = &tt[get_tt_index(board_hash)];

    struct ScoredMove pass_in_move = {{0, 0, 0, -1}, 0, 0};

    if (tt_entry->bound != NONE && tt_entry->zob_hash == board_hash)
    {
        pass_in_move = tt_entry->best;
        // can check for forced mate as well, since that will never reach a higher magnitude score
        if ((tt_entry->best.score > MATE_SCORE || tt_entry->best.score < -MATE_SCORE) || tt_entry->log2_budget >= log2_budget(budget) && tt_entry->plys_left >= (max_ply - ply))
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
    minimax(board, ret_move, parent_color, color, score, alpha, beta, budget, ply, stats, &pass_in_move);
    tt_entry->zob_hash = board_hash;
    tt_entry->best = *ret_move;
    tt_entry->log2_budget = log2_budget(budget);
    tt_entry->plys_left = max_ply - ply;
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

void minimax(struct Board *board, struct ScoredMove* ret_move, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int alpha, int beta, int64_t budget, int ply, struct SearchStats *stats, struct ScoredMove *tt_move)
{

    struct ScoredMove best_so_far = {{0, 0, 0, -1}, INT_MIN, 0};

    uint64_t my_pieces_inverted = ~(color ? board->black_pieces : board->white_pieces);

    struct Move captures[220];
    struct Move quiet_moves[220];
    uint8_t captures_found = 0;
    uint8_t quiet_moves_found = 0;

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
                    mask = check_king_move_threats(board, &pos, color);
                    break;
            }

            mask &= my_pieces_inverted;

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
                if ((tt_move->exists && is_move_equal(&move, &tt_move->move))|| !check_move(board, &move))
                {
                    continue;
                }

                if (attack_index != -1)
                {
                    captures[captures_found++] = move;
                }
                else
                {
                    quiet_moves[quiet_moves_found++] = move;
                }
                budget--; // cost for generating node
            }
        }
    }

    uint8_t has_tt_move = tt_move->exists ? 1 : 0;
    uint8_t num_moves = captures_found + quiet_moves_found + has_tt_move;

    if (!num_moves)
    {
        struct Coord king_pos = INDEX_TO_POS(__builtin_ctzll(board->by_piece[color*6+KING]));
        if (!square_attacked(board, &king_pos, !color))
        {
            best_so_far.score = 0;
        }
        else
        {
            best_so_far.score = (color == parent_color) ? INT_MIN : INT_MAX;
        }
        record_leaf(stats, ply);
        *ret_move = best_so_far;
        return;
    }

    if (budget < num_moves || ply >= max_ply)
    {
        record_leaf(stats, ply);
        best_so_far.score = score(board, parent_color);
        *ret_move = best_so_far;
        return;
    }

    int64_t budget_per_node = budget / num_moves;
    if (budget_per_node > max_budget_per_node)
    {
        budget_per_node = max_budget_per_node;
    }
    struct ScoredMove captures_scored[100];
    for (uint8_t i = 0; i < captures_found; i++)
    {
        struct Move move = captures[i];
        captures_scored[i] = (struct ScoredMove){.move = move, .score = simple_score(&move), .exists = 1};
    }

    for (int16_t i = has_tt_move ? -1 : 0 ; i < (captures_found + quiet_moves_found); i++)
    {
        struct Move move;

        if (i == -1)
        {
            move = tt_move->move;
        }
        else if (i < captures_found)
        {
            struct ScoredMove best_so_far = {{0, 0, 0, -1}, 0, 0};
            uint8_t best_index = i;
            for (uint8_t j = i; j < captures_found; j++)
            {
                struct ScoredMove current = captures_scored[j];
                if (!best_so_far.exists || current.score > best_so_far.score)
                {
                    best_so_far = current;
                    best_index = j;
                }
            }
            captures_scored[best_index] = captures_scored[i]; // we don't have to set captures_scored[i] back because it won't be used

            move = best_so_far.move;
        }
        else
        {
            move = quiet_moves[i - captures_found];
        }
        struct Board test_board = make_temp_move(board, &move);
        int move_score;
        if (budget_per_node != 1)
        {
            struct ScoredMove ret;
            minimax_wrapper(&test_board, &ret, parent_color, !color, score, alpha, beta, budget_per_node, ply + 1, stats);
            move_score = ret.score;
            if (move_score > MATE_SCORE)
            {
                move_score -= 1;
            }
            else if (move_score < -MATE_SCORE)
            {
                move_score += 1;
            }
        }
        else
        {
            record_leaf(stats, ply + 1);
            move_score = score(&test_board, parent_color);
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
        }
    }

    struct Coord king_pos = INDEX_TO_POS(__builtin_ctzll(board->by_piece[(!color)*6+KING]));
    ret -= __builtin_popcountll(check_king_move_threats(board, &king_pos, !color));

    ret += !!(board->by_piece[(!color)*6+KING] & 0b1111111110000001100000011000000110000001100000011000000111111111);

    return ret;
}

void get_move(struct Board* board, struct Move* ret, enum Color color, int new_max_ply, int64_t budget, int64_t new_max_budget_per_node)
{
    max_ply = new_max_ply;
    max_budget_per_node = new_max_budget_per_node;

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
    minimax_wrapper(board, &ret_scored, color, color, score_board_material, INT_MIN, INT_MAX, budget, 0, &stats);
    printf("Leaf branch depth: shallowest=%d, deepest=%d plies (%d leaves)\n",
           stats.shallowest_leaf, stats.deepest_leaf, stats.leaves);
    if (ret_scored.score > MATE_SCORE)
    {
        printf("FORCED MATE: M%d\n", (INT_MAX - ret_scored.score + 1) / 2);
    }
    *ret = ret_scored.move;
}
