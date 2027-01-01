// Scores positions with the network from train_nnue.py. Only used when bot.c is built with -DNNUE.
#pragma once
#include "engine.h"
#include "nnue_weights.h" // made by export_nnue.py

// Returns centipawns for the side to move: material plus the network's correction.
int score_nnue(struct Board* board, enum Color to_move)
{
    // the hidden layer seen by the side to move, then by the other side
    int16_t hidden[2][NNUE_HIDDEN];
    for (int side = 0; side < 2; side++)
    {
        for (int i = 0; i < NNUE_HIDDEN; i++)
        {
            hidden[side][i] = nnue_in_bias[i];
        }
    }

    int material = 0;
    for (int piece = 0; piece < 12; piece++)
    {
        enum Color color = piece / 6;
        int kind = piece % 6;
        for (uint64_t left = board->by_piece[piece]; left; left &= left - 1)
        {
            int square = __builtin_ctzll(left);
            material += color == to_move ? nnue_piece_values[kind] : -nnue_piece_values[kind];
            for (int side = 0; side < 2; side++)
            {
                // this numbering must match decode in position_data.py
                enum Color player = side ? !to_move : to_move;
                int feature = ((color != player) * 6 + kind) * 64 + (square ^ (player * 56));
                const int16_t* weights = &nnue_in_weight[feature * NNUE_HIDDEN];
                for (int i = 0; i < NNUE_HIDDEN; i++)
                {
                    hidden[side][i] += weights[i];
                }
            }
        }
    }

    int32_t sum = nnue_out_bias;
    for (int side = 0; side < 2; side++)
    {
        const int16_t* weights = &nnue_out_weight[side * NNUE_HIDDEN];
        for (int i = 0; i < NNUE_HIDDEN; i++)
        {
            // same as clipping to 0-1 in training
            int16_t value = hidden[side][i] < 0 ? 0 : hidden[side][i] > NNUE_INPUT_SCALE ? NNUE_INPUT_SCALE : hidden[side][i];
            sum += value * weights[i];
        }
    }
    return material + (int)((int64_t)sum * NNUE_SCORE_SCALE / (NNUE_INPUT_SCALE * NNUE_OUTPUT_SCALE));
}
