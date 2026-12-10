"""从 Minecraft JAR 试读、导出、筛选和校验结构模板。"""

import argparse
from pathlib import Path
from zipfile import ZipFile

from mc_common.cli import CommandParser, execute
from mc_common.config import DEFAULT_JAR, DEFAULT_OUTPUT
from mc_common.nbt import read_size
from .exporter import build, filter_library, verify
from .extractor import iter_structure_entries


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


def add_jar_argument(parser):
    parser.add_argument("--jar", type=Path, default=argparse.SUPPRESS, help="Minecraft 游戏 JAR")


def run(args):
    jar_path = getattr(args, "jar", DEFAULT_JAR)
    if args.command == "verify":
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


def add_commands(parser, commands):
    add_jar_argument(parser)
    parser.set_defaults(run=run, active_parser=parser)
    builder = commands.add_parser("build", help="导出全量结构库")
    add_jar_argument(builder)
    verifier = commands.add_parser("verify", help="从磁盘独立校验结构库")
    refilter = commands.add_parser("filter", help="从已导出的原始库重建静态候选索引")
    for subparser in (builder, verifier, refilter):
        subparser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="模板库目录")


def main():
    parser = CommandParser(description=__doc__)
    add_commands(parser, parser.add_subparsers(dest="command"))
    execute(parser)
