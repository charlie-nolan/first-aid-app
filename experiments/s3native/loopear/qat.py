"""Quantization-aware training: int8 per-output-channel fake quant on every conv weight (straight-through).

Activations are int8 on the device too; their scales are calibrated at export (fasr export_int8 recipe)."""
from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.utils.parametrize as P


class FakeQuant8(nn.Module):
    def forward(self, w):
        s = w.detach().abs().flatten(1).amax(1).clamp(min=1e-8) / 127
        s = s.view(-1, *([1] * (w.dim() - 1)))
        return w + (torch.round(w / s).clamp(-127, 127) * s - w).detach()


def enable(model: nn.Module) -> int:
    n = 0
    for m in model.modules():
        if isinstance(m, nn.Conv1d) and not P.is_parametrized(m, "weight"):
            P.register_parametrization(m, "weight", FakeQuant8()); n += 1
    return n


def plain_state(model: nn.Module) -> dict:
    """State dict with the float master weights under their normal names (loadable without QAT)."""
    out = {}
    for k, v in model.state_dict().items():
        out[k.replace("parametrizations.weight.original", "weight")] = v
    return out


def load_plain(model: nn.Module, state: dict):
    """Load a plain state dict into a model that may have QAT parametrizations."""
    if any(P.is_parametrized(m) for m in model.modules()):
        state = {(k[:-len("weight")] + "parametrizations.weight.original"
                  if k.endswith(".weight") and _is_qconv(model, k[:-len(".weight")]) else k): v for k, v in state.items()}
    return state


def _is_qconv(model, name):
    m = model
    for part in name.split("."):
        if not hasattr(m, part):
            return False
        m = getattr(m, part)
    return isinstance(m, nn.Conv1d) and P.is_parametrized(m, "weight")
