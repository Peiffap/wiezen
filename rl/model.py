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
    def widen(self, width):
        """Add trainable ReLUs without changing initial logits or seat value."""
        old = self.hidden.out_features
        if width == old:
            return self
        if not old < width <= 512:
            raise ValueError(f"Expected a hidden width between {old} and 512")
        # New units have independent inputs. Their outgoing weights start
        # at zero so only learning can change the old player's predictions.
        net = Net(width).to(self.hidden.weight)
        net.hidden.weight[:old].copy_(self.hidden.weight)
        net.hidden.bias[:old].copy_(self.hidden.bias)
        net.head.weight[:, :old].copy_(self.head.weight)
        net.head.weight[:, old:].zero_()
        net.head.bias.copy_(self.head.bias)
        return net.train(self.training)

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
