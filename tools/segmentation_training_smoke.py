"""Exercise decoder training, checkpoint persistence and real SAM inference on synthetic TIFFs."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PROFILES = {"vit_b": "sam_vit_b_01ec64.pth", "vit_b_lm": "vit_b_lm.pt"}


def file_hash(path):
    with path.open("rb") as reader:
        return hashlib.file_digest(reader, "sha256").hexdigest()


def fixture_pixels(index):
    """Generate offset elliptical rings with known holes on a non-square native canvas."""
    rng = np.random.default_rng(400 + index)
    height, width = 1112, 1304
    cy, cx = 320 + 80 * index, 785 - 65 * index
    y, x = np.ogrid[:height, :width]
    d = ((x - cx) / (100 + 7 * index)) ** 2 + ((y - cy) / (67 + 3 * index)) ** 2
    target = (d < 1) & (d > .20)
    view = rng.integers(9, 26, (height, width), dtype=np.uint8)
    view[target] += 125 + 5 * index
    native = view if index % 2 else view.astype(np.uint16) * 257
    return native, target, (cx, cy)


def build_fixture(home):
    import tifffile

    from src.desktop.project import Project
    from src.desktop.segmentation_snapshot import build_snapshot, load_sample, load_snapshot
    from src.desktop.service import add_sources
    from src.desktop.training_annotations import AnnotationSession
    from src.desktop.training_editor import read_annotation_region

    project = Project.create(home / "project" / "project.json")
    inputs = home / "synthetic_tiffs"
    inputs.mkdir()
    expected = {}
    for index in range(4):
        image, mask, center = fixture_pixels(index)
        path = inputs / f"fixture_{index}.tif"
        tifffile.imwrite(path, image)
        source = add_sources(project, [path])[0]
        source["experiment_id"] = f"synthetic_experiment_{index}"
        project.save()
        target = dict(kind="source", id=source["id"])
        bounds = [0, 0, image.shape[1], image.shape[0]]
        session = AnnotationSession(*read_annotation_region(project, target, 0, 0, bounds))
        session.create_object(mask=mask)
        # A small ignored strip exercises the known mask even for complete regions.
        session.paint([(16, 18), (16, 44)], 5, target="ignore")
        session.confirm_shape()
        session.set_shape_complete(True)
        session.save(project)
        expected[hashlib.sha256(image.tobytes()).hexdigest()] = (mask, center)
    snapshot = home / "snapshot"
    build_snapshot(project, snapshot, seed=42)
    manifest = load_snapshot(snapshot)
    if len(manifest["samples"]) != 4 or manifest["split_mode"] != "source_holdout":
        raise RuntimeError("Expected four independent synthetic groups with a held-out split.")
    for record in manifest["samples"]:
        sample = load_sample(snapshot, record)
        if record["class_id"] is not None:
            raise RuntimeError("A geometry-only target acquired a semantic class label.")
        target, center = expected[hashlib.sha256(sample["image"].tobytes()).hexdigest()]
        cx, cy = center
        if not np.array_equal(target, sample["target"]) or target[cy, cx] or not sample["known"][cy, cx]:
            raise RuntimeError("The exact ring pixels or reviewed hole did not survive the snapshot.")
        if sample["known"][30, 16]:
            raise RuntimeError("Ignored pixels appeared as known background.")
    return manifest


def checkpoint_changes(base, candidate):
    import torch

    before = torch.load(base, map_location="cpu", weights_only=True)
    after = torch.load(candidate, map_location="cpu", weights_only=True)
    if before.keys() != after.keys():
        raise RuntimeError("Candidate tensor names differ from the parent model.")
    changed = []
    max_delta = 0.
    for name, value in before.items():
        if value.dtype != after[name].dtype or value.shape != after[name].shape:
            raise RuntimeError(f"Checkpoint tensor geometry or precision changed: {name}")
        if torch.equal(value, after[name]):
            continue
        if not name.startswith("mask_decoder."):
            raise RuntimeError(f"A frozen tensor changed: {name}")
        changed.append(name)
        max_delta = max(max_delta, (value - after[name]).abs().max().item())
    if not changed or not np.isfinite(max_delta) or max_delta <= 0:
        raise RuntimeError("No finite decoder update was observed.")
    return dict(changed_names=sorted(changed), changed_decoder_tensors=len(changed),
                frozen_tensors_verified=sum(not k.startswith("mask_decoder.") for k in before),
                max_absolute_decoder_change=max_delta)


def reload_and_compare(snapshot, profile, base, candidate, inference_python, work, device):
    import torch
    from src.desktop.sam_backend import SamJob, SamModel, SamRequest, prepare_image
    from src.desktop.segmentation_snapshot import load_sample, load_snapshot
    from src.desktop.segmentation_trainer import load_predictor, predict_sample

    changes = checkpoint_changes(base, candidate)
    manifest = load_snapshot(snapshot)
    rec = next(record for record in manifest["samples"] if record["split"] == "test")
    sample = load_sample(snapshot, rec)
    points = rec["points"]
    image = sample["image"]
    rgb, _ = prepare_image(image)
    predictor = load_predictor(candidate, profile, device, train_decoder=False)
    predictor.set_image(rgb)
    direct, _, _ = predictor.predict(point_coords=np.array([p[:2] for p in points], np.float32),
                                      point_labels=np.array([p[2] for p in points]), multimask_output=False)
    with torch.no_grad():
        logits, _ = predict_sample(predictor, image, points)
        adapter_mask = (logits > 0).detach().cpu().numpy()
    del predictor
    expected = direct[0] & sample["valid"]
    experiment = rec["experiment_id"]
    index = int(experiment.removeprefix("synthetic_experiment_"))
    _, _, (cx, cy) = fixture_pixels(index)
    if sample["target"][cy, cx] or not sample["known"][cy, cx]:
        raise RuntimeError("Held-out fixture lost its reviewed interior hole.")
    if not np.array_equal(expected, adapter_mask & sample["valid"]):
        raise RuntimeError("The training adapter and ordinary interactive predictor disagree on native pixels.")
    # Exclude one predicted foreground pixel so the worker must retain both mask domains.
    foreground = np.flatnonzero(expected)
    if not foreground.size:
        raise RuntimeError("Empty prediction for the held-out synthetic ring.")
    display_valid = sample["valid"].copy()
    display_valid.flat[foreground[0]] = False
    visible = direct[0] & display_valid
    model = SamModel("micro_sam", profile, str(candidate), device, python=str(inference_python))
    request = SamRequest(image, display_valid, dict(source_id=rec["id"], channel=0, plane=0), points)
    elapsed = []
    for index in range(2):
        started = time.monotonic()
        job = SamJob(model, request, work / f"reloaded_worker_{index + 1}")
        try:
            while (result := job.poll()) is None:
                if time.monotonic() - started > 300:
                    raise TimeoutError("Timed out waiting for the real inference worker.")
                time.sleep(.02)
            elapsed.append(time.monotonic() - started)
            if not result.is_current(model, request) or len(result.masks) != 1:
                raise RuntimeError("Worker returned a stale result or unexpected number of proposals.")
            if (result.provenance.get("mask_domain") != "native_before_validity" or result.raw_masks is None
                    or not np.array_equal(result.raw_masks[0], direct[0]) or not np.array_equal(result.masks[0], visible)
                    or result.provenance["clipped_invalid_pixels"] != int(np.count_nonzero(direct[0] & ~display_valid))):
                raise RuntimeError("The reloaded worker lost the raw or display mask for native pixels.")
            if result.provenance["reviewed"] or result.provenance["execution"]["actual_device"].split(":")[0] != device:
                raise RuntimeError("Wrong review state or execution device.")
        finally:
            if job.process.poll() is None:
                job.cancel()
    return dict(**changes, native_shape=list(image.shape), native_dtype=str(image.dtype),
                native_adapter_matches_inference=True, exact_worker_reloads=2,
                held_out_hole_center_xy=[cx, cy], prediction_filled_hole_center=bool(expected[cy, cx]),
                native_mask_sha256=hashlib.sha256(expected.tobytes()).hexdigest(),
                visible_mask_sha256=hashlib.sha256(visible.tobytes()).hexdigest(),
                clipped_foreground_pixels=int(np.count_nonzero(expected & ~display_valid)),
                worker_mask_domain="native_before_validity",
                foreground_pixels=int(expected.sum()), worker_elapsed_seconds=elapsed)


def run_profiles(home, profile, inference_python, device):
    import platform
    import torch
    from src.desktop.sam_worker import _sam1_library
    from src.desktop.segmentation_trainer import run_training

    work = home / profile
    work.mkdir()
    base = ROOT / ".sam-models" / PROFILES[profile]
    parent_hash = file_hash(base)
    config = dict(device=device, epochs=1, learning_rate=.0001, patience=1, seed=42)
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    started = time.monotonic()
    training = run_training(home / "snapshot", base, profile, work / "training", config,
                            cancelled=lambda: False, progress=lambda event: print(event, flush=True))
    if device == "cuda":
        torch.cuda.synchronize()
    elapsed = time.monotonic() - started
    peak = torch.cuda.max_memory_allocated() if device == "cuda" else None
    candidate = work / "training" / "candidate.pth"
    checked = reload_and_compare(home / "snapshot", profile, base, candidate, inference_python, work, device)
    if file_hash(base) != parent_hash or file_hash(candidate) != training["candidate_sha256"]:
        raise RuntimeError("The base or candidate checkpoint changed during verification.")
    report = dict(synthetic=True, profile=profile, scientific_accuracy_evaluated=False,
                  parent_sha256=parent_hash, candidate_sha256=training["candidate_sha256"],
                  training_elapsed_seconds=round(elapsed, 3), training_peak_allocated_bytes=peak,
                  device=device, gpu=torch.cuda.get_device_name() if device == "cuda" else None,
                  python=sys.version, platform=platform.platform(), torch=torch.__version__,
                  config=config, **_sam1_library(), **checked)
    (work / "smoke.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {profile}: {work / 'smoke.json'}", flush=True)


def build_trace_fixture(home):
    import cv2
    import tifffile
    from src.desktop.project import Project
    from src.desktop.segmentation_snapshot import build_snapshot
    from src.desktop.segmentation_split import split_by_trace
    from src.desktop.service import add_sources
    from src.desktop.training_annotations import AnnotationSession
    from src.desktop.training_editor import read_annotation_region

    project = Project.create(home / "project/project.json")
    stroke = np.zeros((240, 360), np.uint8)
    trace = [(50, 35), (295, 204)]
    cv2.line(stroke, *trace, 1, 9)
    cv2.line(stroke, (47, 198), (309, 47), 1, 9)
    parent_mask = stroke.astype(bool)
    path = home / "crossing.tif"
    tifffile.imwrite(path, np.uint16(1200) + stroke.astype(np.uint16) * 16000)
    source = add_sources(project, [path])[0]
    session = AnnotationSession(*read_annotation_region(project, dict(kind="source", id=source["id"]),
                                                         0, 0, [0, 0, 360, 240]))
    parent = session.create_object(mask=parent_mask)
    parent_version = session.save(project)
    parent_hash = file_hash(parent_version / "masks.npz")
    masks, geometry = split_by_trace(parent_mask, trace, width=13)
    children = session.replace_objects([parent], masks, operation="split", geometry=geometry)
    for child in children:
        session.select(child)
        session.confirm_shape()
    session.save(project)
    manifest = build_snapshot(project, home / "snapshot", seed=42)
    original = AnnotationSession.load(parent_version).objects[parent]["mask"]
    if (not np.array_equal(original, parent_mask) or not np.array_equal(masks[0] | masks[1], parent_mask)
            or (masks[0] & masks[1]).any() or file_hash(parent_version / "masks.npz") != parent_hash
            or len(manifest["samples"]) != 2):
        raise RuntimeError("The split changed its parent or failed to produce two reviewed instances.")
    (home / "split.json").write_text(json.dumps(dict(parent_mask_archive_sha256=parent_hash, trace=geometry,
        parent_foreground=int(parent_mask.sum()), child_foregrounds=[int(mask.sum()) for mask in masks],
        parent_unchanged=True), indent=2) + "\n", encoding="utf8")


def verify_trace_backward(home, device):
    import torch
    from src.desktop.segmentation_snapshot import load_sample, load_snapshot
    from src.desktop.segmentation_trainer import load_predictor, masked_loss, predict_sample

    snapshot = home / "snapshot"
    manifest = load_snapshot(snapshot)
    row = manifest["samples"][0]
    sample = load_sample(snapshot, row)
    (px, py, pos), (nx, ny, neg) = row["points"]
    if (pos != 1 or neg != 0 or not sample["target"][py, px] or not sample["sibling"][ny, nx]
            or not sample["known"][ny, nx] or len(row["reviewed_sibling_ids"]) != 1):
        raise RuntimeError("Expected a reviewed target and a known negative on its split sibling.")
    model = load_predictor(ROOT / ".sam-models" / PROFILES["vit_b_lm"], "vit_b_lm", device)
    logits, _ = predict_sample(model, sample["image"], row["points"])
    loss = masked_loss(logits, sample["target"], sample["known"])
    loss.backward()
    norm = float(torch.nn.utils.clip_grad_norm_(model.model.mask_decoder.parameters(), float("inf"), error_if_nonfinite=True))
    if norm <= 0 or any(p.grad is not None for n, p in model.model.named_parameters() if not n.startswith("mask_decoder.")):
        raise RuntimeError("Expected finite decoder-only gradients.")
    result = dict(profile="vit_b_lm", device=device, dataset_sha256=manifest["dataset_sha256"],
                  sample_id=row["id"], points=row["points"], known_pixels=int(sample["known"].sum()),
                  loss=loss.item(), decoder_gradient_l2=norm, frozen_encoder_gradients=0, optimizer_steps=0)
    (home / "backward.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print(json.dumps(result))


def _interpreter(parser, path):
    # Preserve the virtual environment path even when its interpreter is a symlink.
    path = path.absolute()
    if (not path.is_file() or not os.access(path, os.X_OK)
            or (os.name == "nt" and path.suffix.lower() != ".exe")):
        parser.error(f"Select an executable Python interpreter: {path}")
    return path


def _run_training(python, output, device, *options):
    subprocess.run(  # noqa: S603 - Explicit interpreter, this script and parsed options are separate arguments without a shell.
        [str(python), "-B", str(Path(__file__).resolve()), str(output), "--device", device, *options],
        check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New synthetic workspace (existing data cannot be overwritten).")
    parser.add_argument("--training-python", type=Path, default=ROOT / ".seg-training-env/Scripts/python.exe")
    parser.add_argument("--inference-python", type=Path, default=ROOT / ".sam-gpu-env/Scripts/python.exe")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cuda")
    parser.add_argument("--profiles", choices=tuple(PROFILES), nargs="+", default=list(PROFILES))
    parser.add_argument("--verify-profile", choices=tuple(PROFILES), help=argparse.SUPPRESS)
    parser.add_argument("--trace-split", action="store_true", help="Trace a synthetic crossing and run one decoder backward pass.")
    parser.add_argument("--trace-backward", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    output = args.output.resolve()
    if args.verify_profile:
        run_profiles(output, args.verify_profile, _interpreter(parser, args.inference_python), args.device)
        return
    if args.trace_backward:
        verify_trace_backward(output, args.device)
        return
    training = _interpreter(parser, args.training_python)
    if args.trace_split:
        output.mkdir(parents=True, exist_ok=False)
        build_trace_fixture(output)
        _run_training(training, output, args.device, "--trace-backward")
        return
    inference = _interpreter(parser, args.inference_python)
    for profile in args.profiles:
        if not (ROOT / ".sam-models" / PROFILES[profile]).is_file():
            parser.error(f"Missing local base for {profile} in .sam-models.")
    output.mkdir(parents=True, exist_ok=False)
    manifest = build_fixture(output)
    for profile in args.profiles:
        _run_training(training, output, args.device, "--verify-profile", profile,
                      "--inference-python", str(inference))
    print(f"Verified synthetic snapshot {manifest['dataset_sha256']} with {len(manifest['samples'])} instances.")


if __name__ == "__main__":
    main()
