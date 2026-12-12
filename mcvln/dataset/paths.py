"""The generated dataset is a sibling of the mcvln package."""

from pathlib import Path

DEFAULT_DATASET = Path(__file__).resolve().parents[2] / "dataset"


def dataset_path(path=None):
    return DEFAULT_DATASET if path is None else Path(path).expanduser().resolve()
