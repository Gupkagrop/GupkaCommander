"""Проверка локальной активации по фразе."""
import time
from unittest.mock import MagicMock

import numpy as np

from core.voice.voice_pipeline import VoicePipeline


def test_wake_prefix_and_one_followup() -> None:
    seen: list[str] = []
    wake = MagicMock()
    stt = MagicMock()
    pipeline = VoicePipeline(transcriber=stt, wake_phrase_enabled=True,
                             on_transcription=seen.append, on_wake_detected=wake)
    audio = [np.ones(512, dtype=np.float32)]
    for phrase in ("случайная речь", "Губка, слушай", "Открой Блокнот",
                   "ещё команда", "Commander, listen! Open Calculator"):
        stt.transcribe.return_value = phrase
        pipeline._process_audio_buffer(audio)
    assert seen == ["Открой Блокнот", "Open Calculator"]
    wake.assert_called_once()


def test_wake_expiry_cancel_mute_and_ptt() -> None:
    seen: list[str] = []
    stt = MagicMock()
    pipeline = VoicePipeline(transcriber=stt, wake_phrase_enabled=True,
                             push_to_talk=True, on_transcription=seen.append)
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
