# MC-VLN 实验产物

`output/` 与仓库根目录的 `mcvln/` 并列。每张地图使用一个目录 `output/maps/<地图名>/`，世界存档、可通行网格、路线、英文指令和采集记录都按地图归档。从仓库根目录运行路线、指令或采集命令时，`--map-dir` 指向这个目录。

## 一张地图里有什么

下表中的路径均相对于 `output/maps/<地图名>/`。各阶段完成后，对应文件才会出现。

| 生成模块 | 产物 | 用途 |
| --- | --- | --- |
| [世界生成](../mcvln/world_generation/README.md) | `world/`、`voxels.npz`、`manifest.json` | `world/` 是供 Minecraft 加载的存档。体素数组按 X、Y、Z 排列，清单记录世界边界、建筑入口和路网。 |
| [可通行地图](../mcvln/walkable_map/README.md) | `walkable_map.json` | 二维可通行网格按 `grid[z][x]` 读取。 |
| [路线生成](../mcvln/route_generation/README.md) | `routes/routes.json`、`routes/generation_report.json` | 前者保存完整路线、锚点和世界坐标轨迹 `path_world`，后者记录生成数量及失败原因。 |
| [指令生成](../mcvln/instruction/README.md) | `instructions/instructions.json` | 按路线保存导航事件、英文指令的各个版本，以及每句话对应的路线区间。 |
| [画面采集](../mcvln/capture/README.md) | `capture/index.json`、`capture/<路线ID>/` | 批次索引和逐路线实采记录。同一路线的多个英文版本共用一次回放。指定 `--output-dir` 可为批次另取目录名。 |

## 怎样读取一次采集

1. 打开批次的 `index.json`，查看 `num_completed` 和 `num_failed`。在 `episodes` 中找到目标 `route_id`，确认 `status` 为 `completed`，再从批次目录按 `episode_path` 打开对应的 `episode.json`。
2. 在路线目录中，`frames/` 保存从 `000000.png` 开始的第一视角 RGB 图像。`states.jsonl` 每行对应一帧，包含图像路径和玩家实际位姿。`actions.jsonl` 每行记录一次动作，用 `from_frame_id` 和 `to_frame_id` 连接相邻两帧。一次完整回放有 T 个动作、T+1 帧。
3. 要找一句指令对应的画面，从 `episode.json` 的 `instructions[].sentences[].event_ids` 找到 `alignment.events[]` 中同 ID 的事件。`frame_span` 为左闭右开区间，例如 `[20, 25)` 对应第 20 至 24 帧。

## 已验证样例

`maps/l40_plains_20261210_140853/` 含 10 条路线和 30 份英文指令。其中 `route_000001` 已在 L40 完成实采，共 186 帧、185 次动作，对应 3 份英文指令。

- **在本地看样片**　打开地图目录下的 `routes/route_000001_first_person.mp4`，可查看带英文字幕的 Minecraft 第一视角回放。
- **在 L40 查看原始数据**　打开同一地图目录下的 `capture_verified_1211_081538/index.json`。该批次的 `route_000001/` 中保存了样片、原始 PNG、位姿、动作和事件对齐记录。
