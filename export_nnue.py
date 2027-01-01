"""
Turn trained weights into two C headers with the same numbers:
    nnue_weights.h, which bot.c compiles in when built with: sh compile.sh -DNNUE
    weights.h, laid out for linear() in network.c
export_nnue.py [weights file] [output folder]

Weights become 16-bit integers: the first layer is multiplied by INPUT_SCALE, and the second by OUTPUT_SCALE.
"""
import sys
from pathlib import Path
import torch
from position_data import PIECE_VALUES, SCORE_SCALE

HERE = Path(__file__).resolve().parent
INPUT_SCALE = 1024
OUTPUT_SCALE = 1024
INT16_MAX, INT32_MAX = 2**15 - 1, 2**31 - 1

def quantize(state):
    """Return the four integer tensors, after checking that nothing can overflow in C."""
    if not all(weights.isfinite().all() for weights in state.values()):
        raise ValueError("the weights contain NaN or infinity")
    # double, because float32 can't hold the larger numbers exactly
    in_weight = (state["in_proj.weight"].double() * INPUT_SCALE).round().long()  # (hidden, 768)
    in_bias = (state["in_proj.bias"].double() * INPUT_SCALE).round().long()
    out_weight = (state["out_proj.weight"].double() * OUTPUT_SCALE).round().long().flatten()  # (hidden * 2)
    out_bias = (state["out_proj.bias"].double() * INPUT_SCALE * OUTPUT_SCALE).round().long()

    # a hidden value adds up at most 32 pieces, so it can't pass the sum of its 32 largest weights
    largest = in_weight.abs().topk(32, dim=1).values.sum(1) + in_bias.abs()
    if largest.max() > INT16_MAX:
        raise ValueError(f"a hidden value could reach {largest.max()}, over {INT16_MAX}; lower INPUT_SCALE")
    if out_weight.abs().max() > INT16_MAX or out_weight.abs().sum() * INPUT_SCALE + out_bias.abs() > INT32_MAX:
        raise ValueError("the output weights are too large; lower OUTPUT_SCALE")
    return in_weight, in_bias, out_weight, out_bias

def c_array(declaration, values, row_length=None):
    """Write a C array. With row_length, each row gets its own braces, for a 2D array."""
    values = [str(value) for value in values.flatten().tolist()]
    lines = [", ".join(values[i:i + (row_length or 32)]) for i in range(0, len(values), row_length or 32)]
    if row_length:
        lines = [f"{{{line}}}" for line in lines]
    return f"static const {declaration} = {{\n" + ",\n".join(lines) + "\n};\n"

def make_header(state):
    in_weight, in_bias, out_weight, out_bias = quantize(state)
    hidden, features = in_weight.shape
    if features != 768:
        raise ValueError(f"expected 768 inputs, not {features}")
    return "\n".join([
        "// Made by export_nnue.py; don't edit.",
        "#pragma once",
        "#include <stdint.h>",
        f"#define NNUE_HIDDEN {hidden}",
        f"#define NNUE_INPUT_SCALE {INPUT_SCALE}",
        f"#define NNUE_OUTPUT_SCALE {OUTPUT_SCALE}",
        f"#define NNUE_SCORE_SCALE {SCORE_SCALE}",
        c_array("int nnue_piece_values[6]", PIECE_VALUES.long()),
        # one row per feature, so adding a piece reads one row
        c_array("int16_t nnue_in_weight[768 * NNUE_HIDDEN]", in_weight.T),
        c_array("int16_t nnue_in_bias[NNUE_HIDDEN]", in_bias),
        c_array("int16_t nnue_out_weight[2 * NNUE_HIDDEN]", out_weight),
        f"static const int32_t nnue_out_bias = {out_bias.item()};\n",
    ])

def make_network_header(state):
    """The same weights as 2D arrays of [inputs][outputs], which is the reverse of PyTorch's order."""
    in_weight, in_bias, out_weight, out_bias = quantize(state)
    hidden, features = in_weight.shape
    return "\n".join([
        "// Made by export_nnue.py; don't edit.",
        "// Inputs are 0 or 1. After the first layer, 1.0 is INPUT_SCALE, so clip to 0-INPUT_SCALE before the second.",
        "// centipawns = material + output * SCORE_SCALE / (INPUT_SCALE * OUTPUT_SCALE), using int64_t to avoid overflow",
        "#pragma once",
        "#include <stdint.h>",
        f"#define IN_FEATURES {features}",
        f"#define HIDDEN_FEATURES {hidden}",
        f"#define INPUT_SCALE {INPUT_SCALE}",
        f"#define OUTPUT_SCALE {OUTPUT_SCALE}",
        f"#define SCORE_SCALE {SCORE_SCALE}",
        c_array("int16_t in_weight[IN_FEATURES][HIDDEN_FEATURES]", in_weight.T, hidden),
        c_array("int16_t in_bias[HIDDEN_FEATURES]", in_bias),
        c_array("int16_t out_weight[2 * HIDDEN_FEATURES][1]", out_weight, 1),
        c_array("int32_t out_bias[1]", out_bias),
    ])

if __name__ == "__main__":
    weights = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "nnue.pth"
    folder = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE
    state = torch.load(weights, map_location="cpu")
    for name, make in (("nnue_weights.h", make_header), ("weights.h", make_network_header)):
        (folder / name).write_text(make(state))
        print(f"Wrote {folder / name}")
