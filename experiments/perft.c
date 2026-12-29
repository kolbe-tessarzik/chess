// Counts legal move sequences with the bot's own move generator, for perft_test.py.
#ifdef BOT_X
#include "bot_x.c"
#else
#include "../bot.c"
#endif

uint64_t perft(struct Board* board, enum Color color, int depth)
{
    struct Move captures[220];
    struct Move quiet_moves[220];
    uint8_t captures_found = 0;
    uint8_t quiet_moves_found = 0;
    struct Coord king_pos = INDEX_TO_POS(__builtin_ctzll(board->by_piece[color*6+KING]));
    uint64_t targets = ~(color ? board->black_pieces : board->white_pieces);

    generate_moves(board, color, square_attacked(board, &king_pos, !color), targets, 0, 0, captures, &captures_found, quiet_moves, &quiet_moves_found);
    if (depth == 1)
    {
        return captures_found + quiet_moves_found;
    }
    uint64_t ret = 0;
    for (int i = 0; i < captures_found + quiet_moves_found; i++)
    {
        struct Board next = make_temp_move(board, i < captures_found ? &captures[i] : &quiet_moves[i - captures_found]);
        ret += perft(&next, !color, depth - 1);
    }
    return ret;
}
