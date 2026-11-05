"""Minimal TFRecord reader (no TensorFlow dependency).

A TFRecord file is a sequence of frames: uint64 length, uint32 masked CRC of the length,
`length` bytes of data, uint32 masked CRC of the data. NDWS stores one serialized
`tf.train.Example` per frame. CRCs are not verified here.
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from pathlib import Path

import numpy as np

_HEADER = struct.Struct("<QI")
_FOOTER_SIZE = 4

# Protobuf wire types
_VARINT, _FIXED64, _LENGTH_DELIMITED, _FIXED32 = 0, 1, 2, 5


def iter_records(path: str | Path) -> Iterator[bytes]:
    """Yield the raw bytes of every record in a TFRecord file."""
    with open(path, "rb") as f:
        while header := f.read(_HEADER.size):
            if len(header) < _HEADER.size:
                raise ValueError(f"{path}: truncated record header")
            (length, _) = _HEADER.unpack(header)
            data = f.read(length)
            footer = f.read(_FOOTER_SIZE)
            if len(data) < length or len(footer) < _FOOTER_SIZE:
                raise ValueError(f"{path}: truncated record")
            yield data


def count_records(path: str | Path) -> int:
    """Count records by reading only the frame headers."""
    path = Path(path)
    size = path.stat().st_size
    count = 0
    with open(path, "rb") as f:
        while f.tell() < size:
            header = f.read(_HEADER.size)
            if len(header) < _HEADER.size:
                raise ValueError(f"{path}: truncated record header")
            (length, _) = _HEADER.unpack(header)
            end = f.tell() + length + _FOOTER_SIZE
            if end > size:
                raise ValueError(f"{path}: truncated record")
            f.seek(end)
            count += 1
    return count


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    result, shift = 0, 0
    while True:
        if pos >= len(buf):
            raise ValueError("truncated varint")
        byte = buf[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7


def _iter_fields(buf: bytes) -> Iterator[tuple[int, int, bytes | int]]:
    """Yield (field number, wire type, value) for each field of a protobuf message."""
    pos = 0
    while pos < len(buf):
        tag, pos = _read_varint(buf, pos)
        field, wire_type = tag >> 3, tag & 0x7
        if wire_type == _VARINT:
            value, pos = _read_varint(buf, pos)
        elif wire_type == _LENGTH_DELIMITED:
            length, pos = _read_varint(buf, pos)
            value, pos = buf[pos : pos + length], pos + length
        elif wire_type == _FIXED64:
            value, pos = buf[pos : pos + 8], pos + 8
        elif wire_type == _FIXED32:
            value, pos = buf[pos : pos + 4], pos + 4
        else:
            raise ValueError(f"unsupported protobuf wire type {wire_type}")
        if pos > len(buf):
            raise ValueError("truncated protobuf message")
        yield field, wire_type, value


def _iter_feature_entries(record: bytes) -> Iterator[tuple[str, bytes]]:
    """Yield (name, serialized Feature) for each entry of a `tf.train.Example`.

    Example { Features features = 1; }  Features { map<string, Feature> feature = 1; }
    A map entry is a message with the key in field 1 and the value in field 2.
    """
    for field, wire_type, features in _iter_fields(record):
        if field != 1 or wire_type != _LENGTH_DELIMITED:
            continue
        for entry_field, entry_type, entry in _iter_fields(features):
            if entry_field != 1 or entry_type != _LENGTH_DELIMITED:
                continue
            key, value = None, b""
            for item_field, item_type, item in _iter_fields(entry):
                if item_type != _LENGTH_DELIMITED:
                    continue
                if item_field == 1:
                    key = item.decode("utf-8")
                elif item_field == 2:
                    value = item
            if key is not None:
                yield key, value


def example_feature_keys(record: bytes) -> list[str]:
    """Return the sorted feature names of a serialized `tf.train.Example`."""
    return sorted(key for key, _ in _iter_feature_entries(record))


def _decode_float_list(message: bytes) -> np.ndarray:
    chunks = []
    for field, _, value in _iter_fields(message):
        if field != 1:
            continue
        # Packed (length-delimited) or unpacked (fixed32): both are little-endian floats.
        chunks.append(np.frombuffer(value, dtype="<f4"))
    return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


def _decode_int64_list(message: bytes) -> np.ndarray:
    values = []
    for field, wire_type, value in _iter_fields(message):
        if field != 1:
            continue
        if wire_type == _VARINT:
            values.append(value)
            continue
        pos = 0
        while pos < len(value):
            number, pos = _read_varint(value, pos)
            values.append(number)
    # Varints encode negative int64 values in two's complement.
    return np.array(values, dtype=np.uint64).view(np.int64)


def parse_example(record: bytes) -> dict[str, np.ndarray]:
    """Decode a serialized `tf.train.Example` with float or int64 features into arrays.

    Feature { oneof kind { BytesList bytes_list = 1; FloatList float_list = 2;
    Int64List int64_list = 3; } }. Bytes features are not supported.
    """
    arrays = {}
    for key, feature in _iter_feature_entries(record):
        array = None
        for field, wire_type, value in _iter_fields(feature):
            if wire_type != _LENGTH_DELIMITED:
                continue
            if field == 2:
                array = _decode_float_list(value)
            elif field == 3:
                array = _decode_int64_list(value)
            elif field == 1:
                raise ValueError(f"feature {key!r}: bytes features are not supported")
        arrays[key] = np.zeros(0, dtype=np.float32) if array is None else array
    return arrays
