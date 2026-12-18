"""Проверки голосового конвейера и обработки звука."""

import json
import queue
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from core.voice.sentence_streamer import SentenceAccumulator
from core.voice.transcriber import FasterWhisperTranscriber
from core.voice.vad_detector import VADDetector
from core.voice.voice_pipeline import PipelineState, VoicePipeline


class MockAudioCapture:
    """Мок для захвата аудио с очередью чанков."""

    def __init__(self) -> None:
        self.chunks_queue: queue.Queue[np.ndarray | None] = queue.Queue()
        self.started = False
        self.stopped = False
        self.cleared = False

    def start(self) -> None:
        self.started = True
        self.stopped = False

    def stop(self) -> None:
        self.stopped = True
        self.started = False

    def read_chunk(self, timeout: float | None = None) -> np.ndarray | None:
        try:
            return self.chunks_queue.get(timeout=timeout or 0.05)
        except queue.Empty:
            return None

    def clear(self) -> None:
        self.cleared = True
        while not self.chunks_queue.empty():
            try:
                self.chunks_queue.get_nowait()
            except queue.Empty:
                break

    def is_active(self) -> bool:
        return self.started and not self.stopped

    def mute(self) -> None:
        self.muted = True

    def unmute(self) -> None:
        self.muted = False


class MockVADDetector:
    """Мок для детектора речи с управляемым флагом speech."""

    def __init__(self, is_speech_active: bool = False) -> None:
        self._is_speech_active = is_speech_active
        self.speech_flags: list[bool] = []
        self.reset_count = 0

    @property
    def is_speech_active(self) -> bool:
        return self._is_speech_active

    @is_speech_active.setter
    def is_speech_active(self, value: bool) -> None:
        self._is_speech_active = value

    def process_chunk(self, chunk: np.ndarray) -> bool:
        if self.speech_flags:
            val = self.speech_flags.pop(0)
            self._is_speech_active = val
            return val
        return self._is_speech_active

    def reset_states(self) -> None:
        self.reset_count += 1
        self._is_speech_active = False


class MockTranscriber:
    """Мок для транскрибера STT."""

    def __init__(self, return_text: str = "Тестовая транскрипция") -> None:
        self.return_text = return_text
        self.transcribed_audios: list[np.ndarray] = []

    def transcribe(self, audio: np.ndarray, language: str = "ru", beam_size: int = 1) -> str:
        self.transcribed_audios.append(audio)
        return self.return_text


class MockSynthesizer:
    """Мок для синтезатора речи TTS с поддержкой Barge-In."""

    def __init__(self) -> None:
        self._speaking = False
        self.spoken_texts: list[str] = []
        self.stopped = False

    def speak(self, text: str, blocking: bool = False) -> None:
        self._speaking = True
        self.spoken_texts.append(text)
        if blocking:
            self._speaking = False

    def stop(self) -> None:
        self._speaking = False
        self.stopped = True

    def is_speaking(self) -> bool:
        return self._speaking


def test_push_to_talk_admits_one_phrase() -> None:
    capture = MockAudioCapture()
    vad = MockVADDetector()
    recognizer = MockTranscriber(return_text="Тест")
    completed = threading.Event()
    pipeline = VoicePipeline(
        audio_capture=capture,
        vad_detector=vad,
        transcriber=recognizer,
        synthesizer=MockSynthesizer(),
        push_to_talk=True,
        on_transcription=lambda _: completed.set(),
    )
    speech = np.ones(512, dtype=np.float32)
    silence = np.zeros(512, dtype=np.float32)
    pipeline.start()
    try:
        capture.chunks_queue.put(speech)
        assert not completed.wait(0.10)
        assert pipeline.arm_voice_capture()
        time.sleep(0.075)
        vad.speech_flags = [True, False, True, False]
        for chunk in (speech, silence, speech, silence):
            capture.chunks_queue.put(chunk)
        assert completed.wait(1)
        time.sleep(0.08)
        assert len(recognizer.transcribed_audios) == 1
        pipeline.set_muted(True)
        assert not pipeline.arm_voice_capture()
    finally:
        pipeline.stop()


def test_push_to_talk_interrupts_playback_and_accepts_new_command() -> None:
    capture = MockAudioCapture()
    vad = MockVADDetector()
    synth = MockSynthesizer()
    receiver = MagicMock()
    pipeline = VoicePipeline(
        audio_capture=capture,
        vad_detector=vad,
        transcriber=MockTranscriber(return_text="Новая команда"),
        synthesizer=synth,
        push_to_talk=True,
        wake_phrase_enabled=True,
        echo_tail_seconds=0,
        on_transcription=receiver,
    )
    pipeline.start()
    try:
        pipeline.speak("Старый ответ")
        assert synth.is_speaking()
        assert pipeline.arm_voice_capture()
        assert not synth.is_speaking()
        assert pipeline.state == PipelineState.IDLE
        time.sleep(0.10)
        vad.speech_flags = [True, False]
        capture.chunks_queue.put(np.ones(512, dtype=np.float32))
        capture.chunks_queue.put(np.zeros(512, dtype=np.float32))
        for _ in range(100):
            if receiver.called:
                break
            time.sleep(0.01)
        receiver.assert_called_once_with("Новая команда")
    finally:
        pipeline.stop()


def test_cancelled_recognition_cannot_deliver_a_late_transcript() -> None:
    transcriber = MagicMock()
    entered = threading.Event()
    finish = threading.Event()
    receiver = MagicMock()

    def recognize(_audio: np.ndarray) -> str:
        entered.set()
        assert finish.wait(2)
        return "Запоздалая команда"

    transcriber.transcribe.side_effect = recognize
    pipeline = VoicePipeline(transcriber=transcriber, on_tagged_transcription=receiver)
    worker = threading.Thread(
        target=pipeline._process_audio_buffer,
        args=([np.ones(512, dtype=np.float32)],),
    )
    worker.start()
    try:
        assert entered.wait(1)
        pipeline.cancel_voice_capture()
    finally:
        finish.set()
        worker.join(timeout=3)
    assert not worker.is_alive()
    receiver.assert_not_called()


def test_voice_settings_apply_to_loaded_vad(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Порог и пауза применяются к загруженному детектору без перезапуска."""
    monkeypatch.setattr(VADDetector, "_init_session", lambda self: None)
    settings = tmp_path / "settings.json"
    settings.write_text(
        json.dumps({"audio": {"vad_threshold": 0.7, "silence_duration_ms": 500}}),
        encoding="utf-8",
    )
    pipeline = VoicePipeline.from_settings(settings)
    detector = pipeline.vad_detector
    assert isinstance(detector, VADDetector)
    assert detector.threshold == 0.7
    assert detector.silence_duration_ms == 500
    quiet_voice = np.full(512, 0.015, dtype=np.float32)
    assert not detector.process_chunk(quiet_voice)

    settings.write_text(
        json.dumps({"audio": {"vad_threshold": 0.3, "silence_duration_ms": 200}}),
        encoding="utf-8",
    )
    pipeline.reload_engines_from_settings()
    assert pipeline.vad_detector is detector
    assert detector.threshold == 0.3
    assert detector.silence_duration_ms == 200
    assert detector.process_chunk(quiet_voice)

    silence = np.zeros(512, dtype=np.float32)
    for _ in range(6):
        assert not detector.process_chunk(silence)
        assert detector.is_speech_active
    assert not detector.process_chunk(silence)
    assert not detector.is_speech_active


def test_wake_prefix_and_one_followup() -> None:
    seen: list[str] = []
    wake = MagicMock()
    stt = MagicMock()
    pipeline = VoicePipeline(
        transcriber=stt,
        wake_phrase_enabled=True,
        on_transcription=seen.append,
        on_wake_detected=wake,
    )
    audio = [np.ones(512, dtype=np.float32)]
    for phrase in (
        "случайная речь",
        "Губка, слушай",
        "Открой Блокнот",
        "ещё команда",
        "Commander, listen! Open Calculator",
    ):
        stt.transcribe.return_value = phrase
        pipeline._process_audio_buffer(audio)
    assert seen == ["Открой Блокнот", "Open Calculator"]
    wake.assert_called_once()


def test_wake_expiry_cancel_mute_and_ptt() -> None:
    seen: list[str] = []
    stt = MagicMock()
    pipeline = VoicePipeline(
        transcriber=stt, wake_phrase_enabled=True, push_to_talk=True, on_transcription=seen.append
    )
    audio = [np.ones(512, dtype=np.float32)]
    stt.transcribe.return_value = "Губка слушай"
    pipeline._process_audio_buffer(audio)
    pipeline._wake_until = time.monotonic() - 1
    stt.transcribe.return_value = "Открой Блокнот"
    pipeline._process_audio_buffer(audio)
    assert not seen
    pipeline._process_audio_buffer(audio, ptt_utterance=True)
    assert seen == ["Открой Блокнот"]
    pipeline._wake_until = time.monotonic() + 8
    pipeline.cancel_voice_capture()
    pipeline._process_audio_buffer(audio)
    assert seen == ["Открой Блокнот"]
    pipeline.set_muted(True)
    stt.transcribe.return_value = "Губка слушай открой Блокнот"
    pipeline._process_audio_buffer(audio)
    assert seen == ["Открой Блокнот"]


class DummySegment:
    """Заглушка сегмента распознавания Faster-Whisper."""

    def __init__(self, text: str) -> None:
        self.text = text


def test_transcriber_transcribe_multiple_segments() -> None:
    """Проверка корректной конкатенации и очистки нескольких сегментов."""
    mock_model = MagicMock()
    mock_model.transcribe.return_value = (
        [
            DummySegment(" Открой "),
            DummySegment(" браузер "),
            DummySegment(" пожалуйста. "),
        ],
        MagicMock(),
    )

    transcriber = FasterWhisperTranscriber(model_factory=lambda *a, **kw: mock_model)
    transcriber.initialize()

    audio = np.ones(8000, dtype=np.float32) * 0.1
    text = transcriber.transcribe(audio, language="ru", beam_size=2)

    assert text == "Открой браузер пожалуйста."
    args, kwargs = mock_model.transcribe.call_args
    assert kwargs["language"] == "ru"
    assert kwargs["beam_size"] == 2
    assert kwargs["vad_filter"] is False


def test_transcriber_empty_audio() -> None:
    """Проверка обработки пустого или нулевого аудиосигнала."""
    mock_factory = MagicMock()
    transcriber = FasterWhisperTranscriber(model_factory=mock_factory)

    assert transcriber.transcribe(np.array([], dtype=np.float32)) == ""
    assert transcriber.transcribe(None) == ""  # type: ignore[arg-type]
    mock_factory.assert_not_called()


def test_transcriber_audio_preprocessing_types() -> None:
    """Проверка нормализации размерностей и форматов (int16, 2D, float64)."""
    mock_model = MagicMock()
    mock_model.transcribe.return_value = ([DummySegment("тест")], MagicMock())

    transcriber = FasterWhisperTranscriber(model_factory=lambda *a, **kw: mock_model)
    transcriber.initialize()

    # 1. Проверка 2D int16 PCM данных
    int16_audio = np.array([[16384], [-16384], [0]], dtype=np.int16)
    transcriber.transcribe(int16_audio)

    passed_audio = mock_model.transcribe.call_args[0][0]
    assert passed_audio.ndim == 1
    assert passed_audio.dtype == np.float32
    assert np.isclose(passed_audio[0], 16384.0 / 32767.0, atol=1e-3)

    # 2. Проверка float64
    float64_audio = np.array([0.5, -0.5], dtype=np.float64)
    transcriber.transcribe(float64_audio)
    passed_audio_2 = mock_model.transcribe.call_args[0][0]
    assert passed_audio_2.dtype == np.float32


def test_speech_state_transitions() -> None:
    """Проверка цепочки переходов: тишина -> начало речи -> пауза -> конец фразы."""
    vad = VADDetector(
        model_path="non_existent.onnx",
        silence_duration_ms=100,  # ~3 чанка по 32 мс
        energy_threshold=0.02,
    )

    loud_chunk = np.ones(512, dtype=np.float32) * 0.1
    silent_chunk = np.zeros(512, dtype=np.float32)

    # 1. Первый кадр речи -> speech_start=True, is_speech_active=True
    is_speech = vad.process_chunk(loud_chunk)
    assert is_speech
    assert vad.is_speech_active
    assert vad.is_speech_start
    assert not vad.is_speech_end

    # 2. Второй кадр речи -> speech_start=False, is_speech_active=True
    is_speech = vad.process_chunk(loud_chunk)
    assert is_speech
    assert vad.is_speech_active
    assert not vad.is_speech_start
    assert not vad.is_speech_end

    # 3. Первый кадр тишины (32 мс < 100 мс) -> речь продолжается
    vad.process_chunk(silent_chunk)
    assert vad.is_speech_active
    assert not vad.is_speech_start
    assert not vad.is_speech_end

    # 4. Второй кадр тишины (64 мс < 100 мс) -> речь еще продолжается
    vad.process_chunk(silent_chunk)
    assert vad.is_speech_active
    assert not vad.is_speech_end

    # 5. Третий кадр тишины (96 мс < 100 мс) -> речь еще продолжается
    vad.process_chunk(silent_chunk)
    assert vad.is_speech_active
    assert not vad.is_speech_end

    # 6. Четвертый кадр тишины (128 мс >= 100 мс) -> фиксация окончания фразы!
    vad.process_chunk(silent_chunk)
    assert not vad.is_speech_active
    assert vad.is_speech_end

    # 7. Последующий кадр тишины -> speech_end сбрасывается в False
    vad.process_chunk(silent_chunk)
    assert not vad.is_speech_active
    assert not vad.is_speech_end


def test_input_normalization_int16() -> None:
    """Проверка автоматической конвертации целочисленных аудиосэмплов."""
    vad = VADDetector(model_path="non_existent.onnx", energy_threshold=0.01)
    int16_chunk = np.ones(512, dtype=np.int16) * 10000

    is_speech = vad.process_chunk(int16_chunk)
    assert is_speech
    assert vad.is_speech_active


def test_sentence_accumulator_basic_punctuation_split() -> None:
    """Проверка разделения по базовым знакам препинания с пробелом."""
    acc = SentenceAccumulator()
    chunks = ["Привет! ", "Как твои ", "дела? ", "Все отлично."]

    results: list[str] = []
    for chunk in chunks:
        results.extend(acc.feed(chunk))

    assert results == ["Привет!", "Как твои дела?"]

    # Хвост без завершающего пробела возвращается через flush()
    tail = acc.flush()
    assert tail == "Все отлично."


def test_sentence_accumulator_fractional_numbers_protection() -> None:
    """Проверка защиты от ложного разбиения на дробных числах (3.14, 0.5)."""
    acc = SentenceAccumulator()
    text = "Константа пи равна 3.14 примерно. А половина — это 0.5 ровно."

    results = list(acc.feed(text))
    assert results == ["Константа пи равна 3.14 примерно."]

    tail = acc.flush()
    assert tail == "А половина — это 0.5 ровно."


def test_qwen_failure_routes_remaining_sentences_to_fallback() -> None:
    import requests

    from core.voice.qwen_tts_synthesizer import QwenTTSSynthesizer

    session = MagicMock(spec=requests.Session)
    session.post.side_effect = requests.ConnectionError("offline")
    fallback = MockSynthesizer()
    synth = QwenTTSSynthesizer(session=session, fallback_synthesizer=fallback)
    synth.speak_stream(iter(["Первая фраза.", "Вторая фраза."]), blocking=True)
    assert fallback.spoken_texts == ["Первая фраза.", "Вторая фраза."]
    assert synth.backend == QwenTTSSynthesizer.BACKEND_FALLBACK


def test_english_recording_uses_english_recognition_and_delivers_command() -> None:
    from core.routing.intent_router import ExecutionTier, IntentRouter

    class Recognizer:
        def transcribe(self, audio, language=None):
            assert language == "en"
            assert len(audio) == 512
            return "Open Notepad and type a message"

    received = []
    pipeline = VoicePipeline(transcriber=Recognizer(), on_transcription=received.append)
    pipeline._stt_language = "en"
    pipeline._process_audio_buffer([np.ones(512, dtype=np.float32)])
    assert len(received) == 1
    assert IntentRouter().route(received[0]).tier == ExecutionTier.AUTONOMOUS_AGENT
