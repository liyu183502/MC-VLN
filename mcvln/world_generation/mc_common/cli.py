"""两个命令行入口共用的参数解析与错误回报。"""

import argparse
from zipfile import BadZipFile
from zlib import error as ZlibError


class CommandParser(argparse.ArgumentParser):
    def error(self, message):
        if self.get_default("command") in ("generate", "verify-map"):
            self.exit(1, f"{self.prog}: {message}\n")
        super().error(message)


def execute(parser):
    args, extra = parser.parse_known_args()
    if extra:
        args.active_parser.error(f"unrecognized arguments: {' '.join(extra)}")
    try:
        args.run(args)
    except (OSError, ValueError, BadZipFile, EOFError, ZlibError, RuntimeError) as exc:
        parser.exit(1, f"{args.command or '试读'} 失败：{exc}\n")
