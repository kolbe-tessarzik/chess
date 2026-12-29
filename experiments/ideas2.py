"""Second round of ideas, tested on top of the ten that worked in the first. A switch starting with "-" is turned off."""
BASE = "LEAF NULLMOVE LMR HIST FUTILITY CHKEXT REP PASSED KSAFE MOBILITY"
VARIANTS = {
    # speed
    "fast-attack": ("FASTATT", "trace each kind of line once when testing whether a square is attacked"),
    "fast-gen":    ("FASTGEN", "only test king safety when generating moves, not the whole move again"),
    "no-leaf-tt":  ("NOLEAFTT", "don't use the transposition table at the last ply"),
    "lazy-eval":   ("LAZYQ", "skip positional scoring when material alone decides"),
    # variable depth
    "lmr-more":    ("LMRMORE", "reduce late moves more, and more again at high depth"),
    "null-more":   ("NULLMORE", "skip an extra ply after a pass when depth is high"),
    "late-prune":  ("LMP", "near the end, skip the last quiet moves entirely"),
    "no-hash-reduce": ("IIR", "search one ply less when no earlier search suggested a move"),
    "one-reply":   ("ONEREPLY", "forced replies don't use up depth"),
    # other search
    "exchange":    ("SEE", "work out whole exchanges on a square before trying a capture"),
    "aspiration":  ("ASPIRE", "start each deeper search with a narrow window"),
    "pvs-again":   ("PVS", "narrow window for later moves, retested on the faster version"),
    # evaluation
    "square-tables": ("PST", "full piece-square tables, with a separate king table for endgames"),
    "king-attack": ("KZONE", "bonus for aiming pieces at the enemy king's surroundings"),
    "passed-more": ("PASSED2", "passed pawns: guarded, blocked, and king distance in endgames"),
    "threats":     ("THREATS", "bonus for pawns attacking pieces"),
    "tempo":       ("TEMPO", "small bonus for having the move"),
    # is each unproven idea from the first round pulling its weight? a negative result means keep it
    "minus-king-safe": ("-KSAFE", "first round without king safety"),
    "minus-null":  ("-NULLMOVE", "first round without null-move pruning"),
    "minus-futility": ("-FUTILITY", "first round without futility pruning"),
    "minus-history": ("-HIST", "first round without history ordering"),
    "minus-check-ext": ("-CHKEXT", "first round without check extensions"),
}
