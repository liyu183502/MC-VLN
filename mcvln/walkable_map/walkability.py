"""超平坦世界的地面通行性判断。"""

import numpy as np

from .scanner import VoxelMap


# 可以安全支撑玩家的方块
SUPPORT_BLOCKS = {
    "minecraft:grass_block",
    "minecraft:grass_path",
    "minecraft:dirt",
    "minecraft:coarse_dirt",
    "minecraft:podzol",
    "minecraft:stone",
    "minecraft:cobblestone",
    "minecraft:mossy_cobblestone",
    "minecraft:stone_bricks",
    "minecraft:bricks",
    "minecraft:sandstone",
    "minecraft:red_sandstone",
    "minecraft:oak_planks",
    "minecraft:spruce_planks",
    "minecraft:birch_planks",
    "minecraft:jungle_planks",
    "minecraft:acacia_planks",
    "minecraft:dark_oak_planks",
}


# 不会阻碍玩家行走的方块
CLEAR_BLOCKS = {
    "minecraft:air",
    "minecraft:cave_air",
    "minecraft:void_air",
    "minecraft:grass",
    "minecraft:tall_grass",
    "minecraft:fern",
    "minecraft:large_fern",
}


def is_support(block_name: str) -> bool:
    """判断方块是否能够安全支撑玩家。"""
    return block_name in SUPPORT_BLOCKS


def is_clear(block_name: str) -> bool:
    """判断方块是否允许玩家经过。"""
    return block_name in CLEAR_BLOCKS


def is_walkable(
    voxel_map: VoxelMap,
    position: tuple[int, int, int],
) -> bool:
    """判断指定世界坐标是否可以通行。"""

    x, y, z = position

    if y != voxel_map.feet_y:
        return False

    below = (x, y - 1, z)
    feet = (x, y, z)
    head = (x, y + 1, z)

    if not all(
        voxel_map.in_bounds(p)
        for p in (below, feet, head)
    ):
        return False

    ix, _, iz = voxel_map.world_to_index(position)
    return (
        (is_support(voxel_map.get_block_name(below)) or bool(voxel_map.road_surface_xz[ix, iz]))
        and is_clear(voxel_map.get_block_name(feet))
        and is_clear(voxel_map.get_block_name(head))
    )


def build_palette_masks(
    voxel_map: VoxelMap,
) -> tuple[np.ndarray, np.ndarray]:
    """预处理调色板中的支撑属性和通行属性。"""

    support = np.array([
        is_support(name)
        for name in voxel_map.block_names
    ], dtype=bool)

    clear = np.array([
        is_clear(name)
        for name in voxel_map.block_names
    ], dtype=bool)

    return support, clear