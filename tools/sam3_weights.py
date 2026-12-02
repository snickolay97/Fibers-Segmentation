"""Install the official facebook/sam3 image tracker snapshot using local Hub credentials."""

import argparse
import hashlib
import sys
from pathlib import Path


REPOSITORY = "facebook/sam3"
REVISION = "3c879f39826c281e95690f02c7821c4de09afae7"
# Git blob IDs from the Hub tree at REVISION. The weight's Git blob is an LFS pointer.
FILES = {
    "config.json": (25843, "3e600e765b0f1b4c52680aed9ad242c9a90f7ed1"),
    "processor_config.json": (1712, "9d3bd6df8a54852cd56087a3ae019cce051de2b2"),
    "model.safetensors": (3439938512, "73db27738f64ada2822e1798a378e3e7321811b1"),
}


def verified(path, size, git_oid):
    if not path.is_file() or path.stat().st_size != size:
        return False
    if path.name == "model.safetensors":
        sha256 = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(4 * 1024**2), b""):
                sha256.update(chunk)
        content = f"version https://git-lfs.github.com/spec/v1\noid sha256:{sha256.hexdigest()}\nsize {size}\n".encode()
    else:
        content = path.read_bytes()
    blob = f"blob {len(content)}\0".encode() + content
    return hashlib.sha1(blob).hexdigest() == git_oid


def install(destination):
    from filelock import FileLock
    from huggingface_hub import hf_hub_download

    destination = destination.resolve()
    staging = destination / ".download"
    staging.mkdir(parents=True, exist_ok=True)
    with FileLock(staging / "install.lock"):
        for name, (size, oid) in FILES.items():
            installed = destination / name
            if installed.exists():
                if verified(installed, size, oid):
                    continue
                raise ValueError(f"Existing file differs from the pinned release: {installed}. "
                                 "Choose a separate destination or move the file before retrying.")
            # The Hub resumes interrupted transfers under staging/.cache. A completed
            # but corrupt staging file needs a fresh download even if its metadata matches.
            staged = staging / name
            if not verified(staged, size, oid):
                hf_hub_download(REPOSITORY, name, revision=REVISION, local_dir=staging,
                                endpoint="https://huggingface.co", force_download=staged.exists())
                if not verified(staged, size, oid):
                    raise ValueError(f"Integrity check failed for {name}. Run the download again.")
            staged.replace(installed)
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="Snapshot folder, usually .sam-models/sam3")
    args = parser.parse_args(argv)
    try:
        from huggingface_hub.errors import GatedRepoError
    except ImportError:
        parser.exit(1, "Run this tool with the SAM 3 worker installed by tools/install_sam3.ps1.\n")
    try:
        installed = install(args.destination)
    except GatedRepoError:
        parser.exit(1, "Access to facebook/sam3 requires approval at https://huggingface.co/facebook/sam3. "
                    "After approval, sign in locally with 'hf auth login' and rerun this command.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"SAM 3 download failed: {error}\n")
    print(f"Verified {REPOSITORY} at revision {REVISION} in {installed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
