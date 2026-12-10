"""可通行地图配置。"""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WalkableConfig:
    """可通行地图构建配置。"""

    map_dir: str | Path

    @property
    def voxels_path(self) -> Path:
        return Path(self.map_dir) / "voxels.npz"

    @property
    def manifest_path(self) -> Path:
        return Path(self.map_dir) / "manifest.json"

    @property
    def output_path(self) -> Path:
        return Path(self.map_dir) / "walkable_map.json"