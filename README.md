<div align="center">

# 🎖️ GupkaCommander 2.0

**Автономный локальный командный центр и ИИ-оператор ОС Windows 11**

[![Версия](https://img.shields.io/badge/Version-2.0.1-E9B44C.svg)](https://github.com/Gupkagrop/GupkaCommander/releases/tag/v2.0.1)
[![Platform](https://img.shields.io/badge/Platform-Windows%2011-0078D4.svg?logo=windows11&logoColor=white)](https://www.microsoft.com/windows)
[![Python Version](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![GUI Framework](https://img.shields.io/badge/GUI-PySide6%20Fluent%202-41CD52.svg?logo=qt&logoColor=white)](https://doc.qt.io/qtforpython-6/)
[![Tests](https://img.shields.io/badge/Tests-769%20Passed-brightgreen.svg)](#-тестирование-и-сенсоры-качества-harness)
[![Code Style](https://img.shields.io/badge/Code%20Style-Ruff-black.svg?logo=ruff&logoColor=white)](https://github.com/astral-sh/ruff)
[![Type Checking](https://img.shields.io/badge/Type%20Checking-mypy%20strict-blue.svg)](https://mypy-lang.org/)
[![Hardware Profile](https://img.shields.io/badge/GPU%20Target-RTX%205050%20%7C%208GB%20VRAM-76B900.svg?logo=nvidia&logoColor=white)](#-аппаратный-профиль-и-бюджет-памяти)
[![Privacy](https://img.shields.io/badge/Privacy-100%25%20Local-success.svg)](#-безопасность-и-аварийный-сброс-emergency-kill-switch)
[![Fast-Path](https://img.shields.io/badge/Latency-%3C%2020ms%20Fast--Path-orange.svg)](#-матрица-уровней-исполнения-4-tier-pyramid)
[![Distribution](https://img.shields.io/badge/Distribution-Standalone%20.exe%20%2B%20Portable%20ZIP-blueviolet.svg)](#-быстрый-старт-установка-и-удаление)

<p align="center">
  <b>Fluent 2 Docked Blade «Губка» • 8 зон докинга и мультимониторность • 3-уровневый роутер + ReAct (CDP/UIA/SoM) • Qwen3.5-4B + Qwen3-TTS GPU + GigaAM v3 ONNX</b>
</p>

</div>

---

> [!NOTE]
> **GupkaCommander 2.0** — это персональный ИИ-оператор компьютера на базе Windows 11, работающий полностью локально.
> Фирменная выдвижная панель **Fluent 2 Docked Blade («Губка»)** с живой 9-поровой матрицей `SpongePoreWidget` крепится к любой из 8 зон экрана на мультимониторных конфигурациях, принимает голосовые и текстовые команды по **`Alt+Space`**, мгновенно исполняет системные действия через **Fast-Path** или решает сложные многошаговые задачи через автономный **ReAct-цикл (Browser CDP / Microsoft UIA / Set-of-Mark Vision)**.

---

## ✨ Ключевые возможности GupkaCommander 2.0

* **🧽 Интерфейс Fluent 2 Docked Blade «Губка»:**
  * Нативный DWM **Acrylic / Mica** backdrop, автосинхронизация **Dark / Light** тем Windows 11 с акцентом **Sponge Ochre** (`#E9B44C`).
  * **8 зон стыковки** (`top`, `bottom`, `left`, `right`, `top_left`, `top_right`, `bottom_left`, `bottom_right`) с автоматическим перемагничиванием и инверсией панели ввода внизу.
  * **Мультимониторность и Per-Monitor DPI v2:** независимая работа на 1, 2, 3+ мониторах со смешанным масштабированием (`MonitorManager` + `DockManager`).
  * Живой анимированный индикатор **«Губка»** (`SpongePoreWidget` с 9 порами 0/15/60 FPS, реагирующий на RMS-громкость микрофона), контекстные чипы (`ContextChipBar`) и компактный `AgentMiniBar` с кнопкой **`Esc · Стоп`**.
* **🧠 3-уровневый роутер + автономный ReAct-движок:**
  * `CASUAL_CHAT` — потоковый диалог с многоходовой историей, фильтрацией `<think>`-тегов и инъекцией фактов о пользователе.
  * `FAST_PATH` — детерминированное исполнение за **< 20 мс** с нулевым расходом VRAM (реестр Windows, `.lnk`, `rapidfuzz`, браузер, громкость, заметки).
  * `AUTONOMOUS_AGENT` — цикл `Observe -> Think -> Act -> Verify` (`ReActEngine`, 21 системный инструмент) с эскалацией `CDP -> UIA -> SoM Vision`, `dhash`-верификацией изменений и защитой от зацикливания.
* **🎙️ Гибридный голосовой стек 2026 (CPU + GPU под контролем `VRAMBudgetGuard`):**
  * **VAD:** `Silero VAD v5` (ONNX CPU, < 3 мс, подавление акустического эха `echo_guard` и мгновенный `Barge-In`).
  * **STT:** `GigaAM v3 E2E CTC` (INT8 ONNX CPU без PyTorch, нормализация IT-брендов) + автоматический откат на `Faster-Whisper Base INT8`.
  * **TTS:** `Qwen3-TTS 1.7B Base` (`llama-server :8081` на GPU с эталонным голосом `assets/default_speaker_ru.wav`) + автоматический откат на `Piper TTS` (ONNX CPU) при нехватке VRAM (< 6.5 ГБ) или офлайне.
* **💾 Долговременная память SQLite Memory v2 (`config/memory.db`):**
  * SQLite WAL с `FTS5` полнотекстовым поиском заметок, профилем фактов о пользователе, историей диалогов и эпизодической памятью ReAct-шагов.
* **📦 Автономный мастер установки И безопасного удаления зависимостей:**
  * Графический мастер `DependencySetupDialog` (докачка HTTP 206, Zip Slip защита, выбор GPU `llama.cpp` CUDA/Vulkan/CPU) с выборочной кнопкой **`Удалить`** на каждой карточке и **`Удалить все зависимости`**.
  * Безопасное снятие файловых блокировок перед удалением (`_release_dependency_locks` + `VoicePipeline.release_models()`), защита `_safe_remove_path` (строго внутри `models/` и `bin/`), CLI **`--remove-dependencies --yes`** и очистка моделей в деинсталляторе Windows.

---

## 🏗️ Архитектура системы v2.0

```mermaid
flowchart TD
    subgraph Ввод["Источники команд и UI (Fluent 2 Docked Blade)"]
        A1["🎙️ Микрофон (16 кГц)"]
        A2["🧽 SpotlightBar (8 зон докинга, Multi-Monitor DPI v2)"]
        A3["⌨️ Alt+Space / Esc Kill-Switch"]
    end

    subgraph Голос["Голосовой контур (CPU + GPU TTS)"]
        B1["Silero VAD v5 (ONNX CPU, Echo Guard)"]
        B2["GigaAM v3 ONNX / Faster-Whisper (CPU)"]
        B3["Qwen3-TTS 1.7B (:8081 GPU + default_speaker_ru.wav) / Piper CPU"]
    end

    subgraph Ядро["3-уровневый роутер и Память v2"]
        C1{"IntentRouter (ExecutionTier)"}
        C2["💾 SQLite Memory v2 (WAL + FTS5 + Эпизоды)"]
        C3["🧠 Qwen3.5-4B Q4_K_M (:8080 GPU llama-server)"]
    end

    subgraph Исполнение["4-уровневая пирамида автоматизации и ReAct"]
        D0["⚡ Tier 0: Fast-Path (Registry, Shell, Win32) < 20 мс"]
        D1["🪟 Tier 1: Microsoft UI Automation ~50-100 мс"]
        D2["🌐 Tier 2: Browser CDP Bridge (RFC6455, без Playwright)"]
        D3["👁️ Tier 3: SoM Vision Grounding (Set-of-Mark + mss + dhash)"]
    end

    A1 --> B1 --> B2 --> C1
    A2 <--> C1
    A3 --> C1

    C1 -- "FAST_PATH" --> D0
    C1 -- "CASUAL_CHAT" --> C3
    C1 -- "AUTONOMOUS_AGENT (ReAct)" --> C3

    C2 <--> C1
    C2 <--> C3

    C3 --> D0 & D1 & D2 & D3
    D0 & D1 & D2 & D3 --> B3
```

---

## ⚡ Быстрый старт, установка и удаление

### Вариант 1: Запуск из исходников (`uv` и 1-Click скрипты)
```powershell
# Установка окружения
uv sync

# Запуск приложения
uv run python main.py

# Скрипты в корне проекта
.\start.bat        # Обычный запуск
.\setup.bat        # Мастер настройки и ярлыки
.\start.ps1 -Quiet # Фоновый запуск в системный трей
```

### Вариант 2: Автономный пакет (`.exe`, портативный `.zip` и инсталлятор)
GupkaCommander 2.0 собирается в автономный Windows-пакет без зависимости от установленного Python:
```powershell
# Сборка dist/GupkaCommander/GupkaCommander.exe + портативного ZIP
uv run python scripts/build_executable.py

# Сборка инсталлятора Inno Setup (dist/GupkaCommander-Setup-v2.0.0.exe)
uv run python scripts/build_installer.py
```
* **Автономный запуск:** `dist\GupkaCommander\GupkaCommander.exe` (при первом старте предложит скачать только выбранные модели в `%LOCALAPPDATA%\GupkaCommander\models` и `bin`).
* **Портативная версия:** `dist\GupkaCommander-v2.0.0-win64-portable.zip` — распакуйте и запускайте без установки.

### Управление и удаление локальных зависимостей
* **Через GUI:** в трее выберите **`Модели и зависимости...`** -> используйте кнопку **`Удалить`** у любого компонента или **`Удалить все зависимости (~X.X ГБ)`**. Приложение автоматически остановит `llama-server.exe` и снимет блокировки с ONNX-файлов.
* **Через CLI (без GUI):**
  ```powershell
  # Интерактивное подтверждение
  GupkaCommander.exe --remove-dependencies

  # Автоматическое удаление без запроса
  uv run python main.py --remove-dependencies --yes
  ```
* **При деинсталляции приложения:** секция `[UninstallDelete]` в `scripts/installer.iss` удаляет `%LOCALAPPDATA%\GupkaCommander\models` и `bin`, сохраняя пользовательскую базу `config\memory.db` и `config\settings.json`.

> [!TIP]
> * **Вызов панели:** нажмите **`Alt+Space`** в любом окне Windows.
> * **Экстренная остановка:** нажмите **`Esc`**, кнопку **`Esc · Стоп`** на мини-баре или резко встряхните мышью (`FailSafe`).

---

### Быстрый профиль на Windows

Сборка использует пользовательские модели в `%LOCALAPPDATA%\GupkaCommander`.
Чтобы исходники работали с тем же профилем, задайте `GUPKA_USE_APPDATA=1` перед запуском.
Нажмите **Alt+Space**, чтобы открыть строку, и **Esc**, чтобы остановить выполняемую задачу.
Команда «Освободить видеопамять» в трее выгружает модель между задачами.
Если основной движок не запускается или не проходит прогрев, помощник пробует
следующий установленный движок. После успешного прогрева он запоминает резервный
движок для следующего запуска, а причину переключения записывает в журнал.
Локальный сервер модели по умолчанию ограничивает кэш запросов 512 МиБ.
При необходимости этот предел задаётся переменной окружения `LLAMA_ARG_CACHE_RAM`.

Для озвучки по умолчанию используется Piper. Активность речи определяет локальная
Silero ONNX. Если её модель недоступна, помощник использует порог громкости сигнала.
В настройках голоса можно включить ввод по клавише. Ctrl+Shift+Space разрешает одну
фразу, затем распознавание ждёт следующего нажатия.

В настройках можно отдельно включить
**«Уточнять название приложения через JEV»**. Для этой опции нужен `OPENCODE_API_KEY`
в окружении процесса. При неоднозначном запросе OpenCode получает фразу и названия
кандидатов. Выбор приложения подтверждается вводом номера или названия.

### Подтверждение и продолжение задачи

При удалении заметки, закрытии окна или распознанном необратимом нажатии UI Automation
помощник показывает действие, цель и последствие. Подтверждение действует один раз.
Если цель изменилась, время истекло или пользователь нажал Esc, действие останавливается.
Поддержка подтверждения зависит от инструмента и данных, которые предоставляет интерфейс.
Через встроенный PowerShell выполняются простые команды чтения. Для остальных команд
можно открыть терминал и выполнить их вручную.

Фраза **«Продолжи задачу»** возобновляет последнюю незавершённую многошаговую задачу
с проверенной контрольной точки. Помощник заново читает состояние Windows. Если исход
последнего действия неизвестен, проверьте его и задайте команду для оставшихся действий.
Контрольные точки хранятся локально в `config/task_checkpoints.db` пользовательского профиля.

Кнопка **«Пауза»** в панели многошаговой задачи останавливает запуск следующих действий.
Текущий шаг успевает завершиться и пройти проверку. После **«Продолжить»** агент заново
читает окно и строит план. Во время паузы доступны **Esc** и кнопка остановки.

### Управление памятью

Пункт **«Память…»** в трее или настройках открывает сохранённые факты и заметки.
Выберите запись, чтобы изменить её текст или удалить после подтверждения.
**«Сбросить память»** очищает факты, заметки, историю диалогов, сводки и эпизоды задач.
Настройки, сохранённые сценарии и контрольные точки незавершённых задач хранятся отдельно.

### Сценарии

После подтверждённой многошаговой задачи откройте **«Сценарии…»** в трее или нажмите
**Ctrl+Shift+S** в командной строке. Затем нажмите
**«Сохранить задачу»**. Запишите сценарий под своим именем. Позже выберите его и нажмите
**«Запустить»**. Агент получает исходную цель и краткие подсказки по проверенным шагам,
заново наблюдает интерфейс и запрашивает подтверждения для значимых действий.

### Внешняя локальная модель Ollama

Запустите Ollama с установленной локальной моделью. В настройках GupkaCommander выберите
Ollama как источник текстовой модели, укажите её точное имя и перезапустите помощника.
Для модели с тегом `:latest` можно указать имя с тегом или без него.
Для многошаговых задач с Qwen3.5-4B в Ollama проверен контекст 8192 токена.
При 4096 токенах в контрольной задаче Блокнота планировщик не смог продолжить
после первого действия из-за переполнения контекста.
Адрес по умолчанию — `http://127.0.0.1:11434/v1`. Для многошаговых задач нужна модель
с поддержкой вызова инструментов. Разрешайте передачу снимков только для модели с поддержкой
изображений. Быстрые команды Windows продолжают работать, когда Ollama недоступна.
Список поддерживаемых полей приведён в документации совместимости Ollama.
[OpenAI compatibility](https://github.com/ollama/ollama/blob/main/docs/api/openai-compatibility.mdx)

### Облачная модель OpenRouter

В настройках выберите OpenRouter и укажите идентификатор модели из каталога. Задайте
`OPENROUTER_API_KEY` в окружении приложения или в `.env` каталога данных, затем перезапустите
помощника. Для многошаговых задач выбирайте модель с поддержкой инструментов.

Облачный режим передаёт OpenRouter текущую команду и текстовые наблюдения задачи.
Снимки отправляются при включённом разрешении в настройках модели. Сохранённая история
диалогов и персональная память в облачный запрос не добавляются.
[Документация API OpenRouter](https://openrouter.ai/docs/api/api-reference/chat/send-chat-completion-request)

### Комбинированный режим

Выберите режим в настройках модели и укажите локальный источник — встроенную модель
или Ollama. OpenRouter помогает с визуальным шагом, когда у локальной модели нет
зрения или она не предложила действия. Для этого укажите облачную модель с поддержкой
изображений и отдельно разрешите передачу снимков. Агент проверяет, что кадр
относится к текущему окну.
Выбор действует после перезапуска. В настройках можно отдельно разрешить передачу
сложных текстовых шагов. В этом случае агент передаёт цель и текущее наблюдение
интерфейса при наличии хотя бы 20 элементов UI Automation, после двух неудач
или начиная с шестого шага. Снимки требуют отдельного разрешения. При недоступности
облачного планировщика агент пробует локальную модель. Память и история диалогов
в облачный запрос не входят.

### Вопрос о файле

Нажмите скрепку в строке, выберите файл, введите вопрос и нажмите Enter. Крестик рядом
со скрепкой убирает вложение. Один запрос принимает один файл до 10 МиБ.
Текст в UTF-8 (TXT) и изображения PNG/JPEG доступны локально при поддержке формата.
В комбинированном режиме PDF, WAV, MP3 и изображения для модели без зрения можно
направить в OpenRouter. В облачном режиме все вложения проходят проверку по каталогу
выбранной модели. Если формат неизвестен или не поддерживается, файл остаётся на ПК.

Перед каждой отправкой файла в облако проверьте путь и модель в диалоге подтверждения.
Разрешение на снимки экрана для явно выбранного файла не требуется.
Вопрос с вложением обрабатывается как запрос к модели без запуска инструментов Windows.
Ответ может содержать сведения из файла и сохраняется в локальной истории.

При первом открытии строки после перезапуска помощник предлагает продолжить задачу
с сохранённой проверенной точки. Если результат последнего действия неизвестен,
сначала проверьте его и отдельно задайте оставшиеся действия.

### Проверки на Windows

В [стабильной версии 2.0.1](https://github.com/Gupkagrop/GupkaCommander/releases/tag/v2.0.1)
прошли 60 сценариев Windows и 979 автоматических тестов. В EXE проверены
ответ OpenRouter, продолжение задачи после перезапуска, сохранение заметки,
редактирование, удаление и сброс памяти, а также обновление временного профиля.
На готовых записях русский и английский с явным выбором языка дали по 10 из
10 правильных маршрутов, автоопределение — 17 из 20. Микрофон в этой приёмке
не использовался. В этой версии OpenRouter принимает текст и разрешённые снимки окна.
Вложения и выбор сложных текстовых шагов появились после выпуска 2.0.1.

Локальная сборка из `30f5a66` прошла 60 из 60 сценариев Windows, включая
три чтения статуса драйвера в NVIDIA App и шесть проверок отмены перед кликом
или вводом. Матрица использовала временный профиль и запускалась без микрофона.

В [v2.0.1-rc.5](https://github.com/Gupkagrop/GupkaCommander/releases/tag/v2.0.1-rc.5)
добавлены выбор модели и язык голосового ввода. Пройдены 944 автоматических теста и
57 из 60 сценариев Windows. Три проверки статуса NVIDIA App дали тот же сбой при
контрольном запуске RC 4. Приёмка с реальными моделями Ollama и OpenRouter продолжается.

Портативная сборка [v2.0.1-rc.3](https://github.com/Gupkagrop/GupkaCommander/releases/tag/v2.0.1-rc.3)
прошла 60 из 60 сценариев Windows. Alt+Space открыл панель за 24,31 мс p95 на 30 измерениях.
Проверены возобновление задачи после перезапуска EXE и миграция профиля с RC 2.
На RTX 5050 Laptop с CUDA первый видимый текст появился за 689 мс p95 на 30 прогретых
запросах и за 4,33–4,94 с на пяти холодных. Микрофон был выключен.
Приёмка 20 команд через реальный микрофон остаётся открытой.

Локальная сборка `86ddf81` повторила 60 из 60 сценариев Windows. С той же моделью
Qwen3.5-4B и CUDA она показала 785,5 мс p95 на 30 прогретых запросах и
4,38–4,94 с на пяти холодных. Чат проверен с временной историей и явно заданными
каталогами модели и движка.

Сборка [v2.0.1-rc.4](https://github.com/Gupkagrop/GupkaCommander/releases/tag/v2.0.1-rc.4)
прошла 60 из 60 сценариев Windows. Из строки ввода EXE агент выполнил команду в Блокноте
за 6,58 с. Он выделил текст, заменил его кириллицей и прочитал точное значение поля
через UI Automation. Независимая проверка подтвердила значение и сохранённый итог задачи.

В портативной сборке доступны следующие команды PowerShell.

```powershell
.\GupkaCommander.exe --benchmark-ui logs/ui.json
.\GupkaCommander.exe --benchmark-chat logs/chat.json
.\GupkaCommander.exe --benchmark-windows logs/windows.json
.\GupkaCommander.exe --benchmark-voice logs/voice.json
```

Для проверки из исходников замените `.\GupkaCommander.exe` на `uv run python main.py`.
Чтобы при проверке из исходников использовать установленный профиль и его модели,
перед запуском задайте в PowerShell `$env:GUPKA_USE_APPDATA = '1'`.
Проверка чата измеряет отрисовку первого текста по идентификатору команды.
Для голосового прогона произнесите по очереди 20 фраз из подсказок в окне. Отчёт сохраняет
распознанный текст, маршрут и результат. В голосовом прогоне запуск приложений и регулировка
громкости используют тестовые исполнители.
В текущих исходниках язык речи задаётся в настройках. По умолчанию выбран русский
с GigaAM. Английский и автоопределение используют установленные веса Faster-Whisper.
Для отдельного английского прогона запустите `uv run python main.py --benchmark-voice logs/voice-en.json --benchmark-voice-english`

В настройках микрофона можно включить активацию по фразе «Губка, слушай» или
«Commander, listen». Произнесите фразу вместе с командой или отдельно, затем
дайте одну команду в течение восьми секунд. Распознавание фразы выполняется
локально. Голосовая горячая клавиша останавливает озвучку и принимает новую
команду без ключевой фразы. При включённой защите от эха дайте звуку затихнуть.
Для проверки добавьте `--benchmark-voice-wake` к голосовому прогону.
Флаг `--benchmark-voice-auto` включает автоопределение языка в проверке. Для
английских фраз добавьте также `--benchmark-voice-english`.
В проверке на синтетических записях правильные маршруты получены в 10 из 10 фраз
для каждого явно выбранного языка и в 17 из 20 фраз при автоопределении.
Для коротких команд лучше выбирать язык явно. Приёмка живой речи проводится отдельно.
Текущий сценарий сохраняет тестовую историю отдельно и использует модели установленного профиля.
При ошибке открытия входа он завершает прогон и сохраняет код `microphone_unavailable`.
Если в профиле включён Push-to-Talk, подтверждение подсказки разрешает принять одну фразу.
Глобальное сочетание Ctrl+Shift+Space в этом прогоне проверяется отдельно.

## 📊 Матрица уровней исполнения (4-Tier Pyramid)

| Уровень | Технологический стек | Сценарии использования | Задержка | Расход VRAM |
| :--- | :--- | :--- | :--- | :--- |
| **Tier 0: Fast-Path** | Windows Registry, `.lnk`, `rapidfuzz`, Win32 API | Запуск программ, сайты, поиск, громкость, окна, заметки | **< 20 мс** | **0 МБ** |
| **Tier 1: Semantic UIA** | `uiautomation` (Microsoft UI Automation COM) | Клик по кнопкам и ввод текста по элементам окон Windows | **~50–100 мс** | **0 МБ** |
| **Tier 2: Browser CDP** | `BrowserCDPBridge` (HTTP + чистый RFC6455 WebSocket) | Инспекция DOM (`[index]<tag>`), клики, ввод, навигация в Chrome/Edge | **~50–100 мс** | **0 МБ** |
| **Tier 3: SoM Vision** | `mss` + `MonitorManager` + `SoMAnnotator` + `Qwen3.5-4B` | Неразмеченный GUI, игры, сложные элементы (с `dhash`-верификацией) | **~1–2 сек** | **~3.4 ГБ** |

---

## 💻 Аппаратный профиль и бюджет памяти

Оптимизировано для ноутбуков и десктопов уровня **NVIDIA RTX 5050 Laptop (8 ГБ VRAM)** / **Intel i5-14450HX** / **16 ГБ RAM**:

| Компонент | Вычислитель | Потребление памяти |
| :--- | :--- | :--- |
| **Silero VAD v5 + GigaAM v3 INT8 (ONNX)** | CPU | **0 МБ VRAM** / ~260 МБ RAM |
| **Qwen3.5-4B (Q4_K_M + mmproj F16, `:8080`)** | GPU (`llama-server`) | **~3.4–4.0 ГБ VRAM** |
| **Qwen3-TTS 1.7B (Q4_K_M + mmproj Q8_0, `:8081`)** | GPU (`VRAMBudgetGuard >= 6.5 ГБ`) | **~1.5 ГБ VRAM** (автооткат на Piper CPU при < 6.5 ГБ) |
| **PySide6 Fluent 2 Blade + SQLite WAL** | CPU / DWM | **0 МБ VRAM** / ~100 МБ RAM |

---

## 🛡️ Безопасность и аварийный сброс (Emergency Kill-Switch)

> [!IMPORTANT]
> * **Аппаратный перехватчик `Esc` и кнопка «Стоп»:** мгновенно прерывают `ReActEngine`, эмуляцию ввода и потоковый вывод.
> * **Mouse Shake Detector:** резкое движение мыши пользователем прерывает автономные действия (с защитой `suppress_mouse_shake()` при синтетических кликах).
> * **Hardening `ShellExecutor`:** блокировка `-EncodedCommand`, Base64-обфускации, backtick-инъекций и деструктивных операций ФС.
> * **Изолированное удаление моделей (`_safe_remove_path`):** каноническая проверка `is_relative_to` запрещает выход за пределы `models/` и `bin/` (включая симлинки и `..`).

---

## 📁 Организация репозитория

```text
GupkaCommander/
├── main.py                         # Главный контроллер, VoiceBridge, ReAct wiring, CLI
├── GupkaCommander.spec             # PyInstaller спецификация автономной сборки
├── pyproject.toml                  # Зависимости uv, настройки ruff, mypy strict, pytest
├── AGENTS.md / TASK.md             # Контракт разработки и живой трекер состояния
├── assets/
│   ├── gupka_commander.ico / .png  # Фирменная иконка приложения
│   └── default_speaker_ru.wav      # Стабильный эталонный голос для Qwen3-TTS
├── config/
│   ├── settings.json               # Параметры UI (докинг/тема), аудио, STT/TTS и LLM
│   ├── commands.json               # Базовые алиасы приложений и веб-сайтов
│   └── memory.db                   # SQLite WAL: факты, заметки FTS5, диалоги, эпизоды
├── core/
│   ├── paths.py                    # Виртуализация путей (_MEIPASS vs %LOCALAPPDATA%)
│   ├── bootstrap.py                # Инспекция, докачка и безопасное удаление моделей/bin
│   ├── app_finder.py               # Сканер приложений и .lnk (rapidfuzz)
│   ├── os_controller.py            # ShellExecutor, управление окнами, звуком и URL
│   ├── failsafe.py                 # Аварийный монитор (Esc / Mouse Shake)
│   ├── agent/                      # ReActEngine, ToolRegistry (21 инструмент), StepVerifier
│   ├── brain/                      # LocalLLMClient (SSE + ThinkTagFilter), LlamaServerManager
│   ├── browser/                    # BrowserCDPBridge (чистый CDP без Playwright)
│   ├── memory/                     # MemoryManager v2 и SQLite WAL/FTS5 схема
│   ├── routing/                    # 3-уровневый IntentRouter (CASUAL_CHAT/FAST_PATH/AGENT)
│   ├── uia/                        # Microsoft UI Automation (Tier 1 UIA)
│   ├── vision/                     # MonitorManager (DPI v2), ScreenCapture, SoMAnnotator, VisionAgent
│   └── voice/                      # AudioCapture, Silero VAD, GigaAM v3, Whisper, Qwen3-TTS, Piper
├── gui/
│   ├── theme_manager.py            # Fluent 2 токены (Dark/Light + Sponge Ochre), DWM Acrylic/Mica
│   ├── dock_manager.py             # 8 зон докинга и мультимониторное позиционирование
│   ├── sponge_pore_widget.py       # Живой 9-поровый индикатор «Губка» (0/15/60 FPS)
│   ├── agent_widgets.py            # ContextChipBar, StepCard, AgentMiniBar
│   ├── spotlight_bar.py            # Главная панель Docked Blade
│   ├── chat_drawer.py              # Выдвижная история чата и живых шагов ReAct
│   ├── setup_dialog.py             # Мастер загрузки и удаления зависимостей
│   ├── settings_dialog.py          # Окно системных настроек и темы
│   ├── hotkey_manager.py           # Win32 глобальный хоткей Alt+Space
│   └── tray_icon.py                # Системный трей Windows
├── scripts/
│   ├── build_executable.py         # Сборка .exe и GupkaCommander-v2.0.0-win64-portable.zip
│   ├── build_installer.py          # Сборка Inno Setup инсталлятора
│   ├── installer.iss               # Конфигурация установщика и [UninstallDelete]
│   └── download_models.py / run_llama_server.* / create_shortcut.py / generate_icon.py
└── tests/                          # Полный набор детерминированных тестов (pytest)
```

---

## 🗺️ Дорожная карта v2.0

- [x] **Фаза 1 (Мультимониторность и SoM):** `MonitorManager`, Per-Monitor DPI v2, `SoMAnnotator`.
- [x] **Фаза 2 (Память v2 и контекст):** `FTS5` заметки, эпизодическая память ReAct, многоходовый чат и `ThinkTagFilter`.
- [x] **Фаза 3 (3-уровневый роутер и ReAct):** `ExecutionTier`, `BrowserCDPBridge`, `ToolRegistry` (21 инструмент), `StepVerifier`, `ReActEngine`.
- [x] **Фаза 4 (GPU-стек 2026):** `Qwen3.5-4B`, `Qwen3-TTS 1.7B` (`:8081` + `default_speaker_ru.wav`), `GigaAM v3 ONNX`, `VRAMBudgetGuard`.
- [x] **Фаза 5 (Fluent 2 Docked Blade «Губка»):** `ThemeManager`, `DockManager` (8 зон), `SpongePoreWidget`, `ContextChipBar`, `StepCard`, `AgentMiniBar`.
- [x] **Фаза 6 (Управление зависимостями и релиз v2.0):** безопасное удаление моделей в GUI и CLI (`--remove-dependencies --yes`), `[UninstallDelete]` в инсталляторе, сборка `.exe` и портативного `.zip`.

---

<a id="desktop-checks"></a>

## Проверка качества

Для проверки Windows используйте интерактивный рабочий стол. Сначала соберите приложение,
затем выполните команду ниже. Не скрывайте тестовое окно и дождитесь завершения процесса.
Если одновременно запустить другую проверку интерфейса, окна могут перехватить фокус.
Матрица открывает тестовые окна и проверяет статус драйвера в NVIDIA App без установки.

```powershell
uv run python -m PyInstaller GupkaCommander.spec --clean --noconfirm
$exe = (Resolve-Path .\dist\GupkaCommander\GupkaCommander.exe).Path
$report = Join-Path $PWD ("logs/windows-" + [guid]::NewGuid() + ".json")
& $exe --benchmark-windows $report | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Приёмка не пройдена. Отчёт $report" }
Get-Content $report -Raw -Encoding utf8 | ConvertFrom-Json | Select-Object passed,total
```

Покрытие кода измеряйте одинаково до и после изменения тестов. Процент показывает,
какой код выполнился. Для проверки качества утверждений отдельно воспроизведите дефект
и убедитесь, что тест обнаруживает именно его.

```powershell
New-Item -ItemType Directory -Force logs | Out-Null
$env:COVERAGE_FILE = "$PWD/logs/.coverage"
uv run --with coverage python -m coverage run --branch --source=core,gui,main -m pytest -q
uv run --with coverage python -m coverage report
```

```powershell
# Запуск полного набора тестов
uv run pytest -q

# Статический анализ кода (Ruff linter)
uv run ruff check .

# Проверка форматирования (Ruff formatter)
uv run ruff format --check .

# Строгая проверка типов приложения
uv run mypy core gui scripts main.py
```

---

## 📜 Лицензия

Проект распространяется под открытой лицензией **MIT**. Разработано [Gupkagrop](https://github.com/Gupkagrop).
