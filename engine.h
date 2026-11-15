#pragma once
#include <stdint.h>

enum Color
{
    WHITE,
    BLACK,
};

enum PieceType
{
    PAWN,
    KING,
    QUEEN,
    BISHOP,
    KNIGHT,
    ROOK,
};

enum Piece
{
    WHITE_PAWN,
    WHITE_KING,
    WHITE_QUEEN,
    WHITE_BISHOP,
    WHITE_KNIGHT,
    WHITE_ROOK,

    BLACK_PAWN,
    BLACK_KING,
    BLACK_QUEEN,
    BLACK_BISHOP,
    BLACK_KNIGHT,
    BLACK_ROOK,
};

struct Coord
{
    int8_t x;
    int8_t y;
};

struct Board
{
    uint64_t by_piece[12];

    uint64_t white_pieces;
    uint64_t black_pieces;

    uint8_t castling_rights; // 0 0 0 0 BKS BQS WKS WQS
};

struct Move
{
    uint8_t i; // enum Piece
    uint64_t initial;
    uint64_t result;
    int8_t attack_index;  // enum Piece (that is attacked; -1 is no attack)
};

#define INDEX_TO_POS(i) (struct Coord){(7 - ((i) % 8)), 7 - ((i) / 8)}
#define POS_INDEX(pos) ((7 - (pos)->x) + (7 - (pos)->y) * 8)
#define MASK_POS(pos)  (1ULL << POS_INDEX(pos))

struct Board make_temp_move(struct Board* board, struct Move* move);
uint8_t check_move(struct Board* board, struct Move* move);
void make_move(struct Board* board, struct Move* move);
