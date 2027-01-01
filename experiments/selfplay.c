// Plays the bot against itself and saves scored positions for training.
// selfplay <output file> <ms per move> <seed>
// One process plays one game at a time on one thread. selfplay.py builds this and starts one per core.
// Runs until it gets SIGINT or SIGTERM. Only finished games are saved.
#include "bot_x.c"
#include <signal.h>

#define MAX_PLIES 300
#define MIN_RANDOM_PLIES 6
#define MAX_RANDOM_PLIES 10
#define MAX_START_SCORE 300  // throw out openings that are already lopsided
#define MIN_DEPTH 3          // don't trust scores from shallower searches
#define SEEN_LEN (1ULL << 20)

// One saved position: 36 bytes, little-endian, no file header. In Python's struct: "<Q16sIhhbBBB"
struct __attribute__((packed)) Record
{
    uint64_t occupied;     // bit 0 is h1, bit 7 is a1, bit 63 is a8 (same as struct Board)
    uint8_t pieces[16];    // enum Piece of each occupied square, lowest bit first, two per byte, low half first
    uint32_t game;         // counts up from 0 in each file; split training and validation by this
    int16_t score;         // search score in centipawns, for the side to move
    int16_t static_score;  // hard-coded evaluation without searching, for the side to move
    int8_t result;         // 1 if the side to move went on to win, 0 for a draw, -1 for a loss
    uint8_t to_move;       // enum Color
    uint8_t castling_rights;
    uint8_t ply;           // half-moves since the start, at most 255
};
_Static_assert(sizeof(struct Record) == 36, "the record layout is documented as 36 bytes");

static volatile sig_atomic_t stop = 0;
static void on_signal(int number)
{
    stop = 1;
}

static uint64_t rng;
static uint64_t saved_hashes[SEEN_LEN]; // recently saved positions, to skip duplicates

static int legal_moves(struct Board* board, enum Color color, uint8_t in_check, struct Move* moves)
{
    struct Move quiet_moves[220];
    uint8_t num_captures = 0;
    uint8_t num_quiet = 0;
    generate_moves(board, color, in_check, ~(color ? board->black_pieces : board->white_pieces), 0, 0, moves, &num_captures, quiet_moves, &num_quiet);
    memcpy(moves + num_captures, quiet_moves, num_quiet * sizeof(struct Move));
    return num_captures + num_quiet;
}

static uint8_t is_in_check(struct Board* board, enum Color color)
{
    struct Coord king = INDEX_TO_POS(__builtin_ctzll(board->by_piece[color*6+KING]));
    return square_attacked(board, &king, !color);
}

static int same_board(struct Board* a, struct Board* b)
{
    return !memcmp(a->by_piece, b->by_piece, sizeof(a->by_piece)) && a->castling_rights == b->castling_rights;
}

static struct Board start_board(void)
{
    struct Board board = {.by_piece = {
        0xFF00ULL, 0x08ULL, 0x10ULL, 0x24ULL, 0x42ULL, 0x81ULL,
        0xFFULL << 48, 0x08ULL << 56, 0x10ULL << 56, 0x24ULL << 56, 0x42ULL << 56, 0x81ULL << 56,
    }, .castling_rights = 15};
    redo_board(&board);
    return board;
}

static struct Record make_record(struct Board* board, enum Color turn, int score, int ply, uint32_t game)
{
    struct Record record = {0};
    record.occupied = board->white_pieces | board->black_pieces;
    int n = 0;
    for (uint64_t left = record.occupied; left; left &= left - 1, n++)
    {
        uint64_t square = left & -left;
        uint8_t piece = 0;
        while (!(board->by_piece[piece] & square))
        {
            piece++;
        }
        record.pieces[n / 2] |= piece << (n % 2 * 4);
    }
    int static_score = score_board_material(board, turn);
    record.game = game;
    record.score = score > INT16_MAX ? INT16_MAX : score < -INT16_MAX ? -INT16_MAX : score;
    record.static_score = static_score > INT16_MAX ? INT16_MAX : static_score < -INT16_MAX ? -INT16_MAX : static_score;
    record.to_move = turn;
    record.castling_rights = board->castling_rights;
    record.ply = ply > 255 ? 255 : ply;
    return record;
}

// Plays one game and fills in records. Returns how many, or 0 if the game should be thrown out.
static int play(struct Record* records, double ms, uint32_t game)
{
    static struct Board boards[MAX_PLIES + 1];
    static uint8_t turns[MAX_PLIES + 1];
    struct Board board = start_board();
    enum Color turn = WHITE;
    int random_plies = MIN_RANDOM_PLIES + splitmix64(&rng) % (MAX_RANDOM_PLIES - MIN_RANDOM_PLIES + 1);
    // play one game in ten to the very end, so the data includes finishing won games
    int adjudicate = splitmix64(&rng) % 10 != 0;
    int quiet_plies = 0;
    int decided = 0; // plies in a row where both sides agree who is winning easily
    int count = 0;
    new_game();

    for (int n = 0; n < MAX_PLIES && !stop; n++)
    {
        boards[n] = board;
        turns[n] = turn;
        int white_result = 0;
        int over = 0;
        int repeats = 0;
        for (int i = 0; i < n; i++)
        {
            repeats += turns[i] == turn && same_board(&boards[i], &board);
        }

        struct Move moves[440];
        uint8_t in_check = is_in_check(&board, turn);
        int num_moves = legal_moves(&board, turn, in_check, moves);
        int pieces = __builtin_popcountll(board.white_pieces | board.black_pieces);
        uint64_t strong = board.by_piece[WHITE_PAWN] | board.by_piece[BLACK_PAWN] | board.by_piece[WHITE_QUEEN] | board.by_piece[BLACK_QUEEN] | board.by_piece[WHITE_ROOK] | board.by_piece[BLACK_ROOK];
        if (!num_moves)
        {
            over = 1;
            white_result = in_check ? (turn == WHITE ? -1 : 1) : 0;
        }
        else if (repeats >= 2 || quiet_plies >= 100 || (pieces <= 3 && !strong))
        {
            over = 1;
        }

        struct Move move;
        if (!over && n < random_plies)
        {
            move = moves[splitmix64(&rng) % num_moves];
        }
        else if (!over)
        {
            int score;
            uint64_t used;
            struct Board copy = board;
            int depth = search_timed(&copy, &move, turn, MAX_PLY_CAP, ms, boards, turns, n + 1, &score, &used);
            int found = 0;
            for (int i = 0; i < num_moves; i++)
            {
                found |= is_move_equal(&move, &moves[i]);
            }
            if (!found)
            {
                fprintf(stderr, "game %u: the bot chose an illegal move, so this game was thrown out\n", game);
                return 0;
            }
            if (n == random_plies && (score > MAX_START_SCORE || score < -MAX_START_SCORE))
            {
                return 0;
            }

            int white_score = turn ? -score : score;
            int sign = white_score >= 1000 ? 1 : white_score <= -1000 ? -1 : 0;
            decided = sign && decided * sign > 0 ? decided + sign : sign;
            if (adjudicate && (decided >= 8 || decided <= -8))
            {
                over = 1;
                white_result = sign;
            }

            // the network can't see tactics, so only save quiet positions
            int promotes = move.i % 6 == PAWN && (move.result & 0xFF000000000000FFULL);
            int mate = score > MATE_SCORE || score < -MATE_SCORE;
            if (!in_check && move.attack_index < 0 && !promotes && !mate && !repeats && depth >= MIN_DEPTH)
            {
                uint64_t hash = zob_hash(&board, turn, WHITE);
                uint64_t* slot = &saved_hashes[hash & (SEEN_LEN - 1)];
                if (*slot != hash)
                {
                    *slot = hash;
                    records[count++] = make_record(&board, turn, score, n, game);
                }
            }
        }

        if (over)
        {
            for (int i = 0; i < count; i++)
            {
                records[i].result = records[i].to_move == WHITE ? white_result : -white_result;
            }
            return count;
        }
        quiet_plies = move.attack_index >= 0 || move.i % 6 == PAWN ? 0 : quiet_plies + 1;
        board = make_temp_move(&board, &move);
        turn = !turn;
    }
    return 0; // stopped early or too long, so there is no result to learn from
}

int main(int argc, char** argv)
{
    if (argc != 4)
    {
        fprintf(stderr, "usage: selfplay <output file> <ms per move> <seed>\n");
        return 1;
    }
    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);
    init_zobrist();
    double ms = atof(argv[2]);
    rng = strtoull(argv[3], 0, 10);
    FILE* file = fopen(argv[1], "wbx"); // never overwrite existing data
    if (!file || ms <= 0)
    {
        fprintf(stderr, "can't create %s, or bad ms per move\n", argv[1]);
        return 1;
    }

    static struct Record records[MAX_PLIES];
    uint32_t game = 0;
    while (!stop)
    {
        int count = play(records, ms, game);
        if (!count)
        {
            continue;
        }
        if (fwrite(records, sizeof(struct Record), count, file) != (size_t)count || fflush(file))
        {
            perror("can't save");
            return 1;
        }
        game++;
    }
    return fclose(file) ? 1 : 0;
}
