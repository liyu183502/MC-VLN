"""Minecraft 世界生成总入口。"""
import json
from dataclasses import dataclass, asdict
from pathlib import Path

from .config import WorldConfig
from .templates import TemplateLibrary
from .layout import Placement, LayoutGenerator
from .placer import PlacementResult, StructurePlacer


@dataclass
class WorldResult:
    """世界生成结果。"""

    config: WorldConfig
    placements: list[Placement]
    results: list[PlacementResult]

    @property
    def num_structures(self) -> int:
        return len(self.placements)

    def save_manifest(self, path: str | Path):
        """保存世界生成记录。"""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)

        data = {
            "config": asdict(self.config),
            "requested_count": self.config.num_structures,
            "planned_count": len(self.placements),
            "executed_count": len(self.results),
            "structures": [],
        }

        for i, item in enumerate(self.placements):
            data["structures"].append({
                "id": i + 1,
                "template_id": item.template_id,
                "category": item.category,
                "position": item.position,
                "rotation": item.rotation,
                "size": item.template.size,
                "bounds": item.bounds,
                "commands": self.results[i].commands,
            })

        with path.open("w", encoding="utf-8") as f:
            json.dump(
                data,
                f,
                ensure_ascii=False,
                indent=4,
            )


def generate_world(
    sim,
    config: WorldConfig,
    template_dir: str | Path,
    manifest_path: str | Path | None = None,
) -> WorldResult:
    """在已经初始化的超平坦世界中生成随机结构布局。"""

    if config.world_type != "flat":
        raise ValueError("当前仅支持超平坦世界")

    # 1. 加载结构模板库。
    library = TemplateLibrary(template_dir)
    library.scan()

    # 2. 生成随机布局。
    layout = LayoutGenerator(config, library)
    placements = layout.generate()

    # 3. 初始化结构放置器。
    placer = StructurePlacer(
        sim,
        support_block="minecraft:grass_block",
    )

    # 4. 依次执行结构放置。
    results = []

    for i, item in enumerate(placements):
        try:
            result = placer.place_template(
                template=item.template,
                position=item.position,
                rotation=item.rotation,
            )
        except Exception as exc:
            raise RuntimeError(
                f"第 {i + 1} 个结构放置异常: "
                f"{item.template_id}"
            ) from exc

        results.append(result)

    # 5. 整理生成结果。
    world = WorldResult(
        config=config,
        placements=placements,
        results=results,
    )

    # 6. 保存世界生成记录。
    if manifest_path is not None:
        world.save_manifest(manifest_path)

    return world
