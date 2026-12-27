"""Small actor-relative network. Rust consumes the same weights for CPU inference."""

import torch
from safetensors.torch import load_file
from torch import nn

FEATURES = 1024
ACTIONS = 83


class Net(nn.Module):
    def __init__(self, width=64):
        super().__init__()
        self.hidden = nn.Linear(FEATURES, width)
        self.head = nn.Linear(width, ACTIONS + 1)

    def forward(self, x, legal):
        out = self.head(torch.relu(self.hidden(x)))
        logits = out[:, :ACTIONS].masked_fill(~legal, -torch.inf)
        return logits, out[:, ACTIONS]

    @torch.no_grad()
    def export(self):
        return (
            self.hidden.weight.T.flatten().tolist(),
            self.hidden.bias.tolist(),
            self.head.weight.flatten().tolist(),
            self.head.bias.tolist(),
        )


def load(path):
    weights = load_file(str(path))
    model = Net(weights["hidden.bias"].numel())
    model.load_state_dict(weights)
    return model.eval()
