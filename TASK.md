# Project Living State Tracker (TASK.md)

> [!NOTE]
> **Назначение файла:** Живой журнал состояния проекта GupkaCommander для сквозной памяти между чатами ("Zero-Context-Amnesia").
> Обновляется агентом в конце каждого выполненного этапа или задачи (Stage 4 SOP).

## 1. Project Health & Stage
- **Текущий этап:** Проверка следующего выпуска после 2.0.1.
- **Состояние:** Стабильный выпуск 2.0.1 прошёл 979 автоматических тестов. Результаты приёмки портативной сборки и контрольные суммы в разделе 51.
- **Обновлено:** 2026-12-14.
- **Active Branch:** `main`

## 2. Completed Milestones
- [x] **2026-11-19 Исследование и архитектурное проектирование:** Проведен глубокий анализ подходов к автономным Computer-Use агентам (UI-TARS, Qwen2.5-VL, OmniParser v2, Fast-Path). Разработана 4-уровневая архитектура (Fast-Path -> UIA -> Browser Bridge -> Vision Fallback), спроектирован CPU-контур для голоса (VAD + Whisper + Piper) и подготовлены базовые спецификации. (Commit: `26b4609`)
- [x] **2026-11-19 Глубокий анализ и утверждение идеального стека:** Проведен сравнительный анализ моделей и библиотек под профиль RTX 5050 (8GB VRAM) / i5-14450HX. Утверждена связка: PySide6 (GUI) + Silero VAD/Faster-Whisper/Piper TTS (CPU) + Qwen2.5-VL-3B-Instruct Q4 через llama-server (GPU ~2.6GB VRAM) + Windows Registry/UIA/mss/rapidfuzz. Документ зафиксирован в `docs/architecture/ideal_stack_analysis.md`. (Commit: `077c51c`)
- [x] **2026-11-19 Ребрендинг в GupkaCommander и оформление репозитория:** Утверждено название проекта GupkaCommander. Сформирован конфигурационный файл `pyproject.toml`, подготовлена эталонная структура каталогов (`core/`, `gui/`, `tests/`), обновлены манифесты и презентационный `README.md`. Репозиторий на GitHub переименован в `Gupkagrop/GupkaCommander`, обновлен git remote origin. (Commit: `3981f4c`)
- [x] **2026-11-19 Реализация Спринта 1 (Fast-Path Core):** Роем автономных агентов (`app-finder`, `os-controller`, `failsafe`, `verifier`) реализовано ядро автоматизации: сканер реестра/.lnk с rapidfuzz (`core/app_finder.py`), исполнитель веб/шелл/win32 (`core/os_controller.py`), монитор прерываний Esc и Mouse Shake (`core/failsafe.py`). Написаны 74 модульных и интеграционных теста (`tests/`), 100% тестов пройдены успешно, 0 ошибок mypy strict и ruff. (Commit: `252b05e`)
- [x] **2026-11-19 Реализация Спринта 2 (Voice Pipeline на CPU):** Роем автономных агентов (`audio-vad`, `stt-tts`, `pipeline-orch`, `verifier-2`) реализован полный речевой контур на CPU с нулевым расходом VRAM: захват 16 кГц PCM с кольцевым буфером (`AudioCapture`), Silero VAD v5 с отсечением пауз (`VADDetector`), CTranslate2 Faster-Whisper INT8 (`FasterWhisperTranscriber`), многоуровневый Piper TTS синтез (`PiperSynthesizer`) и оркестратор `VoicePipeline` с мгновенным перебиванием речи (Barge-In). Написаны 50 новых тестов (всего 124 теста в проекте), 100% тестов пройдены успешно, 0 ошибок mypy strict и ruff. (Commit: `a8afab5`)
- [x] **2026-11-19 Реализация Спринта 3 (PySide6 GUI & System Tray):** Роем автономных агентов (`ui-components`, `spotlight-app`, `verifier-3`) реализован графический интерфейс в стиле Windows 11 Fluent Dark: плавающий безорамочный `SpotlightBar` с вызовом по `Alt+Space` через Win32 `RegisterHotKey`, анимированный эквалайзер речевой активности `WaveformWidget`, выдвижное полотно карточек истории `ChatDrawer`, системный трей с динамической индикацией `TrayManager` и точка входа `main.py` (`GupkaCommanderApp`) с потокобезопасным мостом `VoiceBridge`. Написаны 60 новых тестов (всего 184 теста в проекте), 100% тестов пройдены успешно, 0 ошибок mypy strict и ruff. (Commit: `d396cd7`)
- [x] **2026-11-19 Реализация Спринта 4 (Cognitive Brain, Routing & Vision Grounding):** Роем автономных агентов (`router-brain`, `vision-grounding`, `verifier-4`) реализовано когнитивное ядро и координатное зрение: двухуровневый маршрутизатор с Fast-Path First (`IntentRouter`), OpenAI-совместимый клиент `LocalLLMClient` с поддержкой 8 системных инструментов и автономным `FallbackRuleEngine`, модуль захвата экрана `ScreenCapture` (mss + Win32 DPI awareness + dhash) и координатный агент `VisionAgent` с плавным S-curve наведением курсора, верификацией изменения кадра и безопасным прерыванием по Esc. Написано 103 новых теста (всего 287 тестов в проекте), 100% тестов пройдены успешно, 0 ошибок mypy strict и ruff. (Commit: `32794c4`)
- [x] **2026-11-19 Реализация Спринта 5 (Deployment, Models Setup & Windows Autostart):** Роем автономных агентов (`packager`, `model-fetcher`, `verifier-5`, `monitor-5`) реализованы утилиты дистрибуции и автономного развертывания: скрипт загрузки весов моделей с докачкой (`scripts/download_models.py` для Silero VAD, Piper TTS ru_RU, Whisper и Qwen2.5-VL GGUF), генератор многослойной Fluent Dark иконки `assets/gupka_commander.ico` (`scripts/generate_icon.py`), скрипт создания Windows-ярлыков на Рабочем столе и в автозагрузке (`scripts/create_shortcut.py`), скрипты запуска `llama-server.exe` под NVIDIA RTX 5050 (`scripts/run_llama_server.bat` и `.ps1`) и интеграция локальных путей моделей в ядро и GUI. Написано 44 новых теста (всего 331 тест в проекте), 100% тестов пройдены успешно, 0 ошибок mypy strict и ruff. (Commit: `12bedff`)
- [x] **2026-11-19 Создание корневых скриптов запуска (1-Click Launchers):** Добавлены файлы быстрого запуска в корень проекта: `start.bat` (запуск в 1 клик с автопроверкой окружения и моделей), `setup.bat` (мастер первоначальной настройки под ключ с созданием ярлыка), `start_quiet.vbs` (тихий запуск в трей без окна консоли) и `start.ps1` (PowerShell скрипт с поддержкой флагов `-Background` и `-Setup`). Написано 4 теста в `tests/test_launch_scripts.py` (всего 335 тестов), 100% green. (Commit: `fb0afb3`)
- [x] **2026-11-19 Реализация Вектора 1 (Microsoft UI Automation / Tier 1 UIA):** Роем автономных агентов (`uia-engineer`, `router-brain-v1`, `verifier-uia`, `monitor-7`) реализован уровень семантического управления Windows UIA без компьютерного зрения: модуль `core/uia/uia_controller.py` (`UIAutomationManager`) на базе нативного Microsoft UIA с безопасным поиском окон/кнопок/полей за 30-50 мс, поддержка `Intent.UI_AUTOMATION` в `IntentRouter`, регистрация 3 системных инструментов (`click_ui_element`, `type_into_ui_element`, `inspect_ui_elements`) в `LocalLLMClient` и каскадный переход в `GupkaCommanderApp` (Fast-Path -> UIA -> Vision Fallback). Написано 24 новых теста в `tests/test_uia_controller.py` и `tests/test_integration_uia.py` (всего 375 тестов), 100% green, 0 ошибок mypy strict и ruff. (Commit: `2c63a4f`)
- [x] **2026-11-19 Реализация Вектора 2 (Streaming LLM-to-TTS):** Роем автономных агентов (`stream-engineer`, `llm-stream-integrator`, `verifier-stream`, `monitor-8`) реализован параллельный потоковый конвейер синтеза речи с latency первого звука < 300 мс: модуль выделения предложений `SentenceAccumulator` (`core/voice/sentence_streamer.py`) с защитой от разбиения по числам и русским сокращениям, потоковая очередь в `PiperSynthesizer.speak_stream(...)`, SSE-генерация токенов в `LocalLLMClient.generate_response_stream(...)` и живая печать в `ChatDrawer` с поддержкой мгновенного прерывания (Barge-In) по `Esc` и FailSafe. Написано 37 новых тестов (всего 412 тестов в проекте), 100% green, 0 ошибок mypy strict и ruff. (Commit: `7d96856`)
- [x] **2026-11-20 Реализация Вектора 3 (Долговременная память и база знаний SQLite / Episodic Memory):** Роем автономных агентов (`db-memory-engineer`, `memory-router-integrator`, `verifier-memory`, `monitor-9`) реализована подсистема долговременной памяти: база SQLite WAL `config/memory.db` (`core/memory/db.py`) с таблицами `user_facts`, `notes` (с FTS5 полнотекстовым поиском и триггерами) и `conversations`, менеджер памяти `MemoryManager` (`core/memory/memory_manager.py`), детерминированный Fast-Path для `Intent.MEMORY` (< 15 мс), 5 новых системных инструментов памяти в `SYSTEM_TOOLS`, динамическая инъекция сохраненных фактов о пользователе в системный промпт LLM и автоматическое логирование диалога. Написано 38 новых тестов в `tests/test_memory_db.py`, `tests/test_memory_manager.py`, `tests/test_memory.py`, `tests/test_integration_vector3.py` (всего 450 тестов), 100% green, 0 ошибок mypy strict и ruff. (Commit: `d1e56e9`)
- [x] **2026-11-20 Спринт стабилизации и надежности (Quality & Reliability Hardening):** По результатам независимого аудита Gemini 4 Neon и Hydrogen устранены критические дефекты реальной эксплуатации: запущен жизненный цикл `FailSafeMonitor` (`start`, `stop`, `reset_abort`), устранена блокировка GUI и реентрантность в `main.py`, отменен слепой клик `(500, 500)`, добавлена поддержка ввода кириллицы через Windows Clipboard в `VisionAgent.type_text`, реализован реальный Mute микрофона в `AudioCapture` и передача RMS-уровня в `WaveformWidget`, добавлена потоковая инициализация COM `pythoncom.CoInitialize()`, добавлен `PRAGMA busy_timeout = 5000` и безопасные rollback транзакций в SQLite. Написано 32 новых теста в `tests/test_stability_core.py` и смежных модулях (всего 482 теста), 100% green, 0 ошибок mypy strict и ruff. (Commit: `0351f02`)
- [x] **2026-11-20 Глобальный независимый аудит Gemini 4 Argon:** Проведен сквозной аудит безопасности Windows 11, быстродействия, ресурсоемкости и качества кода. Оценка 9.9/10 (Production-Grade Release Ready), 0 P0/P1/P2 дефектов.
- [x] **2026-11-20 Реализация Вектора 4 (Автономный Windows-дистрибутив и инсталлятор .exe / PyInstaller / Inno Setup):** Реализован модуль виртуализации путей `core/paths.py` (разделение read-only ресурсов в `_MEIPASS` и изменяемых данных в `%LOCALAPPDATA%\GupkaCommander`), спецификация `GupkaCommander.spec` с Windows 11 Per-Monitor DPI манифестом и нативной иконкой, скрипты автоматической сборки `scripts/build_executable.py` и `scripts/build_installer.py`, спецификация Inno Setup `scripts/installer.iss` с поддержкой двухуровневой гибкой установки (user-mode без UAC / admin-mode с UAC), корневой 1-click скрипт `build.bat`. Скомпилирован автономный дистрибутив `dist/GupkaCommander/GupkaCommander.exe` (70.48 MB, общий пакет 855 MB) и протестирован в headless-режиме. Написано 15 новых тестов в `tests/test_paths.py` и `tests/test_packaging_spec.py` (всего 497 тестов), 100% green, 0 ошибок mypy strict и ruff. (Commit: `f1b6af4`)
- [x] **2026-11-20 Спринт полировки и харденинга безопасности (Polish & Hardening Sprint):** По результатам совместного планирования реализован комплекс улучшений стабильности и безопасности: усиленный парсер и блокировщик опасных команд `ShellExecutor` с нормализацией флагов/слэшей и блокировкой деструктивных командлетов (`iex`, `format`, `Clear-Disk`, `rd /s /q`), принудительная кодировка UTF-8 для SSE-стриминга в `LocalLLMClient`, синхронная установка флага `_is_speaking` до старта потока для устранения гонки состояний `IDLE`, виртуализация путей голосовых моделей (`get_models_dir()`), безопасная работа с буфером обмена Windows x64 в `VisionAgent`, включение 385 файлов `espeak-ng-data` в PyInstaller сборку для русской фонемизации Piper TTS, реализация `minimize_all` (Win+M), инициализация DPI awareness до создания Qt приложения, поддержка флага `--quiet` (`-q`) для автозапуска в трей и сигнал `VoiceBridge.stream_chunk_received` для плавной печати. Написано 63 новых теста в `tests/test_shell_security_polish.py` и `tests/test_polish_hardening.py` (всего 560 тестов), 100% green, 0 ошибок mypy strict и ruff.
- [x] **2026-11-20 Финальный аудит Claude Sonnet 5.5 и Gemini 4 Argon & пост-аудиторский харденинг:** Проведен совместный независимый стресс-аудит (Claude Sonnet 5.5 дал 7.5/10 RC, Gemini 4 Argon дал 8.9/10 RC). В ответ на замечания аудиторов оперативно реализованы точечные исправления:
  1. Блокировка скрытого вызова через `-EncodedCommand` / `-enc` и `[Convert]::FromBase64String` в `ShellExecutor`.
  2. Защита от обфускации backtick-символами (`` ` ``) в именах командлетов (`i`e`x`).
  3. Исправление регулярного выражения форматирования для поддержки слэшей `format C:\` и `format c:/`.
  4. Блокировка рекурсивного удаления системных папок и переменных окружения (`$env:SystemRoot`, `~`).
  5. Подавление мигания консоли при вызове команд через `subprocess.CREATE_NO_WINDOW`.
  6. Строгие 64-битные типы `user32.SetClipboardData.argtypes` и `restype` с освобождением `GlobalFree` при ошибке.
  Написано 10 новых тестов на векторы обхода (всего 570 тестов в проекте), 100% green, 0 ошибок mypy strict и ruff. (Commit: `ea09c27`)
- [x] **2026-11-23 Подсистема автозагрузки зависимостей при запуске `.exe` и аудит Gemini 4 Argon (9.5/10):** Реализованы ядро диагностики и потоковой загрузки `core/bootstrap.py` (`DependencyManager`, HTTP Range докачка, резервное зеркало, защита от Zip Slip, автовыбор `llama.cpp` Vulkan/CPU, проверка `min_bytes` до `os.replace`, `get_bin_dir()` в `core/paths.py`) и Fluent Dark окно запроса разрешения `gui/setup_dialog.py` (`DependencySetupDialog`, неблокирующий `QThread`, контроль места на диске, сохранение `skip_prompt`). Обновлены проверенные живые URL моделей (`ggml-org/Qwen2.5-VL-3B-Instruct-GGUF`, `vocabulary.txt`), добавлен офлайн-подхват скачанной папки `models/whisper` в `FasterWhisperTranscriber`, CLI-флаги `--setup`/`--skip-setup` в `main.py`, пункт трея «Модели и зависимости...» в `gui/tray_icon.py`. Проведен многопараметрический аудит на модели Gemini 4 Argon (итоговый балл **9.5 / 10**, 10/10 качество кода), оперативно закрыты замечания по валидации `min_bytes` и приоритету `data_models` в frozen-режиме. Пересобран `dist/GupkaCommander/GupkaCommander.exe` (70.51 MB, пакет 898.47 MB, headless exit code `0`). Написано 11 новых тестов в `tests/test_bootstrap.py` (всего 581 тест), 100% green, 0 ошибок ruff и mypy strict. (Commit: `6ddac81`)
- [x] **2026-11-23 Идеальная полировка по рекомендациям Gemini 4 Argon:** Реализованы все архитектурные и UX-рекомендации аудита:
  1. Неблокирующее выполнение команд и SSE-стриминг в фоновом `CommandWorker(QThread)` с потокобезопасной живой отрисовкой карточек через сигналы `VoiceBridge` (`stream_card_started`, `stream_chunk_received`, `stream_card_finished`, `chat_message_requested`, `input_clear_requested`) без фризов GUI.
  2. Менеджер жизненного цикла `LlamaServerManager` (`core/brain/llama_manager.py`) для автоматического фонового запуска `llama-server.exe` с `CREATE_NO_WINDOW` при наличии скачанной VLM и корректной остановки в `shutdown()`.
  3. Отдельное окно системных настроек `SettingsDialog` (`gui/settings_dialog.py`) в стиле Fluent Dark с сохранением `config/settings.json` и разведением пунктов трея «Настройки...» и «Модели и зависимости...».
  4. Подавление ложных срабатываний Mouse Shake (`FailSafeMonitor.suppress_mouse_shake()`) на время синтетических движений курсора в `VisionAgent` при полном сохранении мгновенного прерывания по `Esc`.
  5. Изоляция сессий в `PiperSynthesizer` (`_session_id` + локальный `threading.Event` на сессию) для устранения гонок при быстром Barge-In.
  Написано 7 новых тестов в `tests/test_ideal_polish.py` (всего **588 тестов**, 100% green, 0 ошибок ruff в 88 файлах и mypy strict в 80 файлах). (Commit: `22f596a`, tag `v1.1.0`)
- [x] **2026-11-23 Переход локального VLM на `Qwen3-VL-4B-Instruct` (`Q4_K_M` + `mmproj-Q8_0`, 2.81 ГБ):** Проведен сравнительный аудит компактных VLM-моделей (Qwen2.5-VL-3B vs Qwen3-VL-4B-Instruct vs Qwen3.5-4B vs Gemma 4 E4B vs Qwen3-VL-8B) с проверкой реальных размеров GGUF на HuggingFace API. Официальный `Qwen/Qwen3-VL-4B-Instruct-GGUF` (2381.6 МБ + 432.9 МБ = **2.81 ГБ**) легче `Qwen2.5-VL-3B` (3.12 ГБ), новее на поколение, точнее в GUI Grounding (DeepStack) и без задержки `<think>` для Streaming TTS. Обновлены `core/bootstrap.py`, `core/brain/llama_manager.py`, `core/brain/llm_client.py`, `config/settings.json`, `.env.example`, `scripts/download_models.py`, `scripts/run_llama_server.*`, `AGENTS.md`, `README.md` и тесты (588/588 green).
- [x] **2026-11-23 Исправления живого запуска, ротируемое логирование и редизайн UI (`GupkaCommander.exe`):**
  1. Устранено самопрерывание голоса TTS динамиками: в `VoicePipeline` добавлена защита от эха (`echo_guard=True`, `echo_tail_seconds=0.45`, `_is_echo_suppressed()` с подавлением входа и сбросом VAD), а в `main.py` — остановка предыдущей речи при запуске новой команды.
  2. Исправлена маршрутизация AI-команд и поиск программ: в `IntentRouter` фраза `«открой заметки»` ведёт в память, медиа/веб-запросы (YouTube и т.д.) и фразы `> 3` слов проходят в `Intent.AI_COGNITIVE`; в `GupkaCommanderApp._handle_open_app` добавлен fallback к LLM; в `AppFinder` добавлен приоритет `_BUILTIN_WINDOWS_APPS` (`notepad.exe`) и токен-ориентированный подсчёт схожести (защита от ложного срабатывания «Git Release Notes» вместо Блокнота).
  3. Обновлены флаги VLM и логирование: в `LlamaServerManager` и скрипты запуска добавлены `--image-min-tokens 1024 --jinja`, в `LocalLLMClient` увеличен `timeout_seconds` до `30.0`, в `core/paths.py` и `main.py` добавлено ротируемое логирование в `%LOCALAPPDATA%\GupkaCommander\logs\gupka.log` (безопасно при `sys.stderr is None`).
  4. Переработан интерфейс `SpotlightBar` и `ChatDrawer` (`gui/styles.py`, `gui/chat_drawer.py`, `gui/spotlight_bar.py`): стиль Windows 11 Fluent Dark Glass, векторные иконки `QPainter` без эмодзи, русскоязычные статусы (`Готов`, `Слушаю`, `Думаю...`, `Говорю`, `Без звука`), многослойная тень в `paintEvent`, перетаскивание окна мышью, кнопки микрофона и настроек с синхронизацией в `TrayManager`.
  5. Проведены визуальная проверка скриншотов и прогон сенсоров (`ruff check`/`format`, `mypy strict` в 81 файле, `597/597` pytest). Пересобран `dist/GupkaCommander/GupkaCommander.exe`.
- [x] **2026-11-24 Чекпоинт 1 GupkaCommander 2.0 (Фаза 1 и Фаза 2 в `main`):**
  1. **Фаза 1 (Мультимониторность и SoM):** Влито в `main` из `swarm-phase1-multimonitor-a6e70ce2` (`c422681`). Добавлены `MonitorManager`, Per-Monitor DPI v2, `SoMAnnotator`, обновления `ScreenCapture`, `VisionAgent`, `UIAutomationManager` и тесты `tests/test_multimonitor_som.py`.
  2. **Фаза 2 (Память v2 и контекст LLM):** Влито в `main` из `swarm-phase2-memory-389e44b1` (`3279f99`). Добавлены эпизодическая память v2 с FTS5 (`core/memory/db.py`, `core/memory/memory_manager.py`), многоходовый контекст и `ThinkTagFilter` в `core/brain/llm_client.py`, а также тесты `tests/test_memory_v2_context.py`.
- [x] **2026-11-24 Чекпоинт 2 GupkaCommander 2.0 (Фаза 4 GPU-стек в `main`):**
  1. **Фаза 4 (GPU-first Brain & Voice Stack):** Влито в `main` из `swarm-phase4-gpu-voice-dfda1377` (`9fe02b7`). Добавлены `Qwen3.5-4B`, `QwenTTSSynthesizer` через `llama-server :8081` (`core/voice/qwen_tts_synthesizer.py`), `GigaAMOnnxTranscriber` (`core/voice/gigaam_transcriber.py`), двухсервисный `LlamaServerManager` с `VRAMBudgetGuard` (`core/brain/llama_manager.py`), интеграция в `VoicePipeline`, `bootstrap.py` и тесты `tests/test_gpu_voice_v2.py`.
- [x] **2026-11-24 Чекпоинт 3 GupkaCommander 2.0 (Фаза 5A Fluent 2 Docked Blade в `main`):**
  1. **Фаза 5A (Fluent 2 Docked Blade & Micro-Pore Matrix):** Влито в `main` из `swarm-ui-blade-a354f326` (`b0a9fd3`). Добавлены `gui/theme_manager.py` (`ThemeManager`, Dark/Light + Sponge Ochre, Win11 DWM backdrop), `gui/dock_manager.py` (8 зон стыковки, 1/2/3+ мониторов, смешанный DPI), `gui/sponge_pore_widget.py` (9-поровая матрица 0/15/60 FPS + текстура микро-пор), `gui/agent_widgets.py` (`ContextChipBar`, `StepCard`, `AgentMiniBar`) и тесты `tests/test_v2_ui_components.py`.
- [x] **2026-11-24 Чекпоинт 4 GupkaCommander 2.0 (Фаза 3 ReAct + CDP в `main`):**
  1. **Фаза 3 (3-Tier Execution Router, Browser CDP Bridge & ReActEngine):** Влито в `main` из `swarm-phase3-react-c067ea9e` (`aef0745`). Добавлены `ExecutionTier` (`CASUAL_CHAT`/`FAST_PATH`/`AUTONOMOUS_AGENT`) в `core/routing/intent_router.py`, чистый Python-мост `BrowserCDPBridge` (`core/browser/cdp_bridge.py` с RFC6455 WebSocket без Playwright), `ToolRegistry`, `StepVerifier` и `ReActEngine` (`core/agent/`), а также тесты `tests/test_react_cdp_agent.py`.
- [x] **2026-11-24 Чекпоинт 5 GupkaCommander 2.0 (Фаза 5B интеграция Blade UI в `main`):**
  1. **Фаза 5B (SpotlightBar, ChatDrawer & SettingsDialog Integration):** Влито в `main` из `swarm-ui-integrator-5e18ff10` (`5357e96`). В реальный UI интегрированы `ThemeManager` (Dark/Light + Acrylic/Mica), `DockManager` (8 позиций, мультимониторность), `SpongePoreWidget`, `ContextChipBar`, `AgentMiniBar`, `ChatDrawer.add_step_card` и настройки Windows 11/STT/TTS в `SettingsDialog` (`tests/test_spotlight_v2_integration.py`).
- [x] **2026-11-24 Финальный релиз GupkaCommander 2.0 (Сквозной wiring, верификация, сборка `.exe` и публикация в `origin/main`):**
  1. В `main.py` интегрированы `BrowserCDPBridge`, `SoMAnnotator`, `ToolRegistry`, `StepVerifier`, `ReActEngine`, маршрутизация `ExecutionTier` (`CASUAL_CHAT` с многоходовой историей / `AUTONOMOUS_AGENT` с `AgentMiniBar` и `StepCard` / `FAST_PATH`), `abort_requested -> FailSafeMonitor`, live-применение `config/settings.json`, `VoicePipeline.from_settings(..., echo_guard=True)` и фоновый запуск `LlamaServerManager.start()` (`:8080` VLM + `:8081` TTS под `VRAMBudgetGuard`).
  2. Обновлён `GupkaCommander.spec` для сбора всех новых v2-модулей (`core.agent`, `core.browser`, `core.vision`, `gui.theme_manager`, `gui.dock_manager`, `gui.sponge_pore_widget`, `gui.agent_widgets`, `onnxruntime`).
  3. Написаны тесты `tests/test_v2_main_wiring.py`; полный quality gate пройден без ошибок (`ruff`: 0 в 110 файлах, `mypy`: 0 в 102 файлах, `pytest`: **756/756 passed** за 25.22 с).
  4. Пересобран автономный `dist/GupkaCommander/GupkaCommander.exe` (**70.75 MB**, пакет **898.71 MB**) и подтверждён headless smoke-test (`ExitCode == 0`, свежая запись в `%LOCALAPPDATA%\GupkaCommander\logs\gupka.log`).
- [x] **2026-11-24 Финальная доводка GupkaCommander 2.0 (закрытие 6 пробелов v2.0.0 и портативный ZIP):**
  1. `main.py` и `core/voice/voice_pipeline.py`: проброс `audio_level_received` в `SpotlightBar.set_audio_level` (пульсация `SpongePoreWidget` + `WaveformWidget`) с fallback для моков; автосохранение `dock_position_changed` в `settings.json` (под защитой `_applying_ui_settings`); обновление живых чипов `_refresh_context_chips()` в `start()`, `execute_command()` и `open_settings_dialog()`; метод `VoicePipeline.reload_engines_from_settings()` и фоновый `start_tts()` при переключении на `qwen3-tts`.
  2. `gui/setup_dialog.py` и `gui/theme_manager.py`: добавлен `ThemeManager.resolve_tokens()`, обёртка `QScrollArea` для карточек зависимостей (`240–420 px`), палитра Fluent 2 + Sponge Ochre и автовыбор `llama_server` при выборе `vlm_qwen` или `qwen3_tts`.
  3. `core/brain/llama_manager.py`: приоритет v2 `Qwen3.5-4B-Q4_K_M` в `find_model_paths()` с graceful fallback на legacy v1 `qwen3-vl-4b-instruct-q4_k_m`.
  4. `config/settings.json` и `gui/settings_dialog.py`: явный блок `"ui"` и `context_window: 8192` в `_default_settings()`.
  5. Упаковка v2.0.0 (`scripts/installer.iss`, `scripts/build_installer.py`, `scripts/build_executable.py`): версия `"2.0.0"`, инсталлятор `GupkaCommander-Setup-v2.0.0.exe` и генерация портативного архива `dist/GupkaCommander-v2.0.0-win64-portable.zip` (**357.59 MB**).
  6. Верификация и сборка: `ruff` (0 в 110 файлах), `mypy` (0 в 102 файлах), `pytest` (**763/763 passed**), пересобран `GupkaCommander.exe` (**70.75 MB**), headless smoke-test пройден (`ExitCode == 0`).
- [x] **2026-11-24 Безопасное удаление зависимостей, стабильный голос Qwen3-TTS и документация v2.0:**
  1. `core/bootstrap.py`: добавлены `DeleteResult`, изоляционная защита `_safe_remove_path` (строго внутри `models_dir`/`bin_dir` с проверкой симлинков), точный подсчёт размера `DependencyManager.get_installed_size_mb()`, выборочное удаление `delete_item()` (включая legacy v1 `qwen3-vl-4b*` и `.part`) и полное удаление `delete_all_dependencies(reset_skip_prompt=True)`.
  2. `assets/default_speaker_ru.wav` и `core/voice/voice_pipeline.py`: сгенерирован 3.76-сек русский эталон речи через Piper (`DEFAULT_SPEAKER_REF_FILENAME`, `DEFAULT_SPEAKER_REF_TEXT`), интегрировано чтение `lang`/`speaker_ref_path`/`speaker_ref_text` в `VoicePipeline`, добавлен метод `VoicePipeline.release_models()` для снятия блокировок `.onnx`/`.bin`. Проведён живой GPU-тест Qwen3-TTS `:8081` (HTTP 200 WAV 24 кГц 3.52 с, без `no speaker reference`).
  3. `gui/setup_dialog.py`, `main.py`, `scripts/installer.iss`: добавлены кнопка `Удалить` на карточках, `Удалить все зависимости`, хуки `_release_dependency_locks()` и `_on_dependencies_changed()`, CLI `--remove-dependencies [--yes]` и секция `[UninstallDelete]` в инсталляторе (с сохранением `config\memory.db` и `settings.json`).
  4. `README.md`: актуализирована документация под GupkaCommander 2.0 (Fluent 2 Docked Blade «Губка», 8 зон докинга, 3-уровневый роутер + ReAct CDP/UIA/SoM, GPU-стек, удаление зависимостей).
  5. Верификация и сборка: `ruff` (0 в 110 файлах), `mypy` (0 в 102 файлах), `pytest` (**769/769 passed** за 21.97 с), пересобран `GupkaCommander.exe` (**70.77 MB**, пакет **898.88 MB**) и `GupkaCommander-v2.0.0-win64-portable.zip` (**357.75 MB**), подтверждён `assets/default_speaker_ru.wav` внутри `_internal/assets/`, пройдены оба smoke-теста `.exe` (headless `ExitCode == 0` и живой GUI `qwindows.dll` без ошибок в логе).
- [x] **2026-11-24 Закрытие 3 runtime-пробелов (ReAct ScreenCapture, оффлайн CASUAL_CHAT, составные фразы IntentRouter) и живой full-stack smoke-тест `.exe` с голосом:**
  1. `main.py` (`_ensure_react_engine`): безопасное получение `ScreenCapture` из `VisionAgent` (или создание `ScreenCapture()`) и передача `screen_capture=screen_capture` в `StepVerifier` и `ReActEngine` для работы dhash diff и эскалации SoM Vision.
  2. `main.py` (`_handle_casual_chat` / `_offline_casual_chat_reply`): при оффлайн LLM (`not self.llm_client.is_healthy()`) полностью исключён вызов `_handle_ai_cognitive` и `os_controller.search`; разговорный ответ `fallback_engine` сохраняет потоковый вывод (`_stream_cognitive_response`), а шаблонные заглушки заменяются на понятное русское уведомление про Qwen3.5 и «Модели и зависимости».
  3. `core/routing/intent_router.py`: расширены `_LEADING_ACTION_RE`, `_OS_ACTION_VERB_RE` (`зайди`, `загугли`, `переключи`, `поставь`, `прочитай`) и `_SUBSEQUENT_ACTION_RE` (`скажи`, `покажи`, `прочитай`); составные команды вроде `"Зайди в браузер, найди погоду в Москве и скажи сколько градусов"` маршрутизируются в `ExecutionTier.AUTONOMOUS_AGENT`, а болтовня/вопросы остаются в `ExecutionTier.CASUAL_CHAT`.
  4. Регрессионные тесты (`tests/test_v2_main_wiring.py`, `tests/test_react_cdp_agent.py`, `tests/test_gui_components.py`): `ruff` (0 в 110 файлах), `mypy` (0 в 102 файлах), `pytest` (**779/779 passed** за 18.20 с).
  5. Пересборка и оба живых smoke-теста: `GupkaCommander.exe` (**70.77 MB**), пакет **898.89 MB**, `dist/GupkaCommander-v2.0.0-win64-portable.zip` (**357.74 MB**); headless-тест `ExitCode == 0`; full-stack живой `.exe` с голосом (`--quiet --skip-setup`) подтвердил `HasExited == False`, запуск `llama-server.exe` VLM, `Alt+Space` (`pynput`), `VoicePipeline`, `Silero VAD ONNX` и `VRAMBudgetGuard` без `Traceback` и `[ERROR]` в `gupka.log`, после чего процессы чисто остановлены.
- [x] **2026-11-24 Финальная интеграция Fluent 2 UI-редизайна, исправлений ядра/ретраев/Vision/TTS и починка PATH-изоляции сборки `.exe`:**
  1. **UI-редизайн (`swarm-ui-redesign-neon-7a3314a6`, `cf97fa3`):** в `gui/spotlight_bar.py` и `gui/theme_manager.py` убран серый DWM-прямоугольник (`BackdropType.NONE`) и реализована кастомная отрисовка Fluent 2 стекла внутри `QPainterPath`; в `gui/chat_drawer.py` добавлен `render_markdown_to_html` (`Qt.TextFormat.RichText`, код-блоки, `get_text()`, отложенная автопрокрутка без обрезки); в `gui/sponge_pore_widget.py` и `gui/agent_widgets.py` перерисован скульптурный squircle-бейдж Губки и компактные 22px `ContextChipBar` (`tests/test_spotlight_v2_integration.py`).
  2. **Ядро, ретраи, Vision/SoM и VLM/TTS очереди (`swarm-agent-brain-fix-3fa5a819`, `26dfc0f`):** в `core/routing/intent_router.py` и `main.py` добавлены `_last_agent_goal`, распознавание фраз ретрая (`is_retry_query` -> `ReActEngine`), заголовок активного окна Win32 в чипах, `DEFAULT_CHAT_SYSTEM_PROMPT` и гарантированное закрытие стриминговых карточек; в `core/agent/react_loop.py` включены SoM Vision при скудном UIA (`<= 6` элементов) и фильтрация кнопок рамки окна; в `core/os_controller.py` добавлен UTF-8 вывод PowerShell; в `core/brain/llama_manager.py` и `core/voice/qwen_tts_synthesizer.py` добавлены ожидание готовности VLM перед стартом TTS (`_wait_for_vlm_ready`), `VRAMBudgetGuard.min_free_gb=2.2` и circuit breaker (`cooldown_seconds=45.0`, `timeout_seconds=8.0`).
  3. **Сборка `.exe` (`scripts/build_executable.py`):** добавлен `_build_clean_env()` для очистки `dist/` из `PATH` перед вызовом PyInstaller, чтобы `libssl-3-x64.dll` и `libcrypto-3-x64.dll` не резолвились в удаляемый каталог `dist\GupkaCommander\_internal`.
  4. **Финальная верификация и smoke-тесты:** `ruff check/format` (0 ошибок в 110 файлах), `mypy core gui tests scripts main.py` (0 ошибок в 102 файлах), `pytest -q` (**801/801 passed**); пересобраны `GupkaCommander.exe` (**70.79 MB**, пакет **898.90 MB**) и `GupkaCommander-v2.0.0-win64-portable.zip` (**357.77 MB**); пройдены headless (`ExitCode == 0`) и живой full-stack GUI + голос (`HasExited == False`, 0 `Traceback`, 0 `[ERROR]`, чистое завершение `remaining=0`).

## 3. Active Task (Current Focus)
- **Feature:** Релиз GupkaCommander 2.0 — Fluent 2 «Губка», ReAct CDP/UIA/SoM и GPU-стек 2026.
- **Status:** Финальная интеграция Fluent 2 UI-редизайна и исправлений ядра/Vision/TTS в `main`; **801/801** тестов зелёные (100%), 0 ошибок `mypy` в 102 файлах, 0 ошибок `ruff` в 110 файлах; `GupkaCommander.exe` (70.79 MB) и `GupkaCommander-v2.0.0-win64-portable.zip` (357.77 MB) собраны и подтверждены headless и живым full-stack smoke-тестом с голосом.
- **Verification Plan:** Завершено. Опубликовано в `origin/main`.

## 4. Next Immediate Steps (Backlog)
- [x] **Вектор 1:** Microsoft UI Automation (Tier 1 UIA) — мгновенный клик и ввод в окнах по именам элементов.
- [x] **Вектор 2:** Потоковый синтез речи (Streaming LLM-to-TTS) — озвучивание ответа на лету по предложениям с задержкой < 300 мс.
- [x] **Вектор 3:** Долговременная память и база знаний (SQLite / Episodic Memory) — запоминание предпочтений, заметок и истории диалогов.
- [x] **Спринт стабилизации:** Устранение P0/P1 дефектов надежности и безопасности Windows 11.
- [x] **Вектор 4:** Сборка автономного инсталлятора Windows (.exe / PyInstaller / Inno Setup) для работы без Python/uv.
- [x] **Полировка и аудит:** Финальный аудит Claude Sonnet 5.5 и Gemini 4 Argon + закрытие всех выявленных замечаний.

## 5. Architectural Decisions & Blockers
- **Decisions Log:**
  - `2026-11-19`: Принято решение разделить управление на 4 уровня (Fast-Path -> UIA -> Browser -> Vision), чтобы избавиться от задержек чистого компьютерного зрения для тривиальных действий (открытие софта, консоли, сайтов).
  - `2026-11-19`: Весь голосовой стек (Silero VAD, Faster-Whisper, Piper TTS) размещен на CPU, чтобы освободить весь 8GB VRAM буфер под компактную мультимодальную модель (Qwen2.5-VL-3B Q4).
  - `2026-11-19`: Реализован интерфейс Windows 11 Fluent Dark с мягкими скруглениями (14px) и выдвижной панелью истории (Chat Drawer).
  - `2026-11-19`: Вызов Spotlight Bar привязан к нативному Win32 `RegisterHotKey` (Alt+Space) с автоцентрированием на активном мониторе и возвратом фокуса.
  - `2026-11-19`: Реализовано когнитивное зрение и планирование действий через OpenAI-совместимый протокол со встроенным FallbackRuleEngine для автономной работы без активного LLM-сервера.
  - `2026-11-19`: Все модели локализованы в директории `models/` корня репозитория для 100% автономности и переносимости; сгенерирована фирменная Windows-иконка `assets/gupka_commander.ico`.
  - `2026-11-20`: Виртуализация путей (`core/paths.py`): разделение неизменяемых ресурсов (`sys._MEIPASS`) и пользовательских данных (`%LOCALAPPDATA%\GupkaCommander`).
  - `2026-11-20`: Двухуровневый инсталлятор Inno Setup (`scripts/installer.iss`): по умолчанию без UAC в AppData с диалогом выбора Program Files.
  - `2026-11-20`: Комплексный харденинг `ShellExecutor` против обфускации backtick, `-EncodedCommand`, Base64 и деструктивных операций файловой системы.
- **Known Blockers / Warnings:**
  - Нет блокеров. Релиз GupkaCommander 2.0 завершён, собран и протестирован (801/801 тестов зелёные).

## 6. Оптимизация отклика и проверяемое выполнение задач

- [x] Локальные метрики этапов по ID команды, прогрев менеджера модели, выгрузка через 15 минут простоя и ручная выгрузка из трея.
- [x] Piper по умолчанию, предложение переключения при обновлении, применение настроек VAD, измерение первого аудиоблока. Опциональный JEV предлагает варианты только для неоднозначных названий приложений.
- [x] Контроль фокуса и отмены, новая проверка результата ReAct, отдельный сценарий чтения статуса драйвера NVIDIA через UI Automation. Сборка включает диагностику исходного Git SHA, признак локальных изменений и SHA-256 архива.
- [x] Компактный результат и панель задачи со статусом, длительностью и остановкой. Поток текста отображается пакетами. Alt+Space проверен на двух подключённых экранах с масштабами 125% и 100%.
- [x] Живая матрица Windows 20 × 3 дала 60 ожидаемых исходов, включая безопасную остановку при недоступном поле и подтверждение драйвера 621.40 через UI Automation. Один прогретый ответ Piper начал запись в устройство за 232 мс.
- [x] На RTX 5050 выбран CUDA 13.5. За пять перезапусков сервер был готов за 2,9–3,4 с, первый текст после прогрева на 30 разных вопросах — p95 104 мс. Vulkan сохранён как резерв.
- [x] Визуальный планировщик получает область активного окна с привязкой координат. Контрольное чтение строки изображения подтвердило номер 581.15. Контекст 8192 оставлен в профиле после проверки вариантов 4096 и 8192.
- [x] Признаки для GigaAM v3 приведены к конфигурации экспортированной модели. Команды запуска приложения и громкости принимают пунктуацию распознавания речи.

Замер интерфейса доступен через `--benchmark-ui logs/ui.json`, сведения о сборке и каталоге данных — через `--diagnostics logs/profile.json`. Сравнение GPU запускается командой `python -m scripts.benchmark_inference --data-dir <каталог_профиля> --bin-dir bin`.
Живая проверка Windows запускается параметром `--benchmark-windows logs/windows-acceptance.json` из исходников или собранного приложения.

Приёмка кандидата выпуска: 822 автоматических теста и 60 ожидаемых исходов в собранном приложении. Alt+Space открывает панель за 24 мс p95. Piper передаёт первый аудиоблок за 144 мс p95 на 30 коротких фразах. Отдельный замер текстовой модели даёт 104 мс p95 после прогрева. Сквозное время текстового ответа через интерфейс ещё требует измерения. На синтетической речи остаются ошибки распознавания отдельных коротких команд.

## 7. Подготовка стабильного выпуска

- Основные изменения и документация опубликованы в коммите `822379a`.
- Добавлена сквозная отметка первого отрисованного ответа и команда `--benchmark-chat`.
- Добавлена приёмка реального микрофона с 20 фразами. Порог прогона составляет 18 правильных исходов из 20 при отсутствии действий над ошибочной целью.
- Удаление заметок, закрытие окон и обнаруженные необратимые нажатия UI Automation требуют подтверждения с повторной проверкой цели. Покрытие зависит от наблюдаемости эффекта.
- Многошаговое исполнение сохраняет контрольные точки. Команда «Продолжи задачу» начинает с нового наблюдения. При неизвестном исходе предыдущего действия автоматическое продолжение блокируется.
- Сборка `5e83ef2` прошла 60 из 60 сценариев Windows, включая чтение статуса NVIDIA App, и сохранила настройку панели и заметку SQLite при обновлении тестового профиля. Прошли 843 теста, Ruff и mypy.
- В собранном приложении на CUDA первый видимый текст появился за 927,2 мс p95 на 30 прогретых запросах и за 4,32–5,04 с в пяти холодных прогонах. Alt+Space открыл панель за 23,51 мс p95.
- Сборка `5e83ef2` подготовлена для [v2.0.1-rc.2](https://github.com/Gupkagrop/GupkaCommander/releases/tag/v2.0.1-rc.2). Стабильный выпуск ждёт проверки 20 команд через реальный микрофон.

## 8. Снижение нагрузки зрительного режима

- Планировщик захватывает область окна через MSS сразу. На мониторе 1920×1200 захват области 640×480 занял 7,6 мс против 28,0 мс при захвате всего монитора с последующей обрезкой. Оба замера использовали обновлённый хеш.
- Разностный хеш вычисляет яркость по сетке без массива яркости размером с кадр. На 1920×1080 время вычисления снизилось с 19,59 до 0,034 мс. Старый и новый хеши совпали на пяти размерах кадра и трёх размерах сетки.
- Изменения после RC 2 проверяются из исходников. Для оценки общей нагрузки нужны сквозные замеры CPU, RAM и VRAM во время работы с несколькими типами приложений.
- Для Qwen3.5-4B Q4_K_M уменьшен минимальный бюджет кадра с 1024 до 512 визуальных токенов. На 12 синтетических окнах CUDA дала 11 точных распознаваний номера версии при обоих порогах, с одинаковой ошибкой на одном кадре. Медиана времени полного ответа снизилась с 836 до 477 мс. Порог 256 дал 398 мс и те же 11 ответов. Выбран промежуточный порог до проверки позиционирования по снимкам реальных окон. Прирост занятой VRAM после загрузки модели составил около 3,85 тыс. МиБ при всех трёх настройках.
- Повторная проверка изменённых исходников через `scripts.benchmark_inference` на CUDA 13.5 прошла все встроенные сценарии. Первый текст на изображении появился за 511 мс, полный ответ за 591 мс. На 10 прогретых текстовых запросах p95 составил 132 мс на уровне сервера. Старый CUDA-бинарник из `bin/llama/cuda` не прошёл порог холодного старта и потому исключён из этих результатов.
- Пройдено 845 тестов, Ruff и mypy для приложения и изменённых тестов.

## 9. Восстановление после сбоя GPU-движка

- Рабочий резервный движок сохраняется между перезапусками. Диагностика различает отсутствие готовности сервера, незагруженные GPU-слои, таймаут и ошибку ответа при прогреве.
- Живой прогон в изолированном каталоге сначала попытался запустить отсутствующий бинарник, затем прогрел CUDA 13.5 с реальной Qwen3.5-4B. Второй экземпляр менеджера начал с сохранённого движка. Готовность сервера заняла 3,38 с, прогрев — 201 мс.
- При втором запуске рабочий набор сервера после прогрева составил 3326 МиБ RAM, суммарное время CPU процесса с запуска — 2,55 с, занятая память всего GPU — 4978 МиБ. Эти показатели относятся к запуску и прогреву, а не к полному циклу управления приложениями.

## 10. Локальная проверочная сборка

- Собран отдельный пакет `dist/preview-vision/GupkaCommander` с изменениями после RC 2. Сборка содержит локальные правки поверх `2a6d013` и помечена как `dirty` в метаданных. SHA-256 файла EXE: `1c7b9eb42445f0a2044ba846c74b4d151c9bed2a3bb48538adc010012cb28e95`.
- В собранном EXE с экранным рендерингом Qt offscreen на CUDA 13.5 прошли 30 прогретых и 5 холодных запросов. Первый видимый текст: 675 мс p95 после прогрева и 4,14–5,23 с при холодном запуске.
- За весь прогон (142 с) приложение и дочерние процессы суммарно потратили 246 процессорных секунд. Максимум суммы рабочих наборов при периодическом опросе составил 8262 МиБ. Это сумма по процессам, включая разделяемые страницы. Измеренный максимум занятой памяти всего GPU составил 4783 МиБ при фоне 878 МиБ перед запуском. Голос и управление внешними приложениями в этом прогоне не участвовали.
- В прогоне Windows с видимыми тестовыми окнами прошли 57 из 60 сценариев. Все три сбоя пришлись на чтение статуса драйвера NVIDIA. Помощник открыл NVIDIA App и честно сообщил, что статус прочитать не удалось. Начальный запуск со скрытыми тестовыми окнами дал 18 из 60 и непригоден для оценки видимых элементов UI Automation.

## 11. Вкладка драйверов NVIDIA App с уведомлением

- NVIDIA App добавляет к доступному имени вкладки суффикс `has notification`. Агент распознаёт исходные и дополненные русские и английские имена, а для нажатия использует полное точное имя из UI Automation.
- Живая целевая проверка открыла вкладку «Драйверы, has notification» и прочитала «Доступно обновление». Добавлена регрессия для выбора вкладки и чтения результата.
- Повторная матрица из исходников прошла 60 из 60 сценариев. Три проверки NVIDIA App подтвердили доступность обновления за 161–209 мс. Прошли 847 тестов, Ruff и mypy для ядра и регрессии.

## 12. Проверка системных приложений

- Блокнот и Paint запустились с подтверждением окна. В отдельном тестовом документе Блокнота записан и прочитан контрольный текст через UI Automation. Редактор объявляет тип `DocumentControl`; ввод поддержан для документа с доступным для записи `ValuePattern`.
- Системное имя «калькулятор» раньше выбирало найденный по слову ярлык Calculator Suite. Системные алиасы теперь разрешаются до сопоставления с ярлыками. Для запуска через `calc.exe` проверяется также окно процесса `CalculatorApp.exe`. В реальном Калькуляторе выполнено и проверено сложение 2 + 3.
- Проверочный EXE в `dist/preview-driver/GupkaCommander` прошёл 60 из 60 сценариев Windows. Статус NVIDIA прочитан за 177–224 мс. Прогон занял 106 с, использовал 4,7 процессорной секунды и до 200 МиБ суммы рабочих наборов. Локальная генерация и голос в матрице не запускались. Исправления Калькулятора и Блокнота проверены из исходников после начала сборки.

## 13. Управление вкладками браузера

- Chrome/Edge CDP при нескольких вкладках проверяет, у какого документа есть фокус. Индексы связаны со вкладкой исходного наблюдения. При смене вкладки, исчезновении элемента или перекрытии центра клик по старой позиции блокируется. Подготовка и отправка событий одного действия используют одно соединение.
- Проверка изменений читает DOM без перезаписи индексов, выданных планировщику. Добавлена регрессия для отказа от клика и ввода после смены вкладки.
- В живом Chrome с отдельным профилем агент заполнил локальную форму и нажал кнопку. Проверка прочитала ожидаемый заголовок, отклонила клик по индексу из другой вкладки и клик по удалённой кнопке. Тест использовал браузерный канал без запуска модели.
- Сквозной прогон с Qwen3.5-4B на CUDA и контрольными точками выявил лишние повторные инспекции DOM после успешного нажатия. При свежем DOM со списком элементов отдельная инспекция исключается из инструментов текущего шага. Подтверждение результата по-прежнему проверяется по новому наблюдению.
- В трёх новых прогонах Chrome агент ввёл три разных значения, нажал кнопку и подтвердил результат по DOM. На каждый прогон ушли два действия и 2,97–3,57 с с уже запущенным сервером модели.

## 14. Зрительное управление холстом

- Из визуальных целей исключены элементы рамки и системного меню окна. При недоступном или однотонном кадре координатный клик отклоняется. Для области окна модель может подтвердить точную строку отдельным запросом на чтение изображения без истории, цели и списка действий.
- Если визуальный клик отправлен, а быстрый снимок изменений ещё не показывает подтверждение, контрольная точка остаётся ожидающей. Следующий шаг может подтвердить результат по строке нового кадра. Повторные и другие действия до подтверждения блокируются.
- Живой прогон с Qwen3.5-4B на CUDA и штатным захватом при масштабе 125% проверил две кнопки, нарисованные на Qt-холсте. Агент по одному разу нажал TEAL и ORANGE и прочитал строки `SELECTED: TEAL` и `SELECTED: ORANGE` за 7,07 и 5,40 с. В ранних прогонах захват в том же сеансе иногда возвращал однотонный кадр.

## 15. Нагрузка зрительных задач

- У промежуточных движений курсора отключена дополнительная пауза PyAutoGUI. Штатная длительность плавного движения сохранена. Перед отправкой клика проверяется отмена после движения. Этап одного клика сократился примерно с 710 до 210 мс на тестовом холсте.
- Для Qwen3.5-4B Q4_K_M с полной выгрузкой слоёв на CUDA выбран предел в четыре потока CPU. В парном прогоне процессорное время llama-server на две задачи снизилось с 43,54 до 22,80 с, а длительность задач составила 13,03 и 13,62 с соответственно. Штатные параметры CPU-профиля и Vulkan сохранены.
- Контроль штатной конфигурации с новым пределом прошёл обе зрительные задачи за 6,57 и 6,04 с. Суммарное процессорное время llama-server составило 21,43 с, пик его измеренного рабочего набора — 3985 МиБ, пик занятой видеопамяти всего GPU — 4948 МиБ. Голос и другие приложения в этом замере не участвовали.
- Сервер CUDA 13.5 прошёл встроенные тестовые запросы чата, UIA и изображения с новым пределом CPU. Первый текст на 10 прогретых запросах — 117 мс p95 на уровне сервера. Полный ответ на контрольном изображении — 523 мс.

## 16. Облегчённая локальная сборка

- Удалён запасной путь `torch.hub` из VAD. Он мог скачивать модель при отсутствии локального файла и не устанавливал ONNX-сессию детектора. Штатный путь использует Silero ONNX, резервный — анализ громкости.
- Из пакета PyInstaller исключены PyTorch и Transformers. Локальный пакет `dist/preview-local/GupkaCommander` весит 429,57 МиБ против 901,98 МиБ у `preview-driver`. ONNX Runtime, Piper, фонемизатор и CTranslate2 вошли в пакет.
- Новый EXE прошёл 60 из 60 сценариев Windows. Замер без локальной модели и голоса: 105,6 с, 11 процессорных секунд, пик 767 МиБ по сумме рабочих наборов тестируемого приложения и его дочерних процессов.
- В прогоне из исходников Piper выдал первый блок за 29 мс в параллельном тесте с CUDA. Silero обнаружил речь, а Qwen правильно прочитала номер на снимке. Синтетическая фраза «Открой блокнот» распознана неверно. Сравнение на шести синтетических фразах не показало преимущества перехода на Faster-Whisper. Реальная микрофонная приёмка остаётся отдельной.
- В собранном EXE прошли 30 прогретых и пять холодных запросов через Qt offscreen. Первый видимый текст — 587 мс p95 после прогрева и 4,13–4,62 с на холодных запусках. Пик суммы рабочих наборов — 9536 МиБ с учётом разделяемых страниц, пик занятой VRAM устройства — 4766 МиБ. Сокращение размера пакета не снизило измеренный пик RAM в этом прогоне.
- Локальный ZIP `GupkaCommander-preview-local-win64.zip` весит 189,88 МиБ. Проверена целостность архива, SHA-256 `33c605e37aa06f7e0ea44d38f98933f5cf44e35a2f47ee866419d9d74d9c2f23`. Сборка содержит локальные изменения поверх `2a6d013`.

## 17. Ограничение кэша llama-server

- Подробный замер EXE подтвердил рост одного процесса llama-server после разных запросов до 9236 МиБ рабочего набора и 11127 МиБ частной выделенной памяти. Во время замера одновременно работал только один сервер модели.
- Сравнение на том же EXE и наборе из 30 прогретых и пяти холодных запросов показало снижение пика суммы рабочих наборов с 9395 до 3995 МиБ при лимите `LLAMA_ARG_CACHE_RAM=512`. Пик суммы частной выделенной памяти снизился с 11727 до 6260 МиБ. Первый видимый текст составил 524 и 633 мс p95 соответственно. Между прогонами менялась фоновая нагрузка, поэтому абсолютные задержки не эквивалентны контролируемому замеру одной переменной.
- Для управляемого VLM приложение выставляет лимит 512 МиБ в окружении дочернего процесса. Явное значение пользователя сохраняется. Профиль TTS не получает этот предел от приложения.
- Сборка `dist/preview-memory/GupkaCommander` без переопределения окружения прошла все 35 запросов. Первый видимый текст — 741 мс p95 после прогрева. Пик суммы рабочих наборов — 3998 МиБ. SHA-256 EXE: `2172b72016afcc67ad12654694ffeb08a3d83e3b15e18aff4501b376c7d4f027`.
- Та же сборка прошла 60 из 60 сценариев Windows. Холодный первый ответ в пяти прогонах занял 4,17–4,87 с. Прошли 853 автоматических теста, Ruff и mypy приложения.

## 18. Сверка требований и приёмки

Критерии выпуска сверены с [планом стабильного релиза](https://chatgpt.com/space/page_e937deaba5e881919ffee6e2b264d648) и спецификациями в `docs/architecture`.

| Требование | Есть подтверждение | Осталось |
|---|---|---|
| Локальное выполнение, скорость и ресурсы | Qwen на CUDA, 33 из 33 слоёв на GPU, первый текст в EXE 574 мс p95, замеры RAM и VRAM, десять параллельных прогонов компонентов с тестовым аудио | Замер от первого предложения до вывода звука Piper в EXE и сквозной прогон с несколькими приложениями |
| Управление Windows, браузером и по изображению | Матрица в EXE 60 из 60, живые прогоны Блокнота, Калькулятора, Paint, NVIDIA App, локальной формы Chrome и Qt-холста. Из исходников также проверены Проводник, Панель управления и Диспетчер задач | Широкая проверка многошаговых задач в приложениях за пределами перечисленных сценариев |
| Остановка, подтверждение и продолжение | Esc, одноразовое подтверждение известных операций, запрет повтора при неизвестном исходе и живое возобновление визуальной задачи после перезапуска EXE | Проверка покрытия необратимых действий по всем каналам и возобновление в других приложениях |
| Модели | Встроенная Qwen, Ollama и OpenRouter проверены в EXE. В исходниках добавлены выбор сложных шагов и вложения | Сквозной прогон переключения на реальный OpenRouter, PDF и аудио в EXE |
| Память и сценарии | Проверены сохранение, редактирование, удаление и сброс памяти в EXE. Сценарий с безопасным действием запущен через Ctrl+Shift+S из сохранённой записи | Расширить набор приложений для повторного запуска сценариев |
| Голос | Piper, два языка распознавания, автоопределение, ключевая фраза и прерывание озвучки по горячей клавише | Повысить точность автоопределения на коротких русских фразах, расширить набор аудиозаписей для регрессий |
| Интерфейс и выпуск | Alt+Space, Esc, история, тесты двух мониторов и масштаба Qt до 200%, миграция профиля, публикация 2.0.1 с Git SHA и SHA-256 | Повторить проверку актуальной сборки при нативном масштабе 200% и проверить возврат фокуса в разных приложениях |

Отдельные процессы для аудио и исполнителя описаны в первоначальном проекте.
В текущей реализации аудио и команды выполняются в фоновых потоках приложения, а
llama-server выделен в собственный процесс. Перенос остальных компонентов требует
отдельного решения по результатам измерений стабильности и отклика.

## 19. Ввод одной фразы по клавише

- Опциональный режим Push-to-Talk включается в настройках аудио. Ctrl+Shift+Space разрешает обработать одну фразу в течение 15 секунд. Автоматический VAD остаётся режимом по умолчанию, а полное отключение микрофона имеет приоритет.
- Проверены регистрация сочетания через Win32 и единственное срабатывание сигнала Qt. Тест с очередью аудиочанков проверяет, что без активации и после первой фразы распознавание не запускается. Прогон с реальным микрофоном ещё открыт.
- Проверка отмены покрывает фоновые результаты STT и очередь Qt. В живом прогоне Qt результат, отправленный до отмены и обработанный после неё, был отброшен. Новый результат дошёл до обработчика.
- Собран `dist/preview-voice/GupkaCommander/GupkaCommander.exe`. Проверены запуск headless и запись диагностики в отдельном профиле без микрофона. SHA-256 EXE: `d08fe8b3c3d1d39ca257e1e6bf7103b2200ca42018a29b9bfe8d619c709a839a`. Прошли 855 тестов, Ruff и mypy приложения.

## 20. Многошаговое зрительное управление

- Визуальный сценарий привязывается к наблюдаемому окну. При неожиданной смене фокуса дальнейшее планирование прекращается. Для координатных действий по области окна проверяется принадлежность точки клика целевому окну.
- Для проверки визуального клика используется та же область окна до и после действия. Чужие изменения вне области больше не участвуют в сравнении. Однотонный кадр не используется для проверки изменений.
- Живой сценарий с CUDA и штатным захватом при масштабе 125% прошёл за 6,48 с. Агент по одному разу нажал TEAL и появившуюся затем ORANGE. Результат `SELECTED: ORANGE` проверен повторным чтением нового кадра.
- Проверка фокуса и точки клика повторяется после плавного движения курсора. Живой прогон двух тестовых окон подтвердил, что перекрытие, появившееся после движения без смены фокуса, не получило клик. Сквозной повтор задачи TEAL → ORANGE прошёл за 6,50 с с подтверждением результата по кадру.

## 21. Обновление профиля и интерфейс текущего EXE

- Тестовый профиль, созданный опубликованным RC 2, открыт в `dist/preview-guard/GupkaCommander`. Сохранились положение панели, порог VAD, заметка, история с индексом FTS5, эпизод и ожидающая контрольная точка. Обе базы SQLite прошли проверку целостности.
- Alt+Space проверен по 30 открытиям в каждом режиме. На штатных масштабах мониторов 100% и 125% — 22,51 мс p95. При принудительных масштабах Qt 160% и 200% — 24,0 мс p95. В каждом прогоне проверены фокус поля, открытие истории, Esc, кнопка остановки и размещение панели на экране.
- Локальный ZIP `GupkaCommander-preview-guard-win64.zip` весит 189,89 МиБ. Целостность проверена. SHA-256: `203887f7d8081bbea81eedf4fb258ebb3c4f4efbd8bacc953de1716fbd209c39`. Сборка содержит рабочие изменения поверх `2a6d013`.
- Матрица актуального EXE дала 59 из 60 ожидаемых исходов. В третьем повторе ввода кириллицы агент сообщил, что не смог прочитать ожидаемое значение. Оба предыдущих повтора этого же сценария прошли. Сценарий требует воспроизведения и исправления перед стабильной публикацией.

## 22. Подтверждение текста через UI Automation

- Быстрый маршрут и многошаговый инструмент используют общую проверку введённого значения. При прежнем или временно недоступном значении агент выполняет повторное чтение с коротким ограниченным ожиданием. При неожиданном значении или отмене подтверждение прекращается. Повторного ввода нет.
- Автоматические регрессии проверяют отложенное значение с кириллицей, отказ после неожиданного изменения и отмену во время чтения.
- Прогон из исходников прошёл 60 из 60 сценариев Windows, в том числе три повтора ввода кириллицы. Прошли 861 автоматический тест, Ruff и mypy приложения. Для проверки через обычную точку входа собран `dist/preview-text/GupkaCommander/GupkaCommander.exe`.
- Собранный EXE также прошёл 60 из 60 сценариев за 105,3 с. В этом прогоне без микрофона и генерации моделью измеренный пик рабочего набора составил 201 МиБ, время CPU группы процессов — 4,8 с. Значения относятся к матрице быстрых действий и не характеризуют нагрузку чата и голоса.

## 23. Дополнительные приложения Windows

- При запуске Проводника агент ошибочно принимал окно рабочего стола Program Manager за окно приложения. Проверка теперь требует окно файлового Проводника класса `CabinetWClass`. Регрессия покрывает случай, когда рабочий стол найден раньше нужного окна.
- Живой прогон из исходников подтвердил открытие Проводника и Диспетчера задач. Панель управления открылась, но агент сообщил, что пока не может подтвердить окно: оно принадлежит `explorer.exe`, хотя команда запуска использует `control.exe`.
- Проверка Панели управления теперь сопоставляет HWND с идентификатором пространства имён Windows Shell. Тот же HWND исключается при проверке Проводника. Повторный живой прогон подтвердил три разных окна. Агент ответил за 131 мс для Панели управления, 22 мс для Диспетчера задач и 255 мс для Проводника. Панель управления уже присутствовала среди окон, поэтому первый показатель относится к повторному запуску. Прошли девять тестов проверки результата, Ruff и mypy изменённого модуля.
- Собран `dist/preview-shell/GupkaCommander/GupkaCommander.exe` с исправлением Windows Shell. SHA-256 EXE: `4f6c048d2aaa9cd3a11e9acee7fa50cd3262f4f3f53c8dab2bf448b36c347ff0`. Прошли 863 автоматических теста, Ruff всего проекта и mypy для `core`, `gui` и `main.py`.
- Портативный архив `dist/GupkaCommander-preview-shell-win64.zip` прошёл проверку ZIP. Размер 199 139 918 байт, SHA-256 `0a33f7273074b9910deb0a307a4b22cf95dad0c393a04d9d4bb5dc05c1f5a2d3`.
- Первый контрольный прогон EXE прошёл 60 из 60 сценариев, но занял 229,7 с против 105,3 с у предыдущей сборки. Во входящих в матрицу сценариях ввода текста среднее время выросло примерно с 3 до 7 с. Измеренный пик рабочего набора — 754 МиБ. Причина разницы пока не установлена.
- Повтор той же сборки подтвердил 60 из 60 сценариев за 227,7 с и задержку ввода кириллицы 6,76–7,10 с. Пик рабочего набора составил 742 МиБ.

## 24. Быстрый поиск окна по точному заголовку

- Для точного заголовка UIA сначала получает видимое окно по HWND через Win32. Если подходящее окно не найдено или преобразование не удалось, используется прежний обход дерева UIA. Регрессия проверяет, что при успешном поиске Win32 общий обход не запускается. Прошли 16 тестов UIA, Ruff и mypy изменённого модуля. Выигрыш времени предстоит измерить на рабочем столе.
- В одном процессе на рабочем столе чередовали два способа поиска. Все 12 вводов текста с кириллицей подтверждены. Среднее время сквозной команды снизилось с 7,09 до 4,55 с (на 36%). Шесть повторов на вариант, одинаковое целевое окно и шесть фоновых тестовых окон. Полная матрица текущих исходников проверяется отдельно.
- Полная матрица с быстрым поиском прошла 60 из 60 сценариев. Три ввода кириллицы заняли 527–530 мс. Поэтапный замер показал, что библиотека UIA добавляла фиксированные 500 мс после записи `ValuePattern`. Пауза отключена, повторное чтение с ограничением времени осталось. В двух замерах из исходников запись заняла 6,4 мс, вся команда подтверждённого ввода — 23,6 и 26,5 мс. Прошли 39 тестов UIA и панели, Ruff и mypy изменённого модуля.
- После отключения паузы повторная полная матрица из исходников прошла 60 из 60 сценариев. Три команды ввода кириллицы с подтверждением заняли 24,6–35,1 мс.
- Собран `dist/preview-uia/GupkaCommander/GupkaCommander.exe`, SHA-256 `f8b5de2add951ffc4d06fd7a8041f41ecc4553af6d7fa47cdedca7e5fcc10f51`. Прошли 864 автоматических теста, Ruff всего проекта и mypy для `core`, `gui` и `main.py`.
- Новый EXE прошёл 60 из 60 сценариев за 15,9 с. Три подтверждённых ввода кириллицы заняли 27,2–33,5 мс. Все шесть проверок отмены перед кликом или вводом прошли. В этом прогоне без микрофона и генерации моделью пик рабочего набора — 199 МиБ, время CPU группы процессов — 2,7 с.
- Портативный архив `dist/GupkaCommander-preview-uia-win64.zip` прошёл проверку ZIP. SHA-256 `bdae0917c2e93a0fc67d2145ae88a6ea35c64aa5fec2fb605d9a223fcedd2a5b`.

## 25. Подготовка приёмки голоса

- Утилита приёмки учитывает Push-to-Talk из профиля. Подтверждение подсказки запускает микрофон и разрешает одну фразу. В отчёте фиксируется способ активации. Регрессия проверяет порядок запуска и остановку при отказе активации. Для проверки глобального сочетания и распознавания реальной речи нужны отдельные прогоны.

## 26. Проверка CUDA в сборке с ускоренным UIA

- Сборка `preview-uia` показала первый видимый текст за 573,6 мс p95 на 30 разных прогретых запросах и за 4,13–4,62 с на пяти холодных. Пик суммы рабочих наборов процессов — 3994 МиБ. Занятая VRAM всего устройства выросла с 1826 до 5685 МиБ. Замер проведён без микрофона.
- Отдельный старт того же CUDA-движка и Qwen3.5-4B с подробным журналом загрузки подтвердил размещение 33 из 33 слоёв на GPU. При штатном уровне журнала движок эту строку не пишет, поэтому поле числа слоёв в отчёте EXE пустое. Подробный режим использовался только в проверке запуска.
- В нагрузочной проверке компонентов из исходников одновременно запускались запрос к Qwen на CUDA и обработка тестовой записи через Silero и GigaAM с последующим синтезом Piper. В 10 из 10 повторов получены текст модели, непустая транскрипция и PCM. Максимум до первого текста на уровне сервера — 200 мс, обработка записи до транскрипции — 286 мс, первый PCM — 240 мс. Минимум свободной физической памяти системы — 3775 МиБ. Использовалась одна запись из `assets`, PCM принимался тестовым выходом. Точность распознавания, физический микрофон и момент начала воспроизведения требуют отдельной проверки.

## 27. Контрольная точка после перезапуска EXE

- В новом процессе `preview-uia` через панель отправлена команда «Продолжи задачу» для заранее подготовленной точки `pending`. Интерфейс сообщил о неизвестном результате последнего действия. Состояние `pending` и пустая история шагов остались в SQLite. После проверок сценарий завершил свой тестовый процесс принудительно, поскольку закрытие панели не завершило приложение за восемь секунд. Продолжение точки `ready` после подтверждённого шага остаётся отдельным сценарием.
- Живой сценарий из исходников с подготовленной точкой `ready` выявил ложный успех: модель процитировала промежуточную строку `SELECTED: TEAL`, хотя требовалось выбрать ORANGE. После возобновления агент теперь проверяет продвижение и отклоняет цитату, которая уже была видна при продолжении. При повторном прогоне ложный успех исчез: задача завершилась `blocked` за 20,91 с. Модель всё ещё не выполнила оставшийся клик в этом сценарии. Прошли 14 тестов проверки результата и контрольных точек, Ruff и mypy изменённого модуля.
- В подсказку планировщика добавлен явный переход к незавершённой части цели. Тестовые данные контрольной точки дополнены полями успешного шага, которые сохраняет исполнитель. Из исходников с CUDA команда «Продолжи задачу» нажала только ORANGE, подтвердила `SELECTED: ORANGE` отдельным чтением и перевела ту же запись SQLite в `completed` за 7,86 с. Контрольная точка перечитана с диска в том же процессе. Повтор с полным перезапуском EXE ещё нужен.
- Собран `dist/preview-resume/GupkaCommander/GupkaCommander.exe`, SHA-256 `fa91371b9e01c4e26fa02e81fdea0c50e2681e3a1a654efd1fa760d60d87296b`. Прошли 866 тестов, Ruff и mypy. В попытке приёмки Windows отклонила активацию тестового холста отдельного процесса. Команда продолжения в этом прогоне не отправлялась.
- После активации тестового холста проверенным кликом EXE принял команду продолжения и прочитал сохранённую точку. В первом размещении защита отклонила координату вне доступной области окна. Во втором размещении клик не попал в ORANGE, контрольная точка осталась `pending`. В исходниках добавлена немедленная остановка при повторном подтверждении прежнего состояния после непроверенного клика, чтобы не тратить весь бюджет на чтение одной строки. Требуется повторная сборка и проверка визуального попадания.
- Координаты в пикселях кадра теперь учитывают его экранное смещение, а точки вне диапазона отклоняются до ввода. Регрессия покрывает кадр с отрицательной координатой X. Прошли 62 теста, Ruff и mypy изменённых модулей. Контрольный CUDA-прогон из исходников снова заблокировался без выбора ORANGE. Исправление преобразования координат не подтверждает, что модель попадает в кнопку.
- Запись тестового запроса подтвердила, что ORANGE видна на кадре, но предложенная моделью точка (500, 400) лежит левее кнопки уже до пересчёта координат. На одном сохранённом снимке сетка дала 3 из 3 попаданий против 2 из 3 без неё. Один живой прогон с сеткой завершился за 7,9 с, повтор промахнулся левее кнопки и остановился без успеха. Сетку оставили экспериментом до проверки на разных окнах и моделях.
- Штатный OCR Windows с языком профиля `ru` шесть раз из шести нашёл `ORANGE` на том же кадре. Центр распознанной надписи `(533, 202,5)` во всех повторах оказался внутри кнопки. Обработка заняла 74–79 мс, полный вызов нового процесса PowerShell — 334–381 мс. Это измерение на одном кадре. OCR пока не подключён к исполнителю. Перед подключением нужно проверить уникальность текста, разницу между кнопкой и строкой состояния и работу на русских и смешанных интерфейсах.
- На шести синтетических кадрах точное совпадение целой строки выделило три одиночные подписи, исключило строку состояния с префиксом и сохранило два совпадения при дублировании текста. Смешанная подпись `Open проект` потребовала обеих установленных OCR-моделей `ru` и `en-US`. Сопоставление слов по одинаковым рамкам дало ожидаемый исход на всех шести кадрах, включая отсутствие цели и неоднозначность. Клики не выполнялись. Совпадение надписи само по себе не подтверждает, что элемент интерактивен.
- Штатное планирование теперь получает координаты уникальных надписей от Windows OCR, если на кадре целевого окна нет подходящих UIA-элементов. Для неизменного кадра результат используется повторно в пределах задачи. Подсказка не выполняет действие самостоятельно. При ошибке OCR, превышении 1,2 с или недоступном языке остаётся обычное планирование по изображению. Встроенный помощник использует язык профиля, эксперимент со смешанными языками пока отдельно.
- В живом прогоне из исходников модель выбрала центр OCR-надписи `(725, 424)`, выполнила один клик по ORANGE и подтвердила новый результат за 6,27 с. Прошли 63 теста проверок OCR и исполнения, Ruff и mypy изменённых модулей. Для приёмки нужны повтор в EXE после перезапуска и прогоны на других окнах.
- Собран `dist/preview-ocr/GupkaCommander/GupkaCommander.exe`, SHA-256 `60c72ab3acf3985fd0d6355d5f33cf8929c18c67889b59f59ca89ee6d9cf9154`. В комплекте проверен запуск OCR-помощника. Сквозной прогон после перезапуска снова дал промах, а точка осталась `pending`. Журнал этого EXE не показывал, получил ли планировщик OCR-подсказку. В исходниках добавлены метки наличия и времени OCR без записи текста снимка. Полный набор перед этой правкой прошёл 869 тестов, Ruff и mypy.
- Диагностическая сборка показала, что OCR завершился без ориентиров за 349 мс. На кадре из её запроса OCR оценил наклон текста в −1,5°, при прежнем допуске ±1° помощник отбрасывал кадр. Допуск расширен до ±3°. На том же кадре найден центр ORANGE `(534, 206,5)` внутри кнопки. Смоделированный унаследованный каталог DLL PyInstaller не воспроизвёл отказ на контрольном изображении.
- В `dist/preview-ocr-trace/GupkaCommander` после обновления OCR-скрипта команда из нового процесса EXE завершила контрольную точку `ready` за 6,54 с. Тестовое окно зарегистрировало ровно один клик по ORANGE, итог `SELECTED: ORANGE` подтверждён, OCR занял 378 мс. SHA-256 EXE: `1476790e0db45c8a77fe4a48e1f87b8b2ea0c9ddd479ff9239291a1c5bf5021f`. Скрипт в комплекте заменён актуальным файлом исходников после сборки.
- Та же сборка прошла полную матрицу Windows, 60 из 60 сценариев за 16,6 с. Измеренный пик рабочего набора — 772 МиБ. Отличие от предыдущего прогона по памяти требует отдельного сравнения состава процессов и фоновой нагрузки.
- В двух последовательных прогонах с разбивкой по процессам обе сборки (`preview-uia` и `preview-ocr-trace`) прошли 60 из 60 сценариев за 15,2 с каждая. Пик самого `GupkaCommander.exe` — 198,6 и 199,9 МиБ соответственно. На замерах общего пика около 750 МиБ в группе одновременно было шесть процессов NVIDIA App, занимавших 561,4 и 554,8 МиБ. Измерение относится к матрице Windows без микрофона и локальной LLM.

## 28. Проверка системной рамки приложений Windows

- В живом прогоне заголовок Калькулятора принадлежал `ApplicationFrameHost.exe`. Контрольный клик в это окно не прошёл проверку цели, поэтому сценарий сложения остановился до действий. Проверка запуска теперь также сопоставляет дочерний HWND системной рамки с ожидаемым процессом приложения. Регрессия отклоняет другую программу с тем же заголовком. В отдельном живом прогоне подтверждено новое окно с владельцем `CalculatorApp.exe`, а ветка системной рамки проверена в регрессии. Прошли 13 тестов, Ruff и mypy изменённого модуля.
- Запасной координатный клик UIA теперь проверяет видимость элемента, принадлежность точки целевому окну до движения курсора и непосредственно перед нажатием, а также сигнал отмены. Прямые вызовы `InvokePattern` и `TogglePattern` остаются первыми. Регрессия проверяет, что при перекрытии после движения события мыши не отправляются. Прошли 53 целевых теста, Ruff и mypy. В Калькуляторе тест сложения всё ещё остановился до ввода на этапе активации отдельного окна.
- После изменения из исходников прошла вся матрица Windows, 60 из 60 сценариев.
- В живом прогоне отдельного окна Калькулятора вызваны `num7Button`, `plusButton`, `num5Button` и `equalButton` через `UIAutomationManager.click_exact_element`. Все четыре элемента предоставляли `InvokePattern`. Независимое чтение `CalculatorResults` вернуло «Отображать как 12». Это проверка исполнителя UIA без активации окна и без участия модели. Автономное планирование этой задачи остаётся открытым.

## 29. Приёмка сборки из чистого коммита

- Сборка `dist/preview-ee2296b/GupkaCommander` содержит Git SHA `ee2296bbef2f3059d9221255f03dd450be380a06` и признак `dirty: false`. Портативный архив `dist/GupkaCommander-ee2296b-win64-portable.zip` прошёл проверку ZIP. SHA-256 `7b72ee3e21e9bddc7f01e7db671a2dcf11644d452b2dd45fe373e3c68614a2f6`.
- Из EXE прошли 60 из 60 сценариев Windows за 23,3 с. В этом прогоне без микрофона и локальной LLM пик рабочего набора составил 200 МиБ. Повтор сценария возобновления на CUDA прошёл за 6,68 с. Подтверждён ровно один клик по ORANGE и перевод контрольной точки в `completed`.
- При сверке GitHub версия `v2.0.1-rc.2` оставалась пререлизом с ZIP и SHA-256. Ветка GitHub `main` указывала на `2a6d013`; сборка `ee2296b` пока доступна локально.
- В сборке `ee2296b` Alt+Space открыл панель за 24,31 мс p95 на 30 попытках при системных масштабах 100% и 125%. Проверены фокус поля, открытие истории клавиатурой, Esc, кнопка остановки и размещение панели на экране. При миграции с чистой сборки RC 2 сохранились настройки, заметка, история и её индекс FTS5, эпизод и контрольная точка. Обе базы прошли проверку целостности.
- Сборка опубликована как [v2.0.1-rc.3](https://github.com/Gupkagrop/GupkaCommander/releases/tag/v2.0.1-rc.3). Тег указывает на `ee2296b`. Размер ZIP и SHA-256 по GitHub совпали с локальным архивом, файл проверки суммы приложен к выпуску.
- В опубликованной сборке с Qwen3.5-4B на CUDA прошли 30 прогретых и 5 холодных запросов чата. Первый видимый текст — 689,2 мс p95 после прогрева и 4,33–4,94 с на холодных запусках. Пик суммы рабочих наборов — 3996 МиБ, пик занятой VRAM устройства — 5397 МиБ при исходном уровне 1541 МиБ. Минимум доступной RAM системы — 3670 МиБ. Замер без микрофона.
- Предварительная проверка голоса подтвердила доступность стандартного входа для 16 кГц, моно, `float32`, наличие весов GigaAM и Piper и выбор этих движков в профиле. Поток записи не открывался, результаты 20 фраз остаются открытыми.
- В голосовой приёмке исправлена изоляция профиля: тестовый контроллер создаёт SQLite во временной папке, а ленивые STT и VAD разрешают пути в исходном профиле. Это подтверждено с установленными моделями без открытия микрофона. При ошибке PortAudio тест останавливается с сообщением и записывает `microphone_unavailable` в отчёт. Исправление проверено в исходниках и пока отсутствует в EXE RC 3.
- Из чистого коммита `3fad22e` собран локальный `dist/preview-3fad22e/GupkaCommander/GupkaCommander.exe` с исправленной голосовой приёмкой. Проверены встроенный SHA, наличие `scripts.benchmark_voice` в EXE и 60 из 60 сценариев Windows за 24 с без микрофона. SHA-256 EXE: `4e942f658a49ea8e6d279a5707f173ff554f9f68b156dbc94ced20ed40226626`.

## 30. Изоляция опционального Jev

- Неоднозначная команда открытия приложения остаётся локальной, если Jev выключен или раздел настройки повреждён. Перед опциональным сетевым запросом проверяется отмена. Если API недоступен или возвращает вероятность вне допустимого диапазона, порядок локальных вариантов сохраняется. Проверки выполнены с подменённым HTTP без обращения к OpenCode.
- Ответ Jev не запускает приложение и отбрасывается при отмене. Уже начатый HTTP-запрос остаётся синхронным до ответа или сетевого тайм-аута. Прошли 876 автоматических тестов, Ruff и mypy.
- Ожидание Jev в приложении теперь прерывается по общему сигналу отмены с интервалом проверки 40 мс. Сам запрос к OpenCode может ещё выполняться до ответа или сетевого тайм-аута. Пока он активен, следующая команда использует локальные варианты, а запоздалый результат не применяется. Регрессия останавливает ожидание до разблокировки подменённого HTTP и проверяет, что второй запрос не отправлен.

## 31. Масштаб и уменьшенная анимация

- В локальном EXE `3fad22e` при принудительном масштабе Qt 160% и 200% на двух мониторах Alt+Space открыл панель за 31,29 мс p95 на 30 открытий. На каждой попытке проверен фокус. Проверки истории, Esc, кнопки остановки и размещения на активном экране прошли. Системный масштаб Windows не менялся.
- В живом прогоне из исходников с отключёнными эффектами Windows панель истории раскрылась сразу, декоративный таймер индикатора при обработке задачи оставался выключенным. Исходная настройка сеанса восстановлена и повторно прочитана. Автоматический тест соответствующей ветки Qt тоже прошёл.

## 32. Освобождение видеопамяти CUDA

- В живом прогоне с Qwen3.5-4B старт CUDA занял 3830 мс, прогрев — 216 мс. Активная задача заблокировала ручную выгрузку и удерживала модель дольше тестового интервала простоя. После задачи ручная выгрузка заняла 758 мс. Занятая VRAM устройства вернулась с 5713 к исходным 1856 МиБ.
- Следующий запрос запустил модель снова за 2910 мс, прогрел за 222 мс и получил текст. После завершения автоматическая выгрузка заняла 1866 мс от освобождения задачи при тестовом интервале 1,5 с. В продукте оставлен интервал 15 минут. Замер из исходников вызвал тот же менеджер, который использует команда трея, без взаимодействия с меню EXE.

## 33. Многошаговая команда в названном окне

- Запрос «В окне “Калькулятор”, нажми кнопку 7, затем нажми кнопку Плюс» раньше ошибочно шёл в быстрый путь как один клик. Маршрутизатор теперь отправляет такую последовательность агенту целиком. Одиночные клики и ввод текста остаются на быстром пути. Слова команды внутри кавычек проверены отдельно. Прошли 86 целевых тестов, Ruff и mypy изменённого модуля. Проверка маршрута не подтверждает, что локальная модель выполнит всю цепочку на рабочем столе.
- Для многошаговой команды с префиксом «в окне» или «внутри» агент проверяет уникальность точного заголовка и фокус перед каждым наблюдением. Если окно не активно либо фокус сменился, задача останавливается с объяснением. Предложенная моделью подмена заголовка в инструментах UIA отклоняется. Проверки покрывают случай с активным Блокнотом вместо Калькулятора и попытку клика в другое окно.
- В живом прогоне с двумя тестовыми окнами запрос к фоновому окну остановился до планирования. Оба окна зарегистрировали ноль кликов. Прошли 884 автоматических теста, Ruff и mypy.
- Перед планированием агент теперь пробует штатную активацию точного HWND и ждёт подтверждения фокуса до 250 мс. Разбор заголовка в кавычках учитывает форму без запятой и слово «последовательно». При двух совпадающих видимых окнах агент запрашивает уточнение.
- В Калькуляторе нужные кнопки были доступны через UIA, но не попадали в первые 40 строк наблюдения. Краткое наблюдение теперь отдаёт приоритет относящимся к цели элементам, включает AutomationId и оставляет место видимым текстовым показаниям. В живом прогоне Qwen нажала 7, плюс, 5 и равно, после чего UIA показал 12. Однако модель затем повторила действия и задача остановилась без подтверждённого итога. Полная приёмка этого сценария остаётся открытой. Прошли 67 целевых тестов, Ruff и mypy изменённого модуля.
- После явной серии нажатий с запросом прочитать результат исполнитель запрещает дальнейшие действия. Планировщик получает только `finish_task`. Цитата полной строки UIA проверяется по строкам, полученным из текущего окна. В живом прогоне через `execute_command` с Qwen3.5-4B/CUDA Калькулятор получил ровно четыре нажатия (`7 + 5 =`), UIA независимо прочитал 12, задача вернула `succeeded` за 10,39 с. Замер проведён из исходников, с тестовым ограничением инструментов вне Калькулятора.

## 34. Приёмка EXE из коммита `86ddf81`

- Чистая сборка `dist/preview-86ddf81/GupkaCommander/GupkaCommander.exe` вернула из встроенной диагностики SHA `86ddf816f58ecffb95cd96015b80783af94133f1`, `dirty=false`. SHA-256 файла: `bb8157d511697e11d626bc89f2fd690f457de8c04bfe2e58872ea4aa25cdfb78`.
- Обычный запуск EXE через `subprocess.run` дал 60 из 60 сценариев Windows. Запуск дочернего EXE с `-WindowStyle Hidden` дал 21 из 60 из-за недоступных окон и элементов UIA. Для этой матрицы нужен обычный интерактивный рабочий стол. Тест использует временный профиль и не открывает микрофон.
- Диагностика EXE увидела Qwen3.5-4B и проектор в пользовательском профиле. Доступ к каталогам CUDA и Vulkan этого профиля в проверочном сеансе отклонён Windows. Отдельная диагностика с каталогом разработки обнаружила оба движка. Совместное обнаружение модели и движка в обычном пользовательском сеансе и многошаговый Калькулятор в собранном EXE ещё требуют проверки.
- В повторной приёмке `--benchmark-chat` тот же EXE запустил CUDA (build 12864), загрузил Qwen3.5-4B за 3426 мс и прогрел модель за 250 мс. Все 30 прогретых запросов завершились, p95 до первого видимого текста — 785,5 мс. Пять запросов после выгрузки и нового запуска дали первый текст за 4,38–4,94 с. Использованы явно заданные каталоги движка и модели, временная история и отключённый микрофон. Автообнаружение движка в пользовательском профиле этим прогоном не проверялось.
- Отдельный профиль со стандартными `bin/llama/cuda` и `models/llm` обнаружил CUDA, модель и проектор без `GUPKA_BENCHMARK_BIN` и `GUPKA_BENCHMARK_MODELS`. В EXE завершились 30 прогретых и пять холодных запросов, p95 до первого текста — 608 мс. Каталоги тестового профиля ссылались на рабочий CUDA из репозитория и установленные веса. Эта проверка подтверждает поиск по структуре профиля, но не права доступа к CUDA в основном профиле.
- Из обычной строки ввода EXE в отдельном профиле отправлена команда к новому окну Калькулятора. Qwen на CUDA выполнила ровно четыре подтверждённых UIA-нажатия `7 + 5 =`. Независимое чтение дисплея вернуло 12, в журнале записан `succeeded`, SQLite сохранила состояние `completed`. От отправки до чтения контрольной точки тестом прошло 10,53 с.
- В живом прогоне EXE с отдельным тестовым файлом Блокнота команда «выдели весь текст Ctrl+A, затем введи новый и прочитай итог» завершилась `blocked` за 23,71 с. По истории был отправлен только `press_key ctrl+a`. Исполнитель не увидел изменения состояния, оставил контрольную точку `pending` и не ввёл текст. UIA независимо прочитал исходный текст. Требуется проверять выделение текста как результат промежуточного шага и продолжать ввод после подтверждения выделения. В этом прогоне жизненный цикл пометил уже запущенный сервер как `external`, поэтому замер не используется для оценки CUDA.
- Для `Ctrl+A` исполнитель теперь сверяет в UIA границы выделения с границами документа в активном поле того же процесса. Проверка игнорирует поля паролей и не сохраняет выделенный текст. При подтверждении исполнитель может зафиксировать промежуточный шаг и передать модели управление для ввода. Регрессия покрывает полный и частичный диапазоны, смену окна и поле пароля. Живой повтор из исходников пока остановился до первого действия: в тестовом сеансе Блокнот не получил фокус.
- Проверка Ctrl+A сравнивает границы диапазона COM API и не читает содержимое выделения. На новом временном документе живой UIA подтвердил отсутствие полного выделения до Ctrl+A и полное выделение после. Повтор сквозного прогона из исходников нашёл документ в переиспользованном окне Блокнота, но не дождался командной строки приложения. Замена текста через агента остаётся открытой.
- Живой прогон CommandWorker из исходников с Qwen на CUDA и временным документом Блокнота подтвердил Ctrl+A и замену кириллицей. Агент не получил читаемое подтверждение ввода, добавил Enter и завершился blocked за 12,3 с. Независимое чтение обнаружило ожидаемый текст с лишним переводом строки. Сценарий ограничивал инструменты окном тестового документа.
- После добавления точного чтения того же поля и передачи значения в следующее наблюдение живой прогон CommandWorker с Qwen на CUDA завершился succeeded за 5,85 с. Выполнены ровно Ctrl+A и один ввод. Независимое чтение Блокнота подтвердило точное совпадение без лишнего перевода строки. Ввод клавиш привязан к ожидаемому окну. Подтверждение относится к запуску из исходников через CommandWorker, повтор из командной строки собранного EXE остаётся открытым.

## 35. Приёмка RC 4

- Чистая сборка содержит SHA `0f0a79b93964e71497bd8c76c3e052f081d97cff` и признак `dirty: false`. Все 899 тестов, Ruff и mypy прошли.
- Из обычной строки EXE команда к отдельному документу Блокнота заняла 6,58 с. Подтверждены только Ctrl+A и ввод, точное значение и запись `completed` в SQLite. Модель обслуживал уже запущенный сервер, поэтому этот прогон не используется для замера CUDA.
- Запуск матрицы со скрытыми тестовыми окнами дал 21 из 60. Повтор с видимыми тестовыми окнами, требуемыми для проверки UI Automation, дал 60 из 60.
- [RC 4](https://github.com/Gupkagrop/GupkaCommander/releases/tag/v2.0.1-rc.4) опубликован как предварительный выпуск. ZIP проверен. SHA-256 — `8e342b235326de9e493d6b1b338c23acdca51877656a92fa20bc7116325cf69d`.

## 36. Русское и английское распознавание

- В настройках можно выбрать русский, английский или автоопределение. Для русского сохраняется выбранный движок, по умолчанию GigaAM. Английский и автоопределение используют установленные веса Faster-Whisper. Для английского добавлены быстрые команды Блокнота, Калькулятора и громкости.
- Вход Realtek открылся с одним каналом, 16 кГц, float32. Содержимое физического микрофона не записывалось. Для живой приёмки доступен отдельный английский набор команд.
- На 20 синтетических записях через голосовой конвейер явно выбранные языки дали по 10 из 10 правильных маршрутов. Автоопределение дало 17 из 20. Медиана прогретого этапа распознавания и маршрутизации составила около 58 мс для русского, 475 мс для английского и 907 мс для автоопределения. Микрофон, VAD и воспроизведение в эти замеры не входили.

## 37. Внешняя локальная модель Ollama

- Профиль выбирает комплектную модель или установленную модель Ollama. Настройки проверяют локальный HTTP-адрес, имя модели и разрешение передачи изображений. После перезапуска в режиме Ollama штатный текстовый llama-server не стартует, а быстрые команды сохраняются.
- Тестовый HTTP-сервер на loopback подтвердил потоковый ответ через обработчик чата, разбор структурированного вызова инструмента и исключение снимка для текстовой модели. Проверка не затрагивала реальную модель Ollama. Сервер Ollama на тестовом ПК не обнаружен.
- Диагностика выводит источник и имя внешней модели. Работу с OpenRouter, автоматический выбор между моделями и проверку на реальной внешней модели предстоит завершить.

## 38. Облачный режим OpenRouter

- Отдельный профиль OpenRouter подключает потоковый чат и планировщик к выбранной модели. Ключ читается из окружения или файла профиля. Комплектный сервер генерации не запускается в облачном режиме.
- Запросы передают текущую команду и наблюдения задачи. Сохранённая история и персональный контекст остаются локальными. Передача снимков включается отдельно.
- Проверены запросы к фиксированному HTTPS-адресу, проверка ключа, отсечение снимка, отсутствие сетевого запроса без ключа и отмена ожидания ответа после установления соединения. DNS и установка соединения могут закончиться по таймауту. Реальная генерация через OpenRouter, комбинированный режим, передача файлов и аудио остаются открытыми.
- Прошёл полный повтор из 941 теста, Ruff и mypy. Собран проверочный EXE, пройдены headless и диагностика с отдельным профилем OpenRouter. Первый параллельный со сборкой прогон дал один сбой теста отрисовки Qt. Отдельный и повторный полный прогоны прошли.

## 39. Комбинированный режим моделей

- Режим использует Ollama для чата и локальных шагов. Если локальная модель не поддерживает изображения, данные UIA и DOM не дают достаточного контекста и разрешена передача снимков, агент может использовать OpenRouter для актуального кадра окна. Облачный вызов отмечен в панели прогресса.
- В облачный запрос гибридного режима не включаются сохранённая история и персональный контекст. Снимок всего монитора не передаётся, смена фокуса блокирует отправку. Облачный план ограничивается инструментами интерфейса и проверкой результата. Тесты покрывают выбор по возможностям, отсутствие облачного вызова при наличии DOM и отбрасывание команд оболочки.
- Реальный совместный прогон Ollama и OpenRouter, передача файлов и аудио, а также гибридный сценарий с комплектной моделью остаются открытыми.
- Собран и опубликован RC 5 из коммита `409897b`. Чистая сборка прошла headless и диагностику комбинированного профиля. 944 теста, Ruff и mypy прошли. Матрица Windows дала 57 из 60 и для RC 5, и для RC 4 в том же сеансе. Три одинаковых сбоя относятся к чтению статуса в NVIDIA App. SHA-256 ZIP на GitHub совпал с локальным: `4e2548a7ab433beff72397240023a85291783a7ff3c8bbdd9089c186ef53c958`.

## 40. Управление персональной памятью

- Окно «Память…» открывается из трея и настроек. Оно показывает факты и заметки, включая выполненные. Редактирование сохраняет категорию факта, теги и статус заметки. Запись сверяется с версией из списка.
- Удаление и сброс требуют явного подтверждения. Сброс одной транзакцией очищает факты, заметки, историю, эпизоды и сводки. FTS обновляется существующими триггерами. Настройки и отдельное хранилище контрольных точек сохраняются.
- Проверены редактирование через диалог Qt, отказ от удаления, сброс с повторным открытием БД, откат транзакции при ошибке и очистка видимой истории. Использовался временный профиль.
- Коммит `1e9bd81`: прошли 948 тестов, Ruff и mypy. В чистом EXE через «Настройки» открыто окно «Память…», подтверждён сброс тестовой записи. Независимое чтение SQLite подтвердило удаление, настройка темы сохранилась.

## 41. Именованные сценарии

- Через пункт «Сценарии…» в трее можно сохранить последнюю многошаговую задачу с подтверждённым итогом и запустить её повторно. В отдельной базе сохраняются имя, исходная цель и короткие подсказки из проверенных этапов.
- При запуске создаётся новая задача с собственной контрольной точкой. Координаты, прежние согласия, команды оболочки и необработанные результаты прошлых шагов не передаются исполнителю повторно.
- Проверены сохранение и чтение после открытия базы, управление через Qt, запуск после закрытия диалога и два независимых запроса подтверждения при повторном отказе в закрытии окна.
- Полный прогон дал 955 успешных тестов. Ruff и mypy прошли.
- Ctrl+Shift+S из командной строки открывает тот же менеджер сценариев, что и пункт трея. Связь со штатным исполнителем проверена для обеих точек входа.
- Коммит `6005493`: реальное нажатие Qt на Ctrl+Shift+S из сфокусированного поля вызвало открытие сценариев в проверке offscreen. Чистый EXE прошёл headless. Живой прогон нашёл тестовое окно и поле EXE через UIA, но Windows не передала фокус EXE в проверочном сеансе. Глобальный ввод остановлен до отправки клавиш.

## 42. Пауза многошаговой задачи

- Панель задачи принимает запрос паузы и продолжения. Исполнитель ждёт безопасной границы, не запускает действие из устаревшего плана и перечитывает окно после продолжения. Время фактической паузы исключено из бюджета. Esc и «Стоп» остаются активными.
- Если панель перехватила фокус, приложение восстанавливает его только для окна с совпавшей идентичностью. При смене цели исполнитель останавливает задачу. Специальный путь чтения статуса NVIDIA App пока поддерживает только отмену.
- 123 целевых теста проверили устаревший план, смену окна, отмену и управление с панели. В отдельном Qt-сеансе проверены мышь, клавиатура и Esc.
- Полный прогон: 962 теста. Ruff и mypy прошли.
- Собран чистый EXE из `cd6de81`, проверка запуска headless завершилась с кодом 0. SHA-256 EXE: `6671aa13527763dbd909f6c7ec26e812b7dc74d02550ea823be9d02c596ad62d`. Сквозная пауза над внешним окном в собранном EXE ещё требует проверки.

## 43. Голосовая активация по фразе

- Опциональный режим принимает команду после «Губка, слушай» или «Commander, listen». Если произнесена только ключевая фраза, открывается восьмисекундное окно на одну команду. Горячая клавиша обходит фильтр фразы. По умолчанию режим выключен.
- Через локальный распознаватель и фильтр прогнаны 16 синтезированных WAV, по восемь на язык. Все дали ожидаемое событие, включая подавление обычной речи и фразы в середине высказывания. Этот прогон начинался с готового аудиобуфера. Проверка живой речи через микрофон и VAD в EXE ещё открыта.
- Полный прогон: 964 теста. Ruff и mypy прошли.
- Чистая сборка из `fc2216b` прошла запуск headless с кодом 0. SHA-256 EXE — `749a844786dcc11f21b96dbea71ec472af8146e85da27c7e151b65cf66708852`.

## 44. Прерывание озвучки голосовой клавишей

- Голосовая клавиша останавливает воспроизведение до приёма новой команды и закрывает прежнее окно активации по фразе. Защита от хвоста эха сохраняется.
- Регрессия через фоновый цикл захвата проверяет остановку активного синтезатора и доставку новой команды при включённой активации по фразе. Прошли 965 тестов, Ruff и mypy. Живой микрофон и собранный EXE для этого изменения ещё требуют проверки.

## 45. Приёмка EXE из коммита `7404325`

- Чистая сборка содержит SHA `74043254b0eca7f26df2c886a89a5ef750ee0dec` и признак `dirty: false`. Headless-запуск во временном профиле завершился с кодом 0. SHA-256 EXE — `4fd6505a0605027be6d6056deaa7cd5dfcb2736aa9e6127a4bc50fd0dc5089be`.
- Матрица из 20 сценариев в три прогона на видимом рабочем столе дала 60 из 60 ожидаемых исходов. Все три проверки NVIDIA App прочитали статус актуального драйвера 621.47. Все шесть проверок отмены перед кликом или вводом прошли. Микрофон был отключён в матрице.

## 46. Автоопределение языка при голосовой активации

- Один экземпляр Faster-Whisper с автоопределением получил 16 синтезированных WAV с чередованием русского и английского. Все события совпали с ожиданиями: шесть команд маршрутизированы, две фразы открыли окно приёма, восемь записей отфильтрованы. Распознавание, фильтр и маршрутизация заняли 866–1191 мс на запись. Замер начинался с готового аудиобуфера.
- Флаг `--benchmark-voice-auto` включает автоопределение в микрофонной приёмке, в том числе вместе с проверкой ключевой фразы. Отчёт сохраняет выбранное переопределение языка.

## 47. Проверка реального Ollama на CUDA

- Ollama 0.40.22 запущена на loopback с отключёнными облачными функциями и отдельным каталогом моделей. Для проверки импортирована установленная Qwen3.5-4B Q4_K_M. Ollama сообщила о CUDA на RTX 5050 и размещении около 3 ГБ модели в VRAM.
- Исправлена проверка доступности моделей с неявным тегом `:latest`. При отключённых рассуждениях клиент передаёт Ollama `reasoning_effort: none`.
- На прогретой модели исходники через профиль GupkaCommander получили русский ответ за 0,39 с и разобрали вызов `open_application` за 1,14 с. В ранних запросах с холодной загрузкой и очередью сработал 30-секундный таймаут. Замер не включает исполнение инструмента и не подтверждает холодный запуск.
- Прошли 53 целевых теста, Ruff и mypy. Этот прогон не проверял Ollama из EXE или в связке с OpenRouter.
- Повторная проверка из `f9cc15a`: перед каждым из пяти запросов Ollama выгрузила модель, а `/api/ps` вернул пустой список. Все пять запросов через профиль GupkaCommander получили ожидаемый ответ за 3,13–3,38 с от отправки до полного текста. Следующий вызов планировщика во всех пяти опытах вернул `open_application` с целью `notepad` за 1,24–1,27 с. Сервер оставался запущенным между опытами.
- После изменений Ollama и микрофонной приёмки прошёл полный набор из 966 тестов. Ruff и mypy для ядра, интерфейса и голосового бенчмарка прошли.
- В чистом EXE `c4608f0` из обычной строки отправлен короткий вопрос через временный профиль Ollama. После подтверждённой выгрузки модели получен ответ «Семнадцать» за 3,14 с. Ответ независимо прочитан из SQLite, сервер зафиксировал HTTP 200. SHA-256 EXE — `a2a00068878801c691d110d492d47dfc6130d3b2067145f5ef9bc1b8e05f5058`.

## 48. Многошаговая задача в Блокноте через Ollama

- В EXE `c4608f0` через временный профиль запрошены Ctrl+A, замена текста и чтение результата в отдельном тестовом документе Блокнота. При контексте 4096 Ollama исчерпала окно во втором запросе планировщика и вернула HTTP 500. Агент сообщил о блокере, сохранил контрольную точку после Ctrl+A, текст остался исходным.
- При контексте 8192 та же модель выполнила задачу за 8,99 с. Независимое чтение UI Automation подтвердило точный новый текст, SQLite сохранила состояние `completed` и два успешных действия. Проверен один сценарий с Ollama в EXE без микрофона.
- Ошибка HTTP при планировании через Ollama теперь даёт состояние `blocked` с указанием кода ответа. Успешный HTTP-ответ без вызовов инструментов по-прежнему обрабатывается как пустой план. Регрессия покрывает оба ответа, 967 тестов прошли до добавления обработчика прямых команд, после него прошли 127 целевых тестов, Ruff и mypy.
- При ошибке второго запроса итог показывает код HTTP и последнее действие. Регрессия с временной SQLite проверяет один вызов инструмента, отсутствие свидетельства завершения и сохранение проверенного действия в контрольной точке `ready`. Прошли все 968 тестов, Ruff и mypy.

## 49. Приёмка обработки сбоя Ollama в EXE

- Чистая сборка из `35a9115`, SHA-256 EXE — `4d4c7e5a6358b638971936e1868384bec093d54d9b1c51836c31115dc6f0f6af`.
- При прямом запросе с контекстом 4096 Ollama вернула HTTP 400 на первом шаге. Агент показал код, документы не менялись. Серверный лог зафиксировал запрос на 4117 токенов.
- При контексте 8192 первый план обработала реальная Ollama, а тестовый прокси вернул HTTP 500 на втором запросе. За 5,89 с агент сообщил код ошибки и выполненный Ctrl+A. В SQLite осталась точка `ready` с одним проверенным действием. Независимое чтение Блокнота подтвердило, что текст остался исходным.

## 50. Повторная проверка NVIDIA App

- UI Automation показывает кнопку и заголовки с одинаковым именем «Драйверы». Агент ищет видимую активную кнопку по точному имени и типу. Изменение фокуса позволяет повторить нажатие, а подтверждение задачи требует прочитанного статуса. Для запуска приложения и загрузки статуса выделено до 15 секунд на этап в пределах общего бюджета.
- Матрица из исходников прошла 60 из 60 сценариев. Три проверки NVIDIA App подтвердили актуальность драйвера 621.47 за 243–270 мс. Приложение было запущено до матрицы.
- Чистая сборка из `30f5a66` прошла ту же матрицу на рабочем столе Windows с временным профилем. Получены 60 из 60 ожидаемых исходов, включая шесть проверок отмены перед кликом или вводом. NVIDIA App подтвердила актуальность драйвера 621.47 во всех трёх прогонах за 256–315 мс. Микрофон не участвовал в прогоне.
- SHA-256 проверенного EXE — `544a9ac3bd6f47e8eacf9721995bc255c4c858930d853b259930dfac372a7d1c`.

## 51. Облачный режим, гибрид и продолжение после перезапуска

- В гибридном профиле доступны встроенная модель и Ollama. Старые профили сохраняют Ollama. Для облачного визуального шага нужны разрешение на снимки и актуальный кадр целевого окна. OpenRouter возвращает ошибки планирования с кодом HTTP.
- Чистая сборка из `889b2b1` прошла 60 из 60 сценариев Windows. В EXE с реальным OpenRouter и `meta/muse-ember-1.1:free` команда из строки получила ответ «семнадцать». В проверке клиента эта же модель вернула структурированный вызов `open_application`.
- В EXE первая запись в тестовое поле подтверждена через UI Automation. Тестовый планировщик вернул HTTP 500 на следующем запросе. После перезапуска команда продолжения записала второе поле, независимая проверка прочитала его точное значение, а та же запись SQLite перешла в `completed`. Сохранённый первый шаг остался в истории один раз.
- При обновлении временного профиля проверено сохранение настроек, заметки, истории чата и её индекса, эпизода и контрольной точки. На готовых WAV явно выбранные языки дали 10 из 10 правильных маршрутов каждый. Автоопределение дало 17 из 20. Проверка физического микрофона исключена по указанию пользователя.
- SHA-256 EXE — `5720eb1cd05f7bbf841c4c87e4f4f2e098324e2072435c059104e16a1668424c`.
- Заметка, созданная из строки EXE, осталась с тем же идентификатором после перезапуска. В диалоге памяти проверены редактирование, отмена и подтверждение удаления, затем сброс. Изменения подтверждены чтением SQLite, настройка темы сохранилась.
- Полный прогон — 979 тестов. Ruff и mypy прошли. Портативный архив 2.0.1 содержит чистую сборку из `889b2b1`. SHA-256 ZIP — `f9decb32d87ce181e8705bf57ea0d8a610a979dd8d8a9633dceebd19ff6faa6e`.

## 52. Защита от повторного ввода в поле UIA

- Если последний изменяющий шаг записал текст в поле и прочитал новое значение через UIA, исполнитель отклоняет повтор тех же параметров в том же окне. Промежуточный шаг чтения не снимает защиту. Планировщик получает подсказку прочитать итог или перейти к следующему шагу.
- Регрессия сохраняет возможность ввода в другое поле и в другое активное окно. Матрица остатка по требованиям обновлена в разделе 18.
- В EXE `66c371a` после возобновления тестовый планировщик дважды предложил один ввод во второе поле. В SQLite сохранилось ровно одно действие на каждое поле. Независимое чтение второго поля подтвердило точное значение без дублирования, исходная задача завершилась со статусом `completed`.
- Прошли 980 автоматических тестов, Ruff и mypy. Piper из исходников передал первый непустой PCM-блок тестовому выходу за 794 мс при холодном запуске и за 41,8 мс p95 на 30 разных прогретых фразах. Измерение заканчивается на передаче PCM, до физического воспроизведения.
- Свежий EXE прошёл 60 из 60 сценариев Windows. Отдельно через Ctrl+Shift+S запущен сохранённый сценарий с безопасным кликом по тестовой кнопке. UI Automation прочитала изменившийся статус, SQLite сохранила `completed` с одним действием.


## 53. Вложения и выбор модели по сложности

- В строке появился выбор вложения (`0f64bb6`). Передача вопроса и снимка прочитанного файла в OpenRouter требует одноразового согласия. Поддержка модальности проверяется по публичному каталогу. Локальный TXT и изображения не требуют сетевого запроса в каталог.
- Выбор сложного шага (`db149a4`) подключён к отдельному разрешению профиля. При отказе облачной модели доступен локальный повтор. Запрещённый вызов инструмента отклоняется отдельно.
- Проверены сериализация и запрет отправки при отказе, неизвестном или несовместимом формате, исключение памяти и истории, отсутствие подмены прочитанного вложения после подтверждения. Сетевой ответ модели в этих тестах подменён.
- В EXE 0e95f21 после закрытия системного диалога файла Qt завершал процесс. Фоновый агент теперь работает до явного выхода. Добавлен тест политики закрытия окон.
- В EXE e0b0433 проверены отказ и согласие при запуске сохранённого сценария с тестовой кнопкой «Удалить образец», возобновление без повторного ввода, локальный TXT и отказ от передачи WAV. При запуске матрицы с принудительно скрытым первым окном прошло 21/60, с видимым окном 60/60. Добавлен возврат фокуса в строку после выбора или отмены файла. Прошли 1002 теста, Ruff и mypy.


## 54. Приёмка c1f2c33 и исходные показатели тестов

- В чистой сборке из `c1f2c33` прошли 60/60 сценариев Windows. После выбора TXT и WAV системный фокус и клавиатурный фокус вернулись в строку. Локальный тестовый HTTP-сервер получил текст файла, при отказе от отправки WAV приложение показало отмену. Внешний каталог моделей использован без передачи файла.
- Отдельные последовательные прогоны EXE подтвердили сохранение заметки при перезапуске, редактирование, отмену и подтверждение удаления, сброс с сохранением темы и возобновление задания без дублирования двух полей. Сохранённый сценарий запросил новое подтверждение для кнопки «Удалить образец» в тестовом окне. При отказе состояние окна не менялось, после согласия UIA прочитала изменившуюся надпись, в задаче сохранён один клик. Планировщик тестовый.
- Причина нестабильности приёмки — запуск следующих проверок до завершения GUI-процесса и принудительное скрытие первого окна. В README зафиксирован последовательный запуск с ожиданием процесса.
- До переработки собрано и пройдено 1002 случая pytest в 755 функциях. Измерение coverage по core, gui и main — 12 774 из 15 055 строк (84,85%), 3 246 из 4 468 ветвей (72,65%). Отчёт хранится локально в logs/baseline-coverage.json. Контрольная версия набора в Git — `c1f2c33`.

## 55. Проверка чувствительности тестов до сокращения

Контрольная версия `861833b`. Временные копии из `git archive`, отдельный каталог данных и Qt offscreen. В чистой копии прошли 1001 из 1002 проверок. Тест `test_vad_detector_picks_up_models_directory` требует отсутствующую в Git модель. После копирования локального `models/silero_vad.onnx` (SHA-256 `1A153A22F4509E292A94E67D6F9B85E8DEB25B4988682B7E174C65279D8788E3`) прошли 1002 из 1002. Для каждого эксперимента использовалась новая копия с этой моделью. В рабочем приложении дефекты не вносились.

| Изменение в изолированной копии | Набор | Результат |
|---|---|---|
| Не сохранять подтверждение ввода, записывая `verified_input=False` в шаг | Весь | 1002 прошли, пропуск |
| Не передавать `cloud_text_client` из приложения планировщику | Весь | 1002 прошли, пропуск |
| Разрешить завершение Qt при закрытии последнего окна | test_v2_main_wiring | 1 из 40 обнаружил ошибку |
| Разрешить повторное использование согласия | test_consent | 3 из 8 обнаружили ошибку, при конкурентном запросе 32 разрешения вместо одного |
| Убрать возврат фокуса в строку после выбора файла | test_attachment_ui | 1 из 2 обнаружил ошибку |

Для переписывания важны две сквозные проверки. Первая должна начинаться с реального ввода и чтения значения, а после перезапуска обнаруживать дублирование в целевом поле. Вторая должна начинаться с настроек профиля и проверять, какой сервер фактически получил сложный шаг. Подстановка готовой записи шага или готового клиента в планировщик скрывает эти дефекты. Пять опытов не дают оценки точности всего набора. Локальные журналы находятся в `logs/trial-*.txt`.

## 56. Остановка переработки и локальные навыки

- По согласованным направлениям подготовлен промежуточный набор из 71 проверки. Отдельный прогон всех 71 прошёл. В эксперименте с отключённой фиксацией подтверждённого ввода новый тест обнаружил «КазаньКазань» после продолжения задания. На рабочем коде он прошёл.
- Черновики сохранены в локальном каталоге `logs/test-consolidation/`. Штатный набор из 1002 проверок сохранён полностью. Замена на 100 сценариев, проверка всего нового набора на известных дефектах и повторный замер покрытия остались незавершёнными. Выпуск с новой тестовой базой не опубликован.
- В `.agents/skills/` установлены локальные копии tdd, ponytail, harness-ratchet, project-harness-init, windows-development-workflow и find-skills. Эти копии предназначены для разработки и проверок в этом репозитории. Глобальные настройки и MCP-серверы не менялись.

- По уточнению пользователя шесть ранее добавленных копий удалены из проекта. Наличие глобальных оригиналов проверено. Подбор внешних навыков ведётся отдельно через skills.sh.


## 57. Набор из 100 проверок и проектные навыки

- `pytest --collect-only` обнаруживает ровно 100 случаев в шести модулях. Прежние 63 модуля доступны в Git на ревизии `8ef0279`. Распределение по направлениям в README.
- Повторены пять экспериментов из раздела 55. Новый набор обнаружил потерю подтверждения ввода, отключение облачного планировщика, выход приложения при закрытии диалога, повторное использование согласия и потерю фокуса. Изменения для экспериментов внесены только в память тестовых процессов. Локальные журналы в `logs/new-suite-mutation-*.txt`.
- Сквозной тест гибридного режима обнаружил, что облачный клиент не получал схему `finish_task`. Схема синхронизируется у локального и обоих облачных клиентов. Проверка ограничений списка инструментов по-прежнему исключает для облачного шага запуск терминала.
- По `core,gui,main` покрыто 6 920 из 15 056 строк (45,96%), 1 114 из 4 470 ветвей (24,92%). До замены было 84,85% строк и 72,65% ветвей. Отчёт `logs/coverage-after.json`. Поведенческие сценарии дополняются приёмкой EXE.
- В `.agents/skills/` установлены пять согласованных навыков с skills.sh. Файлы сверены по Git blob SHA, глобальные копии и инструменты не менялись.

| Навык | Источник | Git tree SHA |
|---|---|---|
| pyside6-engineer | vosslab/vosslab-skills | `052c3b11f13d0ba7d96fdaa6ef6d2e79d307d1e9` |
| winapp-ui-automation | microsoft/winappcli | `ab50776fa702308d6774960bea5f3d121dd10135` |
| python-testing-patterns, python-performance-optimization, llm-evaluation | wshobson/agents | `ec7a90c03fcb6a453bf79e14de611b23d04c1c53` |

- Итоговая проверка — 100 тестов прошли за 7,77 с, Ruff и mypy прошли. PyInstaller собрал EXE в `dist/test-suite-100/`. В изолированном профиле EXE записал диагностический отчёт и завершил запуск с `--headless` с кодом 0. SHA-256 EXE — `F53C3AC4C0E42679EAB700D09521A7AC4AFCDCAD54BF806C70AE0FEDF179C502`. Это локальная сборка рабочей копии. Интерактивная матрица Windows для неё не повторялась.
