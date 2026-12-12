"""Run Day 1 acquisition and inspection from any working directory."""

import argparse
from collections import Counter
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.acquisition.download_datasets import download_all, load_sources
from src.acquisition.inspect_datasets import inspect_all


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Inspect local sources without network access.")
    args = parser.parse_args()
    config = yaml.safe_load((ROOT / "configs/config.yaml").read_text(encoding="utf-8"))
    sources = load_sources(ROOT / "configs/data_sources.yaml")
    manifest = download_all(ROOT, config, sources, offline=args.offline)
    profiles = inspect_all(ROOT, config, sources, manifest)
    for status, count in sorted(Counter(profile["status"] for profile in profiles).items()):
        print(f"{status}: {count}")
    for profile in profiles:
        if profile.get("inspection_error"):
            print(f"Inspection failed for {profile['id']}: {profile['inspection_error']}", file=sys.stderr)
    print(f"Day 1 acquisition and inspection outputs: {config['paths']['day1']}")
    return int(any(profile.get("inspection_error") or profile["status"] in {"failed", "invalid_local"}
                   for profile in profiles))


if __name__ == "__main__":
    raise SystemExit(main())
