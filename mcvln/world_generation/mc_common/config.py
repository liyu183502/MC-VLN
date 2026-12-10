"""MC-Template 的默认输入和输出路径。"""

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_JAR = PROJECT_ROOT / "mc_template" / "assets" / "minecraft.jar"
DEFAULT_OUTPUT = PROJECT_ROOT / "mc_template" / "library"
