# Generation（世界生成模块）

`generation` 模块负责为 MC-VLN 离线生成确定性的 Minecraft Java 1.16.5 随机地图数据包。模块内置从 1.16.5 原版 JAR 预提取的 866 个结构 NBT 与 296 个建筑/地标/装饰候选索引（`generation/output/`），无需启动 Java 游戏引擎即可直接通过单一内存三维体素画布（`VoxelCanvas`）同源导出：

- `world/`：Minecraft 1.16.5 标准 Anvil 世界存档（`level.dat` + `region/*.mca`，`DataVersion = 2586`），可直接传入模拟器 `FileWorldGenerator`
- `voxels.npz`：与存档逐体素一致的三维方块数组（`grid`、`origin`、`palette`、`block_names`、`surface_y`），供下游 `walkable_map` 直接加载
- `manifest.json`：世界边界、出生点、建筑实例、世界坐标系入口锚点与正交路网拓扑清单，供下游 `walkable_map`、`landmark`、`atomic_route`、`route` 与 `instruction` 模块使用

## 环境依赖

主项目环境（见仓库根目录 `requirements.txt`）已包含所需依赖；也可单独安装轻量离线依赖：

```powershell
python -m pip install -r generation/requirements.txt
```

## 生成与校验随机地图

在 `mcvln` 仓库根目录下，可通过 `python -m generation`（或 `python generation/main.py`）执行命令行生成与独立校验：

```powershell
python -m generation generate --output-dir output/maps/world_0001 --seed 42 --topology crossroads --building-count 12 --json-stdout
python -m generation verify-map --map-dir output/maps/world_0001 --json-stdout
```

| 参数 | 用法 |
|---|---|
| `--library`、`--output-dir` | 默认从 `generation/output/` 读取内置候选索引、元数据和结构 NBT。必须指定地图输出目录。覆盖非空目录需显式启用 `--overwrite` |
| `--spec` | UTF-8 JSON 请求文件，键名使用下划线，例如 `output_dir`。相对路径从当前运行目录解析，显式 CLI 参数优先 |
| `--seed` | 有符号 64 位整数。省略时生成非负 63 位种子，回执和清单均保存实际值 |
| `--topology` | `auto`（默认）、`crossroads`（十字街）、`plaza_hub`（广场）、`multi_cluster`（多聚落） |
| `--theme`、`--style` | 主题可取 `auto`（默认）、`single_style`、`mixed_style`、`frontier_abandoned`、`landmark_expedition`。主风格可指定 `plains`、`desert`、`savanna`、`snowy`、`taiga` |
| `--building-count`、`--quota` | 主体数量默认 10，范围 1–60。配额为关键词到非负整数的 JSON 对象，优先于主题，配额总数可抬高目标至最多 60。装饰物单独计数 |
| `--surface-y`、`--border-margin` | 地表 Y 默认 4，范围 4–200（玩家默认落脚高度 `feet_y = surface_y + 1`）。草地边距默认 16，至少 8 格，最终边界按区块对齐 |
| `--road-block`、`--safe-lava` | 道路默认使用 1.16.5 的 `minecraft:grass_path`。启用安全熔岩选项会将模板中的熔岩替换为岩浆块 |
| `--json-stdout` | 成功时标准输出仅含 JSON 回执。失败时读取标准错误并检查退出码 |

## 下游模块调用方式

### 1. Python 包直接调用（推荐同进程模块集成）

```python
import json
from pathlib import Path
import numpy as np

from generation import WorldSpec, generate_world

receipt = generate_world(
    WorldSpec(
        output_dir="output/maps/world_0001",
        seed=42,
        topology="crossroads",
        building_count=12,
        quota={"house": 4, "library": 1, "watchtower": 1},
        overwrite=True,
    )
)

manifest = json.loads(Path(receipt["manifest_path"]).read_text(encoding="utf-8"))
feet_y = manifest["world"]["feet_y"]

with np.load(receipt["voxels_path"], allow_pickle=False) as vox:
    grid = vox["grid"]          # uint16, shape = (X, Y, Z)
    origin = vox["origin"]      # int32, [min_x, 0, min_z]
    palette = vox["palette"]    # 完整方块状态字符串
    block_names = vox["block_names"]
```

生成后的 `output/maps/world_0001` 目录可直接传入 `walkable_map`：

```python
from walkable_map.config import WalkableConfig
from walkable_map.builder import generate_walkable_map

config = WalkableConfig(map_dir="output/maps/world_0001")
walkable = generate_walkable_map(config)
```

### 2. 子进程 CLI 调用

```python
import json
import subprocess
import sys

request = [
    "--output-dir", "output/maps/world_0001",
    "--seed", "42",
    "--quota", json.dumps({"house": 4, "library": 1, "watchtower": 1}),
    "--overwrite",
    "--json-stdout",
]
result = subprocess.run(
    [sys.executable, "-m", "generation", "generate", *request],
    capture_output=True,
    text=True,
    check=True,
)
receipt = json.loads(result.stdout)
```

## 输出数据契约

```text
world_0001/
├── world/                 # Minecraft 1.16.5 世界存档（level.dat + region/*.mca）
├── voxels.npz             # 三维方块数据
└── manifest.json          # 世界语义清单
```

| 地图产物 | 读取约定 |
|---|---|
| `world/` | Minecraft Java 1.16.5 世界目录，含 `level.dat` 和 `region/*.mca`。`level.dat` 已对齐同层高 `minecraft:flat` 生成器并锁定晴天正午、和平模式与 `randomTickSpeed=0`，可将 `world_dir` 直接作为模拟器 `FileWorldGenerator` 路径 |
| `voxels.npz` | `grid` 是轴序为 `(X, Y, Z)` 的 `uint16` 数组；世界坐标减去 `int32` 原点 `origin` 得到数组下标。`palette` 保存完整方块态，`block_names` 保存去属性基础方块名，索引 `0` 固定为 `minecraft:air`。`surface_y` 为 `int32` 标量 |
| `manifest.json` | `world` 字段包含 `surface_y`、`feet_y`、`spawn_pos`、`bounds`、`chunk_bounds` 等全局信息；`buildings` 记录所有建筑与装饰实例的 `bbox`、`footprint_xz`、旋转角、调色板及世界坐标系 `entrances`；`road_network` 记录正交路网节点与路段 |

## 静态模板库重建与校验

模块已内置 1.16.5 静态模板库（`generation/output/`）。如需基于原版 1.16.5 JAR 重新导出或校验静态模板库：

```powershell
python -m generation verify
python -m generation filter
python -m generation build --jar generation/assets/minecraft.jar
```

## 单元测试

在仓库根目录运行全套单元测试（涵盖模板库幂等与回滚、296 候选模板全调色板四向旋转清洗、三种正交拓扑无碰撞布局，以及 `.mca` 区块反向解码与 `voxels.npz` 逐体素一致性校验）：

```powershell
python -m unittest discover -s generation/tests -v
```
