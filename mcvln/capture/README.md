# MC-VLN Capture

加载已有 Minecraft 世界，按 `path_world` 执行前进和转向，每步保存第一人称 RGB、实际位姿和实际动作。同一路线只回放一次，多个英文 instruction 版本共享采集结果。

内置后端针对 **MineStudio 1.1.6、mcprec-6.13、Python 3.10**。按已提供的 L40 环境设计，复用现有 Java 8、VirtualGL/EGL、NumPy 和 Pillow，不加载导航策略模型。

## 1. 放置位置

模块位于 `mcvln/capture/`。从仓库根目录运行命令，使用[指令生成模块](../instruction/README.md)和[路线生成模块](../route_generation/README.md)处理过的同一地图目录。

| 文件 | 职责 |
| --- | --- |
| `config.py` | 路径、画面和控制参数。 |
| `models.py` | 同步观测 `Observation` 和实际位姿 `Pose`。 |
| `backend.py` | MineStudio 1.1.6 世界加载、初始化和实际环境交互。 |
| `follower.py` | 根据实际位姿顺序跟随路线，并保留原始路线索引。 |
| `recorder.py` | 流式写 PNG、状态、动作和 episode 元信息。 |
| `runner.py` | 关联路线与指令，组织整批采集。 |
| `__init__.py`、`__main__.py` | Python 统一接口和命令行入口。 |

导入包不启动游戏，不读取世界，也不下载引擎。运行真实后端时要求 MineStudio 引擎资产已经准备好；缺少资产会明确报错。

## 2. 默认文件关系

| 路径 | 含义 |
| --- | --- |
| `map_dir/world/` | Java 世界存档，含 `level.dat` 和 `region/`。 |
| `map_dir/routes/routes.json` | 完整路线；必须包含 `route_id` 和非空 `path_world`。 |
| `map_dir/instructions/instructions.json` | 前面 instruction 模块的嵌套输出。 |
| `map_dir/capture/` | 默认采集输出目录。 |

`map_dir` 相对当前工作目录解析；其他显式相对路径相对 `map_dir` 解析。配置内保存绝对路径。路线坐标直接使用 `[x,y,z]` 的 `path_world`，不再次转换网格坐标，也不增加眼高或格心偏移。

路线输入支持数组、带 `routes` 字段的封装以及单条路线字典。`world_id` 优先取路线，其次封装，最后取地图目录名。输入 instruction 使用现有 `schema_version=1` 的 `routes[].events` 与 `routes[].instructions` 格式；按 `(world_id, route_id)` 关联，保留所有语言版本。

## 3. 第一次运行

激活已有的 `mcvln` 环境，从项目根目录执行；替换地图目录和真实路线 ID：

```bash
MINESTUDIO_GPU_RENDER=1 xvfb-run -a python -m mcvln.capture --map-dir mcvln/world_generation/output/maps/demo --route-id route_000001 --output-dir capture_try_01
```

外层 `xvfb-run -a` 为无头服务器创建虚拟显示，`MINESTUDIO_GPU_RENDER=1` 让 MineStudio 使用已经配置的 VirtualGL/EGL GPU 渲染路径。此命令复用已安装的 Xvfb、xauth 和 VirtualGL，不安装系统组件。

运行后，在该地图目录中的 `capture_try_01/route_000001/` 查看结果。确认单路线可以运行后，在新的输出目录采集全部路线：

```bash
MINESTUDIO_GPU_RENDER=1 xvfb-run -a python -m mcvln.capture --map-dir mcvln/world_generation/output/maps/demo --output-dir capture_run_01 --json-stdout
```

成功回执包含 `num_routes`、`num_completed`、关联的 `num_instructions`、`index_path` 和 `output_dir`。使用 `--json-stdout` 时，采集期间的标准输出日志重定向到 stderr，stdout 留给 JSON 回执。运行失败返回非零状态。

已有 `index.json` 或路线输出目录不会被覆盖。再次采集请换一个 `--output-dir`；当前版本不自动续跑或删除旧数据。

## 4. Python 调用

```python
from mcvln.capture import CaptureConfig, capture_routes

config = CaptureConfig.from_map_dir(
    "mcvln/world_generation/output/maps/demo",
    output_dir="capture_try_01",
    route_ids=["route_000001"],
    render_width=640,
    render_height=360,
    seed=0,
)
result = capture_routes(config)
print(result.num_completed, result.num_instructions, result.index_path)
```

`capture_from_data(routes, instructions, config, *, backend=None)` 接收已经读取的路线与指令对象，但仍执行环境动作、写入结果。省略 backend 时，运行器创建并关闭内置后端；显式传入时由调用方负责关闭它。

## 5. 世界怎样载入

内置后端使用 1.1.6 附带的低层 `HumanSurvival(load_filename=...)`，不向高层 `MinecraftSim` 传入不存在的 `world_dir` 参数。

根据该版本源码及官方 mcprec-6.13 运行时的 `EnvServer` / `ReplaySender` 实现：

1. 将源世界复制到独立临时目录，忽略 `session.lock`。针对项目导出的仅含主世界的 1.16.5 超平坦存档，使用 `nbtlib` 在副本的 `level.dat` 中补齐原版下界与末地维度，使引擎可以无人值守载入地图。
2. 制作符合引擎要求的 ZIP。第一条目录项保留 `./saves/mcvln_world/`，世界文件位于 `saves/mcvln_world/level.dat`、`saves/mcvln_world/region/` 等位置。
3. 通过 `load_filename` 将 ZIP 交给引擎；每条路线重新载入同一快照。
4. 设置固定时间、天气，关闭日夜变化、天气变化和自然生物生成；这些修改只作用于运行副本。
5. 传送到原始路线起点和初始朝向，再执行预热空动作。TP 坐标使用显式小数，避免整数 XZ 被自动对齐到方块中心。
6. 从初始化后的真实观测读取位置和朝向，作为正式 `frame_0`。

源 `world/` 不被修改。后端关闭后清理私有快照。正式 `step()` 不接受聊天/传送命令，轨迹中只有实际环境动作。

在环境返回通信错误时，底层可能提供占位观测；后端会抛出运行错误，不把这些占位图像当成真实采集数据。缺少实际位姿字段时也会明确报错，不从计划坐标或发送的动作推算实际位姿。

## 6. 路线控制

初始 yaw 由首个非零 XZ 路段确定，pitch 默认水平。跟随器只考虑当前相邻目标点：

- 先沿最短角度差转向，再发送前进动作。
- 每步读取实际 XYZ/yaw/pitch，按距离和高度容差推进原路线游标。
- 越过当前点时，只有当前线段的投影、横向距离和高度满足条件才继续，避免越点后反复倒退。
- 不按全局最近点跳段，不平滑穿过路口，不改变原始路线编号。
- 单点与连续重复点可以正常结束；单点路线只有一个初始观测。

最大动作数与无前进进度的步数用于终止卡住的运行。它们不重新判断上游地图、路线或 instruction 的正确性，也不构成单独的验收模块。

## 7. 同步数据约定

采用 `frame_t -- action_t --> frame_(t+1)`：T 个实际动作对应 T+1 个观测。初始化命令和预热动作不进入正式轨迹；初始观测没有占位动作。

| 数据 | 字段与含义 |
| --- | --- |
| `Observation.rgb` | 同一步返回的原始 RGB，HxWx3 uint8。 |
| `Observation.pose` | 玩家脚部 XYZ 与真实 yaw/pitch，角度单位为度。 |
| `sim_step` | 本条路线正式环境调用编号，初始为 0。 |
| `game_tick` | 后端明确提供时记录；内置后端当前为 null。 |
| `executed_action` | 产生本观测的实际完整 env 动作，初始为 null。 |
| `camera` | `[delta_pitch, delta_yaw]`，单位为度。 |

一个 `sim_step` 表示一次环境 `step()` 调用；当前没有证据将其等同于固定的游戏 tick 数或墙钟 FPS。动作记录中的 `repeat=1` 表示一次环境调用。不得用视频播放 FPS 替代动作与帧的索引关系。

## 8. 输出内容

批次根目录保存 `index.json`。每条路线保存以下文件：

| 文件 | 内容 |
| --- | --- |
| `frames/000000.png` 等 | 原始 RGB，按观测编号保存。 |
| `states.jsonl` | frame_id、image_path、实际 pose、sim_step、game_tick、终止标记、路线进度。 |
| `actions.jsonl` | step_id、from_frame_id、to_frame_id、实际 action、repeat。 |
| `episode.json` | 状态、计数、配置、后端来源、原路线、全部指令版本、事件与帧对应关系。 |

图像和 JSONL 逐步写入并 flush，不在内存里堆积整条路线。每步发送前会补齐完整 no-op 控件，避免上一动作的按键被误保留。

`episode.json` 的 `status` 为 `completed` 时表示本次控制器运行到路线末端并完成记录；捕获到的运行错误为 `aborted`。这不代表额外执行过场景可见性、通行性或语义验收。强制终止进程时，可能只留下已写出的帧与 JSONL，不能保证当前 episode 与批次索引已完成更新。

## 9. 指令与帧对齐

每份 episode 保存该路线的全部 `instruction_id` 及完整语言记录。同一路线的不同英文版本共享图像、动作和位姿。

原始 `path_span` 是包含两端的路线点区间；输出 `frame_span` 是半开区间 `[start,end)`。跟随器记录每个原始点的到达帧与开始下一段前进的帧，路口转向过程会落入该点的帧区间。

未到达的事件使用 `frame_span=null`，已观察部分放在 `observed_frame_span`。采集失败或图像写入失败时，区间不会指向未保存的帧。帧、环境步和路线点分别编号。

没有伪造 Minecraft STOP 按键；到达终点后保留最后观测并结束 episode，后续训练可以根据终止位置构造模型自己的停止标签。

## 10. 常用参数

| 参数 | 默认值 |
| --- | --- |
| `--world-dir` / `--routes-path` / `--instructions-path` | 对应默认输入路径。 |
| `--output-dir` | `capture`。 |
| `--route-id` | 省略时全部路线，可重复指定多个 ID。 |
| `--render-width` / `--render-height` | 640 / 360。 |
| `--time-of-day` / `--weather` | 6000 / clear。 |
| `--initial-pitch` | 0 度。 |
| `--arrival-radius` / `--height-tolerance` | 0.20 / 0.75 方块。 |
| `--yaw-tolerance` | 6 度。 |
| `--max-yaw-step` / `--max-pitch-step` | 每次环境调用最多修正 10 / 10 度。 |
| `--warmup-steps` | 20 次初始化空动作。 |
| `--max-steps` | 每条路线最多 20000 个正式动作。 |
| `--max-steps-without-progress` | 300 次没有前进进度的动作。 |
| `--seed` | 0，记录在配置中。 |
| `--backend-factory` | 可选 `module:callable` 自定义启动器。 |

这些是初始控制参数，可根据真实环境的运动响应调整。改变采集输出目录可保留多次实验。

## 11. 自定义启动器

内置后端明确绑定 1.1.6/mcprec-6.13。已有特殊启动方式时，可用 `--backend-factory your_module:create_backend`；函数接收 `CaptureConfig`，返回实现以下方法的对象：

| 方法 | 契约 |
| --- | --- |
| `reset_route(route, *, initial_yaw, initial_pitch)` | 加载/初始化完成后返回 sim_step=0 的 Observation。 |
| `step(action)` | 执行动作，返回 sim_step+1、真实 RGB/pose 和实际 executed_action。 |
| `describe()` | 返回可序列化的后端及坐标/时间设置。 |
| `close()` | 关闭实例并释放自身资源。 |

自定义后端必须提供真实采集状态，不能将计划路线位置或模拟图片当作实际观测。

## 12. 实现依据

- [MineStudio 1.1.6 发行包](https://pypi.org/project/minestudio/1.1.6/)：`HumanSurvival`、`LoadWorldAgentStart`、`_SingleAgentEnv`、`_MultiAgentEnv` 与 CameraAction。
- [官方 SimulatorEngine](https://huggingface.co/CraftJarvis/SimulatorEngine)：mcprec-6.13 的 EnvServer / ReplaySender 世界 ZIP 加载约定。
- [MineStudio GPU 运行说明](https://craftjarvis.github.io/MineStudio/overview/getting-started.html)：既有 VirtualGL/EGL 环境的启动方式。
