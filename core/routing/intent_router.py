"""Модуль маршрутизации намерений (Intent Router) для системы GupkaCommander.

Реализует концепцию Fast-Path First:
1. Детерминированное распознавание команд через регулярные выражения.
2. Нечеткое сопоставление (rapidfuzz) по алиасам приложений и веб-сервисов.
3. Fallback на AI_COGNITIVE для свободных запросов естественного языка.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz, process

logger = logging.getLogger(__name__)


class ExecutionTier(StrEnum):
    """Уровни выполнения запроса: диалог, детерминированный Fast-Path или ReAct-агент."""

    CASUAL_CHAT = "casual_chat"
    FAST_PATH = "fast_path"
    AUTONOMOUS_AGENT = "autonomous_agent"


class Intent(StrEnum):
    """Типы распознаваемых намерений пользователя."""

    OPEN_APP = "open_app"
    OPEN_URL = "open_url"
    SEARCH_WEB = "search_web"
    RUN_COMMAND = "run_command"
    WINDOW_CONTROL = "window_control"
    VOLUME_CONTROL = "volume_control"
    AI_COGNITIVE = "ai_cognitive"
    VISION_INTERACT = "vision_interact"
    UI_AUTOMATION = "ui_automation"
    MEMORY = "memory"


@dataclass(frozen=True)
class RouteResult:
    """Структурированный результат маршрутизации намерения."""

    intent: Intent
    query: str
    target: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0
    matched_rule: str = ""
    tier: ExecutionTier = ExecutionTier.FAST_PATH


class IntentRouter:
    """Маршрутизатор намерений пользователя на основе Fast-Path First."""

    def __init__(
        self,
        config_path: Path | str | None = None,
        fuzzy_threshold: float = 75.0,
    ) -> None:
        """Инициализация маршрутизатора намерения.

        Args:
            config_path: Путь к файлу алиасов commands.json.
            fuzzy_threshold: Порог нечеткого сравнения rapidfuzz (0-100).
        """
        if config_path is not None:
            self.config_path = Path(config_path)
        else:
            from core.paths import get_config_path

            self.config_path = get_config_path("commands.json")
        self.fuzzy_threshold: float = fuzzy_threshold
        self.web_aliases: dict[str, str] = {}
        self.search_engines: dict[str, str] = {}
        self.app_aliases: dict[str, str] = {}
        self.load_config()

    def load_config(self) -> None:
        """Загрузка словарей алиасов и поисковых систем из конфигурационного файла."""
        if not self.config_path.exists():
            logger.warning("Конфиг команд не найден: %s. Применяются дефолты.", self.config_path)
            self._set_default_config()
            return

        try:
            with open(self.config_path, encoding="utf-8") as file:
                data: dict[str, Any] = json.load(file)
            self.web_aliases = {k.lower(): str(v) for k, v in data.get("web_aliases", {}).items()}
            self.search_engines = {
                k.lower(): str(v) for k, v in data.get("search_engines", {}).items()
            }
            self.app_aliases = {k.lower(): str(v) for k, v in data.get("app_aliases", {}).items()}
        except Exception as err:
            logger.error("Ошибка при чтении %s: %s. Применяются дефолты.", self.config_path, err)
            self._set_default_config()

    def _set_default_config(self) -> None:
        """Установка конфигурации по умолчанию при отсутствии файла."""
        self.web_aliases = {
            "ютуб": "https://www.youtube.com",
            "youtube": "https://www.youtube.com",
            "яндекс": "https://ya.ru",
            "yandex": "https://ya.ru",
            "гугл": "https://www.google.com",
            "google": "https://www.google.com",
            "гитхаб": "https://github.com",
            "github": "https://github.com",
            "вк": "https://vk.com",
            "телеграм": "https://web.telegram.org",
        }
        self.search_engines = {
            "google": "https://www.google.com/search?q={query}",
            "yandex": "https://ya.ru/search/?text={query}",
            "youtube": "https://www.youtube.com/results?search_query={query}",
        }
        self.app_aliases = {
            "телега": "telegram",
            "телефон": "telegram",
            "браузер": "chrome",
            "хром": "chrome",
            "терминал": "wt",
            "консоль": "wt",
            "блокнот": "notepad",
            "калькулятор": "calculator",
            "проводник": "explorer",
            "диспетчер задач": "taskmgr",
            "настройки": "ms-settings:",
        }

    _SEQUENTIAL_CONNECTOR_RE = re.compile(
        r"\b(?:потом|затем|после\s+чего|а\s+потом|а\s+затем|а\s+дальше)\b"
    )
    _LEADING_ACTION_RE = re.compile(
        r"^(?:открой|запусти|стартани|включи|перейди|зайди|найди|поищи|погугли|загугли|"
        r"нажми|кликни|щелкни|введи|напечатай|создай|удали|скачай|установи|"
        r"настрой|выбери|закрой|сверни|разверни|проверь|заполни|посмотри|"
        r"переключи|поставь|прочитай)\b"
    )
    _SUBSEQUENT_ACTION_RE = re.compile(
        r"(?:,|;|\s+и)\s+(?:открой|запусти|включи|создай|выбери|напиши|нажми|"
        r"кликни|щелкни|найди|поищи|введи|напечатай|закрой|сверни|разверни|"
        r"перейди|скачай|сохрани|удали|проверь|заполни|сделай|отправь|"
        r"переключи|поставь|скажи|покажи|прочитай)\b"
    )
    _AUTONOMOUS_PHRASE_RE = re.compile(
        r"(?:на\s+свой\s+вкус|создай\s+(?:новый\s+)?проект|напиши\s+прототип|"
        r"выбери\s+модел[ьи]|заполни\s+форму|что-нибудь\s+прикольное|"
        r"какое[-\s]нибудь\s+(?:прикольное\s+)?видео)"
    )
    _CASUAL_PREFIX_RE = re.compile(
        r"^(?:что\s+такое|кто\s+такой|кто\s+такая|кто\s+президент|почему|зачем|"
        r"объясни|расскажи(?:\s+про|\s+о|\s+мне)?|как\s+дела|поболтай|"
        r"давай\s+поболтаем|какая\s+(?:сегодня|завтра)\s+погода|привет|"
        r"здравствуй|добрый\s+(?:день|вечер|утро)|спасибо|благодарю)\b"
    )
    _OS_ACTION_VERB_RE = re.compile(
        r"\b(?:открой|запусти|включи|поставь|нажми|кликни|щелкни|введи|"
        r"перейди|зайди|загугли|переключи|прочитай|скачай|установи|создай|"
        r"удали|перемести|скопируй|закрой|сверни|разверни|настрой|выбери|"
        r"заполни|проверь|посмотри|сделай)\b"
    )
    _OS_CONTEXT_RE = re.compile(
        r"\b(?:ютуб\w*|youtube|видео|ролик\w*|фильм\w*|музык\w*|трек\w*|сайт\w*|"
        r"браузер\w*|хром\w*|chrome|edge|экран\w*|окн\w*|папк\w*|файл\w*|"
        r"проект\w*|прототип\w*|модел\w*|терминал\w*|консол\w*|антигравити|"
        r"antigravity|vscode|приложен\w*|программ\w*|рабочем\s+столе|настройк\w*|"
        r"вкладк\w*|кнопк\w*|форм\w*|репозитори\w*)\b"
    )
    _RETRY_PHRASE_RE = re.compile(
        r"^(?:(?:так|ну|ок|окей|ладно|хорошо)[,\s]+)?"
        r"(?:"
        r"давай\s+ещ[её]\s+раз(?:\s+попробуем|\s+попробуй)?|"
        r"попробуй\s+ещ[её]\s+раз|"
        r"попробуй\s+снова|"
        r"попробуй\s+заново|"
        r"сделай\s+ещ[её]\s+раз|"
        r"сделай\s+снова|"
        r"сделай\s+заново|"
        r"ещ[её]\s+раз(?:\s+попробуем|\s+попробуй)?|"
        r"повтори(?:\s+пожалуйста|\s+ещ[её]\s+раз)?"
        r")"
        r"(?:[,\s]+пожалуйста)?[.!?…]*$"
    )

    def is_retry_query(self, query: str) -> bool:
        """Проверяет, является ли запрос русской командой повтора предыдущей задачи."""
        lower_query = query.strip().lower()
        if not lower_query:
            return False
        return bool(self._RETRY_PHRASE_RE.match(lower_query))

    def _is_compound_autonomous_task(self, lower_query: str) -> bool:
        """Проверяет, является ли запрос составным многошаговым заданием."""
        if re.match(r"^(?:please\s+)?(?:open|launch|start)\b", lower_query) and re.search(
            r"\b(?:then|and then|and (?:open|launch|start|click|type|write|close|search))\b",
            lower_query,
        ):
            return True
        if lower_query.startswith("запомни"):
            return False
        if lower_query.startswith(("в окне", "внутри")):
            return self._is_named_window_sequence(lower_query)
        if self._CASUAL_PREFIX_RE.search(lower_query) and not self._SUBSEQUENT_ACTION_RE.search(
            lower_query
        ):
            return False
        if self._SEQUENTIAL_CONNECTOR_RE.search(lower_query):
            return True
        if self._AUTONOMOUS_PHRASE_RE.search(lower_query):
            return True
        if self._LEADING_ACTION_RE.search(lower_query) and self._SUBSEQUENT_ACTION_RE.search(
            lower_query
        ):
            return True
        return False

    def _is_named_window_sequence(self, query: str) -> bool:
        """Распознаёт несколько действий в явно названном окне, сохраняя литералы ввода."""
        body, window_title = self.extract_window_context(query)
        sequential = body.startswith("последовательно ")
        if sequential:
            body = body.removeprefix("последовательно ").lstrip()
        if not window_title or not self._LEADING_ACTION_RE.match(body):
            return False
        if self._parse_uia_type_command(body) is not None:
            return False
        if sequential:
            return True
        actions = re.sub(r'«[^»]*»|"[^"]*"', "", body)
        if self._SUBSEQUENT_ACTION_RE.search(actions):
            return True
        return any(
            self._LEADING_ACTION_RE.match(part.lstrip(" ,.;:!?"))
            for part in self._SEQUENTIAL_CONNECTOR_RE.split(actions)[1:]
        )

    def _classify_cognitive_tier(self, lower_query: str) -> ExecutionTier:
        """Разделяет AI_COGNITIVE на разговорный CASUAL_CHAT и AUTONOMOUS_AGENT."""
        if not lower_query:
            return ExecutionTier.CASUAL_CHAT
        if self._is_compound_autonomous_task(lower_query):
            return ExecutionTier.AUTONOMOUS_AGENT
        if self._CASUAL_PREFIX_RE.search(lower_query):
            return ExecutionTier.CASUAL_CHAT
        if self._OS_ACTION_VERB_RE.search(lower_query) and self._OS_CONTEXT_RE.search(lower_query):
            return ExecutionTier.AUTONOMOUS_AGENT
        return ExecutionTier.CASUAL_CHAT

    def route(self, query: str) -> RouteResult:
        """Определение намерения и уровня исполнения по входящей строке запроса.

        Args:
            query: Текст запроса от пользователя или распознанный голос.

        Returns:
            RouteResult с определенным намерением, уровнем tier, параметрами и уверенностью.
        """
        clean_query = query.strip()
        if not clean_query:
            return RouteResult(
                intent=Intent.AI_COGNITIVE,
                query="",
                target="",
                params={},
                confidence=1.0,
                matched_rule="empty_query",
                tier=ExecutionTier.CASUAL_CHAT,
            )

        lower_query = clean_query.lower()

        if self._RETRY_PHRASE_RE.match(lower_query):
            return RouteResult(
                intent=Intent.AI_COGNITIVE,
                query=clean_query,
                target=clean_query,
                params={"prompt": clean_query, "is_retry": True},
                confidence=1.0,
                matched_rule="retry_previous_goal",
                tier=ExecutionTier.AUTONOMOUS_AGENT,
            )

        if self._is_compound_autonomous_task(lower_query):
            return RouteResult(
                intent=Intent.AI_COGNITIVE,
                query=clean_query,
                target=clean_query,
                params={"prompt": clean_query},
                confidence=1.0,
                matched_rule="compound_autonomous_task",
                tier=ExecutionTier.AUTONOMOUS_AGENT,
            )

        handlers = (
            self._match_volume_control,
            self._match_window_control,
            self._match_memory,
            self._match_run_command,
            self._match_search_web,
            self._match_ui_automation,
            self._match_vision_interact,
            self._match_open_url,
            self._match_open_app,
            self._match_fuzzy_app_or_web,
        )

        for handler in handlers:
            result = handler(clean_query, lower_query)
            if result is not None:
                return result

        tier = self._classify_cognitive_tier(lower_query)
        return RouteResult(
            intent=Intent.AI_COGNITIVE,
            query=clean_query,
            target=clean_query,
            params={"prompt": clean_query},
            confidence=1.0,
            matched_rule="fallback_ai_cognitive",
            tier=tier,
        )

    def _match_volume_control(self, raw_query: str, lower_query: str) -> RouteResult | None:
        """Распознавание команд изменения системной громкости."""
        lower_query = lower_query.rstrip(".!?… ")
        vol_up_patterns = (
            r"^(?:turn (?:the )?volume up|turn up (?:the )?volume|volume up|"
            r"increase (?:the )?volume)$",
            r"^(?:сделай\s+)?погромче$",
            r"^(?:сделай\s+)?громче$",
            r"^(?:прибавь|увеличь)\s+громкость$",
            r"^(?:громкость|звук)\s+(?:выше|больше)$",
            r"^(?:прибавь|увеличь)\s+звук$",
        )
        for pat in vol_up_patterns:
            if re.search(pat, lower_query):
                return RouteResult(
                    intent=Intent.VOLUME_CONTROL,
                    query=raw_query,
                    target="up",
                    params={"action": "up", "step": 2},
                    matched_rule="volume_up_pattern",
                )

        vol_down_patterns = (
            r"^(?:turn (?:the )?volume down|turn down (?:the )?volume|volume down|"
            r"decrease (?:the )?volume)$",
            r"^(?:сделай\s+)?потише$",
            r"^(?:сделай\s+)?тише$",
            r"^(?:убавь|уменьши)\s+громкость$",
            r"^(?:громкость|звук)\s+(?:ниже|меньше)$",
            r"^(?:убавь|уменьши)\s+звук$",
        )
        for pat in vol_down_patterns:
            if re.search(pat, lower_query):
                return RouteResult(
                    intent=Intent.VOLUME_CONTROL,
                    query=raw_query,
                    target="down",
                    params={"action": "down", "step": 2},
                    matched_rule="volume_down_pattern",
                )

        mute_pat = (
            r"^(?:выключи|заглуши)\s+звук$|^без\s+звука$|^мут$"
            r"|^mute(?: (?:the )?(?:sound|audio))?$"
        )
        mute_match = re.search(mute_pat, lower_query)
        if mute_match:
            return RouteResult(
                intent=Intent.VOLUME_CONTROL,
                query=raw_query,
                target="mute",
                params={"action": "mute"},
                matched_rule="volume_mute_pattern",
            )

        set_match = re.search(r"^(?:установи\s+)?громкость\s+(\d+)$", lower_query)
        if set_match:
            val = int(set_match.group(1))
            return RouteResult(
                intent=Intent.VOLUME_CONTROL,
                query=raw_query,
                target=str(val),
                params={"action": "set", "value": val},
                matched_rule="volume_set_pattern",
            )

        return None

    def _match_window_control(self, raw_query: str, lower_query: str) -> RouteResult | None:
        """Распознавание команд управления окнами Windows."""
        patterns: list[tuple[str, str]] = [
            (r"^(?:сверни|свернуть|минимизируй)\s+окно$", "minimize"),
            (r"^(?:разверни|развернуть|максимизируй)\s+окно$", "maximize"),
            (r"^(?:закрой|закрыть)\s+окно$", "close"),
            (r"^(?:восстанови|восстановить)\s+окно$", "restore"),
            (r"^(?:сверни|свернуть)\s+(?:все|всё)(?:\s+окна)?$", "minimize_all"),
        ]
        for pattern, action in patterns:
            if re.search(pattern, lower_query):
                return RouteResult(
                    intent=Intent.WINDOW_CONTROL,
                    query=raw_query,
                    target=action,
                    params={"action": action},
                    matched_rule=f"window_{action}_pattern",
                )
        return None

    def _parse_fact_key_value(self, text: str) -> tuple[str, str]:
        """Извлечение ключа и значения факта из текста команды.

        Args:
            text: Исходная строка запроса пользователя.

        Returns:
            Кортеж (ключ, значение).
        """
        clean = re.sub(
            r"^запомни(?:\s*,\s*что|:|\s+что)?\s*", "", text, flags=re.IGNORECASE
        ).strip()

        # 1. Поиск явных разделителей: «это», «—», «-», «:»
        sep_match = re.search(r"\s+(?:это|—|-|:)\s+", clean)
        if sep_match:
            left = clean[: sep_match.start()].strip()
            right = clean[sep_match.end() :].strip()
            clean_key = re.sub(r"^(?:мой|моя|моё|мои)\s+", "", left, flags=re.IGNORECASE).strip()
            return (clean_key or left), right

        # 2. Формат «мой/моя/моё/мои <ключ> <значение>»
        parts = clean.split(maxsplit=2)
        if len(parts) >= 3 and parts[0].lower() in ("мой", "моя", "моё", "мои"):
            return parts[1].strip(), parts[2].strip()

        # 3. Общий факт без явного разделителя
        return clean, clean

    def _match_memory(self, raw_query: str, lower_query: str) -> RouteResult | None:
        """Распознавание команд работы с долговременной памятью и заметками.

        Args:
            raw_query: Неизмененный текст запроса.
            lower_query: Текст запроса в нижнем регистре.

        Returns:
            RouteResult с намерением MEMORY или None.
        """
        # 1. Завершение/закрытие заметки: «выполни заметку <id>», «закрой заметку <id>»
        complete_match = re.match(
            r"^(?:выполни|выполнить|закрой|закрыть|отметь)\s+заметку(?:\s+номер|\s+№)?\s+(\d+)$",
            lower_query,
        )
        if complete_match:
            note_id = int(complete_match.group(1))
            return RouteResult(
                intent=Intent.MEMORY,
                query=raw_query,
                target=str(note_id),
                params={"action": "complete_note", "note_id": note_id},
                matched_rule="memory_complete_note",
            )

        # 2. Удаление заметки: «удали заметку <id>»
        delete_match = re.match(
            r"^(?:удали|удалить)\s+заметку(?:\s+номер|\s+№)?\s+(\d+)$",
            lower_query,
        )
        if delete_match:
            note_id = int(delete_match.group(1))
            return RouteResult(
                intent=Intent.MEMORY,
                query=raw_query,
                target=str(note_id),
                params={"action": "delete_note", "note_id": note_id},
                matched_rule="memory_delete_note",
            )

        # 3. Просмотр заметок: «покажи/открой/прочитай мои заметки», «список заметок»
        list_notes_pat = (
            r"^(?:покажи(?:\s+мои)?\s+заметки|прочитай(?:\s+мои)?\s+заметки|"
            r"открой(?:\s+мои)?\s+заметки|список\s+заметок|мои\s+заметки|все\s+заметки)$"
        )
        if re.search(list_notes_pat, lower_query):
            return RouteResult(
                intent=Intent.MEMORY,
                query=raw_query,
                target="list_notes",
                params={"action": "list_notes"},
                matched_rule="memory_list_notes",
            )

        # 4. Создание заметки: «запиши заметку <текст>», «добавь в заметки <текст>»,
        #    «создай заметку <текст>»
        add_note_match = re.match(
            r"^(?:запиши\s+заметку|добавь\s+в\s+заметки|создай\s+заметку|добавь\s+заметку|новая\s+заметка)"
            r"\s*[:,\s]\s*(.+)$",
            raw_query,
            re.IGNORECASE,
        )
        if add_note_match:
            content = add_note_match.group(1).strip()
            return RouteResult(
                intent=Intent.MEMORY,
                query=raw_query,
                target=content,
                params={"action": "add_note", "content": content},
                matched_rule="memory_add_note",
            )

        # 5. Запрос фактов: «что ты обо мне помнишь?», «мои предпочтения», «какие факты ты знаешь?»
        facts_query_pat = (
            r"^(?:что\s+ты\s+обо\s+мне\s+помнишь\??|мои\s+предпочтения|"
            r"какие\s+факты\s+ты\s+знаешь\??|что\s+ты\s+знаешь\s+обо\s+мне\??|"
            r"мои\s+факты|список\s+фактов)$"
        )
        if re.search(facts_query_pat, lower_query):
            return RouteResult(
                intent=Intent.MEMORY,
                query=raw_query,
                target="retrieve_facts",
                params={"action": "retrieve_facts"},
                matched_rule="memory_retrieve_facts",
            )

        # 6. Сохранение факта:
        # «запомни, что <факт>» / «запомни: <ключ> это <значение>» / «мой <ключ> это <значение>»
        is_remember = re.match(r"^запомни(?:\s*,\s*что|:|\s+что|\s)", lower_query)
        is_my_fact = re.match(r"^(?:мой|моя|моё|мои)\s+.+?\s+(?:это|—|-|:)\s+.+$", lower_query)
        if is_remember or is_my_fact:
            key, val = self._parse_fact_key_value(raw_query)
            return RouteResult(
                intent=Intent.MEMORY,
                query=raw_query,
                target=f"{key}: {val}",
                params={"action": "store_fact", "key": key, "value": val},
                matched_rule="memory_store_fact",
            )

        return None

    def _match_run_command(self, raw_query: str, lower_query: str) -> RouteResult | None:
        """Распознавание команд выполнения скриптов и терминала."""
        if re.search(r"^(?:открой\s+|запусти\s+)?(?:терминал|консоль)$", lower_query):
            return RouteResult(
                intent=Intent.RUN_COMMAND,
                query=raw_query,
                target="terminal",
                params={"shell": "powershell", "command": ""},
                matched_rule="terminal_open_pattern",
            )

        pwsh_match = re.match(
            r"^(?:запусти|выполни|выполнить)?\s*(powershell|pwsh|cmd|bash)\s+(.+)$",
            raw_query,
            re.IGNORECASE,
        )
        if pwsh_match:
            shell_name = pwsh_match.group(1).lower()
            cmd_text = pwsh_match.group(2).strip()
            return RouteResult(
                intent=Intent.RUN_COMMAND,
                query=raw_query,
                target=cmd_text,
                params={"shell": shell_name, "command": cmd_text},
                matched_rule="shell_explicit_command",
            )

        term_match = re.match(
            r"^(?:выполни\s+команду|в\s+терминале|в\s+консоли)\s+(.+)$",
            raw_query,
            re.IGNORECASE,
        )
        if term_match:
            cmd_text = term_match.group(1).strip()
            return RouteResult(
                intent=Intent.RUN_COMMAND,
                query=raw_query,
                target=cmd_text,
                params={"shell": "powershell", "command": cmd_text},
                matched_rule="terminal_command_pattern",
            )

        return None

    def _match_search_web(self, raw_query: str, lower_query: str) -> RouteResult | None:
        """Распознавание поисковых запросов в сети и конкретных сервисах."""
        search_in_match = re.match(
            r"^(?:найди|поищи|погугли|поиск)\s+в\s+([a-zA-Zа-яА-ЯёЁ0-9_-]+)\s+(.+)$",
            lower_query,
        )
        if search_in_match:
            engine_raw = search_in_match.group(1).strip()
            subquery = raw_query[search_in_match.start(2) : search_in_match.end(2)].strip()
            engine = self._normalize_search_engine(engine_raw)
            return RouteResult(
                intent=Intent.SEARCH_WEB,
                query=raw_query,
                target=subquery,
                params={"engine": engine, "query": subquery},
                matched_rule="search_in_engine_pattern",
            )

        direct_search = re.match(
            r"^(?:найди|поищи|погугли)\s+(?:в\s+интернете\s+|в\s+сети\s+)?(.+)$",
            raw_query,
            re.IGNORECASE,
        )
        if direct_search:
            subquery = direct_search.group(1).strip()
            return RouteResult(
                intent=Intent.SEARCH_WEB,
                query=raw_query,
                target=subquery,
                params={"engine": "google", "query": subquery},
                matched_rule="direct_search_pattern",
            )

        return None

    def _normalize_search_engine(self, engine_raw: str) -> str:
        """Нормализация идентификатора поисковой системы."""
        lowered = engine_raw.lower()
        if lowered in ("youtube", "ютуб"):
            return "youtube"
        if lowered in ("yandex", "яндекс"):
            return "yandex"
        if lowered in ("google", "гугл"):
            return "google"

        keys = list(self.search_engines.keys()) + ["youtube", "yandex", "google"]
        match = process.extractOne(lowered, keys, scorer=fuzz.ratio)
        if match and match[1] >= self.fuzzy_threshold:
            normalized = str(match[0])
            if normalized in ("ютуб", "youtube"):
                return "youtube"
            if normalized in ("яндекс", "yandex"):
                return "yandex"
            return "google"
        return "google"

    @staticmethod
    def extract_window_context(text: str) -> tuple[str, str]:
        """Извлечение контекста окна ('в окне ...' / 'внутри ...') из запроса.

        Args:
            text: Исходный текст запроса.

        Returns:
            Кортеж (очищенная_команда, заголовок_окна).
        """
        clean_text = text.strip()
        quoted = re.match(
            r'^(?:в\s+окне|внутри)\s+(?:«([^»]+)»|"([^"]+)")\s*[,;:–-]?\s*(\S.*)$',
            clean_text,
            re.IGNORECASE,
        )
        if quoted:
            title = quoted.group(1) or quoted.group(2)
            return quoted.group(3).strip(), title.strip()
        prefix_pattern = (
            r"^(?:в\s+окне|внутри)\s+([^,:;]+?)"
            r"(?:,\s*|:\s*|-\s*|\s+(?=(?:нажми|кликни|щелкни|введи|напечатай|поставь|сними|убери|отметь)))\s*(.+)$"
        )
        prefix_match = re.match(prefix_pattern, clean_text, re.IGNORECASE)
        if prefix_match:
            win = prefix_match.group(1).strip().strip("'\"«»")
            body = prefix_match.group(2).strip()
            return body, win

        suffix_pattern = r"\s+(?:в\s+окне|внутри)\s+([^,:;]+)$"
        suffix_match = re.search(suffix_pattern, clean_text, re.IGNORECASE)
        if suffix_match:
            win = suffix_match.group(1).strip().strip("'\"«»")
            body = clean_text[: suffix_match.start()].strip()
            return body, win

        return clean_text, ""

    def _parse_uia_type_command(self, body: str) -> tuple[str, str] | None:
        """Распознавание команд ввода текста в элемент интерфейса UI Automation.

        Args:
            body: Текст команды после отсечения контекста окна.

        Returns:
            Кортеж (element_name, text) или None.
        """
        # Шаблон: «введи в поле <имя> текст <текст>»
        pat1 = r"^(?:введи|напечатай)\s+в\s+поле\s+(.+?)\s+текст\s+(.+)$"
        m1 = re.match(pat1, body, re.IGNORECASE)
        if m1:
            return m1.group(1).strip().strip("'\"«»"), m1.group(2).strip().strip("'\"«»")

        # Шаблон: «напечатай в <имя> : <текст>» или «введи в <имя> : <текст>»
        pat2 = r"^(?:введи|напечатай)\s+в\s+(?:поле\s+)?(.+?)\s*:\s*(.+)$"
        m2 = re.match(pat2, body, re.IGNORECASE)
        if m2:
            return m2.group(1).strip().strip("'\"«»"), m2.group(2).strip().strip("'\"«»")

        # Шаблон: «введи в <имя> текст <текст>»
        pat3 = r"^(?:введи|напечатай)\s+в\s+(.+?)\s+текст\s+(.+)$"
        m3 = re.match(pat3, body, re.IGNORECASE)
        if m3:
            return m3.group(1).strip().strip("'\"«»"), m3.group(2).strip().strip("'\"«»")

        return None

    def _parse_uia_toggle_command(self, body: str) -> tuple[str, str] | None:
        """Распознавание команд переключения флажков (CheckBox/RadioButton).

        Args:
            body: Текст команды после отсечения контекста окна.

        Returns:
            Кортеж (element_name, state_str) или None.
        """
        on_pat = r"^(?:поставь|установи|отметь)\s+(?:галочку|чекбокс)\s+(.+)$"
        m_on = re.match(on_pat, body, re.IGNORECASE)
        if m_on:
            return m_on.group(1).strip().strip("'\"«»"), "true"

        off_pat = r"^(?:сними|убери|выключи)\s+(?:галочку|чекбокс)\s+(.+)$"
        m_off = re.match(off_pat, body, re.IGNORECASE)
        if m_off:
            return m_off.group(1).strip().strip("'\"«»"), "false"

        return None

    def _parse_uia_click_command(self, body: str, has_window: bool) -> str | None:
        """Распознавание команд нажатия кнопок и ссылок UI Automation.

        Args:
            body: Текст команды после отсечения контекста окна.
            has_window: Указано ли явно окно в запросе.

        Returns:
            Имя целевого элемента или None.
        """
        # «нажми кнопку <имя>» / «нажми на кнопку <имя>»
        btn_pat = r"^нажми(?:\s+на)?\s+кнопку\s+(.+)$"
        m_btn = re.match(btn_pat, body, re.IGNORECASE)
        if m_btn:
            return m_btn.group(1).strip().strip("'\"«»")

        # «кликни по <имя>» (если без окна и указано 'по кнопке', отдается в vision)
        click_by_pat = r"^кликни\s+по\s+(.+)$"
        m_click_by = re.match(click_by_pat, body, re.IGNORECASE)
        if m_click_by:
            target = m_click_by.group(1).strip().strip("'\"«»")
            if not target.lower().startswith("кнопк") or has_window:
                return target

        # «щелкни на <имя>» / «щелкни по <имя>»
        click_on_pat = r"^щелкни\s+(?:на|по)\s+(.+)$"
        m_click_on = re.match(click_on_pat, body, re.IGNORECASE)
        if m_click_on:
            target = m_click_on.group(1).strip().strip("'\"«»")
            if not target.lower().startswith("кнопк") or has_window:
                return target

        # Если окно указано явно, допускаются общие формулировки клика
        if has_window:
            general_pat = (
                r"^(?:кликни|нажми|щелкни)(?:\s+(?:на|по))?"
                r"(?:\s+(?:кнопку|ссылку|элемент))?\s+(.+)$"
            )
            m_gen = re.match(general_pat, body, re.IGNORECASE)
            if m_gen:
                return m_gen.group(1).strip().strip("'\"«»")

        return None

    def _match_ui_automation(self, raw_query: str, lower_query: str) -> RouteResult | None:
        """Распознавание команд Microsoft UI Automation для взаимодействия с элементами окон."""
        # Исключаем команды с явными координатами экрана
        if re.search(r"(?:координатам\s+)?\d+\s*[, ]\s*\d+", lower_query):
            return None

        body, window_title = self.extract_window_context(raw_query)
        has_window = bool(window_title)

        # 1. Проверка команд ввода текста
        type_res = self._parse_uia_type_command(body)
        if type_res is not None:
            elem_name, text_val = type_res
            return RouteResult(
                intent=Intent.UI_AUTOMATION,
                query=raw_query,
                target=elem_name,
                params={
                    "action": "type",
                    "element_name": elem_name,
                    "text": text_val,
                    "window_title": window_title,
                },
                matched_rule="ui_automation_type_pattern",
            )

        # 2. Проверка команд флажков / переключателей
        toggle_res = self._parse_uia_toggle_command(body)
        if toggle_res is not None:
            elem_name, state_val = toggle_res
            return RouteResult(
                intent=Intent.UI_AUTOMATION,
                query=raw_query,
                target=elem_name,
                params={
                    "action": "set_toggle",
                    "element_name": elem_name,
                    "text": state_val,
                    "window_title": window_title,
                },
                matched_rule="ui_automation_toggle_pattern",
            )

        # 3. Проверка команд клика / нажатия кнопок
        elem_click = self._parse_uia_click_command(body, has_window)
        if elem_click is not None:
            return RouteResult(
                intent=Intent.UI_AUTOMATION,
                query=raw_query,
                target=elem_click,
                params={
                    "action": "click",
                    "element_name": elem_click,
                    "text": "",
                    "window_title": window_title,
                },
                matched_rule="ui_automation_click_pattern",
            )

        return None

    def _match_vision_interact(self, raw_query: str, lower_query: str) -> RouteResult | None:
        """Распознавание команд компьютерного зрения и кликов по экрану."""
        inspect_match = re.search(
            r"^(?:что\s+на\s+экране|посмотри\s+на\s+экран|проанализируй\s+экран|снимок\s+экрана)$",
            lower_query,
        )
        if inspect_match:
            return RouteResult(
                intent=Intent.VISION_INTERACT,
                query=raw_query,
                target="screen",
                params={"action": "inspect_screen"},
                matched_rule="inspect_screen_pattern",
            )

        coord_match = re.match(
            r"^(?:кликни|нажми|клик)(?:\s+(?:на|по))?(?:\s+координатам)?\s+(\d+)\s*[, ]\s*(\d+)$",
            raw_query,
            re.IGNORECASE,
        )
        if coord_match:
            x_val = int(coord_match.group(1))
            y_val = int(coord_match.group(2))
            return RouteResult(
                intent=Intent.VISION_INTERACT,
                query=raw_query,
                target=f"{x_val}, {y_val}",
                params={"action": "click_screen", "x": x_val, "y": y_val},
                matched_rule="vision_click_coordinates_pattern",
            )

        click_match = re.match(
            r"^(?:кликни|нажми|клик)(?:\s+(?:на|по))?(?:\s+(?:кнопку|иконку|ссылку))?\s+(.+)$",
            raw_query,
            re.IGNORECASE,
        )
        if click_match:
            target_elem = click_match.group(1).strip()
            return RouteResult(
                intent=Intent.VISION_INTERACT,
                query=raw_query,
                target=target_elem,
                params={"action": "click_screen", "target": target_elem},
                matched_rule="vision_click_pattern",
            )

        type_match = re.match(
            r"^(?:введи|напечатай)(?:\s+текст)?\s+(.+)$|^напиши\s+текст\s+(.+)$",
            raw_query,
            re.IGNORECASE,
        )
        if type_match:
            text_to_type = (type_match.group(1) or type_match.group(2) or "").strip()
            return RouteResult(
                intent=Intent.VISION_INTERACT,
                query=raw_query,
                target=text_to_type,
                params={"action": "type_text", "text": text_to_type},
                matched_rule="vision_type_pattern",
            )

        return None

    def _match_open_url(self, raw_query: str, lower_query: str) -> RouteResult | None:
        """Распознавание команд перехода по веб-ссылкам и веб-алиасам."""
        url_match = re.match(
            r"^(?:открой|перейди\s+на)\s+(https?://\S+)$",
            raw_query,
            re.IGNORECASE,
        )
        if url_match:
            url = url_match.group(1).strip()
            return RouteResult(
                intent=Intent.OPEN_URL,
                query=raw_query,
                target=url,
                params={"url": url},
                matched_rule="explicit_url_pattern",
            )

        site_match = re.match(
            r"^(?:открой|перейди\s+на)\s+(?:сайт\s+)?([a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/\S*)?)$",
            raw_query,
            re.IGNORECASE,
        )
        if site_match:
            raw_domain = site_match.group(1).strip()
            full_url = f"https://{raw_domain}"
            return RouteResult(
                intent=Intent.OPEN_URL,
                query=raw_query,
                target=full_url,
                params={"url": full_url},
                matched_rule="domain_url_pattern",
            )

        return self._check_web_alias_command(raw_query, lower_query)

    def _check_web_alias_command(self, raw_query: str, lower_query: str) -> RouteResult | None:
        """Проверка явного запроса на открытие известного веб-алиаса."""
        match = re.match(
            r"^(?:открой|перейди\s+на)\s+(?:сайт\s+)?([a-zA-Zа-яА-ЯёЁ0-9_-]+)$",
            lower_query,
        )
        if not match:
            return None

        alias_key = match.group(1).strip()
        # Если alias_key явно в app_aliases, даем приоритет приложению
        if alias_key in self.app_aliases:
            return None

        resolved_web = self._resolve_web_alias(alias_key)
        if resolved_web is not None:
            url, matched_alias = resolved_web
            return RouteResult(
                intent=Intent.OPEN_URL,
                query=raw_query,
                target=url,
                params={"url": url, "alias": matched_alias},
                matched_rule="web_alias_matched",
            )

        return None

    def _resolve_web_alias(self, name: str) -> tuple[str, str] | None:
        """Поиск веб-алиаса с учетом нечеткого сопоставления."""
        lowered = name.lower()
        if lowered in self.web_aliases:
            return self.web_aliases[lowered], lowered

        if self.web_aliases:
            match = process.extractOne(lowered, list(self.web_aliases.keys()), scorer=fuzz.ratio)
            if match and match[1] >= self.fuzzy_threshold:
                matched_key = str(match[0])
                return self.web_aliases[matched_key], matched_key
        return None

    def _resolve_app_alias(self, candidate: str) -> str:
        """Поиск алиаса приложения с учетом прямого совпадения и rapidfuzz."""
        cand_lower = candidate.lower()
        if cand_lower in self.app_aliases:
            return self.app_aliases[cand_lower]

        if self.app_aliases:
            match = process.extractOne(cand_lower, list(self.app_aliases.keys()), scorer=fuzz.ratio)
            if match and match[1] >= self.fuzzy_threshold:
                return self.app_aliases[str(match[0])]
        return candidate

    def _match_open_app(self, raw_query: str, lower_query: str) -> RouteResult | None:
        """Распознавание команд открытия приложений с учетом алиасов."""
        english = re.fullmatch(
            r"(?:please\s+)?(?:open|launch|start)\s+(?:(?:the|an?)\s+)?"
            r"(?:application\s+|app\s+)?(notepad|calculator)[.!?… ]*",
            lower_query,
        )
        if english:
            target = english.group(1)
            return RouteResult(
                intent=Intent.OPEN_APP,
                query=raw_query,
                target=target,
                params={"app": target, "raw_target": target},
                matched_rule="open_app_english",
            )
        match = re.match(
            r"^(?:пожалуйста[,]?\s+)?(?:открой|запусти|стартани)"
            r"(?:\s+(?:приложение|программу))?\s+(.+)$",
            raw_query,
            re.IGNORECASE,
        )
        if not match:
            return None

        candidate = match.group(1).strip().rstrip(".!?… ")
        if not candidate:
            return None
        cand_lower = candidate.lower()

        # Исключаем попадание веб-алиасов в запуск приложений
        if cand_lower in self.web_aliases and cand_lower not in self.app_aliases:
            return None

        # Если фраза не является точным алиасом приложения и содержит медиа/веб/креативные маркеры
        # либо слишком длинная (> 3 слов), передаём её дальше в AI-агента
        if cand_lower not in self.app_aliases:
            media_web_markers = (
                "видео",
                "ролик",
                "фильм",
                "музык",
                "песн",
                "клип",
                "ютуб",
                "youtube",
                "браузер",
                "интернет",
                "гугл",
                "яндекс",
                "вкус",
                "что-нибудь",
                "что нибудь",
                "какое-нибудь",
                "какое нибудь",
                "какой-нибудь",
                "какой нибудь",
                "про ",
            )
            if any(marker in cand_lower for marker in media_web_markers):
                return None
            if len(cand_lower.split()) > 3:
                return None

        resolved_name = self._resolve_app_alias(candidate)
        return RouteResult(
            intent=Intent.OPEN_APP,
            query=raw_query,
            target=resolved_name,
            params={"app": resolved_name, "raw_target": candidate},
            matched_rule="open_app_pattern",
        )

    def _match_fuzzy_app_or_web(self, raw_query: str, lower_query: str) -> RouteResult | None:
        """Нечеткое сопоставление (rapidfuzz) по алиасам при наличии опечаток."""
        clean = re.sub(r"^(?:открой|запусти|перейди\s+на)\s+", "", lower_query).strip()
        if not clean or len(clean) < 3:
            return None

        if self.app_aliases:
            app_match = process.extractOne(clean, list(self.app_aliases.keys()), scorer=fuzz.ratio)
            if app_match and app_match[1] >= self.fuzzy_threshold:
                matched_alias = str(app_match[0])
                resolved = self.app_aliases[matched_alias]
                return RouteResult(
                    intent=Intent.OPEN_APP,
                    query=raw_query,
                    target=resolved,
                    params={"app": resolved, "fuzzy_alias": matched_alias},
                    confidence=float(app_match[1]) / 100.0,
                    matched_rule="fuzzy_app_alias",
                )

        if self.web_aliases:
            web_match = process.extractOne(clean, list(self.web_aliases.keys()), scorer=fuzz.ratio)
            if web_match and web_match[1] >= self.fuzzy_threshold:
                matched_alias = str(web_match[0])
                url = self.web_aliases[matched_alias]
                return RouteResult(
                    intent=Intent.OPEN_URL,
                    query=raw_query,
                    target=url,
                    params={"url": url, "fuzzy_alias": matched_alias},
                    confidence=float(web_match[1]) / 100.0,
                    matched_rule="fuzzy_web_alias",
                )

        return None
