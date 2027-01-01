#include <stdint.h>
#include <string.h>
#include "engine.h"
#include "weights.h"

extern int score_for_piece[6]; // defined in bot.c

void linear(int rows, int cols, int batch, const int16_t weight[rows][cols], const int32_t bias[cols], const int16_t input[batch][rows], int32_t output[batch][cols])
{
    for (int b = 0; b < batch; b++)
    {
        memcpy(output[b], bias, cols * sizeof(bias[0]));
        for (int i = 0; i < rows; i++)
        {
            for (int j = 0; j < cols; j++)
            {
                output[b][j] += input[b][i] * weight[i][j];
            }
        }
    }
}

void clip(int features, int batch, const int16_t input[batch][features], int16_t output[batch][features])
{
    for (uint16_t b = 0; b < batch; b++)
    {
        for (uint16_t i = 0; i < features; i++)
        {
            output[b][i] = input[b][i] < 0 ? 0 : (input[b][i] > INPUT_SCALE ? INPUT_SCALE : input[b][i]);
        }
    }
}

void add_to(uint16_t features, int16_t* restrict vec1, const int16_t* restrict vec2)
{
    for (uint16_t i = 0; i < features; i++)
    {
        vec1[i] += vec2[i];
    }
}

void layer1(
    const struct Board* board,
    enum Color to_move,
    const int16_t weight[IN_FEATURES][HIDDEN_FEATURES],
    const int16_t bias[HIDDEN_FEATURES],
    int16_t output[2][HIDDEN_FEATURES]
)
{
    for (uint8_t b = 0; b < 2; b++)
    {
        memcpy(output[b], bias, HIDDEN_FEATURES * sizeof(bias[0]));
    }
    uint8_t to_move_start = to_move*6;
    uint8_t not_to_move_start = (!to_move)*6;
    for (uint8_t piece_type = 0; piece_type < 6; piece_type++)
    {
        uint64_t to_move_bitboard     = board->by_piece[    to_move_start + piece_type];
        uint64_t not_to_move_bitboard = board->by_piece[not_to_move_start + piece_type];

        // access with pieces[whose_pieces][viewpoint]
        uint64_t pieces[2][2] = {
            {    to_move_bitboard, __builtin_bswap64(    to_move_bitboard)},
            {not_to_move_bitboard, __builtin_bswap64(not_to_move_bitboard)},
        };

        // build for to_move first
        for (uint8_t viewpoint = 0; viewpoint < 2; viewpoint++)
        {
            for (uint8_t piece_owner = 0; piece_owner < 2; piece_owner++)
            {
                uint64_t x = pieces[piece_owner][viewpoint];
                while (x)
                {
                    uint8_t i = __builtin_ctzll(x);
                    // there's a piece here; add its vector to the total
                    // we'll add it to the index of output represented by
                    // to_move/not_to_move
                    const int16_t* relevant_row = weight[((piece_owner ^ to_move) != viewpoint)*(IN_FEATURES / 2) + piece_type*(IN_FEATURES / 12) + i];
                    add_to(HIDDEN_FEATURES, output[viewpoint != to_move], relevant_row);

                    // Now it's time to unset the lsb.
                    // subtracting 1 will eliminate the least significant set bit
                    // (but also set all less significant bits, so & with original x)
                    x &= x - 1;
                }
            }
        }
    }
}

int run_network(struct Board* board, enum Color to_move)
{
    int16_t hidden[2][HIDDEN_FEATURES];
    layer1(board, to_move, in_weight, in_bias, hidden);

    int16_t clipped[2][HIDDEN_FEATURES];
    clip(HIDDEN_FEATURES, 2, hidden, clipped);

    int output[1][1];
    linear(2 * HIDDEN_FEATURES, 1, 1, out_weight, out_bias, clipped, output);
    return (int64_t)output[0][0] * SCORE_SCALE / (INPUT_SCALE * OUTPUT_SCALE);
}

// Returns centipawns for the side to move: material plus the network's correction.
int score_with_network(struct Board* board, enum Color to_move)
{
    int material = 0;
    for (uint8_t i = 0; i < 6; i++)
    {
        int difference = __builtin_popcountll(board->by_piece[to_move*6 + i]) - __builtin_popcountll(board->by_piece[(!to_move)*6 + i]);
        material += difference * score_for_piece[i];
    }
    return material + run_network(board, to_move);
}
