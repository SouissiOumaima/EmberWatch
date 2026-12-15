"""Mixed precision and gradient accumulation shared by the training loops."""

from __future__ import annotations

from contextlib import AbstractContextManager

import torch


class GradientStepper:
    """Backward pass and optimizer step with optional AMP and gradient accumulation.

    With `accumulation_steps = k`, each loss is divided by k and the optimizer steps once every
    k batches, so the update matches one batch k times larger (the loss is a mean per batch).
    AMP is only used on CUDA; on CPU the stepper is a plain backward and step.
    """

    def __init__(
        self,
        model: torch.nn.Module,
        optimizer: torch.optim.Optimizer,
        device: torch.device,
        *,
        amp: bool = False,
        accumulation_steps: int = 1,
        grad_clip: float | None = None,
    ) -> None:
        if accumulation_steps < 1:
            raise ValueError("accumulation_steps must be at least 1")
        self.model = model
        self.optimizer = optimizer
        self.device_type = device.type
        self.amp = bool(amp) and device.type == "cuda"
        self.accumulation_steps = int(accumulation_steps)
        self.grad_clip = grad_clip
        self.scaler = torch.amp.GradScaler("cuda", enabled=self.amp)
        self.pending = 0
        self.steps = 0
        optimizer.zero_grad(set_to_none=True)

    def autocast(self) -> AbstractContextManager:
        return torch.autocast(self.device_type, dtype=torch.float16, enabled=self.amp)

    def backward(self, loss: torch.Tensor) -> bool:
        """Accumulate the gradient of `loss`; return True when the optimizer stepped."""
        self.scaler.scale(loss / self.accumulation_steps).backward()
        self.pending += 1
        if self.pending < self.accumulation_steps:
            return False
        self.step()
        return True

    def step(self) -> None:
        """Apply the accumulated gradient, also when fewer than k batches are pending."""
        if self.pending == 0:
            return
        if self.pending < self.accumulation_steps:
            # Rescale a partial group at the end of an epoch to a mean over its batches.
            for parameter in self.model.parameters():
                if parameter.grad is not None:
                    parameter.grad.mul_(self.accumulation_steps / self.pending)
        if self.grad_clip is not None:
            self.scaler.unscale_(self.optimizer)
            torch.nn.utils.clip_grad_norm_(self.model.parameters(), float(self.grad_clip))
        self.scaler.step(self.optimizer)
        self.scaler.update()
        self.optimizer.zero_grad(set_to_none=True)
        self.pending = 0
        self.steps += 1
