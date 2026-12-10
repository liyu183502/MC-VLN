
"""根据模板库生成随机结构布局。"""
from dataclasses import dataclass
from random import Random

from .config import WorldConfig
from .templates import TemplateInfo, TemplateLibrary


MAX_STRUCTURE_SIZE = 48


@dataclass(frozen=True)
class Placement:
    """单个结构的放置方案。"""

    template: TemplateInfo
    position: tuple[int, int, int]
    rotation: int

    # 水平包围盒：(min_x, min_z, max_x, max_z)
    # max_x 和 max_z 不包含在范围内。
    bounds: tuple[int, int, int, int]

    @property
    def template_id(self) -> str:
        return self.template.template_id

    @property
    def category(self) -> str:
        return self.template.category


class LayoutGenerator:
    """随机生成 Minecraft 原生结构布局。"""

    def __init__(
        self,
        config: WorldConfig,
        library: TemplateLibrary,
    ):
        self.config = config
        self.library = library

        # 获取可以通过结构方块放置的模板。
        self.templates = [
            item for item in library.all()
            if all(
                0 < size <= MAX_STRUCTURE_SIZE
                for size in item.size
            )
        ]

        if not self.templates:
            raise ValueError("模板库中没有可用的结构模板")

        # 按类别组织模板。
        self.templates_by_category = {}

        for template in self.templates:
            self.templates_by_category.setdefault(
                template.category, []
            ).append(template)

        # 过滤掉当前模板库中不存在的类别。
        self.category_weights = [
            (category, weight)
            for category, weight in config.category_weights.items()
            if weight > 0
            and category in self.templates_by_category
        ]

        if config.category_weights and not self.category_weights:
            raise ValueError("配置的模板类别在模板库中均不存在")

    def _choose_template(self, rng: Random) -> TemplateInfo:
        """根据类别权重随机选择模板。"""
        if not self.category_weights:
            return rng.choice(self.templates)

        categories = [
            item[0] for item in self.category_weights
        ]
        weights = [
            item[1] for item in self.category_weights
        ]

        category = rng.choices(
            categories,
            weights=weights,
            k=1,
        )[0]

        return rng.choice(
            self.templates_by_category[category]
        )

    @staticmethod
    def _rotation_geometry(
        template: TemplateInfo,
        rotation: int,
    ) -> tuple[int, int, int, int]:
        """
        获取旋转后的占地尺寸和原点偏移。

        返回：
            width: 旋转后的 X 方向尺寸
            length: 旋转后的 Z 方向尺寸
            offset_x: 模板原点相对包围盒最小 X 的偏移
            offset_z: 模板原点相对包围盒最小 Z 的偏移
        """
        sx, _, sz = template.size

        if rotation == 0:
            return sx, sz, 0, 0

        if rotation == 90:
            return sz, sx, sz - 1, 0

        if rotation == 180:
            return sx, sz, sx - 1, sz - 1

        if rotation == 270:
            return sz, sx, 0, sx - 1

        raise ValueError(f"不支持的旋转角度: {rotation}")

    def _has_overlap(
        self,
        bounds: tuple[int, int, int, int],
        placed: list[Placement],
    ) -> bool:
        """检查新结构是否与已有结构过近或重叠。"""
        x0, z0, x1, z1 = bounds
        spacing = self.config.min_spacing

        for item in placed:
            ox0, oz0, ox1, oz1 = item.bounds

            separated = (
                x1 + spacing <= ox0
                or ox1 + spacing <= x0
                or z1 + spacing <= oz0
                or oz1 + spacing <= z0
            )

            if not separated:
                return True

        return False

    def _sample_placement(
        self,
        rng: Random,
        placed: list[Placement],
    ) -> Placement | None:
        """随机寻找一个合法的结构放置位置。"""
        config = self.config

        for _ in range(config.max_attempts):
            # 随机选择结构和旋转方向。
            template = self._choose_template(rng)
            rotation = rng.choice(config.rotations)

            width, length, offset_x, offset_z = (
                self._rotation_geometry(template, rotation)
            )

            # 检查结构是否能够放进地图。
            if width > config.width or length > config.length:
                continue

            # 随机采样包围盒左上角。
            min_x = rng.randint(
                config.origin_x,
                config.origin_x + config.width - width,
            )

            min_z = rng.randint(
                config.origin_z,
                config.origin_z + config.length - length,
            )

            bounds = (
                min_x,
                min_z,
                min_x + width,
                min_z + length,
            )

            # 检查结构之间的距离。
            if self._has_overlap(bounds, placed):
                continue

            # ground_y 是地面方块高度，
            # 建筑模板从地面上方一格开始。
            position = (
                min_x + offset_x,
                config.ground_y + 1,
                min_z + offset_z,
            )

            return Placement(
                template=template,
                position=position,
                rotation=rotation,
                bounds=bounds,
            )

        return None

    def generate(self, seed: int | None = None) -> list[Placement]:
        """生成完整的随机结构布局。"""
        layout_seed = (
            self.config.layout_seed if seed is None else seed
        )
        rng = Random(layout_seed)

        placed = []

        for _ in range(self.config.num_structures):
            placement = self._sample_placement(
                rng,
                placed,
            )

            if placement is not None:
                placed.append(placement)

        return placed


def generate_layout(
    config: WorldConfig,
    library: TemplateLibrary,
    seed: int | None = None,
) -> list[Placement]:
    """生成结构布局的快捷接口。"""
    generator = LayoutGenerator(config, library)
    return generator.generate(seed)
