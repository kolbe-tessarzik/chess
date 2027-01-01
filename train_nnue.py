import torch
from position_data import get_position_vectors

BATCH_SIZE = 8192
NUM_ITERS = 50_000
CHECK_EVERY = 500 # steps between validation checks
VALIDATION_BATCHES = 4

device = torch.device("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
print(f"Using {device}")

def get_batch(validation=False):
    # build the batch on the CPU, then move it to the GPU
    (to_move, not_to_move), targets = get_position_vectors(BATCH_SIZE, validation)
    return (to_move.to(device), not_to_move.to(device)), targets.to(device)

class ClampLayer(torch.autograd.Function):
    def __init__(self):
        pass

    @staticmethod
    def forward(ctx, batch):
        ctx.save_for_backward(batch)
        return torch.clip(batch, 0, 1)

    @staticmethod
    def backward(ctx, grad_output):
        batch, = ctx.saved_tensors

        # to avoid vanishing gradients outside the 0-1 range,
        # set a small but non-zero value to the slope outside that region
        return torch.where((batch > 0) & (batch < 1), grad_output, grad_output * 0.05)

class NNUE(torch.nn.Module):
    def __init__(self, in_features, hidden_features):
        super().__init__()
        self.in_proj = torch.nn.Linear(in_features, hidden_features)

        self.out_proj = torch.nn.Linear(hidden_features*2, 1)

    def forward(self, to_move, not_to_move):
        hidden = torch.concat((self.in_proj(to_move), self.in_proj(not_to_move)), dim=-1)
        return self.out_proj(ClampLayer.apply(hidden))

model = torch.compile(NNUE(768, 128).to(device))

optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-2)

scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, NUM_ITERS, eta_min=1e-5)

criterion = torch.nn.BCEWithLogitsLoss()

# use the same positions for every check, so the losses can be compared
validation_set = [get_batch(validation=True) for _ in range(VALIDATION_BATCHES)]

@torch.no_grad()
def validation_loss():
    return sum(criterion(model(*inputs), targets).item() for inputs, targets in validation_set) / len(validation_set)

for step in range(NUM_ITERS):
    inputs, targets = get_batch()
    outputs = model(*inputs)

    loss = criterion(outputs, targets)
    optimizer.zero_grad(set_to_none=True)
    loss.backward()

    optimizer.step()
    scheduler.step()
    if step % CHECK_EVERY == 0 or step == NUM_ITERS - 1:
        print(f"step {step}: training loss {loss.item():.4f}, validation loss {validation_loss():.4f}")
        torch.save(getattr(model, "_orig_mod", model).state_dict(), "nnue.pth")

torch.save(getattr(model, "_orig_mod", model).state_dict(), "nnue.pth")
