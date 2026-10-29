import struct
from pathlib import Path

import pytest


def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        byte, n = n & 0x7F, n >> 7
        out.append(byte | 0x80 if n else byte)
        if not n:
            return bytes(out)


def _field(number: int, payload: bytes) -> bytes:
    """Length-delimited protobuf field."""
    return _varint(number << 3 | 2) + _varint(len(payload)) + payload


def encode_example(features: dict[str, list[float] | list[int]]) -> bytes:
    """Serialize a tf.train.Example: floats as FloatList (2), ints as Int64List (3)."""
    entries = b""
    for key, values in features.items():
        if all(isinstance(v, int) for v in values):
            feature = _field(3, _field(1, b"".join(_varint(v) for v in values)))
        else:
            feature = _field(2, _field(1, struct.pack(f"<{len(values)}f", *values)))
        entries += _field(1, _field(1, key.encode()) + _field(2, feature))
    return _field(1, entries)


def write_tfrecord(path: Path, records: list[bytes]) -> Path:
    with open(path, "wb") as f:
        for record in records:
            f.write(struct.pack("<QI", len(record), 0))
            f.write(record)
            f.write(b"\0\0\0\0")
    return path


@pytest.fixture
def ndws_record() -> bytes:
    return encode_example(
        {"elevation": [1.0, 2.0], "vs": [3.5], "PrevFireMask": [0, 1], "FireMask": [1, 1]}
    )
