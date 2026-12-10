# Walkable Map（可通行地图构建模块）

## 1. 模块介绍

`walkable_map` 负责将 Minecraft 世界生成模块输出的三维方块数据转换为二维可通行地图，为后续地标提取、原子路线生成和路径规划提供基础数据。

当前世界以超平坦世界为基础，第一版仅支持固定高度的地面导航，不考虑跳跃、游泳、攀爬和多层建筑导航。

本模块采用确定性规则，不依赖生成式 AI。

## 2. 文件结构

```text
walkable_map/
├── config.py          # 扫描范围及路径配置
├── scanner.py         # 读取三维方块数据
├── walkability.py     # 判断位置是否可以通行
├── builder.py         # 构建二维 01 地图
└── README.md          # 模块说明
```

## 3. 输入数据

本模块读取世界生成模块输出的同一地图目录：

```text
world_0001/
├── world/             # Minecraft 世界存档
├── voxels.npz         # 三维方块数据
└── manifest.json      # 世界语义清单
```

### voxels.npz

主要字段：

| 字段 | 含义 |
|---|---|
| grid | 三维方块索引数组，形状为 (X,Y,Z) |
| origin | 世界坐标原点 |
| palette | 方块完整状态调色板 |
| block_names | 方块基础名称 |
| surface_y | 超平坦地表高度 |

### manifest.json

主要读取：

- `world.feet_y`：玩家默认脚部高度。
- `world.surface_y`：地表方块高度。
- `world.bounds`：世界空间边界。
- 其他建筑和道路信息由后续模块使用。

## 4. 核心算法

### 4.1 方块数据读取

通过 NumPy 加载 `voxels.npz`，建立统一的 `VoxelMap` 查询接口。

支持世界坐标与数组下标转换，以及方块名称和方块状态查询。

### 4.2 可通行性判断

对于玩家脚部位置 `(x,y,z)`，检查三个位置：

1. `(x,y-1,z)`：脚下必须存在安全支撑方块。
2. `(x,y,z)`：身体空间必须允许通行。
3. `(x,y+1,z)`：头部空间必须允许通行。

三个条件同时满足，当前位置标记为可通行。

生成地图中的路面按清单识别：格子须位于 `road_network.segments[].bbox_xz` 的闭区间内，地表体素的完整方块状态须与 `world.road_block` 一致。匹配的路面可支撑玩家，仍须检查身体和头部空间。其他地面以及缺少路面声明或路段的旧地图沿用原有支撑白名单。此规则用于固定高度的路网导航，复杂碰撞形状和伤害效果未建模。

### 4.3 二维地图构建

从三维方块数组中提取三个高度层，利用 NumPy 进行批量判断。

最终生成二维矩阵：

- `1`：玩家可以通行。
- `0`：玩家不能通行。

矩阵采用 `grid[z][x]` 的存储方式。

## 5. 输出数据

生成的地图保存在原世界目录：

```text
world_0001/
├── world/
├── voxels.npz
├── manifest.json
└── walkable_map.json
```

输出格式：

```json
{
    "world_id": "world_0001",
    "origin": [0, 5, 0],
    "width": 4,
    "length": 3,
    "grid": [
        [1, 1, 1, 0],
        [1, 0, 1, 1],
        [1, 1, 1, 1]
    ]
}
```

字段说明：

| 字段 | 含义 |
|---|---|
| world_id | 世界唯一标识 |
| origin | 地图对应的世界坐标原点 |
| width | X 方向尺寸 |
| length | Z 方向尺寸 |
| grid | 二维 01 可通行矩阵 |

世界坐标转换：

```python
world_x = x + origin[0]
world_y = origin[1]
world_z = z + origin[2]
```

## 6. 调用方式

```python
from walkable_map.config import WalkableConfig
from walkable_map.builder import generate_walkable_map

config = WalkableConfig(
    map_dir="output/maps/world_0001"
)

data = generate_walkable_map(config)

print("Map size:", data["width"], data["length"])
print("Output:", config.output_path)
```

## 7. 模块接口关系

```text
world_generation
    |
    | voxels.npz
    | manifest.json
    v
walkable_map
    |
    | walkable_map.json
    v
landmark
    |
    v
atomic_route
    |
    v
route
    |
    v
instruction
```

## 8. 当前版本限制

1. 仅支持固定高度的地面导航。
2. 仅考虑四方向移动。
3. 暂不支持跳跃、游泳、攀爬和楼梯。
4. 暂不进行连通区域筛选。
5. 暂不处理复杂方块碰撞形状。
6. 方块白名单需要结合实际使用的建筑模板进一步完善。

## 9. 后续验证

正式接入前需要完成：

- 使用真实世界生成产物进行读取测试。
- 检查世界坐标与数组下标转换。
- 验证建筑墙壁、入口和道路的通行性。
- 检查地图边界和孤立可通行区域。
- 与 Minecraft 实际玩家移动结果进行对照。

本模块只负责生成物理通行性初步判断结果，不负责路线规划和导航指令生成。