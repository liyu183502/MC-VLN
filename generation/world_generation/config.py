"""世界生成模块的统一配置。"""
from dataclasses import dataclass, field


@dataclass
class WorldConfig:
    # Minecraft 世界设置
    world_type: str = "flat"
    world_seed: int = 43

    # 地图范围
    width: int = 128
    length: int = 128
    origin_x: int = 0
    origin_z: int = 0
    ground_y: int = 3

    # 随机生成设置
    layout_seed: int = 43
    num_structures: int = 20

    # 空间布局约束
    min_spacing: int = 8
    max_attempts: int = 100

    # 结构旋转角度
    rotations: tuple[int, ...] = (0, 90, 180, 270)

    # 不同类别模板的抽取权重
    category_weights: dict[str, float] = field(default_factory=lambda: {
        "buildings": 0.4,
        "facilities": 0.25,
        "ruins": 0.2,
        "decorations": 0.15,
    })

    def __post_init__(self):
        if self.width <= 0 or self.length <= 0:
            raise ValueError("地图宽度和长度必须大于 0")

        if self.num_structures < 0:
            raise ValueError("结构数量不能为负数")

        if self.min_spacing < 0:
            raise ValueError("最小间距不能为负数")

        if self.max_attempts <= 0:
            raise ValueError("最大尝试次数必须大于 0")

        if not self.rotations:
            raise ValueError("至少需要一种旋转方向")

        if any(r not in (0, 90, 180, 270) for r in self.rotations):
            raise ValueError("旋转角度必须为 0、90、180 或 270")

        if any(w < 0 for w in self.category_weights.values()):
            raise ValueError("模板抽取权重不能为负数")

        if self.category_weights and sum(self.category_weights.values()) <= 0:
            raise ValueError("模板抽取权重之和必须大于 0")
