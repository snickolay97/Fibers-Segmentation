"""Verify actual CUDA kernels in the optional SAM worker, without model weights."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.metadata
import json
from pathlib import Path
import platform
import sys
import time


def probe(result: dict) -> None:
    import torch
    import torchvision

    result.update({
        "python": sys.version,
        "executable": sys.executable,
        "platform": platform.platform(),
        "torch": torch.__version__,
        "torchvision": torchvision.__version__,
        "cuda_runtime": torch.version.cuda,
        "cudnn": torch.backends.cudnn.version(),
        "cuda_available": torch.cuda.is_available(),
    })
    if not result["cuda_available"]:
        raise RuntimeError(
            "CUDA is unavailable in this worker. Install the CUDA worker and check the NVIDIA driver. "
            f"torch={torch.__version__}, runtime={torch.version.cuda}"
        )

    device = torch.device("cuda:0")
    props = torch.cuda.get_device_properties(device)
    result.update(
        device=str(device),
        gpu=props.name,
        total_memory_bytes=props.total_memory,
        capability=list(torch.cuda.get_device_capability(device)),
        compiled_architectures=torch.cuda.get_arch_list(),
        bf16_supported=torch.cuda.is_bf16_supported(),
    )
    started = time.perf_counter()
    with torch.inference_mode():
        # Small exact inputs exercise cuBLAS, cuDNN and torchvision CUDA kernels.
        values = torch.arange(64 * 64, dtype=torch.float32).reshape(64, 64) / 4096
        expected = values @ values.T
        actual = values.to(device) @ values.to(device).T
        torch.testing.assert_close(actual.cpu(), expected, rtol=1e-4, atol=1e-4)

        image = torch.arange(64 * 64, dtype=torch.float32).reshape(1, 1, 64, 64) / 4096
        kernel = torch.ones((1, 1, 3, 3), dtype=torch.float32)
        expected_conv = torch.nn.functional.conv2d(image, kernel)
        actual_conv = torch.nn.functional.conv2d(image.to(device), kernel.to(device))
        torch.testing.assert_close(actual_conv.cpu(), expected_conv, rtol=1e-4, atol=1e-4)

        boxes = torch.tensor([[0, 0, 10, 10], [1, 1, 9, 9], [20, 20, 30, 30]],
                             dtype=torch.float32, device=device)
        scores = torch.tensor([0.9, 0.8, 0.7], device=device)
        kept = torchvision.ops.nms(boxes, scores, 0.5).cpu().tolist()
        if kept != [0, 2]:
            raise RuntimeError(f"Unexpected CUDA NMS result: {kept}")
        torch.cuda.synchronize(device)

    result["checks"] = ["cuda_matmul_matches_cpu", "cuda_conv2d_matches_cpu", "torchvision_cuda_nms"]
    result["kernel_check_seconds"] = round(time.perf_counter() - started, 4)
    result["packages"] = {}
    for package in ("micro_sam", "SAM-2", "numpy", "Pillow", "pydantic"):
        try:
            result["packages"][package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            result["packages"][package] = None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional JSON report destination")
    args = parser.parse_args()
    result = {"checked_at_utc": datetime.now(timezone.utc).isoformat()}
    try:
        probe(result)
        result["status"] = "passed"
        exit_code = 0
    except Exception as exc:
        result.update(status="failed", error=f"{type(exc).__name__}: {exc}")
        exit_code = 1
    content = json.dumps(result, ensure_ascii=False, indent=2)
    print(content)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content + "\n", encoding="utf-8")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
