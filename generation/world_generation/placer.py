"""通过 Minecraft 结构方块放置原生 NBT 模板。"""
from dataclasses import dataclass
from typing import Any
import re

from .templates import TemplateInfo


ROTATIONS = {
    0: "NONE",
    90: "CLOCKWISE_90",
    180: "CLOCKWISE_180",
    270: "COUNTERCLOCKWISE_90",
}

MIRRORS = {"NONE", "LEFT_RIGHT", "FRONT_BACK"}

RESOURCE_ID_PATTERN = re.compile(
    r"^[a-z0-9_.-]+:[a-z0-9_./-]+$"
)


@dataclass(frozen=True)
class PlacementResult:
    """单次结构放置的执行记录。"""

    template_id: str
    position: tuple[int, int, int]
    rotation: int
    commands: tuple[str, ...]
    responses: tuple[Any, ...]


class StructurePlacer:
    """Minecraft 原生结构模板放置器。"""

    def __init__(
        self,
        sim,
        support_block: str = "minecraft:dirt",
    ):
        self.sim = sim
        self.support_block = self._validate_resource_id(
            support_block
        )
        self.last_observation = None

    @staticmethod
    def _validate_resource_id(value: str) -> str:
        """检查 Minecraft 资源 ID。"""
        if not RESOURCE_ID_PATTERN.fullmatch(value):
            raise ValueError(f"无效的资源 ID: {value}")

        return value

    @staticmethod
    def _normalize_position(position) -> tuple[int, int, int]:
        """检查并规范化放置坐标。"""
        if len(position) != 3:
            raise ValueError("position 必须包含 x、y、z")

        if any(not isinstance(v, int) for v in position):
            raise ValueError("坐标必须为整数")

        return tuple(position)

    @staticmethod
    def _rotation_name(rotation: int) -> str:
        """将角度转换为 Minecraft 旋转名称。"""
        if rotation not in ROTATIONS:
            raise ValueError(
                f"不支持的旋转角度: {rotation}"
            )

        return ROTATIONS[rotation]

    @classmethod
    def build_commands(
        cls,
        template: TemplateInfo,
        position: tuple[int, int, int],
        rotation: int = 0,
        mirror: str = "NONE",
        support_block: str = "minecraft:dirt",
        ignore_entities: bool = True,
        cleanup: bool = True,
    ) -> tuple[str, ...]:
        """构造结构方块加载命令。"""
        template_id = cls._validate_resource_id(
            template.template_id
        )
        support_block = cls._validate_resource_id(
            support_block
        )

        x, y, z = cls._normalize_position(position)

        if y < 1:
            raise ValueError("结构放置高度不能小于 1")

        if rotation not in ROTATIONS:
            raise ValueError(
                f"不支持的旋转角度: {rotation}"
            )

        if mirror not in MIRRORS:
            raise ValueError(f"不支持的镜像模式: {mirror}")

        sx, sy, sz = template.size

        # Java 版结构方块的尺寸上限为 48。
        if any(size <= 0 or size > 48 for size in template.size):
            raise ValueError(
                f"结构尺寸超出结构方块限制: {template.size}"
            )

        rotation_name = cls._rotation_name(rotation)

        # 结构方块放在目标结构原点下方一格。
        bx, by, bz = x, y - 1, z

        # 在结构方块旁边放置红石块，触发加载。
        rx, ry, rz = x + 1, y - 1, z

        nbt = (
            f'{{mode:"LOAD",'
            f'name:"{template_id}",'
            f'posX:0,posY:1,posZ:0,'
            f'sizeX:{sx},sizeY:{sy},sizeZ:{sz},'
            f'rotation:"{rotation_name}",'
            f'mirror:"{mirror}",'
            f'ignoreEntities:{1 if ignore_entities else 0}b,'
            f'integrity:1.0f,seed:0L,'
            f'powered:0b,showboundingbox:0b}}'
        )

        commands = [
            # 放置 LOAD 模式的结构方块。
            (
                f"/setblock {bx} {by} {bz} "
                f"minecraft:structure_block[mode=load]"
                f"{nbt} replace"
            ),

            # 使用红石信号触发结构加载。
            (
                f"/setblock {rx} {ry} {rz} "
                f"minecraft:redstone_block replace"
            ),
        ]

        if cleanup:
            # 恢复临时占用的地基层方块。
            commands.extend([
                (
                    f"/setblock {rx} {ry} {rz} "
                    f"{support_block} replace"
                ),
                (
                    f"/setblock {bx} {by} {bz} "
                    f"{support_block} replace"
                ),
            ])

        return tuple(commands)

    def place_template(
        self,
        template: TemplateInfo,
        position: tuple[int, int, int],
        rotation: int = 0,
        mirror: str = "NONE",
        ignore_entities: bool = True,
        cleanup: bool = True,
    ) -> PlacementResult:
        """在当前 Minecraft 世界中放置结构模板。"""
        env = getattr(self.sim, "env", None)
        execute_cmd = getattr(env, "execute_cmd", None)

        if not callable(execute_cmd):
            raise RuntimeError(
                "Minecraft 环境尚未初始化，"
                "请先调用 sim.reset()"
            )

        commands = self.build_commands(
            template=template,
            position=position,
            rotation=rotation,
            mirror=mirror,
            support_block=self.support_block,
            ignore_entities=ignore_entities,
            cleanup=cleanup,
        )

        responses = []

        for command in commands:
            obs, reward, done, info = execute_cmd(command)

            self.last_observation = obs

            responses.append({
                "reward": reward,
                "done": done,
                "info": info,
            })

        return PlacementResult(
            template_id=template.template_id,
            position=position,
            rotation=rotation,
            commands=commands,
            responses=tuple(responses),
        )
