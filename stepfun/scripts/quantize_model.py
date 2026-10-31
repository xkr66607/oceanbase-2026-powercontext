#!/usr/bin/env python3
"""
Optional reproduction of the INT8 weight quantisation.

The model shipped in public/models/.../onnx/model_int8.onnx is the ONNX Runtime
QInt8 artefact published alongside Xenova/bge-small-zh-v1.5. Its configuration
is recorded in quantize_config.json (per-channel, reduce_range=true). This
script runs the same dynamic quantisation from the FP32 graph if you want to
verify the size/quality trade-off yourself.

Install:
    python -m pip install onnx onnxruntime numpy

Run:
    python scripts/quantize_model.py \
      --input .bench-cache/model.onnx \
      --output .bench-cache/model_int8_repro.onnx

Then compare the output size with the bundled 23,903,394-byte INT8 file. Exact
byte counts can differ slightly between ONNX Runtime versions.
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from onnxruntime.quantization import QuantType, quantize_dynamic


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True, help="FP32 ONNX graph")
    parser.add_argument("--output", type=Path, required=True, help="INT8 output path")
    args = parser.parse_args()

    if not args.input.exists():
        raise SystemExit(f"Input does not exist: {args.input}")
    args.output.parent.mkdir(parents=True, exist_ok=True)

    quantize_dynamic(
        model_input=str(args.input),
        model_output=str(args.output),
        per_channel=True,
        reduce_range=True,
        weight_type=QuantType.QInt8,
    )

    before = args.input.stat().st_size
    after = args.output.stat().st_size
    print(f"FP32: {before:,} bytes ({before / 1024 / 1024:.2f} MiB)")
    print(f"INT8: {after:,} bytes ({after / 1024 / 1024:.2f} MiB)")
    print(f"compression ratio: {before / after:.3f}x")
    print(f"sha256: {sha256(args.output)}")
    print("Validate quality with: npm run bench:quality (after wiring this file in).")


if __name__ == "__main__":
    main()