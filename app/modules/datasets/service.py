"""Dataset storage helpers and the shared DS identifier resolution layer."""

import hashlib
import json
import math
import shutil
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq

from app.db.dataset_robots import DatasetRobotRepository
from app.db.datasets import STORAGE_AREAS, DatasetRepository

MAX_METADATA_BYTES = 4 * 1024 * 1024
MAX_EGO_MANIFEST_BYTES = 64 * 1024 * 1024
MAX_LIST_FILES = 500
MAX_CHART_POINTS = 2_000
UNKNOWN_ROBOT_TYPE = "未声明"
DISPLAY_TIMEZONE = ZoneInfo("Asia/Shanghai")
JOINT_FIELDS = ("observation.state", "action")


def robot_type_label(info: dict) -> str:
    """Return a stable display/registry value without mutating dataset metadata."""

    value = info.get("robot_type")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return UNKNOWN_ROBOT_TYPE


def directory(root: Path, area: str, name: str) -> Path | None:
    """Resolve one direct child without following links outside its storage area."""
    if area not in STORAGE_AREAS and area not in {"converted", "qc"}:
        return None
    if not name or name in {".", ".."} or Path(name).name != name or name.startswith("."):
        return None
    try:
        parent = root / area
        child = parent / name
        if parent.is_symlink() or child.is_symlink() or not child.is_dir():
            return None
        if child.resolve().parent != parent.resolve():
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    return child


def safe_file(root: Path, relative: str) -> Path | None:
    part = Path(relative)
    if part.is_absolute() or not part.parts or any(p in {"", ".", ".."} for p in part.parts):
        return None
    try:
        base = root.resolve(strict=True)
        target = (root / part).resolve(strict=True)
        if not target.is_relative_to(base) or not target.is_file():
            return None
        current = root
        for name in part.parts:
            current = current / name
            if current.is_symlink():
                return None
        return target
    except (OSError, RuntimeError, ValueError):
        return None


def read_json(path: Path | None, max_bytes: int = MAX_METADATA_BYTES) -> dict | None:
    if path is None:
        return None
    try:
        if path.stat().st_size > max_bytes:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, UnicodeError, ValueError):
        return None


def size_label(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return "—"


def dataset_info(folder: Path) -> tuple[dict | None, str | None]:
    path = safe_file(folder, "meta/info.json")
    if path is None:
        return None, "未找到可读取的 meta/info.json"
    data = read_json(path)
    if data is None:
        return None, "meta/info.json 不是有效的 JSON 对象或文件过大"
    if not str(data.get("codebase_version", "")).startswith("v3"):
        return None, "仅支持 LeRobot v3 数据集"
    return data, None


def info_digest(folder: Path) -> str:
    path = safe_file(folder, "meta/info.json")
    if path is None:
        raise ValueError("元数据文件不可读取")
    if path.stat().st_size > MAX_METADATA_BYTES:
        raise ValueError("元数据文件过大")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest_digest(folder: Path) -> str:
    path = safe_file(folder, "manifest.json")
    if path is None or path.stat().st_size > MAX_EGO_MANIFEST_BYTES:
        raise ValueError("EGO 数据集清单不可读取")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resolve_registered_dataset(
    root: Path,
    dataset_id: str,
    allowed_areas: tuple[str, ...] = ("raw", "derived", "data"),
    availability: str | None = None,
) -> tuple[dict, Path]:
    """Resolve a public DS identifier to its safe on-disk folder."""
    record = DatasetRepository(root).get(dataset_id)
    if record is None:
        raise ValueError("数据集未登记")
    if record.get("manifest_sha256") is not None:
        raise ValueError("历史 EgoDex 数据集不适用 LeRobot 处理流程")
    if record["storage_area"] not in allowed_areas:
        raise ValueError("数据集所在存储区域不允许执行此操作")
    if availability is not None and record["availability"] != availability:
        raise ValueError("数据集当前不可用于此功能，请先完成质检审核")
    folder = directory(root, record["storage_area"], record["storage_relpath"])
    if folder is None:
        raise ValueError("数据集目录缺失或路径不安全")
    if availability == "available":
        if info_digest(folder) != record["info_sha256"]:
            raise ValueError("数据集元数据已变化，请重新质检")
        # Import lazily because quality.service also uses this resolution layer.
        from app.db.quality import QualityRepository
        from app.modules.quality.service import raw_fingerprint

        tasks = QualityRepository(root).list_tasks(dataset_id=dataset_id, visibility="all")
        latest = tasks[0] if tasks else None
        if (latest is None or latest["status"] != "COMPLETED" or latest["decision"] != "PASS"
                or raw_fingerprint(folder) != latest["raw_fingerprint"]):
            raise ValueError("数据集没有有效的最新质检通过结论")
    return record, folder


def register_dataset(
    root: Path,
    storage_area: str,
    storage_relpath: str,
    display_name: str,
    source_dataset_ids: list[str] | None = None,
    *,
    reserved_id: str | None = None,
    dataset_family: str | None = None,
) -> dict:
    folder = directory(root, storage_area, storage_relpath)
    if folder is None:
        raise ValueError("目录不存在或路径不安全")
    info, error = dataset_info(folder)
    if error:
        raise ValueError(error)
    name = display_name.strip()
    if not 1 <= len(name) <= 100:
        raise ValueError("显示名称须为 1–100 个字符")
    repo = DatasetRepository(root)
    record = repo.register(
        storage_area,
        storage_relpath,
        name,
        robot_type_label(info),
        info_digest(folder),
        source_dataset_ids,
        reserved_id=reserved_id,
        dataset_family=dataset_family,
    )
    try:
        DatasetRobotRepository(root).inherit(record["id"], source_dataset_ids or [])
    except Exception:
        # Keep dataset registration and relationship publication as one logical
        # operation for callers that will roll back their file transaction.
        repo.unregister(record["id"])
        raise
    return record


def publish_staged_dataset(
    root: Path, staged: Path, display_name: str,
    source_dataset_ids: list[str] | None = None,
    *, dataset_family: str | None = None,
) -> dict:
    """Publish a validated staged LeRobot dataset as data/<stable DS id>."""
    if staged.is_symlink() or not staged.is_dir():
        raise ValueError("待发布数据集目录不存在或不安全")
    info, error = dataset_info(staged)
    if error or info is None:
        raise ValueError(error or "数据集元数据无效")
    data_root = root / "data"
    if root.is_symlink() or data_root.is_symlink():
        raise ValueError("数据集存储目录不安全")
    data_root.mkdir(parents=True, exist_ok=True)
    repository = DatasetRepository(root)
    repository.ensure_name_available(display_name)
    dataset_id = repository.reserve_id()
    final = data_root / dataset_id
    if final.exists() or final.is_symlink():
        raise ValueError("数据集编号目录已存在")
    moved = False
    try:
        staged.replace(final)
        moved = True
        return register_dataset(root, "data", dataset_id, display_name,
                                source_dataset_ids, reserved_id=dataset_id,
                                dataset_family=dataset_family)
    except Exception:
        if moved and final.exists():
            try:
                final.replace(staged)
            except OSError:
                shutil.rmtree(final, ignore_errors=True)
        raise


def folder_size(folder: Path) -> int:
    total = 0
    for path in folder.rglob("*"):
        if path.is_file() and not path.is_symlink():
            try:
                if path.resolve().is_relative_to(folder.resolve()):
                    total += path.stat().st_size
            except OSError:
                pass
    return total


def summary(root: Path, name: str, registered: dict | None = None, area: str = "raw") -> dict:
    if registered:
        area = registered["storage_area"]
        name = registered["storage_relpath"]
    folder = directory(root, area, name)
    legacy_ego = bool(registered and registered.get("manifest_sha256") is not None)
    if legacy_ego and folder:
        info = read_json(safe_file(folder, "manifest.json"), MAX_EGO_MANIFEST_BYTES)
        payload = folder / "payload"
        error = None if (info and info.get("format") in {"egodex-v1", "generic-zip-v1"}
                         and payload.is_dir() and not payload.is_symlink()) else "EGO 数据集目录或清单无效"
    else:
        info, error = dataset_info(folder) if folder else (None, "数据集目录缺失")
    report_count = len(reports_for(root, registered["id"])) if registered else 0
    try:
        changed = bool(registered and folder and not error
                       and (registered["manifest_sha256"] != manifest_digest(folder)
                            if legacy_ego else registered["info_sha256"] != info_digest(folder)))
    except (OSError, ValueError):
        changed = True
    state = "missing" if not folder else "invalid" if error else "changed" if changed else "ready"
    collector = DatasetRobotRepository(root).get(registered["id"]) if registered else None
    return {
        "id": registered["id"] if registered else None,
        "name": registered["name"] if registered else name,
        "folder": name,
        "storage_area": area,
        "robot_type": registered["robot_type"] if registered else (
            robot_type_label(info) if info else "—"
        ),
        "episodes": (info or {}).get("clip_count") if legacy_ego else (info or {}).get("total_episodes"),
        "frames": (info or {}).get("total_frames"),
        "fps": (info or {}).get("fps"),
        "version": (info or {}).get("codebase_version", "—"),
        "format_label": "历史 EgoDex" if legacy_ego else "LeRobot v3",
        "file_count": (info or {}).get("file_count") if legacy_ego else None,
        "legacy_ego": legacy_ego,
        "state": state,
        "error": error,
        "report_count": report_count,
        "registered_at": registered["registered_at"] if registered else None,
        "description": registered["description"] if registered else "",
        "tags": registered["tags"] if registered else [],
        "availability": registered["availability"] if registered else "unavailable",
        "dataset_family": registered["dataset_family"] if registered else "vla",
        "status_labels": registered["status_labels"] if registered else [],
        "collector_robot_id": collector["robot_id"] if collector else None,
        "collector_robot_name": collector["robot_name"] if collector else None,
        "collector_robot_status": collector["robot_status"] if collector else None,
    }


def catalog(root: Path) -> tuple[list[dict], list[dict]]:
    """Return active DS records; the first element is kept for legacy callers."""
    repo = DatasetRepository(root)
    records = repo.list()
    managed = [summary(root, row["storage_relpath"], row, row["storage_area"]) for row in records]
    return [], managed


def register_selected(root: Path, folders: list[str], names: dict[str, str] | None = None) -> dict:
    results = []
    errors = []
    for name in dict.fromkeys(folders):
        display_name = (names or {}).get(name, name).strip()
        try:
            record = register_dataset(root, "raw", name, display_name)
            results.append({"folder": name, "id": record["id"]})
        except ValueError as exc:
            errors.append({"folder": name, "message": str(exc)})
    return {"registered": results, "errors": errors}


def files_in(folder: Path, limit: int = MAX_LIST_FILES) -> list[dict]:
    rows = []
    for path in sorted(folder.rglob("*")):
        if len(rows) >= limit:
            break
        if path.is_file() and not path.is_symlink():
            relative = path.relative_to(folder).as_posix()
            if safe_file(folder, relative):
                rows.append({"path": relative, "size": size_label(path.stat().st_size)})
    return rows


def _joint_field_definitions(info: dict) -> list[dict]:
    features = info.get("features")
    features = features if isinstance(features, dict) else {}
    result = []
    for name in JOINT_FIELDS:
        feature = features.get(name)
        if not isinstance(feature, dict):
            continue
        shape = feature.get("shape")
        if not isinstance(shape, list) or len(shape) != 1:
            continue
        try:
            width = int(shape[0])
        except (TypeError, ValueError):
            continue
        dtype = str(feature.get("dtype") or "")
        if width <= 0 or not dtype.startswith(("float", "int")):
            continue
        names = feature.get("names")
        names = names if isinstance(names, list) else []
        labels = [
            str(names[index]).strip()
            if index < len(names) and str(names[index]).strip()
            else f"维度 {index}"
            for index in range(width)
        ]
        result.append({"name": name, "dtype": dtype, "width": width, "names": labels})
    return result


def _episode_indices(folder: Path) -> list[int]:
    indexes: set[int] = set()
    try:
        for path in sorted((folder / "meta" / "episodes").rglob("*.parquet")):
            if not path.is_file() or "episode_index" not in pq.read_schema(path).names:
                continue
            values = pq.read_table(path, columns=["episode_index"])["episode_index"].to_pylist()
            indexes.update(int(value) for value in values if value is not None)
    except (OSError, pa.ArrowException, TypeError, ValueError) as exc:
        raise ValueError("无法读取 Episode 索引。") from exc
    return sorted(indexes)


def _finite_number(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _chart_indexes(length: int) -> list[int]:
    if length <= MAX_CHART_POINTS:
        return list(range(length))
    # Evenly retain the beginning/end and representative points in between.
    last = length - 1
    return sorted({round(index * last / (MAX_CHART_POINTS - 1))
                   for index in range(MAX_CHART_POINTS)})


def joint_series(root: Path, record: dict, episode_index: int, field_name: str) -> dict:
    """Read one real Episode vector feature for a browser line chart."""

    folder = directory(root, record["storage_area"], record["storage_relpath"])
    if folder is None:
        raise ValueError("数据集目录缺失或路径不安全。")
    info, error = dataset_info(folder)
    if error:
        raise ValueError(error)
    definitions = {item["name"]: item for item in _joint_field_definitions(info or {})}
    definition = definitions.get(field_name)
    if definition is None:
        raise ValueError("该数据集没有可绘制的关节字段。")

    tables: list[pa.Table] = []
    try:
        for path in sorted((folder / "data").rglob("*.parquet")):
            if not path.is_file():
                continue
            schema = pq.read_schema(path)
            if "episode_index" not in schema.names:
                continue
            columns = ["episode_index"]
            for name in ("frame_index", "timestamp", field_name):
                if name in schema.names:
                    columns.append(name)
            table = pq.read_table(
                path,
                columns=columns,
                filters=[("episode_index", "=", episode_index)],
            )
            if table.num_rows == 0:
                continue
            if field_name not in table.column_names:
                raise ValueError(f"Episode {episode_index} 的帧数据缺少 {field_name}。")
            tables.append(table)
    except (OSError, pa.ArrowException, TypeError, ValueError) as exc:
        if isinstance(exc, ValueError):
            raise
        raise ValueError(f"无法读取 Episode {episode_index} 的关节数据。") from exc
    if not tables:
        raise ValueError(f"没有找到 Episode {episode_index} 的帧数据。")

    table = pa.concat_tables(tables, promote_options="default")
    rows = table.to_pylist()
    rows.sort(key=lambda row: int(row.get("frame_index") or 0))
    frame_indexes = [int(row.get("frame_index") or index) for index, row in enumerate(rows)]
    if len(frame_indexes) != len(set(frame_indexes)):
        raise ValueError(f"Episode {episode_index} 包含重复 frame_index。")

    timestamps = [_finite_number(row.get("timestamp")) for row in rows]
    if timestamps and all(value is not None for value in timestamps):
        start = timestamps[0] or 0.0
        seconds = [round(float(value) - start, 6) for value in timestamps]
        time_source = "timestamp"
    else:
        fps = _finite_number((info or {}).get("fps"))
        if fps is None or fps <= 0:
            raise ValueError("数据缺少有效 timestamp，且 info.json 中没有有效 fps。")
        start = frame_indexes[0]
        seconds = [round((value - start) / fps, 6) for value in frame_indexes]
        time_source = "frame_index/fps"

    width = int(definition["width"])
    values: list[list[float | None]] = []
    for row in rows:
        raw = row.get(field_name)
        vector = list(raw) if isinstance(raw, (list, tuple)) else [raw]
        if len(vector) != width:
            raise ValueError(
                f"{field_name} 声明为 {width} 维，但 Episode {episode_index} 中存在"
                f" {len(vector)} 维数据。"
            )
        values.append([_finite_number(value) for value in vector])

    selected = _chart_indexes(len(rows))
    return {
        "dataset_id": record["id"],
        "episode_index": episode_index,
        "field": definition,
        "time_source": time_source,
        "total_points": len(rows),
        "sampled": len(selected) < len(rows),
        "points": [
            {"seconds": seconds[index], "values": values[index]}
            for index in selected
        ],
    }


def detail(root: Path, record: dict) -> dict:
    area = record["storage_area"]
    folder_name = record["storage_relpath"]
    folder = directory(root, area, folder_name)
    if folder is None:
        return {"folder": None, "info": {}, "stats": {}, "files": [], "cameras": [], "size": "—"}
    if record.get("manifest_sha256") is not None:
        payload = folder / "payload"
        manifest = read_json(safe_file(folder, "manifest.json"), MAX_EGO_MANIFEST_BYTES) or {}
        clips = manifest.get("clips", []) if isinstance(manifest.get("clips"), list) else []
        files = []
        for clip in clips[:50]:
            for key in ("video", "pose"):
                relative = clip.get(key, "")
                file = safe_file(payload, relative) if payload.is_dir() else None
                if file:
                    files.append({"path": relative, "size": size_label(file.stat().st_size)})
        return {"folder": folder_name, "info": manifest,
                "stats": {}, "files": files, "cameras": [],
                "tasks": sorted({clip.get("task", "") for clip in clips}),
                "size": size_label(manifest.get("expanded_bytes", 0)),
                "joint_fields": [], "episode_indices": [], "episode_error": None}
    info = read_json(safe_file(folder, "meta/info.json")) or {}
    stats = read_json(safe_file(folder, "meta/stats.json")) or {}
    cameras = []
    features = info.get("features")
    features = features if isinstance(features, dict) else {}
    for key, feature in features.items():
        if not isinstance(feature, dict) or feature.get("dtype") != "video":
            continue
        if not isinstance(key, str) or "/" in key or "\\" in key or key in {".", ".."}:
            continue
        camera_dir = folder / "videos" / key
        videos = []
        if camera_dir.is_dir() and not camera_dir.is_symlink():
            for file in sorted(camera_dir.rglob("*.mp4"))[:100]:
                relative = file.relative_to(folder / "videos").as_posix()
                if safe_file(folder / "videos", relative):
                    endpoint = "ego/{}/preview" if record["dataset_family"] == "ego" else "datasets/{}/video"
                    videos.append({"name": file.name, "url": f"/data/{endpoint.format(quote(record['id']))}/{quote(relative, safe='/')}"})
        cameras.append({"key": key, "videos": videos})
    if record["dataset_family"] == "ego":
        return {
            "folder": folder_name, "info": info, "stats": stats,
            "features": features, "files": [], "cameras": cameras,
            "size": size_label(folder_size(folder)),
            "joint_fields": [], "episode_indices": [], "episode_error": None,
        }
    try:
        episode_indices = _episode_indices(folder)
        episode_error = None
    except ValueError as exc:
        episode_indices = []
        episode_error = str(exc)
    return {
        "folder": folder_name,
        "info": info,
        "stats": stats,
        "features": features,
        "files": files_in(folder),
        "cameras": cameras,
        "size": size_label(folder_size(folder)),
        "joint_fields": _joint_field_definitions(info),
        "episode_indices": episode_indices,
        "episode_error": episode_error,
    }


def reports_for(root: Path, dataset_id: str) -> list[dict]:
    folder = directory(root / "reports", "qc", dataset_id)
    if folder is None:
        return []
    rows = []
    for file in sorted(folder.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if file.is_symlink() or not file.is_file() or file.name.startswith("."):
            continue
        data = read_json(file) if file.suffix.lower() == ".json" else None
        rows.append({"name": file.name, "size": size_label(file.stat().st_size),
                     "created_at": datetime.fromtimestamp(
                         file.stat().st_mtime, DISPLAY_TIMEZONE
                     ).strftime("%Y-%m-%d %H:%M"),
                     "decision": (data or {}).get("decision", "—"), "status": (data or {}).get("status", "—")})
    return rows


def _report_storage_folder(
    root: Path,
    dataset_id: str,
    *,
    trashed: bool,
    create: bool = False,
) -> Path | None:
    """Resolve one report folder without following storage symlinks."""

    if (
        not dataset_id
        or Path(dataset_id).name != dataset_id
        or dataset_id.startswith(".")
    ):
        return None
    parts = ("trash", "reports") if trashed else ("reports", "qc")
    current = root
    try:
        for part in parts:
            current = current / part
            if current.is_symlink():
                return None
            if create:
                current.mkdir(exist_ok=True)
            if not current.is_dir():
                return None
        folder = current / dataset_id
        if folder.is_symlink():
            return None
        if create:
            folder.mkdir(exist_ok=True)
        if not folder.is_dir() or folder.resolve().parent != current.resolve():
            return None
        return folder
    except OSError:
        return None


def _safe_report_name(filename: str) -> bool:
    return bool(
        filename
        and Path(filename).name == filename
        and not filename.startswith(".")
        and not filename.endswith(".trash-meta.json")
    )


def trashed_report_file(root: Path, dataset_id: str, filename: str) -> Path | None:
    folder = _report_storage_folder(root, dataset_id, trashed=True)
    if folder is None or not _safe_report_name(filename):
        return None
    return safe_file(folder, filename)


def _trash_metadata_file(folder: Path, filename: str) -> Path:
    return folder / f".{filename}.trash-meta.json"


def trashed_reports_for(root: Path, dataset_id: str) -> list[dict]:
    folder = _report_storage_folder(root, dataset_id, trashed=True)
    if folder is None:
        return []
    rows = []
    for file in sorted(folder.iterdir(), key=lambda path: path.name):
        if file.is_symlink() or not file.is_file() or not _safe_report_name(file.name):
            continue
        metadata = read_json(safe_file(folder, _trash_metadata_file(folder, file.name).name)) or {}
        data = read_json(file) if file.suffix.lower() == ".json" else None
        rows.append({
            "name": file.name,
            "size": size_label(file.stat().st_size),
            "trashed_at": metadata.get("trashed_at", "—"),
            "original_path": metadata.get(
                "original_path", f"reports/qc/{dataset_id}/{file.name}"
            ),
            "decision": (data or {}).get("decision", "—"),
            "status": (data or {}).get("status", "—"),
        })
    rows.sort(key=lambda row: row["trashed_at"], reverse=True)
    return rows


def move_report_to_trash(root: Path, dataset_id: str, filename: str) -> dict:
    source_folder = _report_storage_folder(root, dataset_id, trashed=False)
    source = safe_file(source_folder, filename) if source_folder and _safe_report_name(filename) else None
    if source is None:
        raise ValueError("报告文件不存在")
    destination_folder = _report_storage_folder(root, dataset_id, trashed=True, create=True)
    if destination_folder is None:
        raise OSError("无法创建报告回收站目录")
    destination = destination_folder / filename
    metadata_file = _trash_metadata_file(destination_folder, filename)
    if destination.exists() or metadata_file.exists():
        raise FileExistsError("回收站中已有同名报告，请先恢复")

    metadata = {
        "schema_version": 1,
        "dataset_id": dataset_id,
        "filename": filename,
        "original_path": f"reports/qc/{dataset_id}/{filename}",
        "trash_path": f"trash/reports/{dataset_id}/{filename}",
        "trashed_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    source.replace(destination)
    temporary = metadata_file.with_suffix(metadata_file.suffix + ".tmp")
    try:
        temporary.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(metadata_file)
    except OSError:
        temporary.unlink(missing_ok=True)
        if destination.exists() and not source.exists():
            destination.replace(source)
        raise
    return metadata


def restore_trashed_report(root: Path, dataset_id: str, filename: str) -> dict:
    trash_folder = _report_storage_folder(root, dataset_id, trashed=True)
    source = trashed_report_file(root, dataset_id, filename)
    if trash_folder is None or source is None:
        raise ValueError("回收站报告不存在")
    metadata_file = _trash_metadata_file(trash_folder, filename)
    metadata = read_json(safe_file(trash_folder, metadata_file.name))
    expected = f"reports/qc/{dataset_id}/{filename}"
    if metadata is None or metadata.get("original_path") != expected:
        raise ValueError("回收站元数据缺失或无效")
    destination_folder = _report_storage_folder(root, dataset_id, trashed=False, create=True)
    if destination_folder is None:
        raise OSError("无法创建报告目录")
    destination = destination_folder / filename
    if destination.exists():
        raise FileExistsError("报告目录中已有同名文件，不能覆盖")
    source.replace(destination)
    try:
        metadata_file.unlink()
    except OSError:
        if destination.exists() and not source.exists():
            destination.replace(source)
        raise
    return {
        "dataset_id": dataset_id,
        "filename": filename,
        "original_path": expected,
        "restored": True,
    }


def purge_trashed_report(root: Path, dataset_id: str, filename: str) -> dict:
    folder = _report_storage_folder(root, dataset_id, trashed=True)
    file = trashed_report_file(root, dataset_id, filename)
    if folder is None or file is None:
        raise ValueError("回收站报告不存在")
    metadata = _trash_metadata_file(folder, filename)
    if metadata.is_symlink():
        raise ValueError("回收站报告元数据路径不安全")
    metadata.unlink(missing_ok=True)
    file.unlink()
    return {"dataset_id": dataset_id, "filename": filename, "purged": True}
