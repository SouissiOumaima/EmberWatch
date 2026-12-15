import pytest

torch = pytest.importorskip("torch")

from emberwatch.forecasting.optimisation import GradientStepper  # noqa: E402


def _model_and_data(seed: int = 0):
    torch.manual_seed(seed)
    model = torch.nn.Linear(4, 1)
    x = torch.randn(8, 4)
    y = torch.randn(8, 1)
    return model, x, y


def _loss(model, x, y):
    return torch.nn.functional.mse_loss(model(x), y)


def _train(batches, accumulation_steps):
    model, x, y = _model_and_data()
    optimizer = torch.optim.SGD(model.parameters(), lr=0.1)
    stepper = GradientStepper(
        model, optimizer, torch.device("cpu"), accumulation_steps=accumulation_steps
    )
    for part in batches:
        stepper.backward(_loss(model, x[part], y[part]))
    stepper.step()
    return model, stepper


def test_accumulation_matches_one_larger_batch():
    accumulated, stepper = _train([slice(0, 4), slice(4, 8)], accumulation_steps=2)
    single, _ = _train([slice(0, 8)], accumulation_steps=1)
    assert stepper.steps == 1
    for a, b in zip(accumulated.parameters(), single.parameters(), strict=True):
        torch.testing.assert_close(a, b)


def test_partial_group_at_the_end_is_a_mean_over_its_batches():
    # Two batches pending out of four: the step must equal one batch of their union.
    partial, stepper = _train([slice(0, 4), slice(4, 8)], accumulation_steps=4)
    single, _ = _train([slice(0, 8)], accumulation_steps=1)
    assert stepper.steps == 1
    for a, b in zip(partial.parameters(), single.parameters(), strict=True):
        torch.testing.assert_close(a, b)


def test_backward_reports_when_the_optimizer_steps():
    model, x, y = _model_and_data()
    optimizer = torch.optim.SGD(model.parameters(), lr=0.1)
    stepper = GradientStepper(model, optimizer, torch.device("cpu"), accumulation_steps=3)
    stepped = [stepper.backward(_loss(model, x, y)) for _ in range(6)]
    assert stepped == [False, False, True, False, False, True]
    stepper.step()  # nothing pending: no extra step
    assert stepper.steps == 2


def test_amp_is_off_on_cpu_and_clipping_limits_the_update():
    model, x, y = _model_and_data()
    before = [p.detach().clone() for p in model.parameters()]
    optimizer = torch.optim.SGD(model.parameters(), lr=1.0)
    stepper = GradientStepper(model, optimizer, torch.device("cpu"), amp=True, grad_clip=1e-3)
    assert not stepper.amp
    with stepper.autocast():
        loss = _loss(model, x * 100, y)
    stepper.backward(loss)
    # With SGD and lr = 1 the update is the clipped gradient.
    pairs = zip(before, model.parameters(), strict=True)
    change = torch.sqrt(sum(((a - b) ** 2).sum() for a, b in pairs))
    assert 0 < change <= 1e-3 * 1.001


def test_rejects_zero_accumulation_steps():
    model, _, _ = _model_and_data()
    optimizer = torch.optim.SGD(model.parameters(), lr=0.1)
    with pytest.raises(ValueError, match="accumulation_steps"):
        GradientStepper(model, optimizer, torch.device("cpu"), accumulation_steps=0)


@pytest.mark.skipif(not torch.cuda.is_available(), reason="needs a CUDA GPU")
def test_amp_step_on_gpu_updates_the_weights():
    device = torch.device("cuda")
    model, x, y = _model_and_data()
    model = model.to(device)
    before = [p.detach().clone() for p in model.parameters()]
    optimizer = torch.optim.SGD(model.parameters(), lr=0.1)
    stepper = GradientStepper(model, optimizer, device, amp=True, grad_clip=1.0)
    # The scaler starts at 2**16: the first steps can overflow in float16 and are skipped
    # while the scale goes down, so a few steps are needed before the weights move.
    for _ in range(20):
        with stepper.autocast():
            output = model(x.to(device))
            assert output.dtype == torch.float16
            loss = torch.nn.functional.mse_loss(output.float(), y.to(device))
        assert stepper.backward(loss)
    assert stepper.scaler.get_scale() < 2.0**16
    assert any(not torch.equal(a, b) for a, b in zip(before, model.parameters(), strict=True))
