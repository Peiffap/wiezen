"""Small AlphaZero-style network for offline learning. All moves come from Rust."""

import torch
from model import ACTIONS, FEATURES
from torch import nn


def conv(inputs, outputs, size=3, relu=True):
    layers = [
        nn.Conv2d(inputs, outputs, size, padding=size // 2, bias=False),
        nn.BatchNorm2d(outputs),
    ]
    if relu:
        layers.append(nn.ReLU())
    return nn.Sequential(*layers)


class Block(nn.Module):
    def __init__(self, width):
        super().__init__()
        self.path = nn.Sequential(conv(width, width), conv(width, width, relu=False))

    def forward(self, x):
        return torch.relu(x + self.path(x))


class Residual(nn.Module):
    def __init__(self, width=40, blocks=4):
        super().__init__()
        # The first 13 binary planes are already suit x rank. Encode the
        # remaining public context once and broadcast it across the board.
        self.context = nn.Linear(FEATURES - 13 * 52, 16)
        self.trunk = nn.Sequential(
            conv(29, width), *(Block(width) for _ in range(blocks))
        )
        self.policy = nn.Sequential(
            conv(width, 2, 1), nn.Flatten(), nn.Linear(104, ACTIONS)
        )
        self.value = nn.Sequential(
            conv(width, 1, 1),
            nn.Flatten(),
            nn.Linear(52, 64),
            nn.ReLU(),
            nn.Linear(64, 1),
            nn.Tanh(),
        )

    def forward(self, x, legal):
        cards = x[:, :676].reshape(-1, 13, 4, 13)
        context = self.context(x[:, 676:])[:, :, None, None].expand(-1, -1, 4, 13)
        h = self.trunk(torch.cat((cards, context), dim=1))
        # PUCT, the replay buffer and the loss all use seat points / 30.
        return self.policy(h).masked_fill(~legal, -torch.inf), self.value(
            h
        ).flatten() * 5


def frozen(net):
    """Fold batch normalization where TorchScript is available."""
    example = (torch.zeros(1, FEATURES), torch.ones(1, ACTIONS, dtype=torch.bool))
    traced = net.eval()
    jit = getattr(torch, "jit", None)
    if hasattr(jit, "freeze") and hasattr(jit, "trace"):
        traced = jit.freeze(jit.trace(traced, example))
    x, mask = example

    @torch.no_grad()
    def predict(features, legal):
        x.zero_()[0, features] = 1
        mask.zero_()[0, legal] = True
        logits, value = traced(x, mask)
        return torch.softmax(logits[0, legal], 0).tolist(), value.item()

    return predict
