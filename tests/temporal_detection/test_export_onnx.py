"""Work package 1.9: ONNX export, INT8 quantization and parity with PyTorch (small models)."""

import json

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("timm")
pytest.importorskip("onnx")
pytest.importorskip("onnxruntime")

from emberwatch.temporal_detection import export_onnx as ex  # noqa: E402
from emberwatch.temporal_detection.models.baseline import TileClassifier  # noqa: E402
from emberwatch.temporal_detection.models.st_model import build_st_model  # noqa: E402

TILE = 64  # small tiles keep the test fast; the graph has a dynamic tile count anyway


@pytest.fixture(scope="module")
def checkpoints(tmp_path_factory):
    root = tmp_path_factory.mktemp("ckpt")
    torch.manual_seed(0)
    encoder = TileClassifier("resnet10t", pretrained=False)
    enc_settings = {"backbone": "resnet10t", "pooling": "max", "tile_size": TILE,
                    "overlap": 8, "seed": 0}  # fmt: skip
    torch.save({"state_dict": encoder.state_dict(), "settings": enc_settings}, root / "enc.pt")
    m3_settings = {"embedding_size": encoder.embedding_size, "n_tiles": 45, "hidden": 32,
                   "temporal": "lstm", "spatial": "transformer", "layers": 1,
                   "n_frames": 3}  # fmt: skip
    head = build_st_model(**{k: v for k, v in m3_settings.items() if k != "n_frames"})
    torch.save({"state_dict": head.state_dict(), "settings": m3_settings}, root / "m3.pt")
    return root


def _tiles(seed=0):
    return np.random.default_rng(seed).integers(0, 256, (45, TILE, TILE, 3), dtype=np.uint8)


def test_fp32_graphs_match_pytorch(checkpoints, tmp_path):
    encoder, s = ex.load_encoder(checkpoints / "enc.pt")
    head, m = ex.load_m3(checkpoints / "m3.pt")
    enc_path = ex.export_encoder(encoder, tmp_path / "encoder.onnx", tile_size=TILE)
    m3_path = ex.export_m3(head, 3, 45, m["embedding_size"], tmp_path / "m3.onnx")
    det = ex.OnnxDetector(enc_path, m3_path, threads=1)

    tiles = _tiles()
    emb, logits = det.embed(tiles)
    with torch.no_grad():
        ref = encoder.embed(torch.from_numpy(tiles[None]))[0].numpy()
    assert emb.shape == ref.shape and logits.shape == (45,)
    np.testing.assert_allclose(emb, ref, atol=1e-3)
    # the tile count is dynamic: one tile works too
    assert det.embed(tiles[:1])[0].shape == (1, encoder.embedding_size)

    dt = np.array([[60.0, 120.0]], dtype=np.float32)
    inputs = [([_tiles(i), _tiles(i + 1), _tiles(i + 2)], dt) for i in range(2)]
    diff = ex.parity(encoder, head, det, inputs)
    assert diff["max_frame_prob_diff"] < 1e-4 and diff["max_tile_prob_diff"] < 1e-4


def test_int8_graphs_run_and_stay_close(checkpoints, tmp_path):
    encoder, s = ex.load_encoder(checkpoints / "enc.pt")
    head, m = ex.load_m3(checkpoints / "m3.pt")
    enc_path = ex.export_encoder(encoder, tmp_path / "encoder.onnx", tile_size=TILE)
    m3_path = ex.export_m3(head, 3, 45, m["embedding_size"], tmp_path / "m3.onnx")
    frames = [np.random.default_rng(i).integers(0, 256, (200, 300, 3), dtype=np.uint8)
              for i in range(2)]  # fmt: skip
    method = ex.quantize_encoder(enc_path, tmp_path / "encoder_int8.onnx", frames, s)
    assert method.startswith("static")
    assert ex.quantize_encoder(enc_path, tmp_path / "enc_dyn.onnx", None, s).startswith("dynamic")
    minmax = ex.quantize_encoder(enc_path, tmp_path / "enc_mm.onnx", frames, s, method="minmax")
    assert "minmax" in minmax
    ex.quantize_m3(m3_path, tmp_path / "m3_int8.onnx")
    det = ex.OnnxDetector(tmp_path / "encoder_int8.onnx", tmp_path / "m3_int8.onnx", threads=1)
    dt = np.array([[60.0, 60.0]], dtype=np.float32)
    diff = ex.parity(encoder, head, det, [([_tiles(0), _tiles(1), _tiles(2)], dt)])
    assert diff["max_frame_prob_diff"] < 0.2  # random weights: a loose bound, checks it runs


def test_main_writes_the_report(checkpoints, tmp_path):
    out = tmp_path / "onnx"
    code = ex.main(["--encoder", str(checkpoints / "enc.pt"), "--m3", str(checkpoints / "m3.pt"),
                    "--out", str(out), "--repeats", "1", "--threads", "1"])  # fmt: skip
    assert code == 0
    report = json.loads((out / "export_report.json").read_text())
    assert {"encoder_fp32", "encoder_int8", "m3_fp32", "m3_int8"} <= set(report["files"])
    assert report["parity"]["onnx_fp32"]["max_frame_prob_diff"] < 1e-4
    assert set(report["latency_per_frame_cpu"]) == {
        "pytorch_fp32",
        "onnx_fp32",
        "onnx_int8",
        "onnx_int8_encoder_fp32_m3",
    }


def test_labelled_frame_check_on_a_tiny_sequence(tmp_path):
    from PIL import Image

    torch.manual_seed(1)
    encoder = TileClassifier("resnet10t", pretrained=False)
    head = build_st_model(embedding_size=encoder.embedding_size, n_tiles=45, hidden=32, layers=1)
    enc_path = ex.export_encoder(encoder.eval(), tmp_path / "encoder.onnx", tile_size=224)
    m3_path = ex.export_m3(head.eval(), 3, 45, encoder.embedding_size, tmp_path / "m3.onnx")
    det = ex.OnnxDetector(enc_path, m3_path, threads=1)

    sequence = "20200101_FIRE_aa-n-mobo-c"
    folder = tmp_path / "frames" / sequence
    folder.mkdir(parents=True)
    rng = np.random.default_rng(0)
    for i, offset in enumerate((-120, -60, 0, 60)):
        image = rng.integers(0, 256, (1040, 1856, 3), dtype=np.uint8)
        Image.fromarray(image).save(folder / f"{1577836800 + 60 * i}_{offset:+06d}.jpg")
    splits = tmp_path / "splits.csv"
    splits.write_text(
        f"sequence_id,fire_id,camera_id,split\n{sequence},20200101_FIRE,aa-n-mobo-c,test\n"
    )
    settings = {"tile_size": 224, "overlap": 20, "n_frames": 3}
    out = ex.evaluate_on_frames(
        encoder, head, {"onnx_fp32": det}, tmp_path / "frames", splits, "test", 4, 0.5, settings
    )
    assert out["frames"] == 4
    assert out["onnx_fp32"]["max_abs_diff_vs_pytorch"] < 1e-3
    assert out["onnx_fp32"]["decision_agreement"] == 1.0
