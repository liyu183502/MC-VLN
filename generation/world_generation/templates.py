"""Minecraft 原生结构模板资源管理。"""
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile

from .nbt_reader import NBTReader


@dataclass(frozen=True)
class TemplateInfo:
    # Minecraft 模板资源 ID
    template_id: str

    # NBT 文件路径
    path: Path

    # 模板类别
    category: str

    # 结构尺寸 (x, y, z)
    size: tuple[int, int, int]

    @property
    def name(self) -> str:
        return self.template_id.split(":", 1)[-1]

    @property
    def footprint(self) -> tuple[int, int]:
        """获取结构在水平面上的占地尺寸。"""
        return self.size[0], self.size[2]


def extract_vanilla_templates(
    jar_path: str | Path,
    output_dir: str | Path,
    overwrite: bool = False,
) -> int:
    """从 Minecraft JAR 中提取原生结构模板。"""
    jar_path = Path(jar_path)
    output_dir = Path(output_dir)

    if not jar_path.is_file():
        raise FileNotFoundError(f"Minecraft JAR 不存在: {jar_path}")

    prefix = "data/minecraft/structures/"

    output_dir.mkdir(parents=True, exist_ok=True)

    count = 0

    with ZipFile(jar_path, "r") as jar:
        names = sorted(
            name for name in jar.namelist()
            if name.startswith(prefix) and name.endswith(".nbt")
        )

        if not names:
            raise ValueError("JAR 中没有找到原生结构模板")

        for name in names:
            relative_path = Path(name[len(prefix):])
            target = output_dir / relative_path

            if target.exists() and not overwrite:
                continue

            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(jar.read(name))
            count += 1

    return count


class TemplateLibrary:
    """原生结构模板索引与管理。"""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self._templates: dict[str, TemplateInfo] = {}

    @staticmethod
    def _infer_category(path: Path) -> str:
        """根据模板路径初步判断类别。"""
        parts = set(path.parts[:-1])
        stem = path.stem

        if parts & {"decor", "decorations"}:
            return "decorations"

        if parts & {"town_centers", "streets", "terminators"}:
            return "facilities"

        if (
            parts & {
                "ruined_portal",
                "ocean_ruin",
                "shipwreck",
                "trail_ruins",
            }
        ):
            return "ruins"

        if (
            "houses" in parts
            or parts & {
                "mansion",
                "igloo",
                "swamp_hut",
                "pillager_outpost",
            }
            or stem in {
                "desert_pyramid",
                "jungle_pyramid",
            }
        ):
            return "buildings"

        return "other"

    def scan(self):
        """扫描目录，建立全部模板的索引。"""
        if not self.root.is_dir():
            raise FileNotFoundError(
                f"模板目录不存在: {self.root}"
            )

        paths = sorted(self.root.rglob("*.nbt"))

        if not paths:
            raise ValueError(
                f"没有找到 NBT 模板: {self.root}"
            )

        templates = {}

        for path in paths:
            relative_path = path.relative_to(self.root)

            # 相对路径转换成 Minecraft 资源 ID。
            name = relative_path.with_suffix("").as_posix()
            template_id = f"minecraft:{name}"

            # 读取结构尺寸。
            data = NBTReader.read_structure(path)

            templates[template_id] = TemplateInfo(
                template_id=template_id,
                path=path,
                category=self._infer_category(relative_path),
                size=data.size,
            )

        self._templates = templates

        return self

    def get(self, template_id: str) -> TemplateInfo:
        """根据模板 ID 获取模板。"""
        if ":" not in template_id:
            template_id = f"minecraft:{template_id}"

        if template_id not in self._templates:
            raise KeyError(f"找不到模板: {template_id}")

        return self._templates[template_id]

    def all(self, category: str | None = None) -> list[TemplateInfo]:
        """获取全部模板或指定类别的模板。"""
        templates = list(self._templates.values())

        if category is not None:
            templates = [
                item for item in templates
                if item.category == category
            ]

        return sorted(
            templates,
            key=lambda item: item.template_id
        )

    def categories(self) -> list[str]:
        """获取当前模板库中的全部类别。"""
        return sorted({
            item.category
            for item in self._templates.values()
        })

    def __len__(self) -> int:
        return len(self._templates)
