# MC-VLN 模板库与世界生成

这个项目用 Minecraft Java 版 1.16.5 的原生结构生成导航实验地图。项目自带 866 个结构模板，其中 296 个已被筛选为地图生成候选。要生成第一张地图，可以直接使用内置模板库。

## 快速生成一张地图

依赖由主项目根目录的 `requirements.txt` 统一管理。离线生成使用 `nbtlib==2.0.4` 和 `numpy>=1.24,<2`。安装主项目依赖后，从仓库根目录进入 `mcvln/world_generation/` 运行以下命令。仓库根目录的 `output/` 与 `mcvln/` 并列，地图集中保存在 `output/maps/<地图名>/`。

```shell
python -m generation generate --output-dir ../../output/maps/demo --seed 42 --topology crossroads --building-count 3
python -m generation verify-map --map-dir ../../output/maps/demo
```

这会生成一张有 3 栋主体建筑的十字街地图。校验命令从磁盘重新读取地图，检查世界存档、体素数组和语义清单是否一致。生成下一张地图时，换一个输出目录即可。固定种子、模板库和生成参数可以复现同一布局。

| 在仓库根目录的 `output/maps/demo/` 中 | 内容与用途 |
| --- | --- |
| `world/` | Minecraft 世界存档，包含 `level.dat` 和 `region/*.mca`。将这个目录交给游戏或模拟器加载。 |
| `voxels.npz` | 方块网格、原点和调色板。网格按 `(X, Y, Z)` 排列，供 `walkable_map` 扫描地面、脚部和头部空间。 |
| `manifest.json` | 出生点、世界边界、建筑位置与朝向、入口坐标和路网。`walkable_map` 读取导航高度与路面信息，`route_generation` 读取世界边界、建筑入口与道路拓扑。 |

## 从地图生成长路线

| 模块 | 输入 | 默认输出（同一地图目录） |
| --- | --- | --- |
| `world_generation` | 模板库、生成参数 | `world/`、`voxels.npz`、`manifest.json` |
| `walkable_map` | `voxels.npz`、`manifest.json` | `walkable_map.json` |
| `route_generation` | `walkable_map.json`、`manifest.json` | `routes/routes.json`（完整长路线）、`routes/generation_report.json`（生成报告） |
| `instruction` | `manifest.json`、`routes/routes.json` | `instructions/instructions.json`（英文导航指令） |
| `capture` | `world/`、`routes/routes.json`、`instructions/instructions.json` | `capture/index.json` 和逐路线的 RGB 帧、位姿、动作、指令对齐记录 |

上面的示例地图位于仓库的 `output/maps/demo/`。从**仓库根目录**运行以下命令，路线命令会在缺少 `walkable_map.json` 时先生成它，再采样完整长路线。

```shell
python -m mcvln.route_generation --map-dir output/maps/demo --num-routes 10 --seed 42
```

坐标约定见[可通行地图 README](../walkable_map/README.md)，路线字段和采样参数见[路线生成 README](../route_generation/README.md)。

## 模板库与世界生成怎样配合

```text
Minecraft 1.16.5 JAR
    ↓ mc_template build
mc_template/library/       可重复使用的模板库
    ↓ generation generate
../../output/maps/demo/    本次生成的地图
```

| 目录 | 职责 |
| --- | --- |
| `mc_template/` | 提取结构 NBT，分析材料和入口，构建、筛选和校验模板库。模板相关测试在 `mc_template/tests/`。 |
| `mc_template/library/` | `structures/` 保存原始 NBT，`templates.json` 是完整索引，`worldgen_templates.json` 是候选索引，`metadata.json` 记录来源和统计。 |
| `generation/` | 从模板库挑选建筑、旋转并布局、铺设道路、导出和校验地图。地图相关测试在 `generation/tests/`。 |
| `mc_common/` | 两个模块共用的 NBT 解码、方块常量、默认路径和命令行辅助代码。 |

### 重建或更换模板库

以下模板命令均在 `mcvln/world_generation/` 目录运行。检查内置模板库是否完整，可以单独运行：

```shell
python -m mc_template verify
```

如果要从自己的 Minecraft 1.16.5 JAR 重建模板库，可把 JAR 放到 `mc_template/assets/minecraft.jar`，或将下一条命令的 `--jar` 改为实际路径。以下示例把模板导出到新目录，并让地图生成器读取这份库。

```shell
python -m mc_template build --jar mc_template/assets/minecraft.jar --output ../../output/custom_library
python -m mc_template verify --output ../../output/custom_library
python -m generation generate --library ../../output/custom_library --output-dir ../../output/maps/custom_demo --seed 42
```

修改候选筛选规则后，可用 `python -m mc_template filter --output ../../output/custom_library` 从已有模板库重建候选索引。省略模板命令的 `--output` 或地图命令的 `--library` 时，两边都使用 `mc_template/library/`。

### 调整地图

用 `--topology` 选择 `crossroads`（十字街）、`plaza_hub`（广场）或 `multi_cluster`（多聚落）。用 `--building-count` 设置主体建筑数，范围为 1 到 60，装饰物单独计数。要让脚本读取生成结果，可添加 `--json-stdout` 获取包含各产物路径的 JSON 回执。完整参数见 `python -m generation generate --help`。

## 运行测试

```shell
python -m unittest discover -v
```

测试覆盖模板导出与校验、候选模板旋转、布局、存档与体素一致性，以及两个包的独立入口。完整原版 JAR 的解析测试会在 `mc_template/assets/minecraft.jar` 存在时运行。
