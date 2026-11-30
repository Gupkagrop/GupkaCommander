"""Сравнивает версии llama.cpp на локальной модели и синтетических задачах Windows."""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import socket
import statistics
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import requests
from PIL import Image, ImageDraw

from core.bootstrap import DependencyManager
from core.brain.llama_manager import LlamaServerManager
from core.brain.llm_client import DEFAULT_CHAT_SYSTEM_PROMPT
from core.brain.model_lifecycle import save_preferred_backend

CASES = {
    "chat": (
        "Ответь одним предложением, почему дождевые облака имеют серый цвет.",
        "Объясни одним предложением, почему листья осенью меняют цвет.",
        "Что такое ярлык программы в Windows? Одно предложение.",
    ),
    "uia": (
        "Пользователь просит проверить, доступен ли новый драйвер. "
        "В окне NVIDIA App есть элементы «Главная», «Драйверы», "
        "«Скачать драйвер 581.15» и «Установленная версия 580.97». "
        "Перепиши только номер доступной версии.",
    ),
    "image": ("Прочитай номер версии после «Update available» во второй строке изображения.",),
    "long_uia": (
        "\n".join(
            (
                "Наблюдение UI Automation. Не выполняй действий. Выведи только доступную версию.",
                '[1] Text "Доступна версия драйвера 581.15" @ (413, 226)',
                *(
                    f'[{i}] Button "Открыть параметры экрана {i}" @ (410, {i * 5})'
                    for i in range(2, 122)
                ),
                "Установлена версия 580.97. Какая версия доступна по наблюдению?",
            )
        ),
    ),
}

_CHAT_TOPICS = (
    "гроза",
    "иней",
    "океан",
    "эхо",
    "магнит",
    "батарейка",
    "радуга",
    "снег",
    "туман",
    "ветер",
    "облако",
    "планета",
    "метеор",
    "луна",
    "телескоп",
    "компас",
    "барометр",
    "прилив",
    "мираж",
    "фотосинтез",
    "гейзер",
    "вулкан",
    "ледник",
    "песчаная дюна",
    "линза",
    "спектр",
    "аккумулятор",
    "радиоволна",
    "теплопроводность",
    "плотность",
)


def _windows_fixture() -> str:
    image = Image.new("RGB", (440, 170), "#202020")
    draw = ImageDraw.Draw(image)
    draw.text((30, 30), "NVIDIA App | Drivers", fill="white", font_size=20)
    draw.text((30, 70), "Update available: 581.15", fill="white", font_size=20)
    draw.text((30, 110), "Installed: 580.97", fill="white", font_size=20)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _request(base: str, case: str, prompt: str, tokens: int) -> tuple[dict[str, float], str]:
    message: Any = prompt
    if case == "image":
        message = [
            {"type": "image_url", "image_url": {"url": _windows_fixture()}},
            {"type": "text", "text": prompt},
        ]
    system = DEFAULT_CHAT_SYSTEM_PROMPT
    if case != "chat":
        system = "Переписывай данные из запроса или изображения дословно. Отвечай кратко."
    body: dict[str, Any] = {
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": message},
        ],
        "temperature": 0,
        "max_tokens": tokens,
        "stream": True,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    started = time.perf_counter()
    first = None
    pieces: list[str] = []
    with requests.post(base, json=body, stream=True, timeout=(2, 90)) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.startswith(b"data: {"):
                continue
            data = json.loads(line[6:])
            choices = data.get("choices", [])
            text = choices[0]["delta"].get("content") if choices else None
            if text:
                if first is None:
                    first = time.perf_counter()
                pieces.append(text)
    if first is None:
        raise RuntimeError("Запрос завершился без видимого текста.")
    return {
        "first_ms": round((first - started) * 1000, 1),
        "total_ms": round((time.perf_counter() - started) * 1000, 1),
    }, "".join(pieces)


def _measure(
    manager: LlamaServerManager, binary: Path, cold_runs: int, chat_runs: int
) -> dict[str, Any]:
    url = f"http://127.0.0.1:{manager.port}/v1/chat/completions"
    cold: list[dict[str, float]] = []
    try:
        before = manager.vram_used_mb()
        for run_index in range(cold_runs):
            ready, response = _cold_start(manager, binary, url)
            cold.append({"ready_ms": ready, **response})
            if run_index + 1 < cold_runs:
                manager.stop()
        layers = manager.gpu_layers_loaded()
        vram = manager.vram_used_mb()
        cases = _warm_cases(url)
        chat = _measure_chat(url, chat_runs)
        delta = vram - before if vram is not None and before is not None else None
        return {
            "cold": cold,
            "cases": cases,
            "layers": layers,
            "gpu_delta_mib": delta,
            "engine_version": manager.engine_version(),
            "chat": chat,
        }
    finally:
        manager.stop()


def _cold_start(
    manager: LlamaServerManager, binary: Path, url: str
) -> tuple[float, dict[str, float]]:
    started = time.perf_counter()
    if not manager.start_model(binary, lambda: False, force=True):
        raise RuntimeError("llama-server не запустился.")
    ready = round((time.perf_counter() - started) * 1000, 1)
    response, _ = _request(url, "chat", "Ответь одним словом: готов.", 4)
    return ready, response


def _warm_cases(url: str) -> list[dict[str, Any]]:
    timings: list[dict[str, Any]] = []
    for case, prompts in CASES.items():
        for prompt in prompts:
            result, answer = _request(url, case, prompt, 64)
            success = bool(answer.strip()) if case == "chat" else "581.15" in answer
            timings.append(
                {
                    "case": case,
                    "passed": success,
                    **({"answer": answer[:160]} if case != "chat" else {}),
                    **result,
                }
            )
    return timings


def _measure_chat(url: str, runs: int) -> dict[str, float | int]:
    if not runs:
        return {}
    samples = sorted(
        _request(url, "chat", f"Объясни одним предложением термин «{topic}».", 64)[0]["first_ms"]
        for topic in _CHAT_TOPICS[:runs]
    )
    return {"samples": len(samples), "p95_first_ms": samples[math.ceil(len(samples) * 0.95) - 1]}


def _score(result: dict[str, Any]) -> float | None:
    cases = result.get("cases", [])
    offloaded = result.get("layers") or (result.get("gpu_delta_mib") or 0) >= 512
    cold = result.get("cold", [])
    reliable_start = cold and all(
        run["ready_ms"] <= 25_000 and run["first_ms"] <= 45_000 for run in cold
    )
    if (
        not offloaded
        or not reliable_start
        or not cases
        or not all(case["passed"] for case in cases)
    ):
        return None
    windows = [case["total_ms"] for case in cases if case["case"] != "chat"]
    return float(statistics.median(windows))


def main() -> int:
    """Запускает замеры по очереди на отдельном локальном порту."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--bin-dir", type=Path)
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--cold-runs", type=int, default=5, choices=range(1, 11))
    parser.add_argument("--chat-runs", type=int, default=30, choices=range(31))
    parser.add_argument("--backend", choices=("cuda", "vulkan", "cpu"))
    parser.add_argument("--context-window", type=int, choices=(4096, 8192))
    parser.add_argument("--select", action="store_true")
    args = parser.parse_args()
    models = args.data_dir.resolve() / "models"
    bin_dir = (args.bin_dir or args.data_dir / "bin").resolve()
    if args.install:
        _install_backends(args.data_dir, models, bin_dir)
    with TemporaryDirectory(prefix="gupka-benchmark-") as scratch:
        settings = args.data_dir / "config" / "settings.json"
        if args.context_window:
            settings = _context_settings(settings, Path(scratch), args.context_window)
        manager = LlamaServerManager(
            models_dir=models,
            bin_dir=bin_dir,
            settings_path=settings,
            port=_free_port(),
            vlm_ready_timeout=90,
        )
        candidates = [
            item for item in manager.model_backends() if not args.backend or item[0] == args.backend
        ]
        if not candidates or not manager.find_model_paths()[0]:
            parser.error("Укажите каталог с весами VLM и бинарником llama-server.exe.")
        return _compare(manager, candidates, args.cold_runs, args.chat_runs, args.select)


def _context_settings(settings: Path, scratch: Path, context: int) -> Path:
    """Проверяет альтернативное окно контекста без правки пользовательского профиля."""
    config = json.loads(settings.read_text(encoding="utf-8-sig"))
    config.setdefault("models", {}).setdefault("llm", {})["context_window"] = context
    override = scratch / "settings.json"
    override.write_text(json.dumps(config), encoding="utf-8")
    return override


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _install_backends(data: Path, models: Path, bin_dir: Path) -> None:
    dependencies = DependencyManager(models, bin_dir, data / "config" / "bootstrap-state.json")
    with requests.Session() as session:
        for backend in ("vulkan", "cuda"):
            try:
                dependencies.install_llama_backend(
                    backend, session, threading.Event(), lambda *_: None
                )
            except (OSError, RuntimeError, requests.RequestException) as exc:
                print(f"{backend}: {exc}", flush=True)


def _compare(
    manager: LlamaServerManager,
    candidates: list[tuple[str, Path]],
    runs: int,
    chat_runs: int,
    select: bool,
) -> int:
    results: list[tuple[float, str, Path]] = []
    for backend, binary in candidates:
        try:
            result = _measure(manager, binary, runs, chat_runs)
            score = _score(result)
            if score is not None:
                results.append((score, backend, binary))
        except (OSError, RuntimeError, ValueError, requests.RequestException) as exc:
            result = {"error": str(exc)}
        print(json.dumps({"backend": backend, "binary": str(binary), **result}), flush=True)
    if select and len({backend for _, backend, _ in results}) >= 2:
        _, backend, binary = min(results)
        save_preferred_backend(manager.bin_dir, backend, binary)
        print(json.dumps({"selected": backend}), flush=True)
    return 0 if results else 1


if __name__ == "__main__":
    raise SystemExit(main())
