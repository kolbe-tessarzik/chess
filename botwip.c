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

int score_board_material(struct Board* board, enum Color color);

struct ScoredMove
{
    struct Move move;
    int score;
    uint8_t exists;
};

struct ScoredMoveAndBoard
{
    struct ScoredMove scored_move;
    struct Board* board;
};

int compare_scored_moves_descending(const void *a, const void *b)
{
    const struct ScoredMoveAndBoard* m1 = (const struct ScoredMoveAndBoard*)a;
    const struct ScoredMoveAndBoard* m2 = (const struct ScoredMoveAndBoard*)b;

    if (m1->scored_move.score < m2->scored_move.score)
    {
        return 1;
    }

    if (m2->scored_move.score < m1->scored_move.score)
    {
        return -1;
    }

    return 0;
}

int compare_scored_moves_ascending(const void *a, const void *b)
{
    return -compare_scored_moves_descending(a, b);
}

void minimax(struct Board *board, struct ScoredMove* ret_move, enum Color parent_color, enum Color color, int (*score)(struct Board *, enum Color), int current_selection, uint8_t depth)
{
    struct ScoredMoveAndBoard all_moves[220];
    uint8_t num_moves = 0;

    uint64_t my_pieces_inverted = ~(color ? board->black_pieces : board->white_pieces);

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
                if (!check_move(board, &move))
                {
                    continue;
                }
                struct Board test_board = make_temp_move(board, &move);
                int shallow_score = score_board_material(&test_board, parent_color);
                all_moves[num_moves++] = (struct ScoredMoveAndBoard){
                    .scored_move = {
                        .move = move,
                        .score = shallow_score,
                        .exists = 1,
                    },
                    .board = &test_board,
                };

            }
        }
    }

    uint8_t next_depth = depth - 1;

    if (!num_moves)
    {
        struct Coord king_pos = INDEX_TO_POS(__builtin_ctzll(board->by_piece[color*6+KING]));
        int score;
        if (!square_attacked(board, &king_pos, !color))
        {
            score = 0;
        }
        else
        {
            score = (color == parent_color) ? INT_MIN : INT_MAX;
        }

        *ret_move = (struct ScoredMove){
            .move = {0, 1, 1, -1},
            .score = score,
            .exists = 0,
        };
        return;
    }

    qsort(all_moves, num_moves, sizeof(all_moves[0]), (color == parent_color) ? compare_scored_moves_descending : compare_scored_moves_ascending);

    if (!next_depth)
    {
        *ret_move = all_moves[0].scored_move;
        return;
    }

    struct ScoredMove best_so_far = {{0, 0, 0, -1}, INT_MIN, 0};

    for (uint8_t i = 0; i < num_moves; i++)
    {
        struct ScoredMoveAndBoard move_and_board = all_moves[i];
        struct Board test_board = *move_and_board.board;
        struct Move move = move_and_board.scored_move.move;

        struct ScoredMove ret;
        minimax(&test_board, &ret, parent_color, !color, score, best_so_far.score, next_depth);
        int move_score = ret.score;

        if (!best_so_far.exists || ((color == parent_color) ? move_score > best_so_far.score : move_score < best_so_far.score))
        {
            best_so_far.move = move;
            best_so_far.score = move_score;
            best_so_far.exists = 1;
            if ((color == parent_color) ? move_score > current_selection : move_score < current_selection)
            {
                // not best-scoring move; don't bother
                *ret_move = best_so_far;
                return;
            }
        }

    }

    *ret_move = best_so_far;
}

uint16_t score_for_piece[6] = {100, 0, 900, 320, 330, 500};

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
    int ret;
    for (enum PieceType i = 0; i < 12; i++)
    {
        uint8_t num_pieces = __builtin_popcountll(board->by_piece[i]);
        uint16_t total_score = num_pieces * score_for_piece[i % 6];
        ret += (i / 6) == color ? total_score : -total_score;
    }
    return ret;
}

int score_board(struct Board* board, enum Color color)
{
    int ret = score_board_material(board, color);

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

    return ret;

}

void get_move(struct Board* board, struct Move* ret, enum Color color)
{
    struct ScoredMove ret_scored;
    uint8_t depth;
    if (__builtin_popcountll(board->white_pieces | board->black_pieces) <= 10)
    {
        depth = 8;
    }
    else
    {
        depth = 6;
    }
    minimax(board, &ret_scored, color, color, score_board, INT_MAX, depth);
    *ret = ret_scored.move;
}
