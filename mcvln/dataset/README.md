# MC-VLN 数据集

同一世界只保存一份，路线引用世界，多次执行同一条路线时各自保存一份采集。训练时从 `index.jsonl` 读取样本。每行用 `episode_id` 标识样本，以 `world_id`、`route_id`、`instruction_id` 和 `capture_id` 关联各文件。没有独立的 episode 目录或打包导出选项。

```text
dataset/
├── index.jsonl
├── worlds/world_000001/
│   ├── manifest.json
│   ├── walkable_map.json
│   ├── voxels.npz
│   └── save/
│       ├── level.dat
│       └── region/
├── routes/route_000001/
│   ├── route.json
│   └── instruction.json
├── captures/capture_000001/
│   ├── capture.json
│   ├── alignment.json
│   ├── validation.json
│   ├── states.jsonl
│   ├── actions.jsonl
│   └── frames/000000.png
└── splits/
    ├── train.json
    ├── val_seen.json
    ├── val_unseen.json
    └── test.json
```

编号在每个数据集内从 1 开始分配。原始世界、路线和指令编号在 `capture.json` 的 `source` 中。请按索引关联，避免根据编号相同推断关系。数据集整体移动后仍可读取。

## 生成和导入

在仓库根目录运行。源地图目录应包含存档、地图清单、体素和可通行地图。实时采集还需要已生成的路线与指令，以及已配置好的 MineStudio 环境。以下命令在地图目录下创建 `dataset/`，省略 `--route-id` 可采集该地图的全部路线。

```bash
MINESTUDIO_GPU_RENDER=1 xvfb-run -a python -m mcvln.capture --map-dir output/maps/grid_42 --route-id route_000006 --variant-id 0
python -m mcvln.dataset verify output/maps/grid_42/dataset
```

每条路线保存一份英文指令，`--variant-id` 默认选 0。每两个相邻特征点对应一句。句子的帧和动作区间左闭右开，转向期间保持当前句，开始下一段前进时切换。实际动作数比帧数少 1。

已有旧版采集批次时可以直接导入，源文件保持原样。以下命令从 `output/maps/grid_42/capture/index.json` 读取已完成的批次。

```bash
python -m mcvln.dataset build --map-dir output/maps/grid_42 --output-dir output/dataset
python -m mcvln.dataset verify output/dataset
```

可重复指定 `--map-dir` 来合并多个旧批次。采集保存在其他位置时，按顺序为每个地图指定一个 `--capture-dir`。同一世界的同一路线有多次采集时，参考路线和英文指令必须一致。导入命令的相对路径以当前工作目录为基准。导入和实时采集均要求输出目录尚未创建。

## 合并新批次

每次实时采集使用独立输出目录。采集多张地图或重复执行某条路线后，可把多个已验收的新批次合并到一个新目录。合并时统一分配编号，复用相同世界和参考路线，保留每份采集、原始编号和已有数据划分。如果合并会引起路线或世界跨集合泄漏，命令会报错，原批次保持不变。

```bash
python -m mcvln.dataset merge output/maps/grid_42/dataset output/maps/grid_43/dataset --output-dir output/combined
python -m mcvln.dataset verify output/combined
```

## 读取和验收

```python
from mcvln.dataset import load_sample

sample = load_sample("output/dataset", "episode_000001")
print(sample["instruction"]["text"])
print(sample["route"]["path_world"][0])
print(sample["capture_dir"] / "frames" / "000000.png")
print(sample["alignment"]["sentences"][0]["frame_span"])
```

`states.jsonl` 中的 `image_path` 相对于当前采集目录。验收会检查世界存档、体素、可通行地图、参考路径、指令区间、帧和动作、索引引用及数据划分。新批次默认先把全部样本编号放入 `train.json`，其余三个列表为空。正式划分后重新运行 `verify`。每个样本只分配一次，同一路线的多次采集留在同一集合。`val_seen` 使用训练世界中的其他路线，`val_unseen` 和 `test` 使用相互独立且训练时未见过的世界。
