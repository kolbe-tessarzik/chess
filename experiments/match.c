// Plays games between two compiled versions of bot_x.c, and prints one line per game.
// match <a.dylib> <b.dylib> <ms per move> <openings file>, then opening numbers on stdin.
// Each opening is played twice, once with each side, and the result is from a's point of view.
#include "bot_x.c"
#include <dlfcn.h>

typedef int (*SearchFn)(struct Board*, struct Move*, enum Color, int, double, struct Board*, uint8_t*, int, int*, uint64_t*);

struct Player
{
    SearchFn search;
    void (*new_game)(void);
    long depth_sum;
    long moves;
};

static struct Player load(char* path)
{
    void* lib = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (!lib)
    {
        fprintf(stderr, "%s\n", dlerror());
        exit(1);
    }
    return (struct Player){(SearchFn)dlsym(lib, "search_timed"), (void (*)(void))dlsym(lib, "new_game"), 0, 0};
}

static int count_moves(struct Board* board, enum Color color, struct Move* wanted, int* found)
{
    struct Move captures[220];
    struct Move quiet_moves[220];
    uint8_t num_captures = 0;
    uint8_t num_quiet = 0;
    struct Coord king = INDEX_TO_POS(__builtin_ctzll(board->by_piece[color*6+KING]));
    generate_moves(board, color, square_attacked(board, &king, !color), ~(color ? board->black_pieces : board->white_pieces), 0, 0, captures, &num_captures, quiet_moves, &num_quiet);
    *found = 0;
    for (int i = 0; i < num_captures + num_quiet; i++)
    {
        *found |= is_move_equal(wanted, i < num_captures ? &captures[i] : &quiet_moves[i - num_captures]);
    }
    return num_captures + num_quiet;
}

static int same_board(struct Board* a, struct Board* b)
{
    return !memcmp(a->by_piece, b->by_piece, sizeof(a->by_piece)) && a->castling_rights == b->castling_rights;
}

#define MAX_PLIES 300

// returns 1 if white wins, -1 if black wins, 0 for a draw
static int play(struct Player* players[2], struct Board board, enum Color turn, double ms, const char** reason, int* plies)
{
    static struct Board boards[MAX_PLIES + 1];
    static uint8_t turns[MAX_PLIES + 1];
    int quiet_plies = 0;
    int decided = 0; // plies in a row where both sides agree who is winning easily
    for (int n = 0; n < MAX_PLIES; n++)
    {
        *plies = n;
        boards[n] = board;
        turns[n] = turn;
        int repeats = 0;
        for (int i = 0; i < n; i++)
        {
            repeats += turns[i] == turn && same_board(&boards[i], &board);
        }
        int pieces = __builtin_popcountll(board.white_pieces | board.black_pieces);
        uint64_t strong = board.by_piece[WHITE_PAWN] | board.by_piece[BLACK_PAWN] | board.by_piece[WHITE_QUEEN] | board.by_piece[BLACK_QUEEN] | board.by_piece[WHITE_ROOK] | board.by_piece[BLACK_ROOK];
        if (repeats >= 2 || quiet_plies >= 100 || (pieces <= 3 && !strong))
        {
            *reason = repeats >= 2 ? "repetition" : quiet_plies >= 100 ? "50-move" : "material";
            return 0;
        }
        struct Move move;
        int score;
        uint64_t used;
        int found;
        struct Board copy = board;
        int depth = players[turn]->search(&copy, &move, turn, 20, ms, boards, turns, n + 1, &score, &used);
        players[turn]->depth_sum += depth;
        players[turn]->moves++;
        if (!count_moves(&board, turn, &move, &found))
        {
            struct Coord king = INDEX_TO_POS(__builtin_ctzll(board.by_piece[turn*6+KING]));
            int mated = square_attacked(&board, &king, !turn);
            *reason = mated ? "mate" : "stalemate";
            return mated ? (turn ? 1 : -1) : 0;
        }
        if (!found)
        {
            *reason = "ILLEGAL";
            return turn ? 1 : -1;
        }
        int white_score = turn ? -score : score;
        int sign = white_score >= 1000 ? 1 : white_score <= -1000 ? -1 : 0;
        decided = sign && decided * sign > 0 ? decided + sign : sign;
        if (decided >= 8 || decided <= -8)
        {
            *reason = "adjudicated";
            return sign;
        }
        quiet_plies = move.attack_index >= 0 || move.i % 6 == PAWN ? 0 : quiet_plies + 1;
        board = make_temp_move(&board, &move);
        turn = !turn;
    }
    *reason = "too long";
    return 0;
}

int main(int argc, char** argv)
{
    init_zobrist();
    struct Player a = load(argv[1]);
    struct Player b = load(argv[2]);
    double ms = atof(argv[3]);
    static struct Board openings[1000];
    static int turns[1000];
    int count = 0;
    FILE* file = fopen(argv[4], "r");
    while (count < 1000)
    {
        struct Board board = {0};
        int ok = 1;
        for (int i = 0; i < 12; i++)
        {
            ok &= fscanf(file, "%llu", &board.by_piece[i]) == 1;
        }
        int rights;
        ok &= fscanf(file, "%d %d", &rights, &turns[count]) == 2;
        if (!ok)
        {
            break;
        }
        board.castling_rights = rights;
        redo_board(&board);
        openings[count++] = board;
    }
    int number;
    while (scanf("%d", &number) == 1)
    {
        for (int side = 0; side < 2; side++)
        {
            a.new_game();
            b.new_game();
            a.depth_sum = a.moves = b.depth_sum = b.moves = 0;
            struct Player* players[2] = {side ? &b : &a, side ? &a : &b};
            const char* reason;
            int plies;
            int result = play(players, openings[number % count], turns[number % count], ms, &reason, &plies);
            printf("%d %d %s %d %.2f %.2f\n", number, side ? -result : result, reason, plies, (double)a.depth_sum / a.moves, (double)b.depth_sum / b.moves);
            fflush(stdout);
        }
    }
}
