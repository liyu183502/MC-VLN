"""试读 Minecraft Java 版结构模板，或构建和校验完整模板库。"""

import argparse
import json
from pathlib import Path
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

if __package__:
    from .src.config import DEFAULT_JAR, DEFAULT_OUTPUT
    from .src.exporter import build, filter_library, verify
    from .src.extractor import iter_structure_entries
    from .src.nbt_reader import read_size
    from .src.worldgen import generate_world, verify_generated_map
    from .src.worldgen.spec import add_generate_args, from_args
else:
    from src.config import DEFAULT_JAR, DEFAULT_OUTPUT
    from src.exporter import build, filter_library, verify
    from src.extractor import iter_structure_entries
    from src.nbt_reader import read_size
    from src.worldgen import generate_world, verify_generated_map
    from src.worldgen.spec import add_generate_args, from_args


class CommandParser(argparse.ArgumentParser):
    def error(self, message):
        if self.get_default("command") in ("generate", "verify-map"):
            self.exit(1, f"{self.prog}: {message}\n")
        super().error(message)


def preview(jar_path: Path) -> None:
    with ZipFile(jar_path) as jar:
        entry = next(iter_structure_entries(jar), None)
        if entry is None:
            raise ValueError(f"{jar_path}: 未找到原生结构模板")
        with jar.open(entry) as stream:
            try:
                size = read_size(stream)
            except ValueError as exc:
                raise ValueError(f"{entry}: {exc}") from exc
    print(f"模板：{entry}")
    print(f"尺寸 (x, y, z)：{size}")


def main() -> None:
    jar_arg = argparse.ArgumentParser(add_help=False)
    jar_arg.add_argument("--jar", type=Path, default=argparse.SUPPRESS, help="Minecraft 游戏 JAR")
    parser = argparse.ArgumentParser(description=__doc__, parents=[jar_arg])
    commands = parser.add_subparsers(dest="command", parser_class=CommandParser)
    builder = commands.add_parser("build", parents=[jar_arg], help="导出全量结构库")
    verifier = commands.add_parser("verify", help="从磁盘独立校验结构库")
    refilter = commands.add_parser("filter", help="从已导出的原始库重建静态候选索引")
    generate = commands.add_parser("generate", help="从模板库生成 Minecraft 1.16.5 世界")
    generate.set_defaults(command="generate")
    add_generate_args(generate)
    check_map = commands.add_parser("verify-map", help="从磁盘校验地图、体素和语义清单")
    check_map.set_defaults(command="verify-map")
    check_map.add_argument("--map-dir", required=True, type=Path)
    check_map.add_argument("--json-stdout", action="store_true")
    for subparser in (builder, verifier, refilter):
        subparser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="模板库目录")
    args, extra = parser.parse_known_args()
    if extra:
        active_parser = {"generate": generate, "verify-map": check_map}.get(args.command, parser)
        active_parser.error(f"unrecognized arguments: {' '.join(extra)}")
    jar_path = getattr(args, "jar", DEFAULT_JAR)
    try:
        if args.command in ("generate", "verify-map"):
            try:
                receipt = (generate_world(from_args(args)) if args.command == "generate"
                           else verify_generated_map(args.map_dir))
            except (TypeError, KeyError, IndexError) as exc:
                raise ValueError(f"无效的地图参数或数据字段：{exc}") from exc
            if getattr(args, "json_stdout", False):
                print(json.dumps(receipt, ensure_ascii=True))
            elif args.command == "generate":
                print(f"地图生成完成：{receipt['building_count']} 栋建筑，目录 {receipt['output_dir']}")
            else:
                print(f"地图校验通过：{receipt['building_count']} 栋建筑，目录 {args.map_dir}")
        elif args.command == "verify":
            metadata = verify(args.output)
            print(f"校验通过：{metadata['template_count']} 个模板，目录 {args.output}")
        elif args.command == "filter":
            metadata = filter_library(args.output)
            print(f"重筛完成：{metadata['worldgen_template_count']} 个候选模板，目录 {args.output}")
        elif args.command == "build":
            metadata = build(jar_path, args.output)
            print(f"导出完成：{metadata['template_count']} 个模板，目录 {args.output}")
        else:
            preview(jar_path)
    except (OSError, ValueError, BadZipFile, EOFError, ZlibError, RuntimeError) as exc:
        parser.exit(1, f"{args.command or '试读'} 失败：{exc}\n")


if __name__ == "__main__":
    main()
