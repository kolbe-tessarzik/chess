// Known exchanges for see(); the expected results use this bot's piece values.
#include "bot_x.c"

static int check(const char* name, const char* placement, const char* move, int attacker, int victim, int expected)
{
    struct Board board = {0};
    int square = 63;
    for (const char* c = placement; *c; c++)
    {
        if (*c == '/')
        {
            continue;
        }
        if (*c >= '1' && *c <= '8')
        {
            square -= *c - '0';
            continue;
        }
        board.by_piece[strchr("PKQBNRpkqbnr", *c) - "PKQBNRpkqbnr"] |= 1ULL << square--;
    }
    redo_board(&board);
    struct Move m = {attacker, SQUARE(move[0], move[1] - '0'), SQUARE(move[2], move[3] - '0'), victim};
    int result = see(&board, &m);
    fprintf(stderr, "%s %s: %d, expected %d\n", result == expected ? "ok  " : "FAIL", name, result, expected);
    return result != expected;
}

int main(void)
{
    int bad = 0;
    bad += check("free pawn", "1k1r4/1pp4p/p7/4p3/8/P5P1/1PP4P/2K1R3", "e1e5", WHITE_ROOK, BLACK_PAWN, 100);
    bad += check("knight for pawn, x-rays", "1k1r3q/1ppn3p/p4b2/4p3/8/P2N2P1/1PP1R1BP/2K1Q3", "d3e5", WHITE_KNIGHT, BLACK_PAWN, 100 - 330);
    bad += check("queen takes guarded pawn", "4k3/8/3p4/4p3/8/8/4Q3/4K3", "e2e5", WHITE_QUEEN, BLACK_PAWN, 100 - 900);
    bad += check("even pawn trade", "4k3/8/3p4/4p3/3P4/8/8/4K3", "d4e5", WHITE_PAWN, BLACK_PAWN, 0);
    bad += check("black takes free rook", "4k3/8/8/3r4/8/8/3R4/7K", "d5d2", BLACK_ROOK, WHITE_ROOK, 500);
    bad += check("king can't retake a guarded piece", "4k3/8/8/8/1b6/2n5/3P4/4K3", "c3d2", BLACK_PAWN, WHITE_PAWN, 100);
    return bad;
}
