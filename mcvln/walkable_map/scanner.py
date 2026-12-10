"""读取世界体素数据，提供方块查询接口。"""

import json
from dataclasses import dataclass

import numpy as np

from .config import WalkableConfig


@dataclass
class VoxelMap:
    """世界体素数据。"""

    grid: np.ndarray
    origin: tuple[int, int, int]
    palette: np.ndarray
    block_names: np.ndarray
    surface_y: int
    manifest: dict

    @property
    def shape(self) -> tuple[int, int, int]:
        return self.grid.shape

    @property
    def feet_y(self) -> int:
        return int(self.manifest["world"]["feet_y"])

    def world_to_index(self, position: tuple[int, int, int]):
        """将世界坐标转换为数组下标。"""
        x, y, z = position
        ox, oy, oz = self.origin

        return x - ox, y - oy, z - oz

    def in_bounds(self, position: tuple[int, int, int]) -> bool:
        """判断坐标是否位于地图范围内。"""
        x, y, z = self.world_to_index(position)
        sx, sy, sz = self.shape

        return 0 <= x < sx and 0 <= y < sy and 0 <= z < sz

    def get_block_index(self, position: tuple[int, int, int]) -> int:
        """获取方块的调色板索引。"""
        if not self.in_bounds(position):
            raise IndexError(f"Position outside voxel bounds: {position}")

        x, y, z = self.world_to_index(position)
        return int(self.grid[x, y, z])

    def get_block(self, position: tuple[int, int, int]) -> str:
        """获取完整方块状态。"""
        return str(self.palette[self.get_block_index(position)])

    def get_block_name(self, position: tuple[int, int, int]) -> str:
        """获取方块基础名称。"""
        return str(self.block_names[self.get_block_index(position)])


def load_voxel_map(config: WalkableConfig) -> VoxelMap:
    """加载世界生成模块输出的数据。"""

    with np.load(config.voxels_path, allow_pickle=False) as data:
        grid = data["grid"]
        origin = tuple(map(int, data["origin"]))
        palette = data["palette"]
        block_names = data["block_names"]
        surface_y = int(data["surface_y"])

    with open(config.manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    # 检查体素数据格式
    if grid.ndim != 3 or grid.size == 0:
        raise ValueError("Invalid voxel grid")

    if grid.dtype != np.uint16:
        raise ValueError("Invalid voxel grid dtype")

    if len(origin) != 3:
        raise ValueError("Invalid voxel origin")

    if palette.ndim != 1 or block_names.shape != palette.shape:
        raise ValueError("Invalid palette")

    if len(palette) == 0 or palette[0] != "minecraft:air":
        raise ValueError("Invalid air index")

    if int(grid.max()) >= len(palette):
        raise ValueError("Palette index out of bounds")

    # 检查两个文件的地面高度是否一致
    world = manifest["world"]

    if surface_y != world["surface_y"]:
        raise ValueError("Inconsistent surface height")

    if world["feet_y"] != surface_y + 1:
        raise ValueError("Invalid feet height")

    return VoxelMap(
        grid=grid,
        origin=origin,
        palette=palette,
        block_names=block_names,
        surface_y=surface_y,
        manifest=manifest,
    )