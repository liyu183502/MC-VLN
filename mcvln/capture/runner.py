"""按原路线顺序组织采集，同一轨迹供多个英文版本共同引用。"""

from __future__ import annotations

import json
import os
import sys
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Dict, List, Mapping, Optional, Tuple
from urllib.parse import quote

from .config import CaptureConfig
from .follower import RouteFollower
from .recorder import EpisodeRecorder


class CaptureError(RuntimeError):
    """采集运行失败；原始异常保留在 __cause__。"""

    def __init__(self, world_id: str, route_id: str, cause: Exception) -> None:
        self.world_id, self.route_id = world_id, route_id
        self.cleanup_errors: List[str] = []
        super().__init__("Capture failed for {}/{}: {}".format(world_id, route_id, cause))


@dataclass
class CaptureResult:
    output_dir: Path
    config: Dict[str, Any]
    episodes: List[Dict[str, Any]]

    @property
    def num_routes(self) -> int:
        return len(self.episodes)

    @property
    def num_completed(self) -> int:
        return sum(item["status"] == "completed" for item in self.episodes)

    @property
    def num_instructions(self) -> int:
        return sum(len(item["instruction_ids"]) for item in self.episodes if item["status"] == "completed")

    @property
    def index_path(self) -> Path:
        return self.output_dir / "index.json"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": 1, "config": deepcopy(self.config),
            "num_routes": self.num_routes, "num_completed": self.num_completed,
            "num_failed": self.num_routes - self.num_completed,
            "num_instructions": self.num_instructions,
            "episodes": deepcopy(self.episodes),
        }


def _save_index(result: CaptureResult) -> None:
    payload = json.dumps(result.to_dict(), ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    result.output_dir.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", dir=str(result.output_dir),
                                prefix=".index.", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
        os.replace(str(temporary), str(result.index_path))
    finally:
        if temporary is not None:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass


def _routes(data: Any, default_world: str) -> Tuple[List[Dict[str, Any]], str]:
    if isinstance(data, Mapping):
        if "routes" in data:
            default_world = str(data["world_id"]) if data.get("world_id") is not None else default_world
            source = data["routes"]
        elif "route_id" in data:
            source = [data]
        else:
            raise TypeError("Routes must be a list, a route object, or an object with 'routes'.")
    else:
        source = data
    if isinstance(source, (Mapping, str, bytes)):
        raise TypeError("The routes collection must contain route objects.")
    return [dict(route) for route in source], default_world


def _world_id(route: Mapping[str, Any], fallback: str) -> str:
    return str(route["world_id"]) if route.get("world_id") is not None else fallback


def _directory_name(route_id: str) -> str:
    encoded = quote(route_id, safe="")
    return encoded if encoded not in ("", ".", "..") else "route_" + route_id.encode("utf-8").hex()


def capture_from_data(
    routes: Any, instructions: Mapping[str, Any], config: CaptureConfig, *, backend: Any = None,
) -> CaptureResult:
    """读取已在内存中的路线和 instruction 结果，执行采集并写出结果。

    instructions 使用 instruction/generator.py 的 schema_version=1 嵌套格式。
    backend 省略时创建真实 MineStudio 后端，并由本函数负责关闭；传入后端
    时由调用方管理其生命周期。已存在的 index.json 或路线目录不覆盖。
    单条运行异常会保留已写数据和失败原因，然后停止批次并抛出 CaptureError。
    """
    settings = config.to_dict()
    output_dir = Path(config.output_dir)
    if (output_dir / "index.json").exists():
        raise FileExistsError("Capture output already exists; choose a new output_dir: " + str(output_dir))
    records, default_world = _routes(routes, Path(config.map_dir).name)
    if config.route_ids is not None:
        requested = set(config.route_ids)
        missing = requested - {str(route["route_id"]) for route in records}
        if missing:
            raise KeyError("Requested route IDs were not found: " + ", ".join(sorted(missing)))
        records = [route for route in records if str(route["route_id"]) in requested]

    instruction_index = {
        (_world_id(route, default_world), str(route["route_id"])): route
        for route in instructions["routes"]
    }
    tasks = []
    directories = set()
    for route in records:
        route_id = str(route["route_id"])
        world_id = _world_id(route, default_world)
        key = world_id, route_id
        if key not in instruction_index:
            raise KeyError("No instruction record for {}/{}".format(*key))
        directory = output_dir / _directory_name(route_id)
        if directory in directories or directory.exists():
            raise FileExistsError("Capture route directory already exists or is repeated: " + str(directory))
        directories.add(directory)
        tasks.append((route, instruction_index[key], world_id, route_id, directory))

    result = CaptureResult(output_dir, settings, [])
    owned_backend = backend is None
    if not tasks:
        _save_index(result)
        return result
    if backend is None:
        from .backend import create_backend
        backend = create_backend(config)

    try:
        for route, instruction_record, world_id, route_id, directory in tasks:
            recorder = None
            follower = None
            route_error = None
            instruction_ids = [item["instruction_id"] for item in instruction_record["instructions"]]
            summary: Dict[str, Any] = {
                "world_id": world_id, "route_id": route_id,
                "episode_path": directory.relative_to(output_dir).as_posix() + "/episode.json",
                "instruction_ids": instruction_ids,
            }
            try:
                follower = RouteFollower(route["path_world"], config)
                observation = backend.reset_route(
                    route, initial_yaw=follower.initial_yaw, initial_pitch=config.initial_pitch,
                )
                metadata = {
                    "capture_id": quote(world_id, safe="") + "/" + quote(route_id, safe=""),
                    "world_id": world_id, "route_id": route_id,
                    "config": settings, "backend": backend.describe(),
                    "route": deepcopy(route),
                    "instruction_ids": instruction_ids,
                    "instructions": deepcopy(instruction_record["instructions"]),
                    "events": deepcopy(instruction_record.get("events", [])),
                    "time_convention": {"unit": "environment_step", "ticks_per_step": None},
                    "coordinate_convention": {"position": "player_feet_xyz", "angles": "degrees",
                                              "camera_order": ["pitch", "yaw"], "route_offset": [0, 0, 0]},
                }
                recorder = EpisodeRecorder(directory, metadata)
                decision = follower.update(observation.pose, 0)
                recorder.start(observation, decision.to_dict())
                if observation.terminated or observation.truncated:
                    raise RuntimeError("Environment was already ended at the initial observation.")
                best_target = decision.target_index
                best_distance = decision.distance_to_target
                progress_step = 0
                while not decision.done:
                    if observation.terminated or observation.truncated:
                        raise RuntimeError("Environment ended before the route was completed.")
                    if recorder.num_actions >= config.max_steps:
                        raise RuntimeError("Route reached max_steps without reaching its endpoint.")
                    if recorder.num_actions - progress_step >= config.max_steps_without_progress:
                        raise RuntimeError("Route follower made no forward progress within the configured step limit.")

                    observation = backend.step(decision.action)
                    if observation.executed_action is None:
                        raise RuntimeError("Backend must report the action actually executed by step().")
                    next_frame = recorder.num_frames
                    decision = follower.update(observation.pose, next_frame)
                    recorder.append(observation.executed_action, observation, decision.to_dict(), repeat=1)
                    if observation.terminated or observation.truncated:
                        raise RuntimeError("Environment ended during route capture.")
                    if decision.target_index != best_target or decision.distance_to_target < best_distance - 0.01:
                        best_target, best_distance = decision.target_index, decision.distance_to_target
                        progress_step = recorder.num_actions

                recorder.finish(
                    status="completed", reason="route_finished",
                    alignment=follower.alignment(instruction_record.get("events", []), recorder.num_frames),
                )
                summary.update(status="completed", num_frames=recorder.num_frames,
                               num_actions=recorder.num_actions, reason="route_finished")
            except Exception as error:
                route_error = CaptureError(world_id, route_id, error)
                alignment = None
                if recorder is not None:
                    try:
                        alignment = follower.alignment(instruction_record.get("events", []), recorder.num_frames)
                    except Exception as cleanup_error:
                        route_error.cleanup_errors.append("alignment: " + str(cleanup_error))
                    try:
                        recorder.finish(status="aborted", reason=str(error), alignment=alignment)
                    except Exception as cleanup_error:
                        route_error.cleanup_errors.append("episode metadata: " + str(cleanup_error))
                else:
                    summary["episode_path"] = None
                summary.update(status="aborted", reason=str(error),
                               num_frames=recorder.num_frames if recorder is not None else 0,
                               num_actions=recorder.num_actions if recorder is not None else 0)
                result.episodes.append(summary)
                try:
                    _save_index(result)
                except Exception as cleanup_error:
                    route_error.cleanup_errors.append("batch index: " + str(cleanup_error))
                raise route_error from error
            finally:
                if recorder is not None:
                    try:
                        recorder.close()
                    except Exception as cleanup_error:
                        if route_error is None:
                            raise
                        route_error.cleanup_errors.append("recorder close: " + str(cleanup_error))
            result.episodes.append(summary)
            _save_index(result)
    finally:
        if owned_backend:
            active_error = sys.exc_info()[1]
            try:
                backend.close()
            except Exception as cleanup_error:
                if active_error is None:
                    raise
                if isinstance(active_error, CaptureError):
                    active_error.cleanup_errors.append("backend close: " + str(cleanup_error))
    return result


def capture_routes(config: CaptureConfig, *, backend: Any = None) -> CaptureResult:
    """按配置读取现有路线和指令文件，执行并保存采集。"""
    with Path(config.routes_path).open("r", encoding="utf-8") as stream:
        routes = json.load(stream)
    with Path(config.instructions_path).open("r", encoding="utf-8") as stream:
        instructions = json.load(stream)
    return capture_from_data(routes, instructions, config, backend=backend)
