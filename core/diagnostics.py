"""Идентификация сборки, каталога данных и локальных движков."""

import json
import subprocess
from pathlib import Path

from core.brain.llama_manager import LlamaServerManager
from core.brain.model_settings import parse_local_model_settings
from core.paths import get_bundle_root, get_config_path, get_data_root, is_frozen


def source_revision(root: Path) -> dict[str, object]:
    try:
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
        dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=root, text=True)
        return {"git_sha": sha, "dirty": bool(dirty)}
    except (OSError, subprocess.CalledProcessError):
        return {"git_sha": None, "dirty": None}


def capture_diagnostics() -> dict[str, object]:
    root = get_bundle_root()
    if is_frozen():
        try:
            revision = json.loads((root / "build_revision.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            revision = {"git_sha": None, "dirty": None}
    else:
        revision = source_revision(root)
    manager = LlamaServerManager()
    model, projector = manager.find_model_paths()
    try:
        settings_path = get_config_path("settings.json")
        raw_settings = json.loads(settings_path.read_text(encoding="utf-8"))
        configured = parse_local_model_settings(raw_settings)
    except (OSError, ValueError):
        configured = None
    return {
        "build": revision,
        "packaged": is_frozen(),
        "data_root": str(get_data_root()),
        "model": str(model) if model else None,
        "configured_model_source": configured.source if configured else "bundled",
        "hybrid_local_source": (
            configured.hybrid_local_source if configured and configured.source == "hybrid" else None
        ),
        "external_model": (
            configured.model
            if configured and (
                configured.source in {"ollama", "openrouter"}
                or (configured.source == "hybrid" and configured.hybrid_local_source == "ollama")
            )
            else None
        ),
        "cloud_vision_model": (
            configured.cloud_model
            if configured and configured.source == "hybrid" and configured.cloud_supports_images
            else None
        ),
        "projector": str(projector) if projector else None,
        "available_backends": {name: str(binary) for name, binary in manager.model_backends()},
    }
