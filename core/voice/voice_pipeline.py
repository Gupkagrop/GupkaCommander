"""
> [!NOTE]
> Модуль core.voice.voice_pipeline: Оркестратор голосового конвейера GupkaCommander.
> Координирует захват звука, VAD, распознавание речи (STT), синтез (TTS) и Barge-In.
"""

from __future__ import annotations

import gc
import json
import logging
import math
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import numpy as np

from core.paths import get_asset_path

logger = logging.getLogger(__name__)

DEFAULT_SPEAKER_REF_FILENAME = "default_speaker_ru.wav"
DEFAULT_SPEAKER_REF_TEXT = "Привет! Я Губка Коммандер, локальный голосовой помощник для Windows."


@dataclass(frozen=True)
class _EngineConfig:
    """Параметры голосовых движков, считанные из settings.json."""

    stt_engine: str
    stt_language: str
    tts_engine: str
    tts_base_url: str
    tts_lang: str
    speaker_ref_path: Path | None
    speaker_ref_text: str | None
    vad_threshold: float
    silence_duration_ms: int
    push_to_talk: bool = False
    wake_phrase_enabled: bool = False


class PipelineState(StrEnum):
    """Состояния голосового конвейера."""

    IDLE = "IDLE"
    LISTENING = "LISTENING"
    PROCESSING = "PROCESSING"
    SPEAKING = "SPEAKING"


@runtime_checkable
class AudioCaptureProtocol(Protocol):
    """Протокол для захвата аудио."""

    def start(self) -> None: ...
    def stop(self) -> None: ...
    def read_chunk(self, timeout: float | None = None) -> np.ndarray | None: ...
    def clear(self) -> None: ...
    def is_active(self) -> bool: ...
    def mute(self) -> None: ...
    def unmute(self) -> None: ...


@runtime_checkable
class VADDetectorProtocol(Protocol):
    """Протокол для детектора активности речи."""

    def process_chunk(self, chunk: np.ndarray) -> bool: ...
    def reset_states(self) -> None: ...
    @property
    def is_speech_active(self) -> bool: ...


@runtime_checkable
class TranscriberProtocol(Protocol):
    """Протокол для распознавания речи (STT)."""

    def transcribe(
        self, audio: np.ndarray, language: str | None = "ru", beam_size: int = 1
    ) -> str: ...


@runtime_checkable
class SynthesizerProtocol(Protocol):
    """Протокол для синтезатора речи (TTS)."""

    def speak(self, text: str, blocking: bool = False) -> None: ...
    def stop(self) -> None: ...
    def is_speaking(self) -> bool: ...


class PlaybackEvent(threading.Event):
    """Сигнал остановки с однократным уведомлением о записи аудио."""

    def __init__(
        self, on_started: Callable[[], None] | None, parent: threading.Event | None = None
    ) -> None:
        super().__init__()
        self._on_started = on_started
        self._parent = parent

    def is_set(self) -> bool:
        return super().is_set() or (self._parent is not None and self._parent.is_set())

    def report_started(self) -> None:
        """Вызывается после первой успешной записи в поток вывода."""
        callback = self._on_started
        self._on_started = None
        if callback is not None and not self.is_set():
            try:
                callback()
            except Exception:
                logger.exception("Ошибка обратного вызова начала озвучивания.")


class VoicePipeline:
    """Голосовой конвейер GupkaCommander с поддержкой Barge-In и VAD-активации."""

    def __init__(
        self,
        audio_capture: AudioCaptureProtocol | None = None,
        vad_detector: VADDetectorProtocol | None = None,
        transcriber: TranscriberProtocol | None = None,
        synthesizer: SynthesizerProtocol | None = None,
        silence_duration_ms: int = 500,
        sample_rate: int = 16000,
        chunk_size: int = 512,
        on_state_changed: Callable[[PipelineState], None] | None = None,
        on_speech_start: Callable[[], None] | None = None,
        on_transcription: Callable[[str], None] | None = None,
        on_speech_end: Callable[[], None] | None = None,
        on_audio_level: Callable[[float], None] | None = None,
        echo_guard: bool = False,
        echo_tail_seconds: float = 0.45,
        stt_engine: str = "faster-whisper",
        stt_language: str = "ru",
        tts_engine: str = "piper",
        tts_base_url: str = "http://127.0.0.1:8081",
        tts_lang: str = "ru",
        speaker_ref_path: str | Path | None = None,
        speaker_ref_text: str | None = None,
        settings_path: Path | None = None,
        vad_threshold: float = 0.5,
        push_to_talk: bool = False,
        on_tagged_transcription: Callable[[str, int], None] | None = None,
        wake_phrase_enabled: bool = False,
        on_wake_detected: Callable[[], None] | None = None,
    ) -> None:
        """Инициализация голосового конвейера с внедрением зависимостей."""
        self._audio_capture = audio_capture
        self._vad_detector = vad_detector
        self._transcriber = transcriber
        self._synthesizer = synthesizer
        self._injected_vad: bool = vad_detector is not None
        self._injected_transcriber: bool = transcriber is not None
        self._injected_synthesizer: bool = synthesizer is not None

        self.silence_duration_ms = silence_duration_ms
        self.vad_threshold = vad_threshold
        self.sample_rate = sample_rate
        self.chunk_size = chunk_size
        self._echo_guard = echo_guard
        self._echo_tail_seconds = max(0.0, echo_tail_seconds)
        self._echo_guard_until: float = 0.0
        self._stt_engine = stt_engine
        self._stt_language = stt_language if stt_language in {"ru", "en", "auto"} else "ru"
        self._tts_engine = tts_engine
        self._tts_base_url = tts_base_url
        self._tts_lang = (tts_lang or "ru").strip() or "ru"
        self._speaker_ref_path: Path | None = (
            Path(speaker_ref_path) if speaker_ref_path is not None else None
        )
        self._speaker_ref_text = speaker_ref_text
        self._settings_path = settings_path

        self.on_state_changed = on_state_changed
        self.on_speech_start = on_speech_start
        self.on_transcription = on_transcription
        self.on_tagged_transcription = on_tagged_transcription
        self.on_speech_end = on_speech_end
        self.on_audio_level = on_audio_level

        self._state: PipelineState = PipelineState.IDLE
        self._state_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._loop_thread: threading.Thread | None = None
        self._is_muted: bool = False
        self.push_to_talk = push_to_talk
        self.wake_phrase_enabled = wake_phrase_enabled
        self.on_wake_detected = on_wake_detected
        self._wake_until = 0.0
        self._ptt_until = 0.0
        self._ptt_generation = 0

        self._silence_chunks_threshold = self._silence_chunk_count()

    def _silence_chunk_count(self) -> int:
        """Переводит паузу в число кадров с округлением вверх."""
        return max(
            1, math.ceil(self.silence_duration_ms * self.sample_rate / (1000 * self.chunk_size))
        )

    @property
    def audio_capture(self) -> AudioCaptureProtocol:
        """Ленивая инициализация AudioCapture при отсутствии внешней зависимости."""
        if self._audio_capture is None:
            from core.voice.audio_capture import AudioCapture

            self._audio_capture = AudioCapture()
        return self._audio_capture

    @property
    def vad_detector(self) -> VADDetectorProtocol:
        """Ленивая инициализация VADDetector при отсутствии внешней зависимости."""
        if self._vad_detector is None:
            from core.voice.vad_detector import VADDetector

            self._vad_detector = VADDetector(
                sample_rate=self.sample_rate,
                chunk_size=self.chunk_size,
                threshold=self.vad_threshold,
                silence_duration_ms=self.silence_duration_ms,
            )
            self._apply_vad_settings()
        return self._vad_detector

    @classmethod
    def from_settings(
        cls,
        settings_path: Path | None = None,
        **kwargs: Any,
    ) -> VoicePipeline:
        """Создает VoicePipeline, считывая выбранные движки STT/TTS из settings.json."""
        cfg = cls._read_engine_config(settings_path)
        kwargs.setdefault("stt_engine", cfg.stt_engine)
        kwargs.setdefault("stt_language", cfg.stt_language)
        kwargs.setdefault("tts_engine", cfg.tts_engine)
        kwargs.setdefault("tts_base_url", cfg.tts_base_url)
        kwargs.setdefault("tts_lang", cfg.tts_lang)
        kwargs.setdefault("speaker_ref_path", cfg.speaker_ref_path)
        kwargs.setdefault("speaker_ref_text", cfg.speaker_ref_text)
        kwargs.setdefault("settings_path", settings_path)
        kwargs.setdefault("vad_threshold", cfg.vad_threshold)
        kwargs.setdefault("silence_duration_ms", cfg.silence_duration_ms)
        kwargs.setdefault("push_to_talk", cfg.push_to_talk)
        kwargs.setdefault("wake_phrase_enabled", cfg.wake_phrase_enabled)
        return cls(**kwargs)

    @staticmethod
    def _resolve_default_speaker_ref(
        raw_path: object, raw_text: object
    ) -> tuple[Path | None, str | None]:
        """Определяет путь и текст эталонного голоса (или дефолтный WAV из assets)."""
        ref_path_str = str(raw_path).strip() if raw_path else ""
        ref_text_str = str(raw_text).strip() if raw_text else ""
        if ref_path_str:
            return Path(ref_path_str), (ref_text_str or None)

        default_ref = get_asset_path(DEFAULT_SPEAKER_REF_FILENAME)
        if default_ref.is_file():
            return default_ref, (ref_text_str or DEFAULT_SPEAKER_REF_TEXT)
        return None, (ref_text_str or None)

    @classmethod
    def _read_engine_config(cls, settings_path: Path | None = None) -> _EngineConfig:
        """Считывает параметры движков STT/TTS и speaker_ref из settings.json."""
        from core.paths import get_config_path

        path = settings_path if settings_path is not None else get_config_path("settings.json")
        stt_engine = "faster-whisper"
        stt_language = "ru"
        tts_engine = "piper"
        tts_base_url = "http://127.0.0.1:8081"
        tts_lang = "ru"
        raw_ref_path: object = None
        raw_ref_text: object = None
        audio_cfg: object = None

        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                audio_cfg = data.get("audio") if isinstance(data, dict) else None
                models_cfg = data.get("models", {}) if isinstance(data, dict) else {}
                stt_cfg = models_cfg.get("stt", {}) if isinstance(models_cfg, dict) else {}
                if isinstance(stt_cfg, dict) and stt_cfg.get("engine"):
                    stt_engine = str(stt_cfg["engine"])
                if isinstance(stt_cfg, dict) and stt_cfg.get("language") in {"ru", "en", "auto"}:
                    stt_language = stt_cfg["language"]

                tts_cfg = models_cfg.get("tts", {}) if isinstance(models_cfg, dict) else {}
                if isinstance(tts_cfg, dict):
                    if tts_cfg.get("engine"):
                        tts_engine = str(tts_cfg["engine"])
                    if tts_cfg.get("port"):
                        tts_base_url = f"http://127.0.0.1:{int(tts_cfg['port'])}"
                    if tts_cfg.get("lang"):
                        tts_lang = str(tts_cfg["lang"]).strip() or "ru"
                    raw_ref_path = tts_cfg.get("speaker_ref_path")
                    raw_ref_text = tts_cfg.get("speaker_ref_text")
            except Exception as exc:
                logger.debug("Ошибка чтения конфигурации голосовых движков из %s: %s", path, exc)

        speaker_ref_path, speaker_ref_text = cls._resolve_default_speaker_ref(
            raw_ref_path, raw_ref_text
        )
        threshold, silence_duration_ms = cls._read_vad_settings(audio_cfg)
        return _EngineConfig(
            stt_engine=stt_engine,
            stt_language=stt_language,
            tts_engine=tts_engine,
            tts_base_url=tts_base_url,
            tts_lang=tts_lang,
            speaker_ref_path=speaker_ref_path,
            speaker_ref_text=speaker_ref_text,
            vad_threshold=threshold,
            silence_duration_ms=silence_duration_ms,
            push_to_talk=isinstance(audio_cfg, dict) and audio_cfg.get("push_to_talk") is True,
            wake_phrase_enabled=isinstance(audio_cfg, dict)
            and audio_cfg.get("wake_phrase_enabled") is True,
        )

    @staticmethod
    def _read_vad_settings(audio_cfg: object) -> tuple[float, int]:
        """Читает порог и длительность паузы независимо друг от друга."""
        if not isinstance(audio_cfg, dict):
            return 0.5, 600
        try:
            threshold = float(audio_cfg.get("vad_threshold", 0.5))
        except (ValueError, TypeError, OverflowError):
            threshold = 0.5
        try:
            duration_ms = int(audio_cfg.get("silence_duration_ms", 600))
        except (ValueError, TypeError, OverflowError):
            duration_ms = 600
        return (
            threshold if 0.10 <= threshold <= 0.95 else 0.5,
            duration_ms if 200 <= duration_ms <= 2000 else 600,
        )

    def _resolve_stt_engine(self) -> str:
        """Возвращает нормализованный идентификатор STT-движка."""
        if self._stt_engine == "auto":
            cfg = self._read_engine_config(self._settings_path)
            return cfg.stt_engine.strip().lower()
        return self._stt_engine.strip().lower()

    def _resolve_tts_engine(self) -> str:
        """Возвращает нормализованный идентификатор TTS-движка."""
        if self._tts_engine == "auto":
            cfg = self._read_engine_config(self._settings_path)
            self._tts_base_url = cfg.tts_base_url
            self._tts_lang = cfg.tts_lang
            self._speaker_ref_path = cfg.speaker_ref_path
            self._speaker_ref_text = cfg.speaker_ref_text
            return cfg.tts_engine.strip().lower()
        return self._tts_engine.strip().lower()

    @property
    def transcriber(self) -> TranscriberProtocol:
        """Ленивая инициализация STT-движка (GigaAM v3 ONNX или Faster-Whisper)."""
        if self._transcriber is None:
            engine = self._resolve_stt_engine() if self._stt_language == "ru" else "faster-whisper"
            if engine in {"gigaam", "gigaam-v3", "gigaam_v3", "gigaam-v3-onnx"}:
                from core.voice.gigaam_transcriber import GigaAMOnnxTranscriber

                self._transcriber = GigaAMOnnxTranscriber()
            else:
                from core.voice.transcriber import FasterWhisperTranscriber

                self._transcriber = FasterWhisperTranscriber(
                    download_root=None, local_files_only=True
                )
        return self._transcriber

    @property
    def synthesizer(self) -> SynthesizerProtocol:
        """Ленивая инициализация TTS-движка (Qwen3-TTS с откатом на Piper или Piper)."""
        with self._state_lock:
            if self._synthesizer is None:
                self._synthesizer = self._create_synthesizer()
            return self._synthesizer

    def _create_synthesizer(self) -> SynthesizerProtocol:
        """Создаёт настроенный экземпляр движка без загрузки модели."""
        engine = self._resolve_tts_engine()
        if engine not in {"qwen3-tts", "qwen-tts", "qwen_tts"}:
            from core.voice.synthesizer import PiperSynthesizer

            return PiperSynthesizer()

        from core.voice.qwen_tts_synthesizer import QwenTTSSynthesizer

        ref_path = self._speaker_ref_path
        ref_text = self._speaker_ref_text
        if ref_path is None:
            ref_path, ref_text = self._resolve_default_speaker_ref(None, ref_text)
        return QwenTTSSynthesizer(
            base_url=self._tts_base_url,
            lang=self._tts_lang,
            speaker_ref_path=ref_path,
            speaker_ref_text=ref_text,
        )

    def reload_engines_from_settings(self) -> None:
        """Применяет настройки VAD и меняет экземпляры голосовых движков по необходимости."""
        cfg = self._read_engine_config(self._settings_path)
        old_synth: SynthesizerProtocol | None = None

        with self._state_lock:
            stt_changed = (
                cfg.stt_engine.strip().lower() != self._stt_engine.strip().lower()
                or cfg.stt_language != self._stt_language
            )
            tts_changed = (
                cfg.tts_engine.strip().lower() != self._tts_engine.strip().lower()
                or cfg.tts_base_url != self._tts_base_url
                or cfg.tts_lang != self._tts_lang
                or cfg.speaker_ref_path != self._speaker_ref_path
                or cfg.speaker_ref_text != self._speaker_ref_text
            )

            self._stt_engine = cfg.stt_engine
            self._stt_language = cfg.stt_language
            self._tts_engine = cfg.tts_engine
            self._tts_base_url = cfg.tts_base_url
            self._tts_lang = cfg.tts_lang
            self._speaker_ref_path = cfg.speaker_ref_path
            self._speaker_ref_text = cfg.speaker_ref_text

            self.vad_threshold = cfg.vad_threshold
            self.silence_duration_ms = cfg.silence_duration_ms
            if self.wake_phrase_enabled != cfg.wake_phrase_enabled:
                self.cancel_voice_capture()
                self.wake_phrase_enabled = cfg.wake_phrase_enabled
            if self.push_to_talk != cfg.push_to_talk:
                self.cancel_voice_capture()
                self.push_to_talk = cfg.push_to_talk
            self._silence_chunks_threshold = self._silence_chunk_count()
            self._apply_vad_settings()

            if stt_changed and not self._injected_transcriber:
                self._transcriber = None
            if tts_changed:
                old_synth = self._synthesizer
                if not self._injected_synthesizer:
                    self._synthesizer = None

        if old_synth is not None:
            try:
                old_synth.stop()
            except Exception as exc:
                logger.debug("Ошибка остановки прежнего синтезатора при смене настроек: %s", exc)

    def _apply_vad_settings(self) -> None:
        """Обновляет загруженный детектор без перезапуска ONNX."""
        if self._injected_vad or self._vad_detector is None:
            return
        from core.voice.vad_detector import VADDetector

        if isinstance(self._vad_detector, VADDetector):
            self._vad_detector.threshold = self.vad_threshold
            self._vad_detector.silence_duration_ms = self.silence_duration_ms

    def release_models(self) -> None:
        """Безопасно останавливает синтезатор и сбрасывает ссылки на модели для снятия lock-ов."""
        with self._state_lock:
            old_synth = self._synthesizer
            if old_synth is not None:
                try:
                    old_synth.stop()
                except Exception as exc:
                    logger.debug("Ошибка остановки синтезатора при освобождении моделей: %s", exc)

            if not self._injected_vad:
                self._vad_detector = None
            if not self._injected_transcriber:
                self._transcriber = None
            if not self._injected_synthesizer:
                self._synthesizer = None

        gc.collect()

    @property
    def state(self) -> PipelineState:
        """Текущее состояние конвейера."""
        with self._state_lock:
            return self._state

    def _set_state(self, new_state: PipelineState) -> None:
        """Потокобезопасная смена состояния с вызовом обратного вызова."""
        callback_to_run: Callable[[PipelineState], None] | None = None
        with self._state_lock:
            if self._state == new_state:
                return
            self._state = new_state
            callback_to_run = self.on_state_changed

        if callback_to_run is not None:
            self._safe_invoke(callback_to_run, new_state)

    def _safe_invoke(self, fn: Callable[..., None], *args: object) -> None:
        """Безопасный вызов пользовательского хука с перехватом исключений."""
        try:
            fn(*args)
        except Exception as exc:
            logger.exception("Ошибка при выполнении обратного вызова %s: %s", fn, exc)

    def start(self) -> None:
        """Запуск конвейера в фоновом потоке-демоне."""
        with self._state_lock:
            if self._loop_thread is not None and self._loop_thread.is_alive():
                logger.warning("Голосовой конвейер уже запущен.")
                return

            self._stop_event.clear()
            self.audio_capture.start()
            self._set_state(PipelineState.IDLE)

            self._loop_thread = threading.Thread(
                target=self._pipeline_loop,
                name="VoicePipelineThread",
                daemon=True,
            )
            self._loop_thread.start()
            logger.info("Голосовой конвейер успешно запущен.")

    def stop(self) -> None:
        """Остановка конвейера и освобождение ресурсов."""
        self._stop_event.set()
        self.cancel_voice_capture()

        self.stop_speaking()

        try:
            self.audio_capture.stop()
        except Exception as exc:
            logger.warning("Ошибка при остановке захвата аудио: %s", exc)

        if self._loop_thread is not None and self._loop_thread.is_alive():
            self._loop_thread.join(timeout=2.0)
            self._loop_thread = None

        self._set_state(PipelineState.IDLE)
        logger.info("Голосовой конвейер остановлен.")

    def stop_speaking(self) -> None:
        """Останавливает текущую речь без инициализации синтезатора."""
        synth = self._synthesizer
        if synth is not None:
            try:
                synth.stop()
            except Exception as exc:
                logger.warning("Ошибка при остановке синтезатора: %s", exc)
        if self.state == PipelineState.SPEAKING:
            self._set_state(PipelineState.IDLE)

    def prepare_tts(self) -> None:
        """Подготавливает выбранный голос в фоновом потоке."""
        if self._injected_synthesizer or self._stop_event.is_set():
            return
        from core.voice.qwen_tts_synthesizer import QwenTTSSynthesizer
        from core.voice.synthesizer import PiperSynthesizer

        synth = self.synthesizer
        if isinstance(synth, (PiperSynthesizer, QwenTTSSynthesizer)):
            synth.prepare()

    def is_running(self) -> bool:
        """Проверка активности фонового потока конвейера."""
        return (
            self._loop_thread is not None
            and self._loop_thread.is_alive()
            and not self._stop_event.is_set()
        )

    def set_muted(self, muted: bool) -> None:
        """
        Устанавливает состояние отключения микрофона (Mute).

        Args:
            muted: True, если микрофон отключен.
        """
        with self._state_lock:
            self._is_muted = muted
            capture = self._audio_capture
            if capture is not None:
                if hasattr(capture, "is_muted"):
                    capture.is_muted = muted
                if muted:
                    if hasattr(capture, "mute"):
                        capture.mute()
                    if hasattr(capture, "clear"):
                        capture.clear()
                else:
                    if hasattr(capture, "unmute"):
                        capture.unmute()

            if muted:
                self.cancel_voice_capture()
                self.stop_speaking()
                if self._state == PipelineState.LISTENING:
                    self._set_state(PipelineState.IDLE)
                if self.on_audio_level is not None:
                    self._safe_invoke(self.on_audio_level, 0.0)
        logger.info("Состояние микрофона в VoicePipeline: muted=%s", muted)

    def is_muted(self) -> bool:
        """Проверяет, отключен ли микрофон."""
        with self._state_lock:
            return self._is_muted

    def arm_voice_capture(self) -> bool:
        """Разрешает одну фразу после явного нажатия горячей клавиши."""
        with self._state_lock:
            if not self.push_to_talk or self._is_muted or not self.is_running():
                return False
            # Сохраняем защиту от хвоста эха, даже если звук уже остановлен.
            self._is_echo_suppressed()
            self.stop_speaking()
            self.audio_capture.clear()
            self._ptt_generation += 1
            self._wake_until = 0.0
            self._ptt_until = time.monotonic() + 15
            return True

    def cancel_voice_capture(self) -> None:
        """Отбрасывает текущую активацию и запоздалый результат распознавания."""
        with self._state_lock:
            self._ptt_generation += 1
            self._ptt_until = 0.0
            self._wake_until = 0.0

    def accepts_transcription(self, generation: int) -> bool:
        """Перепроверяет актуальность результата на стороне получателя."""
        with self._state_lock:
            return (
                generation == self._ptt_generation
                and not self._is_muted
                and not self._stop_event.is_set()
            )

    def speak(
        self,
        text: str,
        blocking: bool = False,
        *,
        on_playback_started: Callable[[], None] | None = None,
    ) -> None:
        """Воспроизведение речи через выбранный голосовой движок."""
        if self._echo_guard:
            self._echo_guard_until = max(
                self._echo_guard_until,
                time.monotonic() + self._echo_tail_seconds,
            )
        self._set_state(PipelineState.SPEAKING)
        try:
            synth = self.synthesizer
            if on_playback_started is not None:
                from core.voice.qwen_tts_synthesizer import QwenTTSSynthesizer
                from core.voice.synthesizer import PiperSynthesizer

                if isinstance(synth, (PiperSynthesizer, QwenTTSSynthesizer)):
                    synth.speak(text, blocking=blocking, on_playback_started=on_playback_started)
                else:
                    synth.speak(text, blocking=blocking)
            else:
                synth.speak(text, blocking=blocking)
        finally:
            if self._echo_guard:
                self._echo_guard_until = max(
                    self._echo_guard_until,
                    time.monotonic() + self._echo_tail_seconds,
                )
            if blocking or not self.synthesizer.is_speaking():
                self._set_state(PipelineState.IDLE)

    def _is_echo_suppressed(self) -> bool:
        """Проверяет, подавлен ли вход микрофона из-за речи ассистента и хвоста эха."""
        if not self._echo_guard and not self.wake_phrase_enabled:
            return False

        now = time.monotonic()
        synth = self._synthesizer
        is_speaking = False
        if synth is not None:
            try:
                is_speaking = bool(synth.is_speaking())
            except Exception:
                is_speaking = False

        if is_speaking or self.state == PipelineState.SPEAKING:
            self._echo_guard_until = max(
                self._echo_guard_until,
                now + self._echo_tail_seconds,
            )
            return True

        return now < self._echo_guard_until

    def _handle_barge_in_if_speaking(self) -> None:
        """Немедленное прерывание воспроизведения речи при начале речи пользователя."""
        if self._synthesizer is None or not self._synthesizer.is_speaking():
            return
        logger.info("Barge-In: речь обнаружена во время синтеза. Прерываем синтезатор.")
        self.stop_speaking()

    def _check_speech_end(
        self,
        is_speech_chunk: bool,
        silence_counter: int,
    ) -> tuple[bool, int]:
        """Определение завершения речи по VAD или порогу пауз."""
        vad_active = getattr(self.vad_detector, "is_speech_active", None)
        if vad_active is not None:
            # Если детектор явно сообщает о завершении активности речи
            return not vad_active, silence_counter

        # Резервный расчет по количеству чанков тишины
        if not is_speech_chunk:
            silence_counter += 1
        else:
            silence_counter = 0

        is_ended = silence_counter >= self._silence_chunks_threshold
        return is_ended, silence_counter

    def _process_audio_buffer(
        self,
        buffer: list[np.ndarray],
        generation: int | None = None,
        *,
        ptt_utterance: bool = False,
    ) -> None:
        """Конкатенация аудиобуфера, отправка в STT и вызов хука транскрипции."""
        if not buffer:
            self._set_state(PipelineState.IDLE)
            return

        self._set_state(PipelineState.PROCESSING)
        if generation is None:
            with self._state_lock:
                generation = self._ptt_generation
        try:
            audio_array = np.concatenate(buffer, axis=0).astype(np.float32)
            if self._stt_language == "ru":
                transcription = self.transcriber.transcribe(audio_array)
            else:
                language = None if self._stt_language == "auto" else self._stt_language
                transcription = self.transcriber.transcribe(audio_array, language=language)
            if not self.accepts_transcription(generation):
                return
            if self.wake_phrase_enabled and not ptt_utterance:
                transcription = self._wake_command(transcription, generation)
                if not transcription:
                    return
            if self.on_tagged_transcription is not None:
                self._safe_invoke(self.on_tagged_transcription, transcription, generation)
            elif self.on_transcription is not None:
                self._safe_invoke(self.on_transcription, transcription)
        except Exception as exc:
            logger.exception("Ошибка при распознавании речи: %s", exc)
        finally:
            with self._state_lock:
                if self._state == PipelineState.PROCESSING:
                    self._state = PipelineState.IDLE
                    if self.on_state_changed is not None:
                        self._safe_invoke(self.on_state_changed, PipelineState.IDLE)

    def _wake_command(self, text: str, generation: int) -> str:
        """Принимает команду с ключевой фразой или в коротком окне после неё."""
        match = re.match(r"^\s*(?:губка\W+слушай|commander\W+listen)(?=$|[^\w])\W*", text, re.I)
        with self._state_lock:
            if generation != self._ptt_generation or self._is_muted or self._stop_event.is_set():
                return ""
            now = time.monotonic()
            if match:
                command = text[match.end():].strip()
                self._wake_until = now + 8.0 if not command else 0.0
                if not command and self.on_wake_detected:
                    self._safe_invoke(self.on_wake_detected)
                return command
            if now < self._wake_until:
                self._wake_until = 0.0
                return text.strip()
            self._wake_until = 0.0
            return ""

    def _pipeline_loop(self) -> None:
        """Главный цикл фонового потока конвейера."""
        speech_chunks: list[np.ndarray] = []
        is_speech_active = False
        silence_counter = 0
        ptt_utterance = False
        with self._state_lock:
            recorded_generation = self._ptt_generation

        while not self._stop_event.is_set():
            # Если находились в состоянии SPEAKING, но синтез завершился
            if self.state == PipelineState.SPEAKING and not self.synthesizer.is_speaking():
                self._set_state(PipelineState.IDLE)

            chunk = self.audio_capture.read_chunk(timeout=0.05)
            with self._state_lock:
                muted = self._is_muted
                ptt = self.push_to_talk
                generation = self._ptt_generation
                ptt_armed = ptt and time.monotonic() < self._ptt_until
                armed = not ptt or ptt_armed or self.wake_phrase_enabled

            generation_changed = recorded_generation != generation
            recorded_generation = generation
            if muted or not armed or generation_changed or self._is_echo_suppressed():
                if self.on_audio_level is not None and (muted or armed or is_speech_active):
                    self._safe_invoke(self.on_audio_level, 0.0)
                if is_speech_active:
                    is_speech_active = False
                    speech_chunks.clear()
                    silence_counter = 0
                    try:
                        self.vad_detector.reset_states()
                    except Exception:
                        pass
                    if self.state == PipelineState.LISTENING:
                        self._set_state(PipelineState.IDLE)
                continue
            if chunk is None:
                continue

            if self.on_audio_level is not None:
                try:
                    if len(chunk) > 0:
                        rms = float(np.sqrt(np.mean(np.square(chunk.astype(np.float32)))))
                        level = min(1.0, max(0.0, rms))
                    else:
                        level = 0.0
                    self._safe_invoke(self.on_audio_level, level)
                except Exception as exc:
                    logger.debug("Ошибка вычисления RMS уровня: %s", exc)

            is_speech = bool(self.vad_detector.process_chunk(chunk))

            if is_speech:
                self._handle_barge_in_if_speaking()
                if not is_speech_active:
                    is_speech_active = True
                    ptt_utterance = ptt_armed
                    self._set_state(PipelineState.LISTENING)
                    if self.on_speech_start is not None:
                        self._safe_invoke(self.on_speech_start)

            if is_speech_active:
                speech_ended, silence_counter = self._check_speech_end(is_speech, silence_counter)
                if not speech_ended or is_speech:
                    speech_chunks.append(chunk)

                if speech_ended:
                    is_speech_active = False
                    silence_counter = 0
                    if self.on_speech_end is not None:
                        self._safe_invoke(self.on_speech_end)

                    current_buffer = list(speech_chunks)
                    speech_chunks.clear()
                    try:
                        self.vad_detector.reset_states()
                    except Exception as exc:
                        logger.warning("Ошибка reset_states() у VAD: %s", exc)

                    if ptt_utterance:
                        with self._state_lock:
                            if generation != self._ptt_generation:
                                continue
                            self._ptt_until = 0.0
                    self._process_audio_buffer(
                        current_buffer, generation, ptt_utterance=ptt_utterance
                    )
