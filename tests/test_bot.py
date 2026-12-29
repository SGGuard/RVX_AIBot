import asyncio
import base64
import json
import os
import unittest
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch

import httpx
from telegram import Update
from telegram.error import BadRequest, TimedOut
from telegram.ext import Application
from telegram.request import BaseRequest

from rvx_bot.__main__ import build_application, log_update_error, register_commands
from rvx_bot.config import ConfigurationError, Settings
from rvx_bot.glossary import CATEGORY_TITLES, TERMS
from rvx_bot.lesson_handlers import COURSE_COPY, MODULES
from rvx_bot.lesson_store import LessonStore
from rvx_bot.lessons import LESSONS
from rvx_bot.locales import BOOKMARK_COPY, CALCULATOR_COPY, COPY, LANGUAGE_NAMES, NEWS_COPY, ROADMAP_GROUPS, SECTION_LABELS
from rvx_bot.news import GEMINI_MODEL, GEMINI_URL, NEWS_INPUT_LIMIT, GeminiNewsExplainer

TEST_PHOTO = b"\xff\xd8\xffoffline-test"


def news_payload(happened, matters, unknown, *, crypto="not_established", stocks="not_established"):
    def impact(relation):
        return {"relation": relation, "mechanism": "Связь через ожидания по ставкам." if relation != "not_established" else ""}

    return {
        "kind": "news", "happened": happened, "matters": matters, "unknown": unknown,
        "crypto": impact(crypto), "stocks": impact(stocks),
    }


def structured_response(payload):
    return httpx.Response(200, json={"candidates": [{
        "finishReason": "STOP",
        "content": {"parts": [
            {"thought": True, "text": "Private reasoning placeholder"},
            {"text": json.dumps(payload)},
        ]},
    }]})


def gemini_response(happened, matters, unknown):
    return structured_response(news_payload(happened, matters, unknown))


class TelegramStub(BaseRequest):
    def __init__(self):
        self.replies = []
        self.photos = []
        self.photo_file_id = "test"
        self.endpoints = []
        self.command_languages = []
        self.command_requests = []
        self.removed_commands = []
        self.chat_type = "private"
        self.callback_answers = []
        self.closed = False

    async def initialize(self):
        pass

    async def shutdown(self):
        self.closed = True

    async def do_request(self, url, method, request_data=None, **timeouts):
        endpoint = url.rsplit("/", 1)[-1]
        self.endpoints.append(endpoint)
        if endpoint == "getMe":
            result = {"id": 1, "is_bot": True, "first_name": "RVX", "username": "rvx_testbot"}
        elif endpoint in {"sendMessage", "editMessageText", "sendPhoto", "editMessageCaption"}:
            self.replies.append(request_data.parameters)
            result = {
                "message_id": 10,
                "date": 0,
                "chat": {"id": 42, "type": "private"},
            }
            if endpoint == "sendPhoto" and request_data.multipart_data:
                self.photos.append(request_data.multipart_data["photo"][1])
            if endpoint in {"sendPhoto", "editMessageCaption"}:
                if "caption" in self.replies[-1]:
                    result["caption"] = self.replies[-1]["caption"]
                result["photo"] = [{"file_id": self.photo_file_id, "file_unique_id": "test", "width": 1, "height": 1}]
            else:
                result["text"] = self.replies[-1]["text"]
            if "reply_markup" in self.replies[-1]:
                result["reply_markup"] = self.replies[-1]["reply_markup"]
        elif endpoint == "answerCallbackQuery":
            self.callback_answers.append(request_data.parameters.get("text"))
            result = True
        elif endpoint == "setMyCommands":
            self.command_languages.append(request_data.parameters.get("language_code"))
            self.command_requests.append(request_data.parameters)
            result = True
        elif endpoint == "getChat":
            result = {"id": request_data.parameters["chat_id"], "type": self.chat_type,
                      "accent_color_id": 0, "max_reaction_count": 1}
        elif endpoint == "deleteMyCommands":
            self.removed_commands.append(request_data.parameters)
            result = True
        elif endpoint == "getFile":
            file_id = request_data.parameters["file_id"]
            result = {
                "file_id": file_id, "file_unique_id": file_id,
                "file_path": "photos/offline.jpg", "file_size": len(TEST_PHOTO),
            }
        elif endpoint == "offline.jpg":
            return 200, TEST_PHOTO
        else:
            raise AssertionError(f"Unexpected Telegram endpoint: {endpoint}")
        return 200, json.dumps({"ok": True, "result": result}).encode()


class ConfigurationTests(unittest.TestCase):
    def test_preload_requires_a_valid_explicit_private_chat_id(self):
        for raw, expected in (("", None), ("-42", None), ("wrong", None), ("4503599627370496", None), ("42", 42)):
            with self.subTest(raw=raw), patch.dict(os.environ, {
                "TELEGRAM_BOT_TOKEN": "offline-placeholder",
                "WELCOME_PRELOAD_CHAT_ID": raw,
            }, clear=True):
                self.assertEqual(Settings.from_env().welcome_preload_chat_id, expected)

    def test_stats_admin_requires_numeric_telegram_id_and_has_separate_test_ids(self):
        for raw, expected in (("", None), ("@owner", None), ("-42", None), ("１２３", None), ("42", 42)):
            with self.subTest(raw=raw), patch.dict(os.environ, {
                "TELEGRAM_BOT_TOKEN": "offline", "RVX_ADMIN_USER_ID": raw,
                "RVX_ANALYTICS_TEST_USER_IDS": "45, 46,@tester,-1",
            }, clear=True):
                settings = Settings.from_env()
                self.assertEqual(settings.admin_user_id, expected)
                self.assertEqual(settings.analytics_test_ids, frozenset({45, 46}))

    def test_missing_or_blank_token_fails(self):
        for env in ({}, {"TELEGRAM_BOT_TOKEN": "   "}):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                with self.assertRaisesRegex(ConfigurationError, "TELEGRAM_BOT_TOKEN"):
                    Settings.from_env()

    def test_settings_repr_omits_token(self):
        self.assertNotIn("offline-placeholder", repr(Settings("offline-placeholder")))
        self.assertNotIn("gemini-placeholder", repr(Settings("bot", gemini_api_key="gemini-placeholder")))

    def test_coingecko_demo_key_is_optional_and_omitted_from_repr(self):
        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "offline"}, clear=True):
            self.assertEqual(Settings.from_env().coingecko_api_key, "")
            with patch.dict(os.environ, {"COINGECKO_API_KEY": " demo-offline-placeholder "}):
                settings = Settings.from_env()
                self.assertEqual(settings.coingecko_api_key, "demo-offline-placeholder")
                self.assertNotIn("demo-offline-placeholder", repr(settings))

    def test_sec_contact_header_is_validated_and_omitted_from_repr(self):
        for raw, usable in (
            ("RVX_AIBot sec-contact@example.test", True), ("", False),
            ("sec-contact@example.test", False), ("RVX_AIBot no-address", False),
            ("RVX_AIBot\nInjected: sec-contact@example.test", False),
        ):
            with self.subTest(raw=raw), patch.dict(os.environ, {
                "TELEGRAM_BOT_TOKEN": "offline", "SEC_EDGAR_USER_AGENT": raw,
            }, clear=True):
                settings = Settings.from_env()
                self.assertEqual(settings.sec_user_agent, raw if usable else "")
                self.assertNotIn("sec-contact@example.test", repr(settings))

    def test_railway_requires_volume_and_selects_its_database(self):
        env = {"TELEGRAM_BOT_TOKEN": "offline-placeholder", "RAILWAY_PROJECT_ID": "test"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(ConfigurationError, "Railway volume"):
                Settings.from_env()
            with TemporaryDirectory() as folder, patch.dict(
                os.environ, {"RAILWAY_VOLUME_MOUNT_PATH": folder}
            ):
                self.assertEqual(Settings.from_env().language_db, Path(folder) / "rvx-bot/languages.db")


class BotTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "languages.db"

    def application(self, *, preload_chat_id=None, coingecko_api_key="", sec_user_agent="", admin_user_id=None):
        request = TelegramStub()
        polling_request = TelegramStub()
        builder = Application.builder().request(request).get_updates_request(polling_request)
        with patch.object(Application, "builder", return_value=builder):
            application = build_application(Settings(
                "1:offline-placeholder", self.db, welcome_preload_chat_id=preload_chat_id,
                coingecko_api_key=coingecko_api_key, sec_user_agent=sec_user_agent, admin_user_id=admin_user_id,
            ))
        return application, request, polling_request

    async def message(self, application, text, *, user_id=42, locale="ru", entities=None):
        await application.process_update(
            self.message_update(application, text, user_id=user_id, locale=locale, entities=entities),
        )

    def message_update(self, application, text, *, user_id=42, locale="ru", entities=None):
        return Update.de_json({
            "update_id": 1,
            "message": {
                "message_id": 10,
                "date": 0,
                "from": {"id": user_id, "is_bot": False, "first_name": "User", "language_code": locale},
                "chat": {"id": user_id, "type": "private"},
                "text": text,
                "entities": entities or [],
            },
        }, application.bot)

    async def command(self, application, command, *, user_id=42, locale="ru"):
        await self.message(application, command, user_id=user_id, locale=locale, entities=[
            {"type": "bot_command", "offset": 0, "length": len(command)},
        ])

    async def forward(
        self, application, *, text=None, caption=None, photo=False, album=None, message_id=20,
        size=len(TEST_PHOTO), kind="channel",
    ):
        origin = {"type": kind, "date": 1}
        if kind == "channel":
            origin.update({"chat": {"id": -10012345, "type": "channel"}, "message_id": message_id})
        else:
            origin["sender_user"] = {"id": 55, "is_bot": False, "first_name": "Sender"}
        message = {
            "message_id": message_id, "date": 1,
            "from": {"id": 42, "is_bot": False, "first_name": "User", "language_code": "en"},
            "chat": {"id": 42, "type": "private"},
        }
        if kind is not None:
            message["forward_origin"] = origin
        if text is not None:
            message["text"] = text
        if caption is not None:
            message["caption"] = caption
        if album is not None:
            message["media_group_id"] = album
        if photo:
            message["photo"] = [{
                "file_id": f"test-{message_id}", "file_unique_id": f"test-{message_id}",
                "width": 160, "height": 90, "file_size": size,
            }]
        await application.process_update(Update.de_json({
            "update_id": message_id,
            "message": message,
        }, application.bot))

    async def callback(
        self, application, data, *, user_id=42, chat_id=42, from_photo=False,
        displayed=None, message_id=10, author_id=1, locale="ru", first_name="User",
    ):
        message = {
            "message_id": message_id, "date": 0, "chat": {"id": chat_id, "type": "private"},
            "from": {"id": author_id, "is_bot": author_id == 1, "first_name": "Sender"},
        }
        if from_photo:
            message["caption"] = displayed["caption"] if displayed else "RVX"
            message["photo"] = [{"file_id": "test", "file_unique_id": "test", "width": 1, "height": 1}]
        else:
            message["text"] = displayed["text"] if displayed else "Previous message"
        if displayed and "reply_markup" in displayed:
            message["reply_markup"] = displayed["reply_markup"]
        await application.process_update(Update.de_json({
            "update_id": 2,
            "callback_query": {
                "id": "offline-click",
                "chat_instance": "offline-chat",
                "from": {"id": user_id, "is_bot": False, "first_name": first_name, "language_code": locale},
                "message": message,
                "data": data,
            },
        }, application.bot))

    async def test_private_stats_access_group_rejection_callback_and_close(self):
        from rvx_bot.analytics_copy import STATS_COPY

        disabled, unused, _ = self.application()
        async with disabled:
            await self.command(disabled, "/stats")
        self.assertEqual(unused.replies[-1]["text"], STATS_COPY["ru"].denied)
        self.assertNotIn("analytics_store", disabled.bot_data)
        self.assertFalse(self.db.with_name(".analytics-hmac").exists())

        app, request, _ = self.application(admin_user_id=42)
        async with app:
            await self.command(app, "/stats", user_id=41)
            self.assertEqual(request.replies[-1]["text"], STATS_COPY["ru"].denied)
            group = Update.de_json({"update_id": 90, "message": {
                "message_id": 10, "date": 0, "chat": {"id": -100, "type": "group"},
                "from": {"id": 42, "is_bot": False, "first_name": "Admin"}, "text": "/stats",
                "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
            }}, app.bot)
            count = len(request.replies)
            await app.process_update(group)
            self.assertEqual(len(request.replies), count)
            await self.command(app, "/stats")
            body = request.replies[-1]
            self.assertTrue(body["protect_content"])
            self.assertIn("Europe/Kyiv", body["text"])
            self.assertIn("Начало сбора", body["text"])
            count = len(request.replies)
            await self.callback(app, "stats:period:7", chat_id=41, user_id=41)
            await self.callback(app, "stats:period:7", chat_id=-100)
            await self.callback(app, "stats:period:7", message_id=99)
            self.assertEqual(len(request.replies), count)
            await self.tap_lesson(app, request, "stats:period:7")
            self.assertIn("7 дней", request.replies[-1]["text"])
            await self.tap_lesson(app, request, "stats:refresh:7")
            self.assertIn("7 дней", request.replies[-1]["text"])
            await self.tap_lesson(app, request, "stats:close")
            self.assertEqual(request.replies[-1]["text"], STATS_COPY["ru"].closed)
            count = len(request.replies)
            await self.callback(app, "stats:period:30")
            self.assertEqual(len(request.replies), count)

    async def test_analytics_counts_only_real_news_outcomes_and_redelivery(self):
        app, request, _ = self.application(admin_user_id=42)
        calls = []

        def respond(query):
            body = json.loads(query.content)
            marker = body["contents"][0]["parts"][0]["text"]
            calls.append(marker)
            if marker.startswith("TIMEOUT"):
                raise httpx.ReadTimeout("private provider details", request=query)
            if marker.startswith("ERROR"):
                return httpx.Response(401)
            return gemini_response("Событие", "Объяснение", "Детали")

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client, app:
            app.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            app.bot_data["analytics_writer"].start()
            await app.start()
            try:
                await self.command(app, "/start", user_id=42)
                await self.command(app, "/start", user_id=51)
                await self.command(app, "/start", user_id=51)
                await self.callback(app, "menu:calculator", user_id=51, chat_id=51)
                await self.callback(app, "menu:calculator", user_id=51, chat_id=51)
                await self.message(app, "GOOD private customer text", user_id=51)
                await self.message(app, "GOOD private customer text", user_id=51)
                await self.message(app, "TIMEOUT private customer text", user_id=52)
                await self.message(app, "ERROR private customer text", user_id=53)
            finally:
                await app.stop()
                await app.post_stop(app)
            report = app.bot_data["analytics_store"].report(1, frozenset({42}))
            self.assertEqual(report.real.active, 3)
            self.assertEqual(report.tests.active, 1)
            self.assertEqual(report.real.counts["start"], 1)
            self.assertEqual(report.real.counts["calculator"], 1)
            self.assertEqual(report.real.counts["analysis"], 3)
            self.assertEqual(report.real.counts["analysis_ok"], 1)
            self.assertEqual(report.real.counts["analysis_timeout"], 1)
            self.assertEqual(report.real.counts["analysis_error"], 1)
            await self.command(app, "/stats")
            self.assertIn("успешные 1, ошибки 1, таймауты 1", request.replies[-1]["text"])
            self.assertNotIn("private", request.replies[-1]["text"])
        self.assertEqual(len(calls), 4)

    async def test_analytics_initialization_failure_keeps_commands_working(self):
        import sqlite3

        with patch("rvx_bot.__main__.AnalyticsStore.open", side_effect=sqlite3.OperationalError("private")):
            with self.assertLogs("rvx_bot", level="WARNING") as log:
                app, request, _ = self.application(admin_user_id=42)
        self.assertNotIn("private", " ".join(log.output))
        async with app:
            await self.command(app, "/start")
            self.assertIn(COPY["ru"].welcome, request.replies[-1]["caption"])
            await self.command(app, "/help")
            self.assertIn("Содержимое сообщений не попадает в статистику.", request.replies[-1]["text"])
            await self.command(app, "/stats")
            self.assertIn("Не удалось получить статистику", request.replies[-1]["text"])

    async def test_stats_command_menu_only_for_the_verified_private_chat(self):
        from rvx_bot.analytics_copy import STATS_COPY

        app, request, _ = self.application(admin_user_id=42)
        scope_path = self.db.with_suffix(".stats-menu-owner")
        async with app:
            await register_commands(app, 42, scope_path)
        public = [item for item in request.command_requests if "scope" not in item]
        private = [item for item in request.command_requests if "scope" in item]
        self.assertEqual(len(public), 3)
        self.assertEqual(len(private), 3)
        for item in public:
            self.assertEqual([command["command"] for command in item["commands"]], ["start", "help", "settings"])
        for item in private:
            locale = item.get("language_code", "en")
            self.assertEqual(item["scope"], {"type": "chat", "chat_id": 42})
            self.assertEqual([command["command"] for command in item["commands"]], ["start", "help", "settings", "stats"])
            self.assertEqual(item["commands"][-1]["description"], STATS_COPY[locale].title)
        self.assertEqual(scope_path.read_text(), "42")

    async def test_disabled_admin_removes_persisted_scope_and_group_is_never_registered(self):
        scope_path = self.db.with_suffix(".stats-menu-owner")
        scope_path.write_text("42")
        app, request, _ = self.application()
        async with app:
            await register_commands(app, None, scope_path)
            self.assertEqual(len(request.removed_commands), 3)
            self.assertCountEqual([item.get("language_code") for item in request.removed_commands], ["ru", "uk", None])
            self.assertTrue(all(item["scope"] == {"type": "chat", "chat_id": 42} for item in request.removed_commands))
            self.assertFalse(scope_path.exists())
            self.assertNotIn("getChat", request.endpoints)

            request.chat_type = "supergroup"
            with self.assertLogs("rvx_bot", level="WARNING"):
                await register_commands(app, 43, scope_path)
        self.assertFalse(scope_path.exists())
        self.assertTrue(all("scope" not in item and len(item["commands"]) == 3 for item in request.command_requests))

    async def test_commands_and_application_shutdown(self):
        application, request, polling_request = self.application()
        async with application:
            await application.post_init(application)
            await application.start()
            try:
                await self.command(application, "/start")
                await self.command(application, "/help")
            finally:
                await application.stop()
        self.assertEqual(len(request.replies), 2)
        self.assertEqual(
            request.replies[0]["caption"],
            "<b>RVX | Криптоассистент</b>\n\n"
            "Разбирайся в криптовалютах, финансах и технологиях без лишнего шума.\n\n"
            "📰 Для начала отправь сюда новость, ссылку или скриншот, чтобы получить понятный разбор.\n"
            "🔖 Сохраняй интересные материалы в закладки.\n\n"
            "Выбери нужный раздел в меню ниже.",
        )
        self.assertEqual(request.replies[0]["parse_mode"], "HTML")
        self.assertTrue(request.photos[0].startswith(b"\x89PNG\r\n\x1a\n"))
        keyboard = request.replies[0]["reply_markup"]["inline_keyboard"]
        self.assertEqual([len(row) for row in keyboard], [2] * 6)
        self.assertEqual(keyboard[-1][1], {
            "text": COPY["ru"].settings_button, "callback_data": "language:open",
        })
        self.assertEqual(keyboard[0][0]["callback_data"], "menu:market")
        self.assertIn("/settings", request.replies[1]["text"])
        self.assertCountEqual(request.command_languages, ["ru", "uk", None])
        self.assertTrue(request.closed)
        self.assertTrue(polling_request.closed)
        self.assertFalse(application.running)

    async def test_slow_reply_does_not_delay_start_in_another_chat(self):
        application, request, _ = self.application()
        first_reply_started = asyncio.Event()
        release_first_reply = asyncio.Event()
        other_chat_answered = asyncio.Event()
        replies = []
        original_request = request.do_request

        async def slow_reply(url, method, request_data=None, **timeouts):
            chat_id = request_data.parameters.get("chat_id") if request_data else None
            endpoint = url.rsplit("/", 1)[-1]
            if chat_id == 42 and endpoint == "sendMessage":
                first_reply_started.set()
                await release_first_reply.wait()
            result = await original_request(url, method, request_data, **timeouts)
            if chat_id in {42, 43}:
                replies.append((chat_id, endpoint))
            if chat_id == 43 and endpoint == "sendPhoto":
                other_chat_answered.set()
            return result

        async with application:
            with patch.object(request, "do_request", side_effect=slow_reply):
                await application.start()
                try:
                    for chat_id, command in ((42, "/help"), (42, "/start"), (43, "/start")):
                        update = self.message_update(application, command, user_id=chat_id, entities=[
                            {"type": "bot_command", "offset": 0, "length": len(command)},
                        ])
                        await application.update_queue.put(update)
                    await asyncio.wait_for(first_reply_started.wait(), timeout=2)
                    await asyncio.wait_for(other_chat_answered.wait(), timeout=2)
                    self.assertEqual(replies, [(43, "sendPhoto")])
                finally:
                    release_first_reply.set()
                    await application.stop()

        self.assertEqual(replies, [(43, "sendPhoto"), (42, "sendMessage"), (42, "sendPhoto")])

    async def test_start_falls_back_after_completed_news_and_keeps_navigation(self):
        application, request, _ = self.application()
        analyzed = asyncio.Queue()
        calls = []
        original_request = request.do_request
        photo_failures = iter((True, True, False))

        def gemini(call):
            calls.append(json.loads(call.content)["contents"][0]["parts"][0]["text"])
            return gemini_response("Событие", "Контекст", "Детали")

        async def telegram(url, method, request_data=None, **timeouts):
            endpoint = url.rsplit("/", 1)[-1]
            if endpoint == "sendPhoto" and next(photo_failures):
                raise TimedOut()
            response = await original_request(url, method, request_data, **timeouts)
            if endpoint == "sendMessage" and "Событие" in request_data.parameters["text"]:
                analyzed.put_nowait(None)
            return response

        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            with patch.object(request, "do_request", side_effect=telegram), patch(
                "rvx_bot.handlers.WELCOME_UPLOAD_COOLDOWN", 0,
            ):
                await application.start()
                try:
                    for batch in (("Новость 1",), ("Новость 2", "Новость 3")):
                        for article in batch:
                            await self.message(application, article)
                        for _ in batch:
                            await asyncio.wait_for(analyzed.get(), timeout=2)
                        await self.command(application, "/start")
                        self.assertIn(COPY["ru"].welcome, request.replies[-1]["text"])
                        self.assertEqual(
                            request.replies[-1]["reply_markup"]["inline_keyboard"][-1][1]["callback_data"],
                            "language:open",
                        )
                    await self.command(application, "/help")
                    self.assertIn("/settings", request.replies[-1]["text"])
                    await self.command(application, "/start")
                    self.assertIn(COPY["ru"].welcome, request.replies[-1]["caption"])
                    await self.command(application, "/settings")
                    await self.callback(application, "menu:back")
                    self.assertIn(COPY["ru"].welcome, request.replies[-1]["text"])
                    await self.callback(application, "menu:bookmarks")
                    await self.callback(application, "menu:back")
                    self.assertIn(COPY["ru"].welcome, request.replies[-1]["text"])
                    await self.command(application, "/unknown")
                finally:
                    await application.stop()
        self.assertEqual(calls, ["Новость 1", "Новость 2", "Новость 3"])

    async def test_profile_languages_and_unsupported_locale(self):
        application, request, _ = self.application()
        self.assertEqual(COPY.keys(), LANGUAGE_NAMES.keys())
        async with application:
            for locale, expected, title in (
                ("ru-RU", "ru", "Криптоассистент"),
                ("uk-UA", "uk", "Криптоасистент"),
                ("en-US", "en", "Crypto Assistant"),
                ("de", "en", "Crypto Assistant"),
            ):
                with self.subTest(locale=locale):
                    await self.command(application, "/start", locale=locale)
                    caption = request.replies[-1]["caption"]
                    self.assertTrue(caption.startswith(f"<b>RVX | {title}</b>\n\n"))
                    self.assertIn(COPY[expected].welcome, caption)

    async def test_settings_button_and_back_edit_the_same_photo_in_the_new_language(self):
        application, request, _ = self.application()
        async with application:
            await self.command(application, "/start")
            await self.callback(application, "language:open", from_photo=True)
            self.assertEqual(len(request.photos), 1)
            self.assertEqual(request.endpoints[-2:], ["answerCallbackQuery", "editMessageCaption"])
            menu = request.replies[-1]
            self.assertEqual(menu["caption"], COPY["ru"].language_prompt)
            self.assertEqual(len(menu["reply_markup"]["inline_keyboard"]), 4)
            await self.callback(application, "language:uk", from_photo=True)
            self.assertEqual(request.replies[-1]["caption"], COPY["uk"].language_saved)
            self.assertEqual(request.replies[-1]["reply_markup"]["inline_keyboard"][-1][0]["text"], (
                COPY["uk"].back_button
            ))
            await self.callback(application, "menu:back", from_photo=True)
            self.assertIn(COPY["uk"].welcome, request.replies[-1]["caption"])
            self.assertEqual(len(request.photos), 1)

    async def test_start_falls_back_to_text_when_logo_is_unavailable(self):
        with patch("rvx_bot.__main__.WELCOME_IMAGE", self.db.with_name("missing.png")):
            application, request, _ = self.application()
            async with application:
                await self.command(application, "/start")
        self.assertNotIn("sendPhoto", request.endpoints)
        self.assertEqual(request.photos, [])
        self.assertIn(COPY["ru"].welcome, request.replies[-1]["text"])
        self.assertIn("reply_markup", request.replies[-1])

    async def test_preload_only_uploads_once_in_the_configured_private_chat(self):
        application, request, _ = self.application(preload_chat_id=42)
        original_request = request.do_request
        write_timeouts = []

        async def record_timeout(url, method, request_data=None, **timeouts):
            if url.endswith("/sendPhoto"):
                write_timeouts.append(timeouts["write_timeout"])
            return await original_request(url, method, request_data, **timeouts)

        async with application:
            await self.command(application, "/preload_welcome", user_id=51)
            group = self.message_update(application, "/preload_welcome", entities=[
                {"type": "bot_command", "offset": 0, "length": len("/preload_welcome")},
            ]).to_dict()
            group["message"]["chat"] = {"id": -42, "type": "group"}
            await application.process_update(Update.de_json(group, application.bot))
            self.assertEqual(request.replies, [])
            with patch.object(request, "do_request", side_effect=record_timeout), self.assertLogs("rvx_bot") as logs:
                await self.command(application, "/preload_welcome")
                await self.command(application, "/preload_welcome")
                await self.command(application, "/start")
                await self.command(application, "/start")
        self.assertEqual(write_timeouts, [30, 1.0, 1.0])
        self.assertEqual(len(request.photos), 1)
        self.assertTrue(all(reply["chat_id"] == 42 for reply in request.replies))
        self.assertEqual(request.replies[-2]["photo"], "test")
        self.assertEqual(request.replies[-1]["photo"], "test")
        output = "\n".join(logs.output)
        self.assertIn("outcome=stored", output)
        self.assertIn("outcome=already_cached", output)
        self.assertEqual(output.count("mode=cached outcome=success"), 2)

        restarted, request, _ = self.application()
        async with restarted:
            await self.command(restarted, "/preload_welcome")
            self.assertEqual(request.replies, [])
            await self.command(restarted, "/start")
        self.assertEqual(request.photos, [])
        self.assertEqual(request.replies[-1]["photo"], "test")

    async def test_preload_reports_disk_failure_and_retries_save_without_resending_photo(self):
        application, request, _ = self.application(preload_chat_id=42)
        async with application:
            with patch.object(application.bot_data["welcome_photo"], "_write", side_effect=OSError):
                await self.command(application, "/preload_welcome")
            self.assertIn("Не удалось сохранить", request.replies[-1]["text"])
            await self.command(application, "/preload_welcome")
            self.assertIn("уже сохранено", request.replies[-1]["text"])
        self.assertEqual(len(request.photos), 1)

    async def test_start_reuses_photo_id_after_restart_and_uploads_replaced_image(self):
        image = self.db.with_name("welcome.png")
        original = b"\x89PNG\r\n\x1a\noriginal"
        replacement = b"\x89PNG\r\n\x1a\nreplacement"
        image.write_bytes(original)
        with patch("rvx_bot.__main__.WELCOME_IMAGE", image):
            application, request, _ = self.application()
            async with application:
                await self.command(application, "/start")
                await self.command(application, "/start", user_id=51)
            self.assertEqual(request.photos, [original])
            self.assertEqual(request.replies[-1]["photo"], "test")

            restarted, request, _ = self.application()
            async with restarted:
                await self.command(restarted, "/start")
            self.assertEqual(request.photos, [])
            self.assertEqual(request.replies[-1]["photo"], "test")

            image.write_bytes(replacement)
            updated, request, _ = self.application()
            request.photo_file_id = "new-id"
            async with updated:
                await self.command(updated, "/start")
                await self.command(updated, "/start")
            self.assertEqual(request.photos, [replacement])
            self.assertEqual(request.replies[-1]["photo"], "new-id")

    async def test_start_invalid_photo_id_uses_text_and_is_forgotten_on_restart(self):
        application, request, _ = self.application()
        original_request = request.do_request

        async def send(url, method, request_data=None, **timeouts):
            if url.endswith("/sendPhoto") and request_data.parameters.get("photo") == "test":
                raise BadRequest("Wrong file identifier: secret-marker")
            return await original_request(url, method, request_data, **timeouts)

        async with application:
            await self.command(application, "/start")
            with patch.object(request, "do_request", side_effect=send), self.assertLogs("rvx_bot") as logs:
                await self.command(application, "/start")
            self.assertIn(COPY["ru"].welcome, request.replies[-1]["text"])
        self.assertNotIn("secret-marker", "\n".join(logs.output))

        restarted, request, _ = self.application()
        request.photo_file_id = "replacement-id"
        async with restarted:
            await self.command(restarted, "/start")
            await self.command(restarted, "/start")
        self.assertEqual(len(request.photos), 1)
        self.assertEqual(request.replies[-1]["photo"], "replacement-id")

    async def test_start_slow_upload_yields_text_and_skips_repeated_upload_during_cooldown(self):
        application, request, _ = self.application()
        original_request = request.do_request
        attempts = []

        async def send(url, method, request_data=None, **timeouts):
            if url.endswith("/sendPhoto"):
                attempts.append(url.rsplit("/", 1)[-1])
                await asyncio.Event().wait()
            return await original_request(url, method, request_data, **timeouts)

        async with application:
            with patch.object(request, "do_request", side_effect=send), self.assertLogs("rvx_bot") as logs:
                await asyncio.wait_for(self.command(application, "/start"), timeout=2)
                await asyncio.wait_for(self.command(application, "/start"), timeout=1)
        self.assertEqual(attempts, ["sendPhoto"])
        self.assertEqual(len(request.replies), 2)
        self.assertEqual(request.replies[0]["text"], request.replies[1]["text"])
        self.assertIn(COPY["ru"].welcome, request.replies[-1]["text"])
        output = "\n".join(logs.output)
        self.assertIn("Telegram start photo mode=upload outcome=TimeoutError duration_ms=", output)
        self.assertIn("Telegram start text duration_ms=", output)
        self.assertIn("Telegram start duration_ms=", output)

    async def test_start_is_served_while_gemini_is_still_processing_news_in_the_same_chat(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def gemini(request):
            started.set()
            await release.wait()
            return gemini_response("Событие", "Контекст", "Детали")

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await application.start()
            try:
                await application.update_queue.put(self.message_update(application, "Новость"))
                await asyncio.wait_for(started.wait(), timeout=2)
                await application.update_queue.put(self.message_update(application, "/start", entities=[
                    {"type": "bot_command", "offset": 0, "length": len("/start")},
                ]))
                await asyncio.wait_for(application.update_queue.join(), timeout=2)
                self.assertEqual(len(request.replies), 1)
                self.assertIn(COPY["ru"].welcome, request.replies[0]["caption"])
            finally:
                release.set()
                await application.stop()
        self.assertIn("Событие", request.replies[-1]["text"])

    async def test_settings_persist_across_instances_and_isolate_two_users(self):
        application, request, _ = self.application()
        async with application:
            await self.command(application, "/settings")
            self.assertEqual(request.replies[-1]["text"], COPY["ru"].language_prompt)
            keyboard = request.replies[-1]["reply_markup"]["inline_keyboard"]
            self.assertEqual([row[0]["text"] for row in keyboard], [
                "✓ Русский", "Українська", "English", COPY["ru"].back_button,
            ])
            await self.callback(application, "language:open")
            self.assertEqual(request.replies[-1]["text"], COPY["ru"].language_prompt)
            await self.callback(application, "language:uk")
            self.assertEqual(request.replies[-1]["text"], COPY["uk"].language_saved)
            await self.command(application, "/help")
            self.assertIn(COPY["uk"].settings_description, request.replies[-1]["text"])
            await self.callback(application, "language:en", user_id=51, chat_id=42)
            await self.callback(application, "language:invalid")

        restarted, request, _ = self.application()
        async with restarted:
            await self.command(restarted, "/start", locale="en")
            self.assertIn(COPY["uk"].welcome, request.replies[-1]["caption"])
            await self.command(restarted, "/start", user_id=51, locale="ru")
            self.assertIn(COPY["ru"].welcome, request.replies[-1]["caption"])
            await self.callback(restarted, "language:en")
            await self.command(restarted, "/start")
            self.assertIn(COPY["en"].welcome, request.replies[-1]["caption"])

    async def test_main_menu_and_optional_onboarding_are_localized_and_use_one_photo(self):
        button_labels = {
            "ru": [
                "📊 Крипторынок", "📈 Фондовый рынок", "💼 Портфель", "📓 Дневник сделок", "🧮 Калькулятор", "🔖 Закладки",
                "📚 Уроки", "🎯 Задания", "📚 Ресурсы", "📖 Как пользоваться", "👤 Профиль", "⚙️ Настройки",
            ],
            "uk": [
                "📊 Крипторинок", "📈 Фондовий ринок", "💼 Портфель", "📓 Щоденник угод", "🧮 Калькулятор", "🔖 Закладки",
                "📚 Уроки", "🎯 Завдання", "📚 Ресурси", "📖 Як користуватися", "👤 Профіль", "⚙️ Налаштування",
            ],
            "en": [
                "📊 Crypto market", "📈 Stock market", "💼 Portfolio", "📓 Trade journal", "🧮 Calculator", "🔖 Bookmarks",
                "📚 Lessons", "🎯 Exercises", "📚 Resources", "📖 How to use RVX", "👤 Profile", "⚙️ Settings",
            ],
        }
        market_guide = {
            "ru": ("в списке наблюдения", "ценового уведомления", "Цены обновляются с задержкой", "уведомления могут прийти позже"),
            "uk": ("до списку спостереження", "цінового сповіщення", "Ціни оновлюються із затримкою", "сповіщення можуть надійти пізніше"),
            "en": ("your watchlist", "a price alert", "Quotes may lag", "alerts may arrive later"),
        }
        link_limits = {
            "ru": "Максимум две ссылки на сообщение.",
            "uk": "Максимум два посилання на повідомлення.",
            "en": "Send up to two links per message.",
        }
        application, request, _ = self.application()
        explainer = AsyncMock()
        application.bot_data["news_explainer"] = explainer
        async with application:
            for user_id, language in enumerate(button_labels, start=50):
                with self.subTest(language=language):
                    # Each locale starts with a new user and no onboarding state.
                    await self.command(application, "/start", user_id=user_id, locale=language)
                    welcome_card = request.replies[-1]
                    self.assertIn(COPY[language].welcome, welcome_card["caption"])
                    keyboard = welcome_card["reply_markup"]["inline_keyboard"]
                    self.assertEqual([len(row) for row in keyboard], [2] * 6)
                    self.assertEqual([button["text"] for row in keyboard for button in row], button_labels[language])
                    self.assertEqual(
                        [button["callback_data"] for row in keyboard for button in row],
                        [
                            "menu:market", "menu:stocks", "menu:portfolio", "menu:journal",
                            "menu:calculator", "menu:bookmarks", "menu:lessons", "menu:quests",
                            "menu:resources", "menu:guide", "menu:profile", "language:open",
                        ],
                    )

                    async def tap(action):
                        await self.tap_lesson(application, request, action, user_id=user_id, locale=language)
                        self.assertEqual(request.endpoints[-1], "editMessageCaption")
                        self.assertEqual(request.replies[-1]["message_id"], 10)
                        self.assertLessEqual(len(request.replies[-1]["caption"].encode("utf-16-le")) // 2, 1024)

                    await tap("menu:guide")
                    guide = request.replies[-1]
                    caption = guide["caption"]
                    copy = COPY[language]
                    self.assertIn(copy.guide, caption)
                    self.assertIn(link_limits[language], caption)
                    for section in ("bookmarks", "lessons", "glossary", "quests", "profile", "calculator", "resources",
                                    "market", "portfolio", "journal", "stocks"):
                        self.assertIn(SECTION_LABELS[language][section], caption)
                    for detail in market_guide[language]:
                        self.assertIn(detail, caption)
                    self.assertEqual(guide["reply_markup"]["inline_keyboard"], [
                        [{"text": copy.roadmap_button, "callback_data": "menu:guide_roadmap"}],
                        [{"text": copy.back_button, "callback_data": "menu:back"}],
                    ])

                    await tap("menu:guide_roadmap")
                    roadmap = request.replies[-1]
                    self.assertIn(copy.roadmap_intro, roadmap["caption"])
                    for section in ("calculator", "lessons", "profile", "quests", "resources"):
                        self.assertNotIn(SECTION_LABELS[language][section], roadmap["caption"])
                    for name, group in zip(copy.roadmap_groups, ROADMAP_GROUPS):
                        labels = ", ".join(SECTION_LABELS[language][item] for item in group)
                        self.assertIn(f"<b>{name}</b>\n{labels}", roadmap["caption"])
                    self.assertEqual(roadmap["reply_markup"]["inline_keyboard"], [
                        [{"text": copy.back_button, "callback_data": "menu:guide"}],
                    ])
                    await tap("menu:guide")
                    self.assertEqual(request.replies[-1]["caption"], guide["caption"])
                    await tap("menu:back")
                    self.assertEqual(request.replies[-1]["caption"], welcome_card["caption"])
                    self.assertEqual(request.replies[-1]["reply_markup"]["inline_keyboard"], keyboard)
                    for action, expected in (
                        ("language:open", COPY[language].language_prompt),
                        ("menu:bookmarks", BOOKMARK_COPY[language].empty),
                    ):
                        await self.callback(
                            application, action, user_id=user_id, chat_id=user_id, from_photo=True, locale=language,
                        )
                        self.assertIn(expected, request.replies[-1]["caption"])
                        await self.callback(
                            application, "menu:back", user_id=user_id, chat_id=user_id,
                            from_photo=True, locale=language,
                        )
                        self.assertEqual(request.replies[-1]["reply_markup"]["inline_keyboard"], keyboard)
        self.assertNotIn("sendMessage", request.endpoints)
        explainer.explain.assert_not_awaited()

    async def test_text_onboarding_and_legacy_menu_buttons_remain_usable(self):
        application, request, _ = self.application()
        async with application:
            await self.callback(application, "menu:guide")
            self.assertIn(COPY["ru"].guide, request.replies[-1]["text"])
            await self.tap_lesson(application, request, "menu:guide_roadmap")
            self.assertIn(COPY["ru"].roadmap_intro, request.replies[-1]["text"])
            self.assertEqual(request.endpoints[-1], "editMessageText")
            await self.tap_lesson(application, request, "menu:guide")
            self.assertIn(COPY["ru"].guide, request.replies[-1]["text"])
            await self.callback(application, "menu:back")
            self.assertIn(COPY["ru"].welcome, request.replies[-1]["text"])
            await self.callback(application, "menu:roadmap")
            roadmap = request.replies[-1]["text"]
            for group in ROADMAP_GROUPS:
                for section in group:
                    await self.callback(application, f"menu:{section}")
                    self.assertEqual(request.replies[-1]["text"], roadmap)
            await self.callback(application, "menu:help")
            self.assertIn(COPY["ru"].help_description, request.replies[-1]["text"])
        self.assertNotIn("sendMessage", request.endpoints)

    async def test_empty_profile_localizes_and_edits_the_welcome_card(self):
        application, request, _ = self.application()
        examples = {
            "ru": ("👤 Профиль", "Язык: Русский", "Пройдено уроков", "Сохранено разборов"),
            "uk": ("👤 Профіль", "Мова: Українська", "Пройдено уроків", "Збережено розборів"),
            "en": ("👤 Profile", "Language: English", "Lessons completed", "Saved analyses"),
        }
        async with application:
            for user_id, (language, labels) in enumerate(examples.items(), 42):
                with self.subTest(language=language):
                    await self.callback(
                        application, f"language:{language}", user_id=user_id, chat_id=user_id, from_photo=True,
                    )
                    await self.callback(
                        application, "menu:profile", user_id=user_id, chat_id=user_id,
                        from_photo=True, locale="en", first_name="<Eva>",
                    )
                    card = request.replies[-1]
                    caption = card["caption"]
                    title, selected_language, lessons, bookmarks = labels
                    for expected in (title, selected_language, "&lt;Eva&gt;", f"{lessons}: 0/15", f"{bookmarks}: 0"):
                        self.assertIn(expected, caption)
                    self.assertEqual(request.endpoints[-1], "editMessageCaption")
                    actions = [button["callback_data"] for row in card["reply_markup"]["inline_keyboard"] for button in row]
                    self.assertEqual(actions, ["menu:continue_learning", "menu:bookmarks", "language:open", "menu:back"])
                    await self.tap_lesson(application, request, "menu:back", user_id=user_id)
                    self.assertIn(COPY[language].welcome, request.replies[-1]["caption"])
            self.assertNotIn("sendMessage", request.endpoints)

    async def test_all_glossary_cards_are_localized_and_navigate_in_one_message(self):
        expected = {
            "crypto": ("blockchain", "seed", "gas", "stablecoin", "marketcap", "tvl"),
            "trading": ("spot", "futures", "funding", "liquidation", "stop-loss", "risk-reward"),
            "stocks": ("share", "dividends", "etf", "index", "bond", "pe"),
            "macro": ("inflation", "policy-rate", "gdp", "cpi", "unemployment", "bond-yield"),
        }
        app, request, _ = self.application()
        explainer = AsyncMock()
        app.bot_data["news_explainer"] = explainer
        async with app:
            store = app.bot_data["lesson_store"]
            for user_id, (language, title, example) in enumerate((
                ("ru", "Словарь", "Пример"), ("uk", "Словник", "Приклад"), ("en", "Glossary", "Example"),
            ), start=41):
                with self.subTest(language=language):
                    from_photo = language != "en"
                    content_key = "caption" if from_photo else "text"
                    app.bot_data["language_store"].set(user_id, language)
                    store.mark_correct(user_id, next(iter(MODULES["crypto"].lessons)), 0)
                    answers_before = store.answers(user_id)
                    await self.callback(app, "menu:lessons", chat_id=user_id, user_id=user_id, from_photo=from_photo)

                    async def click(button):
                        endpoint_count = len(request.endpoints)
                        await self.callback(
                            app, button["callback_data"], chat_id=user_id, user_id=user_id,
                            from_photo=from_photo, displayed=request.replies[-1],
                        )
                        edit = "editMessageCaption" if from_photo else "editMessageText"
                        self.assertEqual(request.endpoints[endpoint_count:], ["answerCallbackQuery", edit])
                        self.assertEqual(request.replies[-1]["message_id"], 10)

                    def buttons():
                        return [button for row in request.replies[-1]["reply_markup"]["inline_keyboard"] for button in row]

                    await click(next(button for button in buttons() if button["text"] == f"📚 {title}"))
                    self.assertIn(f"📚 {title}", request.replies[-1][content_key])
                    self.assertEqual([b["text"] for b in buttons()[:-1]], [CATEGORY_TITLES[key][language] for key in expected])
                    for category_id, term_ids in expected.items():
                        prefix = f"glossary:lessons:{category_id}"
                        await click(next(button for button in buttons() if button["callback_data"] == prefix))
                        self.assertEqual([b["callback_data"] for b in buttons()[:-1]], [f"{prefix}:{key}" for key in term_ids])
                        for term_id in term_ids:
                            with self.subTest(category=category_id, term=term_id):
                                term = TERMS[category_id][term_id][language]
                                button = next(b for b in buttons() if b["callback_data"] == f"{prefix}:{term_id}")
                                self.assertEqual(button["text"], term.title)
                                await click(button)
                                card = request.replies[-1][content_key]
                                for value in (term.title, term.definition, term.example):
                                    self.assertTrue(value.strip())
                                    self.assertIn(escape(value), card)
                                self.assertIn(f"<b>{example}</b>", card)
                                self.assertEqual(buttons(), [{"text": COPY[language].back_button, "callback_data": prefix}])
                                await click(buttons()[-1])
                        await click(buttons()[-1])
                        self.assertIn(f"📚 {title}", request.replies[-1][content_key])
                    await click(buttons()[-1])
                    self.assertIn(SECTION_LABELS[language]["lessons"], request.replies[-1][content_key])
                    self.assertEqual(store.answers(user_id), answers_before)
                    await click(buttons()[-1])
                    self.assertIn(COPY[language].welcome, request.replies[-1][content_key])

        self.assertNotIn("sendMessage", request.endpoints)
        self.assertNotIn("sendPhoto", request.endpoints)
        explainer.explain.assert_not_awaited()

    async def test_glossary_back_preserves_profile_origin_and_unknown_terms_are_ignored(self):
        app, request, _ = self.application()
        async with app:
            store = app.bot_data["lesson_store"]
            for module in MODULES.values():
                for key in module.lessons:
                    for index in range(len(module.lessons[key].correct)):
                        store.mark_correct(42, key, index)
            await self.callback(app, "menu:continue_learning")
            await self.tap_lesson(app, request, "glossary:profile")
            await self.callback(app, "glossary:profile:crypto")
            before = len(request.replies)
            await self.callback(app, "glossary:profile:crypto:pe")
            self.assertEqual(len(request.replies), before)
            self.assertEqual(request.endpoints[-1], "answerCallbackQuery")
            await self.tap_lesson(app, request, "glossary:profile")
            await self.tap_lesson(app, request, "menu:continue_learning")
            await self.tap_lesson(app, request, "menu:profile")
            self.assertIn("Пройдено уроков: 15/15", request.replies[-1]["text"])

    async def test_profile_resumes_partial_lesson_and_counts_bookmarks_for_the_owner(self):
        application, request, _ = self.application()
        async with application:
            lessons = application.bot_data["lesson_store"]
            bookmarks = application.bot_data["bookmark_store"]
            for lesson_id in MODULES["crypto"].lessons:
                for index in (0, 1):
                    lessons.mark_correct(42, lesson_id, index)
            lessons.mark_correct(42, "trade_funding", 0)
            bookmarks.add(42, 201, "Первый разбор")
            bookmarks.add(42, 202, "Второй разбор")

            await self.callback(application, "menu:profile", from_photo=True, first_name="Eva")
            caption = request.replies[-1]["caption"]
            for expected in (
                "Имя: Eva", "Пройдено уроков: 5/15", "Основы криптовалют · 5/5",
                "Основы торговли · 0/5", "Завершено модулей: 1/3", "Сохранено разборов: 2",
            ):
                self.assertIn(expected, caption)
            await self.tap_lesson(application, request, "menu:continue_learning")
            self.assertIn(MODULES["trading"].lessons["trade_funding"].text["ru"].title, request.replies[-1]["caption"])
            await self.tap_lesson(application, request, "quiz")
            self.assertIn("Вопрос 2/2", request.replies[-1]["caption"])
            for action in ("read", "catalog", "modules", "menu:profile", "menu:bookmarks"):
                await self.tap_lesson(application, request, action)
            listing = request.replies[-1]
            await self.callback(
                application, listing["reply_markup"]["inline_keyboard"][0][0]["callback_data"],
                from_photo=True, displayed=listing,
            )
            detail = request.replies[-1]
            await self.callback(
                application, detail["reply_markup"]["inline_keyboard"][0][0]["callback_data"],
                from_photo=True, displayed=detail,
            )
            await self.callback(application, "menu:profile", from_photo=True)
            self.assertIn("Сохранено разборов: 1", request.replies[-1]["caption"])

            await self.tap_lesson(application, request, "language:open")
            await self.tap_lesson(application, request, "language:uk")
            await self.callback(application, "menu:profile", from_photo=True)
            self.assertIn("Пройдено уроків: 5/15", request.replies[-1]["caption"])
            self.assertIn("Збережено розборів: 1", request.replies[-1]["caption"])

            replies_before = len(request.replies)
            await self.callback(application, "menu:profile", user_id=51, chat_id=42, from_photo=True)
            self.assertEqual(len(request.replies), replies_before)
            self.assertEqual(request.endpoints[-1], "answerCallbackQuery")
            await self.callback(application, "menu:profile", user_id=51, chat_id=51, first_name="Alex", locale="en")
            profile = request.replies[-1]["text"]
            for expected in ("Name: Alex", "Lessons completed: 0/15", "Saved analyses: 0"):
                self.assertIn(expected, profile)

    async def test_completed_profile_uses_catalog_totals_and_returns_to_module_picker(self):
        application, request, _ = self.application()
        async with application:
            lessons = application.bot_data["lesson_store"]
            for module in MODULES.values():
                for lesson_id, lesson in module.lessons.items():
                    for question in range(len(lesson.correct)):
                        lessons.mark_correct(42, lesson_id, question)
            await self.callback(application, "menu:profile", locale="en")
            profile = request.replies[-1]["text"]
            for expected in ("Lessons completed: 15/15", "Modules completed: 3/3", "Cryptocurrency basics · 5/5", "Trading basics · 5/5", "Stock market basics · 5/5"):
                self.assertIn(expected, profile)
            await self.tap_lesson(application, request, "menu:continue_learning", locale="en")
            for module in ("crypto", "trading", "stocks"):
                self.assertTrue(self.lesson_button(request, f"module:{module}")["text"].endswith("5/5"))
            await self.tap_lesson(application, request, "menu:profile", locale="en")
            self.assertIn("Lessons completed: 15/15", request.replies[-1]["text"])

    async def test_journal_keypad_record_edit_delete_and_stats_in_one_message(self):
        from decimal import Decimal
        from rvx_bot.market import MarketSnapshot, _parse_markets
        from test_market import market_row

        app, request, _ = self.application()
        market = Mock(cached_snapshot=Mock(return_value=MarketSnapshot(_parse_markets([
            market_row(f"coin-{index}", 0) for index in range(10)
        ] + [market_row("bitcoin", 0, symbol="BTC")]))))
        market.snapshot = AsyncMock()
        app.bot_data["market_data"] = market
        explainer = AsyncMock()
        app.bot_data["news_explainer"] = explainer
        async with app:
            await self.callback(app, "language:en", from_photo=True)
            await self.tap_lesson(app, request, "menu:back")
            await self.tap_lesson(app, request, "menu:journal")
            await self.tap_lesson(app, request, "journal:history:0")
            self.assertIn("Your journal is empty.", request.replies[-1]["caption"])
            await self.tap_lesson(app, request, "menu:journal")
            await self.tap_lesson(app, request, "journal:add")
            self.assertIn("1/2", request.replies[-1]["caption"])
            await self.tap_lesson(app, request, "page:1")
            card = request.replies[-1]
            self.assertIn("2/2", card["caption"])
            coin_button = card["reply_markup"]["inline_keyboard"][0][0]
            self.assertIn("BTC", coin_button["text"])
            self.assertLessEqual(len(coin_button["callback_data"].encode()), 64)
            await self.tap_lesson(app, request, coin_button["callback_data"])
            for step in (
                "2", "next", "1", "0", "0", "next", "1", "1", "0", "next",
                "decimal", "1", "next", "decimal", "1", "next",
            ):
                await self.tap_lesson(app, request, step)
            for digit in "20240230":
                await self.tap_lesson(app, request, digit)
            await self.tap_lesson(app, request, "next")
            self.assertIn("Enter a valid date", request.replies[-1]["caption"])
            await self.tap_lesson(app, request, "clear")
            for digit in "20240229":
                await self.tap_lesson(app, request, digit)
            await self.tap_lesson(app, request, "next")
            result = request.replies[-1]
            self.assertIn("2024-02-29", result["caption"])
            self.assertIn("Net PnL: +$19.58", result["caption"])
            self.assertIn("ROI: +9.78%", result["caption"])
            save = self.lesson_button(request, "save")["callback_data"]
            await self.tap_lesson(app, request, "save")
            await self.callback(app, save, displayed=result, from_photo=True)
            store = app.bot_data["trade_journal_store"]
            entries = store.page(42, 0).entries
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].trade.buy_fee, Decimal("0.1"))
            self.assertEqual(app.bot_data["portfolio_store"].holdings(42), [])
            trade_id = entries[0].id
            await self.tap_lesson(app, request, f"journal:view:{trade_id}")
            await self.tap_lesson(app, request, f"journal:edit:{trade_id}")
            for step in ("clear", "1", "next", "next", "next", "next", "next", "next", "save"):
                await self.tap_lesson(app, request, step)
            self.assertEqual(store.get(42, trade_id).trade.quantity, Decimal(1))
            await self.tap_lesson(app, request, "menu:journal")
            await self.tap_lesson(app, request, "journal:stats")
            for text in ("Trades: 1", "Net PnL: +$9.79", "Win rate: 100%"):
                self.assertIn(text, request.replies[-1]["caption"])
            await self.tap_lesson(app, request, "menu:journal")
            await self.tap_lesson(app, request, "journal:history:0")
            await self.tap_lesson(app, request, f"journal:view:{trade_id}")
            await self.tap_lesson(app, request, f"journal:delete:{trade_id}")
            self.assertEqual(store.stats(42).count, 1)
            stale_delete = request.replies[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
            await self.tap_lesson(app, request, f"journal:view:{trade_id}")
            await self.callback(app, stale_delete, from_photo=True)
            self.assertEqual(store.stats(42).count, 1)
            await self.tap_lesson(app, request, f"journal:delete:{trade_id}")
            confirm_delete = request.replies[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
            await self.tap_lesson(app, request, confirm_delete)
            self.assertIn("Trade deleted.", request.replies[-1]["caption"])
            self.assertEqual(store.stats(42).count, 0)
            self.assertTrue(all(call["message_id"] == 10 for call in request.replies))
            self.assertNotIn("sendMessage", request.endpoints)
            explainer.explain.assert_not_awaited()
            market.snapshot.assert_not_awaited()

    async def test_journal_delete_confirmation_expires_after_help_start_and_leaving(self):
        from test_trade_journal import spot

        app, request, _ = self.application()
        async with app:
            store = app.bot_data["trade_journal_store"]
            store.add(42, "qa-one", spot())
            store.add(42, "qa-two", spot("ethereum"))
            newest, previous = store.page(42, 0).entries
            entry_id = previous.id

            async def open_confirmation(message_id=10):
                await self.callback(app, f"journal:delete:{entry_id}", message_id=message_id)
                card = request.replies[-1]
                return card, card["reply_markup"]["inline_keyboard"][0][0]["callback_data"]

            old_card, confirm = await open_confirmation()
            await self.command(app, "/help")
            await self.callback(app, "menu:back", message_id=11)
            await self.callback(app, confirm, message_id=10, displayed=old_card)
            self.assertIsNotNone(store.get(42, entry_id), "A stale confirmation deleted a trade after /help and Back")

            for leave in ("/start", "menu:guide", "journal:history:0"):
                with self.subTest(leave=leave):
                    card, confirm = await open_confirmation()
                    if leave == "/start":
                        await self.command(app, leave)
                    else:
                        await self.callback(app, leave, message_id=10)
                    await self.callback(app, confirm, message_id=10, displayed=card)
                    self.assertIsNotNone(store.get(42, entry_id))

            card, confirm = await open_confirmation()
            await self.callback(app, confirm, user_id=51, chat_id=51, displayed=card)
            await self.callback(app, confirm, message_id=11, displayed=card)
            rewritten = confirm.rsplit(":", 1)[0] + f":{newest.id}"
            await self.callback(app, rewritten, displayed=card)
            self.assertEqual(store.stats(42).count, 2)
            await self.callback(app, confirm, message_id=10, displayed=card)
            await self.callback(app, confirm, message_id=10, displayed=card)
            self.assertIsNone(store.get(42, entry_id))
            self.assertIsNotNone(store.get(42, newest.id))

    async def test_journal_history_and_localized_stats_after_restart_with_no_cached_coins(self):
        from test_trade_journal import spot

        app, request, _ = self.application()
        async with app:
            await self.callback(app, "menu:journal")
            self.assertIn("Дневник сделок", request.replies[-1]["text"])
            await self.tap_lesson(app, request, "journal:add")
            self.assertIn("Список монет пока недоступен.", request.replies[-1]["text"])
            store = app.bot_data["trade_journal_store"]
            for key, trade in (
                ("win", spot()),
                ("lose", spot(quantity="1", sell="90", buy_fee="0", sell_fee="0")),
                ("flat", spot(quantity="1", sell="100", buy_fee="0", sell_fee="0")),
            ):
                store.add(42, key, trade)
            first = store.page(42, 0).entries[0].id

        restarted, request, _ = self.application()
        async with restarted:
            await self.callback(restarted, "language:uk")
            await self.callback(restarted, "menu:journal")
            self.assertIn("Щоденник угод", request.replies[-1]["text"])
            await self.tap_lesson(restarted, request, "journal:stats")
            for expected in (
                "Угод: 3", "Прибуткових: 1", "Збиткових: 1", "Беззбиткових: 1",
                "+$9,58", "Сумарні комісії: $0,42", "Вінрейт: 33,33%",
            ):
                self.assertIn(expected, request.replies[-1]["text"])
            await self.callback(restarted, f"journal:delete:{first}", user_id=51, chat_id=42)
            self.assertEqual(request.endpoints[-1], "answerCallbackQuery")
            await self.callback(restarted, f"journal:edit:{first}", user_id=51, chat_id=51, locale="en")
            self.assertIn("Trade not found.", request.replies[-1]["text"])
            await self.callback(restarted, f"journal:view:{first}")
            self.assertIn("Дата угоди: 2024-02-29", request.replies[-1]["text"])
            self.assertEqual(restarted.bot_data["trade_journal_store"].stats(42).count, 3)

    async def test_portfolio_keypad_values_edit_delete_refresh_and_cached_market_data(self):
        from test_market import market_row
        from rvx_bot.market import CACHE_SECONDS, MarketData

        application, request, _ = self.application()
        explainer = AsyncMock()
        application.bot_data["news_explainer"] = explainer
        requests = []

        def respond(query):
            from datetime import datetime, timezone

            timestamp = datetime.now(timezone.utc).isoformat()
            requests.append(query)
            rows = [
                market_row("bitcoin", 0, current_price=50000, symbol="BTC", last_updated=timestamp),
                market_row("ethereum", 0, current_price=1800, symbol="ETH", last_updated=timestamp),
            ]
            rows.extend(market_row(f"test-{index}", 0) for index in range(9))
            return httpx.Response(200, json=rows)

        async with application, httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            market = application.bot_data["market_data"] = MarketData(client)
            await self.callback(application, "language:en", from_photo=True)
            await self.tap_lesson(application, request, "menu:back")
            await self.tap_lesson(application, request, "menu:portfolio")
            self.assertIn("Your portfolio is empty.", request.replies[-1]["caption"])
            await self.tap_lesson(application, request, "portfolio:catalog:0")
            self.assertIn("Open Market to load quotes.", request.replies[-1]["caption"])
            self.assertEqual(requests, [])
            await self.tap_lesson(application, request, "menu:market")
            self.assertEqual(len(requests), 1)
            await self.tap_lesson(application, request, "menu:back")
            await self.tap_lesson(application, request, "menu:portfolio")
            await self.tap_lesson(application, request, "portfolio:catalog:0")
            self.assertIn("1/2", request.replies[-1]["caption"])
            await self.tap_lesson(application, request, "portfolio:catalog:1")
            self.assertIn("2/2", request.replies[-1]["caption"])
            await self.tap_lesson(application, request, "portfolio:catalog:0")
            buttons = request.replies[-1]["reply_markup"]["inline_keyboard"]
            btc, eth = (row[0]["callback_data"] for row in buttons[:2])
            await self.tap_lesson(application, request, btc)
            for action in ("0", "next"):
                await self.tap_lesson(application, request, action)
            self.assertIn(CALCULATOR_COPY["en"].invalid, request.replies[-1]["caption"])
            for action in ("decimal", "0", "1", "next", "4", "0", "0", "0", "0", "next", "save"):
                await self.tap_lesson(application, request, action)
            self.assertIn("Value: $500", request.replies[-1]["caption"])
            self.assertIn("+$100 (+25%)", request.replies[-1]["caption"])

            await self.tap_lesson(application, request, "portfolio:catalog:0")
            await self.tap_lesson(application, request, eth)
            for action in ("2", "next", "2", "0", "0", "0", "next", "save"):
                await self.tap_lesson(application, request, action)

            for expected in ("Invested: $4400", "Value: $4100", "−$300 (≈−6.82%)", "Data as of", "Data provided by CoinGecko"):
                self.assertIn(expected, request.replies[-1]["caption"])
            rows = request.replies[-1]["reply_markup"]["inline_keyboard"]
            open_btc, open_eth = (row[0]["callback_data"] for row in rows[:2])
            await self.tap_lesson(application, request, open_eth)
            for expected in ("Coin quantity: 2", "Average purchase price, USD: $2000", "Current price: $1800",
                             "Value: $3600", "−$400 (−10%)"):
                self.assertIn(expected, request.replies[-1]["caption"])

            buttons = request.replies[-1]["reply_markup"]["inline_keyboard"][0]
            edit, delete = (button["callback_data"] for button in buttons)
            await self.tap_lesson(application, request, edit)
            for action in ("delete", "1", "decimal", "5", "next", "next", "save"):
                await self.tap_lesson(application, request, action)
            store = application.bot_data["portfolio_store"]
            self.assertEqual(str(store.holdings(42)[1].quantity), "1.5")

            await self.tap_lesson(application, request, open_eth)
            await self.tap_lesson(application, request, delete)
            self.assertIn("Delete this position?", request.replies[-1]["caption"])
            self.assertEqual(len(store.holdings(42)), 2)
            stale = self.lesson_button(request, "save")["callback_data"]
            await self.tap_lesson(application, request, open_eth)
            await self.callback(application, stale, from_photo=True)
            self.assertEqual(len(store.holdings(42)), 2)
            await self.tap_lesson(application, request, delete)
            await self.tap_lesson(application, request, "save")
            self.assertEqual([entry.coin_id for entry in store.holdings(42)], ["bitcoin"])
            market._received_at -= CACHE_SECONDS + 1
            market._retry_at -= CACHE_SECONDS + 1
            await self.tap_lesson(application, request, "portfolio:refresh")
            self.assertIn("Some quotes are stale", request.replies[-1]["caption"])
            await self.tap_lesson(application, request, open_btc)
            self.assertIn("Current price: $50000", request.replies[-1]["caption"])
            self.assertEqual(len(requests), 1)
            self.assertNotIn("sendMessage", request.endpoints)
            self.assertTrue(all(call["message_id"] == 10 for call in request.replies))
            explainer.explain.assert_not_awaited()

    async def test_portfolio_missing_quote_language_restart_and_owner_boundaries(self):
        from decimal import Decimal
        from rvx_bot.market import MarketSnapshot, _parse_markets
        from rvx_bot.portfolio import Holding
        from test_market import market_row

        app, request, _ = self.application()
        async with app:
            store = app.bot_data["portfolio_store"]
            store.add(42, Holding("bitcoin", Decimal("0.01"), Decimal("40000")))
            store.add(42, Holding("ethereum", Decimal("2"), Decimal("2000")))
            await self.callback(app, "menu:portfolio")
            self.assertIn("Итог неполный", request.replies[-1]["text"])
            rows = request.replies[-1]["reply_markup"]["inline_keyboard"]
            foreign = rows[1][0]["callback_data"]

        restarted, request, _ = self.application()
        cache = MarketSnapshot(_parse_markets([market_row("bitcoin", 0, symbol="BTC", current_price=50000)]))
        market = Mock(cached_snapshot=Mock(return_value=cache))
        market.snapshot = AsyncMock()
        restarted.bot_data["market_data"] = market
        async with restarted:
            await self.callback(restarted, "language:uk")
            await self.callback(restarted, "menu:portfolio")
            summary = request.replies[-1]["text"]
            for expected in ("Портфель · 2/20", "Вкладено: $4400", "Підсумок неповний", "За позиціями з котируваннями", "+$100 (+25%)"):
                self.assertIn(expected, summary)
            await self.tap_lesson(restarted, request, foreign)
            self.assertIn("Котирування недоступне.", request.replies[-1]["text"])
            self.assertNotIn("Поточна ціна: $0", request.replies[-1]["text"])
            target = request.replies[-1]["reply_markup"]["inline_keyboard"][0][1]["callback_data"]
            await self.callback(restarted, target, user_id=51, chat_id=42, locale="en")
            self.assertEqual(request.endpoints[-1], "answerCallbackQuery")
            await self.callback(restarted, target, user_id=51, chat_id=51, locale="en")
            self.assertIn("Portfolio · 0/20", request.replies[-1]["text"])
            self.assertEqual(len(restarted.bot_data["portfolio_store"].holdings(42)), 2)
            market.snapshot.assert_not_awaited()

    async def test_market_screens_use_one_shared_cache_and_the_current_language(self):
        from test_market import market_row

        application, request, _ = self.application(coingecko_api_key="demo-offline-placeholder")
        data = [
            market_row("bitcoin", 4, symbol="btc"),
            market_row("ethereum", None, symbol="eth", current_price=None, market_cap=None),
            market_row("solana", -2, symbol="sol"),
            market_row("binancecoin", -8, symbol="bnb"),
        ]
        http_requests = []

        def respond(query):
            http_requests.append(query)
            return httpx.Response(200, json=data)

        make_client = httpx.AsyncClient

        def client_with_mock(**kwargs):
            return make_client(transport=httpx.MockTransport(respond), **kwargs)

        explainer = AsyncMock()
        application.bot_data["news_explainer"] = explainer
        async with application:
            with patch("rvx_bot.__main__.httpx.AsyncClient", side_effect=client_with_mock):
                await application.post_init(application)
            try:
                task = application.bot_data["alert_monitor_task"]
                self.assertFalse(task.done())
                self.assertEqual(len(http_requests), 0)
                for index, (language, labels) in enumerate({
                    "ru": ("Крипторынок · Обзор", "Топ роста 24ч", "Топ падения 24ч", "Топ-100 по капитализации", "$20,25", "Цена —"),
                    "uk": ("Крипторинок · Огляд", "Топ зростання 24г", "Топ падіння 24г", "Топ-100 за капіталізацією", "$20,25", "Ціна —"),
                    "en": ("Crypto market · Overview", "Top gainers 24h", "Top losers 24h", "Top 100 by market cap", "$20.25", "Price —"),
                }.items()):
                    with self.subTest(language=language):
                        user_id = 42 + index
                        photo = index != 2
                        field = "caption" if photo else "text"
                        overview, gainers, losers, scope, price, missing = labels
                        await self.callback(
                            application, f"language:{language}", user_id=user_id, chat_id=user_id, from_photo=photo,
                        )
                        await self.tap_lesson(application, request, "menu:back", user_id=user_id)
                        await self.tap_lesson(application, request, "menu:market", user_id=user_id)
                        card = request.replies[-1][field]
                        for expected in (overview, price, missing, "2026-10-02 13:00 UTC", "Data provided by CoinGecko",
                                         "https://www.coingecko.com/en/api?utm_source=chatgpt.com"):
                            self.assertIn(expected, card)
                        self.assertLessEqual(len(card.encode("utf-16-le")) // 2, 1024)
                        for symbol in ("BTC", "ETH", "SOL", "BNB"):
                            self.assertIn(f"<b>{symbol}</b>", card)
                        await self.tap_lesson(application, request, "market:gainers", user_id=user_id)
                        card = request.replies[-1][field]
                        self.assertIn(gainers, card)
                        self.assertIn(scope, card)
                        self.assertIn("1. <b>BTC</b>", card)
                        for symbol in ("ETH", "BNB", "SOL"):
                            self.assertNotIn(f"<b>{symbol}</b>", card)
                        await self.tap_lesson(application, request, "market:losers", user_id=user_id)
                        card = request.replies[-1][field]
                        self.assertIn(losers, card)
                        self.assertIn("1. <b>BNB</b>", card)
                        self.assertIn("2. <b>SOL</b>", card)
                        await self.tap_lesson(application, request, "market:refresh:losers", user_id=user_id)
                        self.assertEqual(request.replies[-1][field], card)
                        await self.tap_lesson(application, request, "menu:back", user_id=user_id)
                        self.assertIn(COPY[language].welcome, request.replies[-1][field])
                self.assertEqual(len(http_requests), 1)
                self.assertEqual(http_requests[0].headers["x-cg-demo-api-key"], "demo-offline-placeholder")
                self.assertNotIn("demo-offline-placeholder", str(http_requests[0].url))
                self.assertTrue(all(call["message_id"] == 10 for call in request.replies))
                self.assertNotIn("sendMessage", request.endpoints)
                explainer.explain.assert_not_awaited()
            finally:
                client = application.bot_data["market_client"]
                application.bot_data.pop("news_explainer")
                await application.post_stop(application)
                self.assertTrue(task.cancelled())
                await application.post_shutdown(application)
                self.assertTrue(client.is_closed)

    async def test_price_alert_workflow_at_limit_of_fresh_quote_and_owner_delete(self):
        from test_price_alerts import quotes

        app, request, _ = self.application()
        market = Mock(cached_snapshot=Mock(return_value=quotes()))
        market.snapshot = AsyncMock(return_value=quotes())
        app.bot_data["market_data"] = market
        app.bot_data["watchlist_store"].add(42, "bitcoin")
        async with app:
            await self.callback(app, "watch:s:0", from_photo=True)
            card = request.replies[-1]
            open_coin = card["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
            await self.tap_lesson(app, request, open_coin)
            new_alert = next(
                button["callback_data"] for row in request.replies[-1]["reply_markup"]["inline_keyboard"]
                for button in row if button["text"] == "Установить уведомление"
            )
            await self.tap_lesson(app, request, new_alert)
            for action in ("up", "next"):
                await self.tap_lesson(app, request, action)
            self.assertIn(CALCULATOR_COPY["ru"].invalid, request.replies[-1]["caption"])
            for action in ("1", "0", "0", "next", "confirm"):
                await self.tap_lesson(app, request, action)
            self.assertIn("Условие уже выполнено", request.replies[-1]["caption"])
            self.assertEqual(app.bot_data["alert_store"].active(42), [])
            for action in ("back", "decimal", "9", "delete", "5", "next"):
                await self.tap_lesson(app, request, action)
            self.assertIn("≥ $100,5", request.replies[-1]["caption"])
            confirmed_card = request.replies[-1]
            confirm = self.lesson_button(request, "confirm")["callback_data"]
            await self.tap_lesson(app, request, "confirm")
            self.assertIn("Уведомление установлено.", request.replies[-1]["caption"])
            await self.callback(app, confirm, from_photo=True, displayed=confirmed_card)
            alerts = app.bot_data["alert_store"].active(42)
            self.assertEqual(len(alerts), 1)
            self.assertEqual(str(alerts[0].threshold), "100.5")
            self.assertEqual(market.snapshot.await_count, 2)

            await self.callback(app, "alerts:list", locale="en", user_id=51, chat_id=51, from_photo=True)
            self.assertIn("No active alerts yet.", request.replies[-1]["caption"])
            await self.callback(app, f"alerts:delete:{alerts[0].id}", user_id=51, chat_id=51, from_photo=True)
            self.assertEqual(len(app.bot_data["alert_store"].active(42)), 1)
            await self.callback(app, "language:uk", from_photo=True)
            await self.callback(app, "alerts:list", from_photo=True)
            self.assertIn("Сповіщення · 1/10", request.replies[-1]["caption"])
            await self.tap_lesson(app, request, f"alerts:view:{alerts[0].id}")
            self.assertEqual(self.lesson_button(request, f"alerts:delete:{alerts[0].id}")["text"], "Видалити сповіщення")
            await self.tap_lesson(app, request, f"alerts:delete:{alerts[0].id}")
            self.assertIn("Активних сповіщень поки немає.", request.replies[-1]["caption"])
            self.assertEqual(app.bot_data["alert_store"].active(42), [])
            self.assertNotIn("sendMessage", request.endpoints)
            self.assertTrue(all(call["message_id"] == 10 for call in request.replies))

    async def test_price_alert_down_direction_and_unavailable_quote(self):
        from test_price_alerts import quotes
        from rvx_bot.market import MarketSnapshot

        app, request, _ = self.application()
        market = Mock(cached_snapshot=Mock(return_value=quotes()))
        market.snapshot = AsyncMock(side_effect=[MarketSnapshot(), quotes()])
        app.bot_data["market_data"] = market
        app.bot_data["watchlist_store"].add(42, "bitcoin")
        async with app:
            await self.callback(app, "language:en")
            await self.callback(app, "watch:s:0")
            await self.tap_lesson(app, request, request.replies[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"])
            await self.tap_lesson(app, request, request.replies[-1]["reply_markup"]["inline_keyboard"][1][0]["callback_data"])
            self.assertEqual(self.lesson_button(request, "down")["text"], "Price reaches or falls below")
            for action in ("down", "9", "0", "next", "confirm"):
                await self.tap_lesson(app, request, action)
            self.assertIn("No fresh quote is available.", request.replies[-1]["text"])
            self.assertEqual(app.bot_data["alert_store"].active(42), [])
            await self.tap_lesson(app, request, "confirm")
            self.assertEqual(app.bot_data["alert_store"].active(42)[0].direction, "down")

    async def test_watchlist_navigation_reads_only_cached_quotes_and_keeps_delisted_selections(self):
        from test_market import market_row
        from rvx_bot.market import CACHE_SECONDS, MarketData

        data = [market_row(f"sample-{index:02d}", 0.5, symbol="asset") for index in range(100)]
        long_id = "a-long-coingecko-coin-identifier-" * 4
        data[10] = market_row(long_id, 0.5, symbol="asset")
        data[11] = market_row("giant", None, symbol="GIANT", current_price=None)
        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(200, json=data)

        application, request, _ = self.application()
        explainer = AsyncMock()
        application.bot_data["news_explainer"] = explainer
        async with application, httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            market = application.bot_data["market_data"] = MarketData(client)
            await self.callback(application, "menu:market", from_photo=True)
            self.assertEqual(len(requests), 1)
            await self.tap_lesson(application, request, "watch:s:0")
            self.assertIn("Список пока пуст.", request.replies[-1]["caption"])
            await self.tap_lesson(application, request, "watch:c:0")
            first = request.replies[-1]
            self.assertIn("1/10", first["caption"])
            self.assertEqual(len(first["reply_markup"]["inline_keyboard"][:10]), 10)
            await self.tap_lesson(application, request, "watch:c:1")
            second = request.replies[-1]
            self.assertIn("2/10", second["caption"])
            rows = second["reply_markup"]["inline_keyboard"]
            open_button = rows[0][0]
            self.assertLessEqual(len(open_button["callback_data"].encode()), 64)
            self.assertIn("ASSET · a-long", open_button["text"])
            self.assertIn("GIANT", rows[1][0]["text"])
            await self.tap_lesson(application, request, "watch:c:0")
            self.assertIn("1/10", request.replies[-1]["caption"])
            await self.tap_lesson(application, request, "watch:c:1")
            await self.tap_lesson(application, request, open_button["callback_data"])
            card = request.replies[-1]
            self.assertIn("Цена $20,25", card["caption"])
            self.assertIn("Кап. $2", card["caption"])
            self.assertIn("Объём 24ч $100", card["caption"])
            self.assertIn("2026-10-02 13:00 UTC", card["caption"])
            add_button = card["reply_markup"]["inline_keyboard"][0][0]
            self.assertEqual(add_button["text"], "Добавить в список")
            for _ in range(2):
                await self.callback(application, add_button["callback_data"], from_photo=True, displayed=card)
            self.assertEqual(application.bot_data["watchlist_store"].list_ids(42), [long_id])

            await self.tap_lesson(application, request, "watch:c:1")
            await self.tap_lesson(application, request, "watch:s:0")
            self.assertIn("1/20", request.replies[-1]["caption"])
            self.assertIn("$20,25 · +0,50%", request.replies[-1]["caption"])
            self.assertIn("Data provided by CoinGecko", request.replies[-1]["caption"])

            # Expired snapshots can inform the watchlist but navigation must not refresh them.
            market._received_at -= CACHE_SECONDS + 1
            market._retry_at -= CACHE_SECONDS + 1
            await self.tap_lesson(application, request, "watch:c:0")
            self.assertIn("Котировки устарели", request.replies[-1]["caption"])
            await self.tap_lesson(application, request, "watch:s:0")
            await self.tap_lesson(application, request, "market:cached_overview")
            self.assertEqual(len(requests), 1)

            data[10] = market_row("replacement", 0.5, symbol="asset")
            await self.tap_lesson(application, request, "market:refresh:overview")
            self.assertEqual(len(requests), 2)
            await self.tap_lesson(application, request, "watch:s:0")
            saved = request.replies[-1]
            self.assertIn("Данные временно недоступны.", saved["caption"])
            self.assertIn("1/20", saved["caption"])
            open_saved = saved["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
            await self.tap_lesson(application, request, open_saved)
            self.assertIn("Данные временно недоступны.", request.replies[-1]["caption"])
            self.assertEqual(request.replies[-1]["reply_markup"]["inline_keyboard"][0][0]["text"], "Удалить из списка")
            self.assertEqual(len(requests), 2)
            self.assertTrue(all(call["message_id"] == 10 for call in request.replies))
            explainer.explain.assert_not_awaited()

        restarted, request, _ = self.application()
        async with restarted:
            await self.callback(restarted, "language:uk")
            await self.tap_lesson(restarted, request, "menu:back")
            await self.tap_lesson(restarted, request, "menu:market")
            await self.tap_lesson(restarted, request, "watch:s:0")
            self.assertIn("Список спостереження · 1/20", request.replies[-1]["text"])
            self.assertIn("Дані тимчасово недоступні.", request.replies[-1]["text"])
            await self.callback(restarted, "watch:s:0", user_id=51, chat_id=51, locale="en")
            self.assertIn("Your watchlist is empty.", request.replies[-1]["text"])
            await self.callback(restarted, open_saved, user_id=51, chat_id=51, locale="en")
            self.assertIn("Watchlist · 0/20", request.replies[-1]["text"])
            await self.callback(restarted, "watch:s:0")
            await self.tap_lesson(restarted, request, open_saved)
            remove = request.replies[-1]["reply_markup"]["inline_keyboard"][0][0]
            self.assertEqual(remove["text"], "Видалити зі списку")
            await self.callback(restarted, remove["callback_data"], user_id=51, chat_id=42, locale="en")
            self.assertEqual(restarted.bot_data["watchlist_store"].list_ids(42), [long_id])
            await self.tap_lesson(restarted, request, remove["callback_data"])
            self.assertIn("Список поки порожній.", request.replies[-1]["text"])
            self.assertEqual(restarted.bot_data["watchlist_store"].list_ids(42), [])

    async def test_watchlist_full_and_catalog_with_no_cached_data(self):
        from test_market import market_row
        from rvx_bot.market import MarketData

        application, request, _ = self.application()
        requests = []

        def respond(query):
            requests.append(query)
            return httpx.Response(200, json=[market_row("candidate", 2)])

        async with application, httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            application.bot_data["market_data"] = MarketData(client)
            await self.callback(application, "watch:c:0", locale="en")
            self.assertIn("Refresh to load quotes", request.replies[-1]["text"])
            self.assertEqual(len(requests), 0)
            store = application.bot_data["watchlist_store"]
            for index in range(20):
                self.assertTrue(store.add(42, f"saved-{index:02d}"))
            await self.callback(application, "menu:market", locale="en")
            await self.tap_lesson(application, request, "watch:s:0", locale="en")
            await self.tap_lesson(application, request, "watch:s:1", locale="en")
            self.assertIn("2/2", request.replies[-1]["text"])
            self.assertIn("Watchlist · 20/20", request.replies[-1]["text"])
            await self.tap_lesson(application, request, "watch:c:0", locale="en")
            button = request.replies[-1]["reply_markup"]["inline_keyboard"][0][0]
            await self.tap_lesson(application, request, button["callback_data"], locale="en")
            add = request.replies[-1]["reply_markup"]["inline_keyboard"][0][0]
            self.assertEqual(add["text"], "Add to watchlist")
            await self.tap_lesson(application, request, add["callback_data"], locale="en")
            self.assertIn("Your watchlist already has 20 coins.", request.replies[-1]["text"])
            self.assertNotIn("candidate", store.list_ids(42))
            self.assertEqual(len(requests), 1)

    async def test_market_watchlist_portfolio_and_alerts_share_source_freshness(self):
        from datetime import datetime, timedelta, timezone
        from decimal import Decimal
        from rvx_bot.market import MarketData
        from rvx_bot.portfolio import Holding
        from rvx_bot.price_alerts import AlertMonitor, fresh_coins
        from test_market import market_row

        now = datetime.now(timezone.utc)
        for stamp, fresh in (
            ((now - timedelta(hours=2)).isoformat(), False),
            (None, False),
            ("invalid", False),
            (now.isoformat(), True),
        ):
            with self.subTest(stamp=stamp):
                application, request, _ = self.application()
                calls = []

                def respond(query):
                    calls.append(query)
                    return httpx.Response(200, json=[market_row(
                        "bitcoin", 1, symbol="BTC", current_price=50000, last_updated=stamp,
                    )])

                async with application, httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    market = application.bot_data["market_data"] = MarketData(client)
                    application.bot_data["watchlist_store"].add(42, "bitcoin")
                    portfolio = application.bot_data["portfolio_store"]
                    if not portfolio.holdings(42):
                        portfolio.add(42, Holding("bitcoin", Decimal(1), Decimal(45000)))
                    for language, warning in (("ru", "устар"), ("uk", "застар"), ("en", "stale")):
                        await self.callback(application, f"language:{language}")
                        for action in ("menu:market", "market:gainers", "watch:s:0", "menu:portfolio"):
                            with self.subTest(language=language, action=action):
                                await self.callback(application, action)
                                self.assertEqual(warning in request.replies[-1]["text"].lower(), not fresh)
                        await self.callback(application, "watch:s:0")
                        detail = request.replies[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
                        await self.callback(application, detail)
                        self.assertEqual(warning in request.replies[-1]["text"].lower(), not fresh)
                    self.assertEqual(bool(fresh_coins(market.cached_snapshot())), fresh)
                    alerts = application.bot_data["alert_store"]
                    with patch("rvx_bot.alert_store.time.time", return_value=(now - timedelta(hours=3)).timestamp()):
                        alerts.add(42, "bitcoin", "up", Decimal(49000), "ru")
                    bot = AsyncMock()
                    await AlertMonitor(alerts, application.bot_data["language_store"], market, bot).check_once()
                    self.assertEqual(bot.send_message.await_count, int(fresh))
                    self.assertEqual(len(calls), 1)

    async def test_sec_filings_inline_card_in_three_languages_and_one_shared_cache(self):
        from test_sec_edgar import SecCacheTests

        contact_agent = "RVX_AIBot sec-contact@example.test"
        app, request, _ = self.application(sec_user_agent=contact_agent)
        calls = []

        def respond(query):
            calls.append(query)
            return SecCacheTests.respond(query)

        create_client = httpx.AsyncClient

        def mocked_client(**kwargs):
            return create_client(transport=httpx.MockTransport(respond), **kwargs)

        async with app:
            with patch("rvx_bot.__main__.httpx.AsyncClient", side_effect=mocked_client):
                await app.post_init(app)
            client = app.bot_data["sec_reports"].client
            try:
                self.assertFalse(calls)
                for user, (language, texts) in enumerate({
                    "ru": ("Фондовый рынок", "Текущих цен акций", "Выручка", "Чистая прибыль", "Исходный 10-K"),
                    "uk": ("Фондовий ринок", "Поточних цін акцій", "Виручка", "Чистий прибуток", "Початковий 10-K"),
                    "en": ("Stock market", "Live share prices", "Revenue", "Net income", "Original 10-K"),
                }.items(), 42):
                    await self.callback(app, "language:" + language, user_id=user, chat_id=user, from_photo=True)
                    await self.tap_lesson(app, request, "menu:back", user_id=user)
                    await self.tap_lesson(app, request, "menu:stocks", user_id=user)
                    index = request.replies[-1]
                    self.assertIn(texts[0], index["caption"])
                    buttons = [btn["text"] for row in index["reply_markup"]["inline_keyboard"] for btn in row
                               if btn["callback_data"].startswith("stocks:")]
                    self.assertEqual(buttons, ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA"])
                    await self.tap_lesson(app, request, "stocks:AAPL", user_id=user)
                    card = request.replies[-1]["caption"]
                    for expected in (*texts[1:], "Apple Inc. · AAPL", "Nasdaq", "2022-09-25 → 2023-09-30",
                                     "2023-11-03", "2024-02-02", "2024-01-29", "aapl-annual.htm",
                                     "aapl-q.htm", "aapl-current.htm"):
                        self.assertIn(expected, card)
                    self.assertLessEqual(len(card.encode("utf-16-le")) // 2, 1024)
                    self.assertNotIn(contact_agent, card)
                    self.assertEqual(request.endpoints[-1], "editMessageCaption")
                    await self.tap_lesson(app, request, "menu:stocks", user_id=user)
                    await self.tap_lesson(app, request, "menu:back", user_id=user)
                    self.assertIn(COPY[language].welcome, request.replies[-1]["caption"])
                self.assertEqual(len(calls), 2)
                self.assertTrue(all(call.url.host == "data.sec.gov" and call.headers["user-agent"] == contact_agent for call in calls))
                self.assertNotIn("sendMessage", request.endpoints)
            finally:
                await app.post_shutdown(app)
                self.assertTrue(client.is_closed)

    async def test_sec_filings_without_contact_and_malformed_company_choices(self):
        app, request, _ = self.application()
        async with app:
            await app.post_init(app)
            self.assertNotIn("sec_reports", app.bot_data)
            await self.callback(app, "stocks:AAPL")
            self.assertIn("Данные SEC EDGAR пока недоступны.", request.replies[-1]["text"])
            replies = len(request.replies)
            await self.callback(app, "stocks:ZZZZ")
            self.assertEqual(len(request.replies), replies)
            await self.tap_lesson(app, request, "menu:stocks")
            await self.tap_lesson(app, request, "menu:back")
            self.assertIn(COPY["ru"].welcome, request.replies[-1]["text"])

    async def test_economic_calendar_both_origins_languages_and_pagination(self):
        from datetime import datetime, timedelta, timezone

        from rvx_bot.macro_calendar import SourceData
        from rvx_bot.macro_copy import CALENDAR_COPY
        from rvx_bot.macro_sources import BLS_ICS, EASTERN, FED_CALENDAR, Period, Release

        app, request, _ = self.application()
        now = datetime.now(timezone.utc)
        first = (now + timedelta(days=1)).astimezone(EASTERN)
        second = (now + timedelta(days=10)).astimezone(EASTERN)
        data = {
            "BLS": SourceData((
                Release("cpi", first.date(), first, BLS_ICS, Period(2027, month=1)),
                Release("ppi", second.date(), second, BLS_ICS, Period(2027, month=1)),
            ), now, stale=True),
            "BEA": SourceData(issue=503),
            "FOMC": SourceData((Release(
                "fomc", (first + timedelta(days=1)).date(), None, FED_CALENDAR, meeting_start=first.date(),
            ),), now),
        }
        calendar = Mock(cached=Mock(return_value=data), snapshot=AsyncMock())
        app.bot_data["macro_calendar"] = calendar
        async with app:
            for user, (language, origin, section) in enumerate((
                ("ru", "gainers", "Крипторынок"), ("uk", "stocks", "Фондовий ринок"),
                ("en", "overview", "Crypto market"),
            ), 42):
                copy = CALENDAR_COPY[language]
                await self.callback(app, "language:" + language, user_id=user, chat_id=user, from_photo=True)
                parent = "menu:stocks" if origin == "stocks" else "market:" + origin
                await self.callback(app, parent, user_id=user, chat_id=user, from_photo=True)
                calendar.cached.return_value = data
                for action, expected in (
                    (f"macro:{origin}:open", copy.seven),
                    (f"macro:{origin}:30:0", "1/2"),
                    (f"macro:{origin}:30:1", "2/2"),
                    (f"macro:{origin}:info:30:1", copy.sources),
                    (f"macro:{origin}:30:1", "2/2"),
                    (f"macro:{origin}:back", section),
                ):
                    await self.tap_lesson(app, request, action, user_id=user)
                    caption = request.replies[-1]["caption"]
                    self.assertIn(expected, caption)
                    self.assertEqual(request.replies[-1]["message_id"], 10)
                    self.assertEqual(request.endpoints[-1], "editMessageCaption")
                    if action.endswith(":open"):
                        calendar.cached.return_value = None  # Simulate the shared cache expiring after opening.
                        for phrase in (copy.title, copy.warning, "BLS, BEA", copy.tentative, copy.unknown_time,
                                       "UTC", copy.kyiv, BLS_ICS, FED_CALENDAR):
                            self.assertIn(phrase, caption)
                        self.assertNotIn("PPI", caption)
                    elif ":info:" in action:
                        self.assertIn(copy.updated, caption)
                        self.assertIn(copy.error, caption)
                        self.assertIn("HTTP 503", caption)
                        self.assertIn(copy.stale, caption)
                    elif action.endswith(":30:1"):
                        self.assertIn("PPI", caption)
                        self.assertLessEqual(len(caption.encode("utf-16-le")) // 2, 1024)
        self.assertNotIn("sendMessage", request.endpoints)
        self.assertEqual(calendar.cached.call_count, 3)
        calendar.snapshot.assert_not_awaited()

    async def test_macro_alert_preferences_are_opt_in_localized_and_return_to_calendar(self):
        from rvx_bot.macro_alert_copy import MACRO_ALERT_COPY

        app, request, _ = self.application()
        calendar = Mock(cached=Mock(return_value={}), snapshot=AsyncMock())
        app.bot_data["macro_calendar"] = calendar
        async with app:
            store = app.bot_data["macro_alert_store"]
            for user_id, language in ((41, "ru"), (42, "uk"), (43, "en")):
                copy = MACRO_ALERT_COPY[language]
                app.bot_data["language_store"].set(user_id, language)
                await self.callback(app, "macro:stocks:open", user_id=user_id, chat_id=user_id, from_photo=True)
                await self.tap_lesson(app, request, "macro:stocks:30:0", user_id=user_id)
                await self.tap_lesson(app, request, "macroalert:stocks:30:0:open", user_id=user_id)
                panel = request.replies[-1]
                self.assertIn(copy.button, panel["caption"])
                self.assertIn(copy.empty, panel["caption"])
                self.assertEqual(
                    [row[0]["text"] for row in panel["reply_markup"]["inline_keyboard"][:7]],
                    [f"⬜ {label}" for label in copy.categories],
                )
                await self.tap_lesson(app, request, "macroalert:stocks:30:0:on:cpi", user_id=user_id)
                await self.callback(
                    app, "macroalert:stocks:30:0:on:cpi", user_id=user_id, chat_id=user_id, from_photo=True,
                )
                await self.tap_lesson(app, request, "macroalert:stocks:30:0:on:fomc", user_id=user_id)
                self.assertEqual(store.subscriptions(user_id), {"cpi", "fomc"})
                self.assertIn(copy.categories[-1], request.replies[-1]["caption"])
                await self.tap_lesson(app, request, "macroalert:stocks:30:0:off:cpi", user_id=user_id)
                self.assertEqual(store.subscriptions(user_id), {"fomc"})
                await self.tap_lesson(app, request, "macro:stocks:30:0", user_id=user_id)
                self.assertEqual(request.endpoints[-1], "editMessageCaption")
                self.assertEqual(request.replies[-1]["message_id"], 10)
                await self.tap_lesson(app, request, "macroalert:stocks:30:0:open", user_id=user_id)
                await self.tap_lesson(app, request, "macroalert:stocks:30:0:clear", user_id=user_id)
                self.assertIn(copy.empty, request.replies[-1]["caption"])
                self.assertFalse(store.subscriptions(user_id))
            await self.callback(app, "macroalert:stocks:30:0:on:pce", user_id=41, chat_id=42, from_photo=True)
            self.assertFalse(store.active_categories())
        self.assertEqual(calendar.cached.call_count, 3)
        calendar.snapshot.assert_not_awaited()
        self.assertNotIn("sendMessage", request.endpoints)

    async def test_loading_economic_calendar_does_not_hold_start_or_help_and_back_wins(self):
        from rvx_bot.macro_copy import CALENDAR_COPY

        app, request, _ = self.application()
        started, release = asyncio.Event(), asyncio.Event()

        async def slow_snapshot():
            started.set()
            await release.wait()
            return {}

        app.bot_data["macro_calendar"] = Mock(cached=Mock(return_value=None), snapshot=slow_snapshot)
        async with app:
            await app.start()
            try:
                await self.callback(app, "macro:stocks:open", from_photo=True)
                await asyncio.wait_for(started.wait(), timeout=1)
                self.assertIn(CALENDAR_COPY["ru"].loading, request.replies[-1]["caption"])
                await asyncio.wait_for(self.command(app, "/help"), timeout=1)
                self.assertIn("/settings", request.replies[-1]["text"])
                await asyncio.wait_for(self.command(app, "/start"), timeout=1)
                self.assertIn(COPY["ru"].welcome, request.replies[-1]["caption"])
                await self.callback(app, "macro:stocks:back", from_photo=True)
                self.assertIn("Фондовый рынок", request.replies[-1]["caption"])
            finally:
                release.set()
                await app.stop()
        self.assertIn("Фондовый рынок", request.replies[-1]["caption"])

    async def test_market_without_configured_key_shows_unavailable_and_goes_back(self):
        application, request, _ = self.application()
        async with application:
            await application.post_init(application)
            self.assertNotIn("market_data", application.bot_data)
            await self.callback(application, "menu:market")
            self.assertIn("Рыночные данные пока недоступны.", request.replies[-1]["text"])
            await self.tap_lesson(application, request, "menu:back")
            self.assertIn(COPY["ru"].welcome, request.replies[-1]["text"])

    async def test_resource_library_links_and_back_navigation_in_all_languages(self):
        application, request, _ = self.application()
        explainer = AsyncMock()
        application.bot_data["news_explainer"] = explainer
        categories = {
            "market": (
                ("Рынок и аналитика", "Ринок та аналітика", "Markets and analytics"),
                ("рыночная капитализация", "ринкова капіталізація", "market capitalization"),
                {"CoinGecko": "https://www.coingecko.com/", "DefiLlama": "https://defillama.com/"},
            ),
            "blockchain": (
                ("Блокчейн", "Блокчейн", "Blockchain"),
                ("комиссии сети", "комісії мережі", "network fees"),
                {"Mempool.space": "https://mempool.space/", "Etherscan": "https://etherscan.io/"},
            ),
            "economy": (
                ("Экономика и фондовый рынок", "Економіка та фондовий ринок", "Economy and stock market"),
                ("инфляцию", "інфляція", "inflation"),
                {
                    "FRED": "https://fred.stlouisfed.org/",
                    "Federal Reserve (FOMC)": "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
                    "SEC EDGAR": "https://www.sec.gov/search-filings",
                },
            ),
            "learning": (
                ("Обучение", "Навчання", "Learning"),
                ("кошельки и безопасность", "гаманці та безпека", "wallets, and security"),
                {
                    "Bitcoin.org": "https://bitcoin.org/en/how-it-works",
                    "Ethereum.org": "https://ethereum.org/learn/",
                },
            ),
        }

        async with application:
            for index, language in enumerate(("ru", "uk", "en")):
                with self.subTest(language=language):
                    user_id = 42 + index
                    photo = language != "en"
                    field = "caption" if photo else "text"
                    await self.callback(
                        application, f"language:{language}", user_id=user_id, chat_id=user_id, from_photo=photo,
                    )
                    await self.tap_lesson(application, request, "menu:back", user_id=user_id)
                    await self.tap_lesson(application, request, "menu:resources", user_id=user_id)
                    cover = request.replies[-1]
                    self.assertIn(SECTION_LABELS[language]["resources"], cover[field])
                    self.assertEqual(
                        [row[0]["callback_data"] for row in cover["reply_markup"]["inline_keyboard"]],
                        [f"resources:{key}" for key in categories] + ["menu:back"],
                    )
                    for key, (titles, descriptions, sites) in categories.items():
                        self.assertEqual(self.lesson_button(request, f"resources:{key}")["text"], titles[index])
                        await self.tap_lesson(application, request, f"resources:{key}", user_id=user_id)
                        page = request.replies[-1]
                        self.assertIn(titles[index], page[field])
                        self.assertIn(descriptions[index], page[field])
                        self.assertLessEqual(len(page[field].encode("utf-16-le")) // 2, 1024)
                        rows = page["reply_markup"]["inline_keyboard"]
                        self.assertEqual(
                            rows[:-1],
                            [[{"text": f"↗ {name}", "url": url}] for name, url in sites.items()],
                        )
                        for name in sites:
                            self.assertIn(name, page[field])
                        self.assertEqual(rows[-1], [{"text": COPY[language].back_button, "callback_data": "menu:resources"}])
                        await self.tap_lesson(application, request, "menu:resources", user_id=user_id)
                        self.assertEqual(request.replies[-1], cover)
                    await self.tap_lesson(application, request, "menu:back", user_id=user_id)
                    self.assertIn(COPY[language].welcome, request.replies[-1][field])

            replies_before = len(request.replies)
            await self.callback(application, "resources:obsolete")
            await self.callback(application, "resources:market", user_id=99, chat_id=42)
            self.assertEqual(len(request.replies), replies_before)
            self.assertTrue(all(call["message_id"] == 10 for call in request.replies))
            self.assertEqual(set(request.endpoints), {"getMe", "answerCallbackQuery", "editMessageCaption", "editMessageText"})
            explainer.explain.assert_not_awaited()

    async def test_practice_all_answers_and_retries_on_one_localized_card(self):
        application, request, _ = self.application()
        explainer = AsyncMock()
        application.bot_data["news_explainer"] = explainer
        exercises = (
            ("price", 1, ("+25%", "+25%", "+25%"), ("10 процентных пунктов", "10 відсоткових пунктів", "10 percentage points")),
            ("spot", 2, ("$19,58", "$19,58", "$19.58"), ("= $19,58", "= $19,58", "= $19.58")),
            ("average", 0, ("$110", "$110", "$110"), ("= $110 за монету", "= $110 за монету", "= $110 per coin")),
            ("funding", 0, ("Лонги платят шортам", "Лонги платять шортам", "Longs pay shorts"),
             ("держатели лонгов платят", "власники лонгів платять", "long position holders pay")),
            ("loss", 1, ("$10", "$10", "$10"), ("= $10", "= $10", "= $10")),
        )
        translations = (
            ("ru", "Выполнено заданий", "✅ Верно", "❌ Неверно", "Попробовать ещё раз"),
            ("uk", "Виконано завдань", "✅ Правильно", "❌ Неправильно", "Спробувати ще раз"),
            ("en", "Exercises completed", "✅ Correct", "❌ Incorrect", "Try again"),
        )
        async with application:
            for locale_index, (language, progress, passed, failed, retry) in enumerate(translations):
                user_id = 42 + locale_index
                await self.callback(application, "menu:quests", user_id=user_id, chat_id=user_id, locale=language, from_photo=True)
                self.assertIn(f"{progress}: 0/5", request.replies[-1]["caption"])
                for score, (key, correct, choices, solutions) in enumerate(exercises, start=1):
                    with self.subTest(language=language, exercise=key):
                        await self.tap_lesson(application, request, f"practice:open:{key}", user_id=user_id, locale=language)
                        card = request.replies[-1]
                        self.assertEqual([len(row) for row in card["reply_markup"]["inline_keyboard"]], [1, 1, 1, 1])
                        right = f"practice:answer:{key}:{correct}"
                        wrong = f"practice:answer:{key}:{(correct + 1) % 3}"
                        self.assertEqual(self.lesson_button(request, right)["text"], choices[locale_index])
                        await self.tap_lesson(application, request, wrong, user_id=user_id, locale=language)
                        self.assertIn(failed, request.replies[-1]["caption"])
                        self.assertIn(solutions[locale_index], request.replies[-1]["caption"])
                        self.assertEqual(len(application.bot_data["practice_store"].completed(user_id)), score - 1)
                        self.assertEqual(self.lesson_button(request, f"practice:open:{key}")["text"], retry)
                        for _ in range(2):
                            await self.tap_lesson(application, request, f"practice:open:{key}", user_id=user_id, locale=language)
                            await self.tap_lesson(application, request, right, user_id=user_id, locale=language)
                            self.assertIn(passed, request.replies[-1]["caption"])
                            self.assertIn(solutions[locale_index], request.replies[-1]["caption"])
                        await self.tap_lesson(application, request, "menu:quests", user_id=user_id, locale=language)
                        self.assertIn(f"{progress}: {score}/5", request.replies[-1]["caption"])
                        self.assertTrue(self.lesson_button(request, f"practice:open:{key}")["text"].startswith("✅"))
                await self.tap_lesson(application, request, "menu:back", user_id=user_id, locale=language)
                self.assertIn(COPY[language].welcome, request.replies[-1]["caption"])
            self.assertEqual(set(request.endpoints), {"getMe", "answerCallbackQuery", "editMessageCaption"})
            self.assertTrue(all(call["message_id"] == 10 for call in request.replies))
            explainer.explain.assert_not_called()

    async def test_practice_restart_language_and_profile_isolate_users_and_lesson_progress(self):
        application, request, _ = self.application()
        async with application:
            lessons = application.bot_data["lesson_store"]
            for index in (0, 1):
                lessons.mark_correct(42, "crypto", index)
            await self.callback(application, "menu:quests")
            await self.tap_lesson(application, request, "practice:open:funding")
            card = request.replies[-1]
            answer = self.lesson_button(request, "practice:answer:funding:0")["callback_data"]
            await self.callback(application, answer, user_id=99, chat_id=42, displayed=card)
            await self.callback(application, answer, user_id=99, chat_id=99)
            self.assertEqual(request.replies[-1], card)
            self.assertEqual(application.bot_data["practice_store"].completed(99), set())
            await self.tap_lesson(application, request, answer)
            self.assertEqual(lessons.answers(42), {"crypto": {0, 1}})

        restarted, request, _ = self.application()
        async with restarted:
            await self.callback(restarted, "language:uk")
            await self.callback(restarted, "menu:quests", locale="en")
            self.assertIn("Виконано завдань: 1/5", request.replies[-1]["text"])
            self.assertEqual(self.lesson_button(request, "practice:open:funding")["text"], "✅ Додатний funding")
            await self.tap_lesson(restarted, request, "menu:back")
            await self.tap_lesson(restarted, request, "menu:profile")
            self.assertIn("Виконано завдань: 1/5", request.replies[-1]["text"])
            self.assertIn("Пройдено уроків: 1/15", request.replies[-1]["text"])
            await self.callback(restarted, "menu:profile", user_id=99, chat_id=99, locale="en")
            self.assertIn("Exercises completed: 0/5", request.replies[-1]["text"])
            self.assertIn("Lessons completed: 0/15", request.replies[-1]["text"])

    def lesson_button(self, request, action):
        keyboard = request.replies[-1]["reply_markup"]["inline_keyboard"]
        return next(
            button for row in keyboard for button in row
            if "callback_data" in button
            and (button["callback_data"] == action or button["callback_data"].endswith(f":{action}"))
        )

    async def tap_lesson(self, application, request, action, *, user_id=42, locale="ru"):
        card = request.replies[-1]
        await self.callback(
            application, self.lesson_button(request, action)["callback_data"], user_id=user_id, chat_id=user_id,
            locale=locale, from_photo="caption" in card, displayed=card,
        )

    async def test_all_modules_use_one_card_in_all_three_languages(self):
        application, request, _ = self.application()
        explainer = AsyncMock()
        application.bot_data["news_explainer"] = explainer
        async with application:
            for user_id, locale in enumerate(("ru", "uk", "en"), start=42):
                copy = COURSE_COPY[locale]
                with self.subTest(locale=locale):
                    await self.callback(
                        application, "menu:lessons", user_id=user_id, chat_id=user_id, locale=locale, from_photo=True,
                    )
                    self.assertIn(copy.choose, request.replies[-1]["caption"])
                    self.assertEqual(set(MODULES), {"crypto", "trading", "stocks"})
                    for module_id, module in MODULES.items():
                        self.assertEqual(len(module.lessons), 5)
                        self.assertEqual(self.lesson_button(request, f"module:{module_id}")["text"],
                                         f"{module.titles[locale]} · 0/5")
                        await self.tap_lesson(application, request, f"module:{module_id}", user_id=user_id, locale=locale)
                        self.assertIn(copy.progress.format(done=0, total=5), request.replies[-1]["caption"])
                        for done, (key, lesson) in enumerate(module.lessons.items(), start=1):
                            localized = lesson.text[locale]
                            await self.tap_lesson(application, request, f"open:{key}", user_id=user_id, locale=locale)
                            self.assertIn(escape(localized.title), request.replies[-1]["caption"])
                            self.assertIn(escape(localized.explanation), request.replies[-1]["caption"])
                            self.assertIn(escape(localized.example), request.replies[-1]["caption"])
                            await self.tap_lesson(application, request, "quiz", user_id=user_id, locale=locale)
                            self.assertEqual(len(localized.questions), 2)
                            for number, (question, right) in enumerate(zip(localized.questions, lesson.correct), start=1):
                                current = request.replies[-1]
                                self.assertIn(escape(question.text), current["caption"])
                                keyboard = current["reply_markup"]["inline_keyboard"]
                                self.assertEqual([row[0]["text"] for row in keyboard[:3]], [
                                    f"{index}. {choice}" for index, choice in enumerate(question.choices, start=1)
                                ])
                                await self.tap_lesson(application, request, f"answer:{right}", user_id=user_id, locale=locale)
                                self.assertIn(escape(question.explanation), request.replies[-1]["caption"])
                                action = "next" if number == 1 else "finish"
                                await self.tap_lesson(application, request, action, user_id=user_id, locale=locale)
                            self.assertIn(copy.progress.format(done=done, total=5), request.replies[-1]["caption"])
                            await self.tap_lesson(application, request, "catalog", user_id=user_id, locale=locale)
                            self.assertEqual(self.lesson_button(request, f"open:{key}")["text"], f"✅ {localized.title}")
                        first = next(iter(module.lessons))
                        await self.tap_lesson(application, request, f"open:{first}", user_id=user_id, locale=locale)
                        await self.tap_lesson(application, request, "quiz", user_id=user_id, locale=locale)
                        self.assertIn(copy.question.format(current=1, total=2), request.replies[-1]["caption"])
                        await self.tap_lesson(application, request, "read", user_id=user_id, locale=locale)
                        await self.tap_lesson(application, request, "catalog", user_id=user_id, locale=locale)
                        await self.tap_lesson(application, request, "modules", user_id=user_id, locale=locale)
                        self.assertTrue(self.lesson_button(request, f"module:{module_id}")["text"].endswith("5/5"))
                    await self.tap_lesson(application, request, "exit", user_id=user_id, locale=locale)
                    self.assertIn(COPY[locale].welcome, request.replies[-1]["caption"])
        self.assertEqual(set(request.endpoints), {"getMe", "answerCallbackQuery", "editMessageCaption"})
        self.assertTrue(all(len(reply["caption"].encode("utf-16-le")) // 2 <= 1024 for reply in request.replies))
        explainer.explain.assert_not_awaited()

    async def test_stock_lessons_preserve_previous_modules_and_resume_after_restart(self):
        # Start with rows written in the pre-stock schema and with the original lesson IDs.
        legacy = {"crypto": {0, 1}, "trade_spot": {0, 1}, "trade_funding": {0}}
        store = LessonStore(self.db)
        store.initialize()
        for lesson_id, answers in legacy.items():
            for answer in answers:
                store.mark_correct(42, lesson_id, answer)
        application, request, _ = self.application()
        async with application:
            await self.callback(application, "menu:lessons", from_photo=True)
            for module, result in (("crypto", "1/5"), ("trading", "1/5"), ("stocks", "0/5")):
                self.assertTrue(self.lesson_button(request, f"module:{module}")["text"].endswith(result))
            for action in ("module:stocks", "open:stock_shares", "quiz", "answer:0"):
                await self.tap_lesson(application, request, action)
            self.assertIn(COURSE_COPY["ru"].incorrect, request.replies[-1]["caption"])
            self.assertEqual(store.answers(42), legacy)
            await self.tap_lesson(application, request, "retry")
            await self.tap_lesson(application, request, "answer:1")
            self.assertEqual(store.answers(42), {**legacy, "stock_shares": {0}})

        restarted, request, _ = self.application()
        async with restarted:
            await self.callback(restarted, "language:uk")
            await self.callback(restarted, "menu:lessons", locale="en")
            for action in ("module:stocks", "open:stock_shares", "quiz"):
                await self.tap_lesson(restarted, request, action)
            self.assertIn("Запитання 2/2", request.replies[-1]["text"])
            for action in ("answer:2", "finish", "catalog", "modules"):
                await self.tap_lesson(restarted, request, action)
            self.assertIn("Основи фондового ринку · 1/5", self.lesson_button(request, "module:stocks")["text"])
            await self.tap_lesson(restarted, request, "exit")
            await self.tap_lesson(restarted, request, "menu:profile")
            profile = request.replies[-1]["text"]
            for expected in (
                "Пройдено уроків: 3/15", "Завершено модулів: 0/3", "Основи криптовалют · 1/5",
                "Основи торгівлі · 1/5", "Основи фондового ринку · 1/5",
            ):
                self.assertIn(expected, profile)
            self.assertEqual(store.answers(42), {**legacy, "stock_shares": {0, 1}})
            await self.callback(restarted, "menu:profile", user_id=51, chat_id=51, locale="en")
            self.assertIn("Stock market basics · 0/5", request.replies[-1]["text"])
            self.assertNotIn("sendMessage", request.endpoints)

    async def test_lessons_retry_and_restore_partial_progress_after_restart_and_language_change(self):
        application, request, _ = self.application()
        async with application:
            await self.callback(application, "menu:lessons")
            await self.tap_lesson(application, request, "module:crypto")
            await self.tap_lesson(application, request, "open:crypto")
            await self.tap_lesson(application, request, "quiz")
            stale = self.lesson_button(request, "answer:0")["callback_data"]
            await self.tap_lesson(application, request, "answer:2")
            self.assertIn(COURSE_COPY["ru"].incorrect, request.replies[-1]["text"])
            self.assertIn(LESSONS["crypto"].text["ru"].questions[0].explanation, request.replies[-1]["text"])
            self.assertEqual(application.bot_data["lesson_store"].answers(42), {})
            await self.callback(application, stale)
            self.assertEqual(request.endpoints[-1], "answerCallbackQuery")
            await self.tap_lesson(application, request, "retry")
            await self.tap_lesson(application, request, "answer:0")
            self.assertEqual(application.bot_data["lesson_store"].answers(42), {"crypto": {0}})

            await self.callback(application, "menu:lessons", user_id=51, chat_id=51)
            self.assertTrue(self.lesson_button(request, "module:crypto")["text"].endswith("0/5"))
            self.assertEqual(application.bot_data["lesson_store"].answers(51), {})

        restarted, request, _ = self.application()
        async with restarted:
            await self.callback(restarted, "language:uk")
            await self.callback(restarted, "menu:lessons")
            await self.tap_lesson(restarted, request, "module:crypto")
            self.assertIn("Прогрес: 0/5", request.replies[-1]["text"])
            await self.tap_lesson(restarted, request, "open:crypto")
            await self.tap_lesson(restarted, request, "quiz")
            self.assertIn("Запитання 2/2", request.replies[-1]["text"])
            await self.tap_lesson(restarted, request, "answer:1")
            await self.tap_lesson(restarted, request, "finish")
            self.assertIn("Прогрес: 1/5", request.replies[-1]["text"])
            await self.tap_lesson(restarted, request, "catalog")
            self.assertTrue(self.lesson_button(request, "open:crypto")["text"].startswith("✅"))

            await self.callback(restarted, "menu:lessons", user_id=51, chat_id=51)
            self.assertTrue(self.lesson_button(request, "module:crypto")["text"].endswith("0/5"))
        self.assertNotIn("sendMessage", request.endpoints)

    async def test_trading_progress_is_independent_and_preserves_legacy_answers_after_restart(self):
        application, request, _ = self.application()
        legacy = {"crypto": {0, 1}, "blockchain": {0}}
        async with application:
            store = application.bot_data["lesson_store"]
            for lesson_id, questions in legacy.items():
                for question in questions:
                    store.mark_correct(42, lesson_id, question)
            await self.callback(application, "menu:lessons")
            self.assertEqual(self.lesson_button(request, "module:crypto")["text"], "Основы криптовалют · 1/5")
            self.assertEqual(self.lesson_button(request, "module:trading")["text"], "Основы торговли · 0/5")
            await self.tap_lesson(application, request, "module:trading")
            await self.tap_lesson(application, request, "open:trade_spot")
            await self.tap_lesson(application, request, "quiz")
            await self.tap_lesson(application, request, "answer:1")
            self.assertEqual(store.answers(42), {**legacy, "trade_spot": {0}})

        restarted, request, _ = self.application()
        async with restarted:
            await self.callback(restarted, "language:uk")
            await self.callback(restarted, "menu:lessons", locale="en")
            await self.tap_lesson(restarted, request, "module:trading")
            await self.tap_lesson(restarted, request, "open:trade_spot")
            await self.tap_lesson(restarted, request, "quiz")
            self.assertIn("Запитання 2/2", request.replies[-1]["text"])
            await self.tap_lesson(restarted, request, "answer:0")
            self.assertIn(COURSE_COPY["uk"].incorrect, request.replies[-1]["text"])
            await self.tap_lesson(restarted, request, "retry")
            await self.tap_lesson(restarted, request, "answer:2")
            await self.tap_lesson(restarted, request, "finish")
            self.assertIn("Прогрес: 1/5", request.replies[-1]["text"])
            await self.tap_lesson(restarted, request, "catalog")
            await self.tap_lesson(restarted, request, "modules")
            self.assertEqual(self.lesson_button(request, "module:trading")["text"], "Основи торгівлі · 1/5")
            self.assertEqual(self.lesson_button(request, "module:crypto")["text"], "Основи криптовалют · 1/5")
            await self.tap_lesson(restarted, request, "module:crypto")
            self.assertTrue(self.lesson_button(request, "open:crypto")["text"].startswith("✅"))
            self.assertTrue(self.lesson_button(request, "open:blockchain")["text"].startswith("○"))
            await self.tap_lesson(restarted, request, "open:blockchain")
            await self.tap_lesson(restarted, request, "quiz")
            self.assertIn("Запитання 2/2", request.replies[-1]["text"])

            await self.callback(restarted, "menu:lessons", user_id=51, chat_id=51)
            for module in MODULES:
                self.assertTrue(self.lesson_button(request, f"module:{module}")["text"].endswith("0/5"))
            self.assertEqual(restarted.bot_data["lesson_store"].answers(42), {**legacy, "trade_spot": {0, 1}})
        self.assertNotIn("sendMessage", request.endpoints)

    async def test_news_remains_automatic_while_a_lesson_question_is_open(self):
        calls = []

        def gemini(request):
            calls.append(json.loads(request.content)["contents"][0]["parts"][0]["text"])
            return gemini_response("Событие", "Контекст", "Детали")

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await application.start()
            try:
                await self.callback(application, "menu:lessons", from_photo=True)
                await self.tap_lesson(application, request, "module:trading")
                await self.tap_lesson(application, request, "open:trade_funding")
                await self.tap_lesson(application, request, "quiz")
                await self.message(application, "Новость во время урока")
            finally:
                await application.stop()
        self.assertEqual(calls, ["Новость во время урока"])
        self.assertIn("Что произошло", request.replies[-1]["text"])
        self.assertEqual(application.bot_data["lesson_store"].answers(42), {})

    def calculator_card(self, request, user_id=42):
        return next(
            reply for reply in reversed(request.replies)
            if reply.get("chat_id") == user_id and any(
                button.get("callback_data", "").startswith("calc:")
                for row in reply.get("reply_markup", {}).get("inline_keyboard", []) for button in row
            )
        )

    def calculator_button(self, request, action, user_id=42):
        keyboard = self.calculator_card(request, user_id)["reply_markup"]["inline_keyboard"]
        return next(
            button for row in keyboard for button in row
            if "callback_data" in button
            and (button["callback_data"] == action or button["callback_data"].endswith(f":{action}"))
        )

    async def tap_calculator(self, application, request, action, user_id=42):
        card = self.calculator_card(request, user_id)
        button = self.calculator_button(request, action, user_id)
        await self.callback(
            application, button["callback_data"], user_id=user_id, chat_id=user_id,
            from_photo="caption" in card, displayed=card,
        )

    async def enter_calculator_number(self, application, request, number, user_id=42):
        for digit in number:
            action = "decimal" if digit in ".," else digit
            await self.tap_calculator(application, request, action, user_id)
        await self.tap_calculator(application, request, "next", user_id)

    async def test_risk_calculator_three_languages_and_optional_inputs_in_the_same_card(self):
        application, request, _ = self.application()
        explainer = AsyncMock()
        application.bot_data["news_explainer"] = explainer
        examples = {
            "ru": ("Управление риском", "Количество монет: 2", "Чистая прибыль при тейке, USD: +20", "проскальзывания"),
            "uk": ("Управління ризиком", "Кількість монет: 2", "Чистий прибуток за тейком, USD: +20", "прослизання"),
            "en": ("Risk management", "Coin quantity: 2", "Net profit at take-profit, USD: +20", "slippage"),
        }
        async with application:
            for user_id, (lang, expected) in enumerate(examples.items(), 42):
                with self.subTest(language=lang):
                    await self.callback(
                        application, f"language:{lang}", user_id=user_id, chat_id=user_id, from_photo=True,
                    )
                    await self.callback(
                        application, "menu:calculator", user_id=user_id, chat_id=user_id, from_photo=True, locale="en",
                    )
                    title = expected[0]
                    self.assertEqual(self.calculator_button(request, "risk", user_id)["text"], title)
                    await self.tap_calculator(application, request, "risk", user_id)
                    for value in ("1000", "1", "100", "95", "110"):
                        await self.enter_calculator_number(application, request, value, user_id)
                    await self.tap_calculator(application, request, "skip", user_id)
                    await self.tap_calculator(application, request, "next", user_id)
                    card = self.calculator_card(request, user_id)
                    for line in (*expected, "Risk/Reward: 1:2"):
                        self.assertIn(line, card["caption"])
                    self.assertEqual(self.calculator_button(request, "again", user_id)["text"], COPY[lang].back_button)
                    await self.tap_calculator(application, request, "again", user_id)
                    for operation in ("change", "spot", "average", "risk"):
                        self.assertIn("calc:", self.calculator_button(request, operation, user_id)["callback_data"])
            self.assertNotIn("sendMessage", request.endpoints)
            self.assertTrue(all(call["message_id"] == 10 for call in request.replies))
            explainer.explain.assert_not_awaited()

    async def test_risk_calculator_validates_stop_take_profit_and_fees_then_allows_skipping(self):
        application, request, _ = self.application()
        async with application:
            await self.callback(application, "menu:calculator", locale="en", from_photo=True)
            await self.tap_calculator(application, request, "risk")
            for value in ("1000", "5", "100"):
                await self.enter_calculator_number(application, request, value)

            await self.enter_calculator_number(application, request, "100")
            self.assertIn("below the entry", request.replies[-1]["caption"])
            self.assertIn(CALCULATOR_COPY["en"].invalid, request.replies[-1]["caption"])
            for _ in range(3):
                await self.tap_calculator(application, request, "delete")
            await self.enter_calculator_number(application, request, "99")

            await self.enter_calculator_number(application, request, "90")
            self.assertIn("above the entry", request.replies[-1]["caption"])
            self.assertIn(CALCULATOR_COPY["en"].invalid, request.replies[-1]["caption"])
            await self.tap_calculator(application, request, "skip")
            await self.tap_calculator(application, request, "back")
            self.assertIn("Current value: —", request.replies[-1]["caption"])
            await self.tap_calculator(application, request, "skip")

            await self.enter_calculator_number(application, request, "100")
            self.assertIn(CALCULATOR_COPY["en"].invalid, request.replies[-1]["caption"])
            await self.tap_calculator(application, request, "skip")
            await self.tap_calculator(application, request, "skip")
            result = request.replies[-1]["caption"]
            for expected in ("Risk budget, USD: 50", "Coin quantity: 10", "Loss if the stop fills, USD: 10",
                             "The deposit limits the position size."):
                self.assertIn(expected, result)
            self.assertNotIn("Risk/Reward", result)

    async def test_risk_calculator_displays_net_loss_when_take_is_above_entry_but_fees_consume_it(self):
        application, request, _ = self.application()
        async with application:
            await self.callback(application, "menu:calculator", locale="en")
            await self.tap_calculator(application, request, "risk")
            for value in ("1000", "1", "100", "95", "101", "1", "1"):
                await self.enter_calculator_number(application, request, value)
            result = request.replies[-1]["text"]
            self.assertIn("Coin quantity: 1.438848920863", result)
            self.assertIn("Net profit at take-profit, USD: ≈−", result)
            self.assertIn("The take-profit produces no net profit after fees.", result)
            self.assertNotIn("Risk/Reward", result)

    async def test_calculator_price_and_spot_sessions_are_isolated_and_localized(self):
        application, request, _ = self.application()
        explainer = AsyncMock()
        application.bot_data["news_explainer"] = explainer
        async with application:
            await self.callback(application, "menu:calculator", from_photo=True)
            self.assertIn("🧮 Калькулятор", request.replies[-1]["caption"])
            await self.tap_calculator(application, request, "change")
            await self.callback(application, "menu:calculator", user_id=51, chat_id=51, from_photo=True, locale="en")
            self.assertIn("🧮 Calculator", request.replies[-1]["caption"])
            await self.tap_calculator(application, request, "spot", 51)
            self.assertEqual(self.calculator_button(request, "decimal")["text"], ",")
            self.assertEqual(self.calculator_button(request, "decimal", 51)["text"], ".")
            self.assertEqual(self.calculator_button(request, "next")["text"], "Далее")
            self.assertEqual(self.calculator_button(request, "next", 51)["text"], "Next")
            await asyncio.gather(
                self.enter_calculator_number(application, request, "0,80"),
                self.enter_calculator_number(application, request, "100", 51),
            )
            await self.enter_calculator_number(application, request, "110", 51)
            await self.enter_calculator_number(application, request, "1.00")
            price = request.replies[-1]["caption"]
            self.assertIn("Абсолютное изменение: +0,2", price)
            self.assertIn("Изменение в процентах: +25%", price)
            self.assertEqual(request.replies[-1]["reply_markup"]["inline_keyboard"][0][0]["text"], "Рассчитать ещё")
            for value in ("2", "0,1", "0.1"):
                await self.enter_calculator_number(application, request, value, 51)
            spot = request.replies[-1]["caption"]
            for expected in (
                "Purchase cost including fee: 200.2", "Sale proceeds after fee: 219.78",
                "Total fees: 0.42", "Net profit or loss: +19.58",
                "Return on total purchase cost: ≈+9.78%", "Fees are calculated in the same currency as the prices.",
            ):
                self.assertIn(expected, spot)
            self.assertEqual(request.replies[-1]["reply_markup"]["inline_keyboard"][0][0]["text"], "Calculate again")
        self.assertNotIn("sendMessage", request.endpoints)
        for user_id in (42, 51):
            session = application.user_data[user_id]["calculator_input"]
            self.assertEqual((session.values, session.buffer), ([], ""))
        explainer.explain.assert_not_awaited()

    async def test_calculator_ukrainian_average_stays_in_photo_and_caps_purchase_count(self):
        application, request, _ = self.application()
        async with application:
            await self.callback(application, "menu:calculator", from_photo=True, locale="uk")
            self.assertIn("Середня ціна купівлі", str(request.replies[-1]["reply_markup"]))
            await self.tap_calculator(application, request, "average")
            self.assertEqual(self.calculator_button(request, "next")["text"], "Далі")
            with patch("rvx_bot.calculator_handlers.MAX_PURCHASES", 2):
                await self.enter_calculator_number(application, request, "100")
                await self.enter_calculator_number(application, request, "2")
                self.assertIn("Додано покупок: 1 із 2.", request.replies[-1]["caption"])
                await self.tap_calculator(application, request, "add")
                await self.enter_calculator_number(application, request, "130")
                await self.enter_calculator_number(application, request, "1")
                self.assertIn("Додано покупок: 2 із 2.", request.replies[-1]["caption"])
                actions = [
                    button["callback_data"].rsplit(":", 1)[-1]
                    for row in request.replies[-1]["reply_markup"]["inline_keyboard"] for button in row
                ]
                self.assertNotIn("add", actions)
                self.assertIn("result", actions)
                await self.tap_calculator(application, request, "result")
            for expected in ("Сума покупок: 330", "Усього монет: 3", "Середньозважена ціна: 110", "Комісії не враховано."):
                self.assertIn(expected, request.replies[-1]["caption"])
            await self.tap_calculator(application, request, "again")
            self.assertIn("Вибери, що порахувати", request.replies[-1]["caption"])
            await self.tap_calculator(application, request, "exit")
            self.assertIn(COPY["uk"].welcome, request.replies[-1]["caption"])
        self.assertNotIn("sendMessage", request.endpoints)
        self.assertNotIn("calculator_input", application.user_data[42])

    async def test_calculator_invalid_input_back_cancel_and_commands(self):
        application, request, _ = self.application()
        async with application:
            await self.callback(application, "menu:calculator", from_photo=True)
            await self.tap_calculator(application, request, "change")
            await self.enter_calculator_number(application, request, "0")
            self.assertIn("Проверь значение", request.replies[-1]["caption"])
            await self.tap_calculator(application, request, "delete")
            self.assertIn("Текущее значение: —", request.replies[-1]["caption"])
            for action in ("decimal", "8", "9", "delete", "0"):
                await self.tap_calculator(application, request, action)
            self.assertIn("Текущее значение: 0,80", request.replies[-1]["caption"])
            await self.tap_calculator(application, request, "next")
            await self.tap_calculator(application, request, "back")
            self.assertIn("Текущее значение: 0,80", request.replies[-1]["caption"])
            await self.tap_calculator(application, request, "next")
            await self.enter_calculator_number(application, request, "0,60")
            self.assertIn("Изменение в процентах: −25%", request.replies[-1]["caption"])
            await self.tap_calculator(application, request, "again")
            await self.tap_calculator(application, request, "spot")
            await self.tap_calculator(application, request, "1")
            await self.tap_calculator(application, request, "cancel")
            self.assertIn("Расчёт отменён.", request.replies[-1]["caption"])
            self.assertEqual(application.user_data[42]["calculator_input"].values, [])
            await self.tap_calculator(application, request, "spot")
            await self.command(application, "/help")
            self.assertNotIn("calculator_input", application.user_data[42])
            await self.callback(application, "menu:calculator", from_photo=True)
            await self.tap_calculator(application, request, "spot")
            await self.command(application, "/start")
            self.assertNotIn("calculator_input", application.user_data[42])
            self.assertIn(COPY["ru"].welcome, request.replies[-1]["caption"])

    async def test_calculator_ignores_stale_buttons_switches_language_and_never_intercepts_news(self):
        calls = []

        def gemini(request):
            calls.append(json.loads(request.content)["contents"][0]["parts"][0]["text"])
            return gemini_response("Событие", "Контекст", "Детали")

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await application.start()
            try:
                await self.callback(application, "calc:change", from_photo=True)
                self.assertEqual(request.replies, [])
                await self.callback(application, "menu:calculator", from_photo=True)
                await self.tap_calculator(application, request, "change")
                stale = self.calculator_button(request, "next")["callback_data"]
                await self.enter_calculator_number(application, request, "100")
                replies_before = len(request.replies)
                await self.callback(application, stale, from_photo=True)
                self.assertEqual(len(request.replies), replies_before)
                self.assertEqual(request.endpoints[-1], "answerCallbackQuery")
                await self.message(application, "Новость во время расчёта")
                self.assertEqual(application.user_data[42]["calculator_input"].values, [100])
                await self.callback(application, "language:uk", from_photo=True)
                self.assertNotIn("calculator_input", application.user_data[42])
                await self.callback(application, stale, from_photo=True)
                self.assertEqual(request.endpoints[-1], "answerCallbackQuery")
                await self.callback(application, "menu:calculator", from_photo=True, locale="en")
                await self.tap_calculator(application, request, "change")
                self.assertIn("Поточне значення: —", request.replies[-1]["caption"])
                self.assertEqual(self.calculator_button(request, "next")["text"], "Далі")
                await self.message(application, "Ще одна новина під час розрахунку")
            finally:
                await application.stop()
        self.assertEqual(calls, [
            "Новость во время расчёта", "Ще одна новина під час розрахунку",
        ])

    async def test_calculator_uses_one_replacement_message_if_the_old_card_is_missing(self):
        application, request, _ = self.application()
        perform = request.do_request

        async def telegram(url, method, request_data=None, **timeouts):
            if url.endswith("/editMessageCaption"):
                raise BadRequest("Message to edit not found")
            return await perform(url, method, request_data, **timeouts)

        with patch.object(request, "do_request", side_effect=telegram):
            async with application:
                await self.callback(application, "menu:calculator", from_photo=True)
                self.assertIn("Калькулятор", request.replies[-1]["text"])
                await self.tap_calculator(application, request, "change")
                await self.enter_calculator_number(application, request, "100")
                self.assertEqual(request.endpoints[-1], "editMessageText")
                await self.enter_calculator_number(application, request, "75")
                self.assertIn("Изменение в процентах: −25%", request.replies[-1]["text"])
        self.assertEqual(request.endpoints.count("sendMessage"), 1)

    async def test_save_actual_news_response_and_open_it_after_restart(self):
        source = "https://www.iana.org/help/example-domains"
        calls = []

        def gemini(request):
            calls.append(request)
            payload = gemini_response("Текст для заголовка", "Контекст", "Подробности").json()
            payload["candidates"][0]["urlContextMetadata"] = {"urlMetadata": [{
                "retrievedUrl": source, "urlRetrievalStatus": "URL_RETRIEVAL_STATUS_SUCCESS",
            }]}
            return httpx.Response(200, json=payload)

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await application.start()
            with patch("rvx_bot.news_urls._host_verdict", return_value="public"):
                try:
                    await self.message(application, source)
                finally:
                    await application.stop()
            answer = request.replies[-1]
            self.assertIn(source, answer["text"])
            self.assertEqual(answer["reply_markup"]["inline_keyboard"][0][0], {
                "text": BOOKMARK_COPY["ru"].save, "callback_data": "book:save",
            })
            store = application.bot_data["bookmark_store"]
            self.assertEqual(store.page(42, 0).entries, ())
            await self.callback(application, "book:save", displayed=answer, author_id=42)
            self.assertEqual(request.callback_answers[-1], BOOKMARK_COPY["ru"].missing)
            self.assertEqual(store.page(42, 0).entries, ())
            await self.callback(application, "book:save", displayed=answer, message_id=123)
            self.assertEqual(request.callback_answers[-1], BOOKMARK_COPY["ru"].saved)
            await self.callback(application, "book:save", displayed=answer, message_id=123)
            self.assertEqual(request.callback_answers[-1], BOOKMARK_COPY["ru"].already_saved)
            self.assertEqual(len(store.page(42, 0).entries), 1)
            await self.callback(application, "language:uk")
        self.assertEqual(len(calls), 1)

        restarted, request, _ = self.application()
        async with restarted:
            await self.callback(restarted, "menu:bookmarks", from_photo=True)
            listing = request.replies[-1]
            first = listing["reply_markup"]["inline_keyboard"][0][0]
            self.assertEqual(first["text"], "Текст для заголовка")
            self.assertIn("Закладки", listing["caption"])
            await self.callback(restarted, first["callback_data"], displayed=listing, from_photo=True)
            detail = request.replies[-1]
            date_label, saved_answer = detail["caption"].split("\n\n", 1)
            self.assertRegex(date_label, r"^Збережено \d{2}\.\d{2}\.\d{4} \d{2}:\d{2} UTC$")
            self.assertEqual(saved_answer, answer["text"])
            self.assertEqual(request.endpoints[-1], "editMessageCaption")
            buttons = detail["reply_markup"]["inline_keyboard"][0]
            self.assertEqual([button["text"] for button in buttons], [
                BOOKMARK_COPY["uk"].delete, COPY["uk"].back_button,
            ])
            await self.callback(restarted, buttons[1]["callback_data"], displayed=detail, from_photo=True)
            self.assertIn(BOOKMARK_COPY["uk"].page.format(current=1, total=1), request.replies[-1]["caption"])

            await self.callback(restarted, first["callback_data"], user_id=51, chat_id=51)
            self.assertEqual(request.callback_answers[-1], BOOKMARK_COPY["ru"].missing)
            self.assertNotIn(saved_answer, request.replies[-1]["text"])
            await self.callback(restarted, buttons[0]["callback_data"], user_id=51, chat_id=51)
            self.assertEqual(request.callback_answers[-1], BOOKMARK_COPY["ru"].missing)
            await self.callback(restarted, buttons[0]["callback_data"], displayed=detail, from_photo=True)
            self.assertEqual(request.callback_answers[-1], BOOKMARK_COPY["uk"].deleted)
            self.assertIn(BOOKMARK_COPY["uk"].empty, request.replies[-1]["caption"])
            await self.callback(restarted, first["callback_data"], displayed=listing, from_photo=True)
            self.assertEqual(request.callback_answers[-1], BOOKMARK_COPY["uk"].missing)
            self.assertIn(BOOKMARK_COPY["uk"].empty, request.replies[-1]["caption"])

        self.assertNotIn("sendMessage", request.endpoints)
        self.assertEqual(len(calls), 1)

    async def test_bookmarks_page_navigation_clamps_after_deleting_last_item_on_page(self):
        application, request, _ = self.application()
        async with application:
            await self.callback(application, "language:en")
            store = application.bot_data["bookmark_store"]
            for index in range(6):
                store.add(42, 200 + index, f"What happened\nItem {index}")
            await self.callback(application, "menu:bookmarks", from_photo=True)
            first = request.replies[-1]
            self.assertIn("Page 1 of 2", first["caption"])
            first_rows = first["reply_markup"]["inline_keyboard"]
            self.assertEqual([row[0]["text"] for row in first_rows[:5]], [
                "Item 5", "Item 4", "Item 3", "Item 2", "Item 1",
            ])
            await self.callback(application, first_rows[5][0]["callback_data"], displayed=first, from_photo=True)
            second = request.replies[-1]
            self.assertIn("Page 2 of 2", second["caption"])
            second_rows = second["reply_markup"]["inline_keyboard"]
            self.assertEqual(second_rows[0][0]["text"], "Item 0")
            await self.callback(application, second_rows[0][0]["callback_data"], displayed=second, from_photo=True)
            detail = request.replies[-1]
            await self.callback(
                application, detail["reply_markup"]["inline_keyboard"][0][0]["callback_data"], displayed=detail,
                from_photo=True,
            )
            self.assertIn("Page 1 of 1", request.replies[-1]["caption"])
            self.assertNotIn("sendMessage", request.endpoints)

    async def test_long_saved_bookmark_opens_in_text_and_can_return_to_main_menu(self):
        application, request, _ = self.application()
        body = "Длинный разбор\n" + "🌍" * 550
        async with application:
            application.bot_data["bookmark_store"].add(42, 123, body)
            await self.callback(application, "menu:bookmarks", from_photo=True)
            listing = request.replies[-1]
            await self.callback(
                application, listing["reply_markup"]["inline_keyboard"][0][0]["callback_data"],
                displayed=listing, from_photo=True,
            )
            detail = request.replies[-1]
            self.assertEqual(request.endpoints[-1], "sendMessage")
            self.assertTrue(detail["text"].endswith(body))
            self.assertEqual(detail["link_preview_options"], {"is_disabled": True})
            await self.callback(
                application, detail["reply_markup"]["inline_keyboard"][0][1]["callback_data"], displayed=detail,
            )
            listing = request.replies[-1]
            self.assertEqual(request.endpoints[-1], "editMessageText")
            await self.callback(application, "menu:back", displayed=listing)
            self.assertIn(COPY["ru"].welcome, request.replies[-1]["text"])
        self.assertEqual(request.endpoints.count("sendMessage"), 1)

    async def test_settings_command_back_keeps_text_fallback_and_restores_main_menu(self):
        application, request, _ = self.application()
        async with application:
            await self.command(application, "/settings")
            await self.callback(application, "menu:back")
            self.assertIn(COPY["ru"].welcome, request.replies[-1]["text"])
            self.assertEqual(request.endpoints[-1], "editMessageText")
            self.assertEqual(
                request.replies[-1]["reply_markup"]["inline_keyboard"][-1][1]["callback_data"],
                "language:open",
            )

    async def test_handler_error_logs_only_exception_type(self):
        context = type("Context", (), {"error": RuntimeError("private payload")})()
        with self.assertLogs("rvx_bot", level="ERROR") as logs:
            await log_update_error(None, context)
        self.assertEqual(logs.output, ["ERROR:rvx_bot:Telegram handler failed (RuntimeError)"])

    async def test_news_rejects_invalid_input_and_analyzes_valid_text_automatically(self):
        calls = []

        def gemini(request):
            calls.append(json.loads(request.content))
            self.assertEqual(str(request.url), GEMINI_URL)
            return gemini_response("Событие", "Контекст", "Детали")

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await application.start()
            try:
                await self.message(application, "а" * (NEWS_INPUT_LIMIT + 1))
                await self.message(application, "https://example.invalid/?token=placeholder")
                await self.message(application, "Читать", entities=[{
                    "type": "text_link", "offset": 0, "length": 6, "url": "http://127.0.0.1/",
                }])
                article = "а" * NEWS_INPUT_LIMIT
                await self.message(application, article)
            finally:
                await application.stop()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["contents"], [{"role": "user", "parts": [{"text": article}]}])
        self.assertIn(GEMINI_MODEL, GEMINI_URL)
        self.assertEqual(calls[0]["generationConfig"]["responseMimeType"], "application/json")
        schema = calls[0]["generationConfig"]["responseJsonSchema"]
        self.assertEqual(schema["required"], ["kind"])
        self.assertEqual(schema["properties"]["kind"]["enum"], [
            "news", "analysis", "announcement", "vacancy", "educational_material", "question", "education", "trade",
        ])
        self.assertEqual([item["text"] for item in request.replies[:3]], [
            NEWS_COPY["ru"].invalid_length.format(limit=2000),
            "\n\n".join((NEWS_COPY["ru"].links_rejected.format(count=1), NEWS_COPY["ru"].links_send_text)),
            "\n\n".join((NEWS_COPY["ru"].links_rejected.format(count=1), NEWS_COPY["ru"].links_send_text)),
        ])
        self.assertEqual(request.replies[-1]["text"], (
            "Что произошло\nСобытие\n\nПочему это важно\nКонтекст\n\nЧего пока не знаем\nДетали\n\n"
            "Влияние на рынки\nКриптовалюты — связь не установлена.\nФондовый рынок и индексы — связь не установлена."
        ))

    async def test_news_provider_failure_is_localized_and_offers_manual_retry(self):
        for failure in ("503", "429", "401", "403", "timeout", "malformed", "blocked"):
            with self.subTest(failure=failure):
                calls = []

                def gemini(request):
                    calls.append(str(request.url))
                    if failure == "timeout":
                        raise httpx.ReadTimeout("internal timeout", request=request)
                    if failure == "malformed":
                        return httpx.Response(200, json={"unexpected": True})
                    if failure == "blocked":
                        return httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})
                    return httpx.Response(int(failure), json={"error": "internal failure"})

                application, request, _ = self.application()
                async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
                    application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
                    await application.start()
                    try:
                        await self.callback(application, "language:uk")
                        await self.message(application, "Текст новини", locale="en")
                    finally:
                        await application.stop()
                self.assertEqual(calls, [GEMINI_URL] * (2 if failure == "503" else 1))
                copy = NEWS_COPY["uk"]
                expected = {"503": copy.temporarily_unavailable, "429": copy.rate_limited}
                self.assertEqual(
                    request.replies[-1]["text"],
                    expected.get(failure, copy.unavailable),
                )
                self.assertNotIn("reply_markup", request.replies[-1])
                self.assertEqual(application.user_data[42]["news_inbox"].pending, 0)
                self.assertEqual(application.bot_data["news_pending"], 0)

    async def test_link_menu_output_lists_only_verified_sources_and_disables_previews(self):
        first = "https://www.iana.org/help/example-domains"
        second = "https://www.iana.org/help/not-found"
        third = "https://example.org/extra"
        requests = []

        def gemini(request):
            requests.append(json.loads(request.content))
            body = gemini_response("one", "two", "three").json()
            body["candidates"][0]["urlContextMetadata"] = {"urlMetadata": [
                {"retrievedUrl": first, "urlRetrievalStatus": "URL_RETRIEVAL_STATUS_SUCCESS"},
                {"retrievedUrl": second, "urlRetrievalStatus": "URL_RETRIEVAL_STATUS_ERROR"},
                {"retrievedUrl": "https://example.net/invented", "urlRetrievalStatus": "URL_RETRIEVAL_STATUS_SUCCESS"},
            ]}
            return httpx.Response(200, json=body)

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await application.start()
            with patch("rvx_bot.news_urls._host_verdict", return_value="public") as dns:
                try:
                    await self.message(application, f"📰 Новость {first} {second} {third}")
                finally:
                    await application.stop()
                self.assertEqual(dns.await_count, 2)
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["tools"], [{"url_context": {}}])
        self.assertEqual(requests[0]["contents"][0]["parts"], [
            {"text": "📰 Новость"}, {"text": f"Allowed public URLs:\n{first}\n{second}"},
        ])
        reply = request.replies[-1]
        self.assertEqual(reply["link_preview_options"], {"is_disabled": True})
        self.assertIn(f"{NEWS_COPY['ru'].read_sources}\n{first}", reply["text"])
        self.assertIn(NEWS_COPY["ru"].links_unavailable.format(count=1), reply["text"])
        self.assertIn(NEWS_COPY["ru"].links_limit, reply["text"])
        for unverified in (second, third, "https://example.net/invented"):
            self.assertNotIn(unverified, reply["text"])

    async def test_unread_link_only_prompts_for_text_without_another_request(self):
        source = "https://www.iana.org/help/not-found"
        requests = []

        def gemini(request):
            requests.append(json.loads(request.content))
            body = gemini_response("unverified", "unverified", "unverified").json()
            body["candidates"][0]["urlContextMetadata"] = {"urlMetadata": [{
                "retrievedUrl": source, "urlRetrievalStatus": "URL_RETRIEVAL_STATUS_ERROR",
            }]}
            return httpx.Response(200, json=body)

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await application.start()
            with patch("rvx_bot.news_urls._host_verdict", return_value="public"):
                try:
                    await self.message(application, source)
                finally:
                    await application.stop()
        self.assertEqual(len(requests), 1)
        self.assertEqual(request.replies[-1]["text"], "\n\n".join((
            NEWS_COPY["ru"].links_unavailable.format(count=1), NEWS_COPY["ru"].links_send_text,
        )))

    async def test_numeric_checks_reach_the_user_independently_of_the_gemini_reply(self):
        cases = {
            "цена токена за сутки выросла на 35% с $0,80 до $1,00": (
                "ru", "Проверка расчёта\n$0,80 → $1,00: +25%. В сообщении заявлено: +35%.",
            ),
            "Безробіття знизилось з 12% до 9%.": (
                "uk", "Перевірка розрахунку\n12% → 9%: −3 в.п. (−300 б.п.); −25% від початкового значення.",
            ),
            "Rate: 2.5% → 2.75% (+25 bps).": (
                "en", "Calculation check\n2.5% → 2.75%: +0.25 pp (+25 bp); +10% relative to the original value.",
            ),
            "USD 80 → EUR 100, claimed +35%.": ("en", None),
            "ВВП США: +4,3% в годовом пересчёте против +2,2%; оценка прироста прибыли снижена на $5,2 млрд до $200,9 млрд.": (
                "ru", None,
            ),
            "ЕЦБ: 2,75%, 2,90%, 3,15%.": ("ru", None),
            "BTC: 60% предложения в убытке.": ("ru", None),
            "Algorand опубликовал статью о Q-Day.": ("ru", None),
        }
        calls = []

        def gemini(request):
            body = json.loads(request.content)
            text = body["contents"][0]["parts"][0]["text"]
            calls.append(text)
            prompt = body["systemInstruction"]["parts"][0]["text"]
            for clause in (
                "annualized quarterly GDP rate",
                "is not the level of profits",
                "levels distinct from each other and from the size of a rate move",
                "not a share of investors",
                "An effect on one asset or sector does not imply a market-wide",
                "Q-Day and Algorand",
                "when positive, longs pay shorts; when negative, shorts pay longs",
                "its sign alone does not always determine the sign of the rate",
            ):
                self.assertIn(clause, prompt)
            return gemini_response("Сообщение источника: +35%", "Контекст", "Детали")

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await application.start()
            try:
                for chat_id, (message, (locale, _)) in enumerate(cases.items(), start=100):
                    await self.message(application, message, user_id=chat_id, locale=locale)
            finally:
                await application.stop()

        self.assertCountEqual(calls, list(cases))
        replies = {reply["chat_id"]: reply for reply in request.replies}
        for chat_id, (message, (locale, calculation)) in enumerate(cases.items(), start=100):
            with self.subTest(message=message):
                reply = replies[chat_id]
                self.assertIn("Сообщение источника: +35%", reply["text"])
                self.assertIn(NEWS_COPY[locale].headings[3], reply["text"])
                self.assertEqual(reply["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "book:save")
                if calculation:
                    self.assertTrue(reply["text"].endswith(calculation))
                else:
                    for heading in ("Проверка расчёта", "Перевірка розрахунку", "Calculation check"):
                        self.assertNotIn(heading, reply["text"])

    async def test_numeric_check_survives_provider_failure_without_an_extra_call(self):
        calls = []

        def gemini(request):
            calls.append(request)
            return httpx.Response(429)

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await application.start()
            try:
                await self.message(application, "Токен X: $0,80 → $1,00, заявлено +35%.")
            finally:
                await application.stop()

        self.assertEqual(len(calls), 1)
        self.assertIn(NEWS_COPY["ru"].rate_limited, request.replies[-1]["text"])
        self.assertIn("+25%. В сообщении заявлено: +35%.", request.replies[-1]["text"])

    async def test_financial_and_general_message_formats_use_one_gemini_request_each(self):
        cases = {
            "NASA Voyager": (
                news_payload("NASA сообщила о Voyager", "Научная миссия", "Детали обновления"),
                "Криптовалюты — связь не установлена.\nФондовый рынок и индексы — связь не установлена.",
            ),
            "CPI США": (
                news_payload("Опубликован CPI США", "Данные об инфляции", "Решение ФРС",
                             crypto="indirect", stocks="indirect"),
                "Криптовалюты — косвенное. Связь через ожидания по ставкам.",
            ),
            "Правила SEC": (
                {
                    **news_payload("SEC опубликовала правила", "Меняются условия для участников", "Срок вступления"),
                    "crypto": {"relation": "direct", "mechanism": "Меняются требования к криптоплощадкам."},
                },
                "Криптовалюты — прямое. Меняются требования к криптоплощадкам.",
            ),
            "Металева і дерев’яна ручки: чому відчуваються по-різному?": (
                {"kind": "question", "answer": "Метал швидше відводить тепло від руки."}, "Метал швидше",
            ),
            "What is a funding rate?": (
                {"kind": "education", "answer": "A periodic payment between long and short positions."},
                "A periodic payment",
            ),
            "На пол сайза, стоп в б/у": (
                {"kind": "trade", "answer": "Автор предлагает половину объёма и стоп на цене входа. Комиссии остаются."},
                NEWS_COPY["ru"].trade_note,
            ),
            "Робот 2,9 м поднимает 600 кг": (
                news_payload("Робот поднимает 600 кг", "Грузоподъёмность не равна собственному весу", "Вес робота"),
                "Грузоподъёмность не равна собственному весу",
            ),
            "Coinbase: трекеры показали переводы на $86 млн": (
                news_payload("Трекеры показали переводы на $86 млн", "Подтверждения убытка нет", "Назначение переводов"),
                "Подтверждения убытка нет",
            ),
            "Цена выросла с $0,80 до $1,00": (
                news_payload("Цена выросла на 25%", "Разница $0,20", "Актив не указан"), "25%",
            ),
        }
        locales = {
            "Металева і дерев’яна ручки: чому відчуваються по-різному?": "uk",
            "What is a funding rate?": "en",
        }
        calls = []

        def gemini(request):
            body = json.loads(request.content)
            message = body["contents"][0]["parts"][0]["text"]
            calls.append(message)
            self.assertEqual(str(request.url), GEMINI_URL)
            self.assertNotIn("tools", body)
            prompt = body["systemInstruction"]["parts"][0]["text"]
            self.assertIn("Classify and answer in this one response", prompt)
            self.assertIn("causal links, or price forecasts", prompt)
            return structured_response(cases[message][0])

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await application.start()
            try:
                for chat_id, message in enumerate(cases, start=100):
                    await self.message(application, message, user_id=chat_id, locale=locales.get(message, "ru"))
            finally:
                await application.stop()

        self.assertCountEqual(calls, list(cases))
        self.assertEqual(len(request.replies), len(cases))
        replies = {reply["chat_id"]: reply for reply in request.replies}
        for chat_id, (message, (payload, expected)) in enumerate(cases.items(), start=100):
            with self.subTest(message=message):
                reply = replies[chat_id]
                copy = NEWS_COPY[locales.get(message, "ru")]
                self.assertIn(expected, reply["text"])
                if payload["kind"] == "news":
                    self.assertTrue(reply["text"].startswith(copy.headings[0] + "\n"))
                    self.assertIn(copy.headings[3], reply["text"])
                    self.assertIn(copy.market_labels[1], reply["text"])
                else:
                    self.assertTrue(reply["text"].startswith(payload["answer"]))
                    for heading in copy.headings:
                        self.assertNotIn(heading, reply["text"])
                self.assertEqual(reply["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "book:save")

    async def test_material_kinds_preserve_conditions_attribution_and_market_scope(self):
        cases = (
            (
                "Binance × DOROFEEVA: 7 днів на заповнення форми, інакше приз анулюється. Грошові призи протягом 7 днів.",
                "ru", "Russian", "announcement", "Что объявили",
                "Binance × DOROFEEVA объявили условия получения призов.",
                "Форму нужно заполнить за 7 дней, иначе приз аннулируется. Денежные призы выплатят в течение 7 дней.",
                "Факт выплаты конкретному участнику пока неизвестен.",
                ("за 7 дней, иначе приз аннулируется", "в течение 7 дней"), "claim deadline and a payout window",
            ),
            (
                "RollerCoin Winter Loot: 4.5 billion GH/s and 36% bonus if all conditions are completed.",
                "uk", "Ukrainian", "announcement", "Що оголосили",
                "RollerCoin Winter Loot обіцяє 4,5 млрд GH/s (4,5 EH/s) і бонус 36%.",
                "Нагороду дадуть за виконання всіх умов.",
                "Вартість проходження невідома.",
                ("4,5 млрд GH/s (4,5 EH/s)", "36%", "всіх умов", "Вартість проходження невідома"),
                "1 EH/s equals 1 billion GH/s",
            ),
            (
                "Альтсезон: индекс 65 → 35, максимум 72. За 90 дней порог 75% превосходства над BTC.",
                "en", "English", "analysis", "What the analysis shows",
                "The altseason index fell from 65 to 35 after a high of 72. The threshold is 75% outperforming BTC over 90 days.",
                "Beating BTC does not guarantee a portfolio gain in US dollars.",
                "The index alone does not establish future returns.",
                ("65 to 35", "high of 72", "75%", "90 days", "does not guarantee a portfolio gain in US dollars"),
                "outperformance against BTC does not imply a dollar gain",
            ),
            (
                "Вакансія Media Buyer: віддалено, дедлайн через 23 дні.",
                "ru", "Russian", "vacancy", "Что предлагают в вакансии",
                "Работодатель ищет Media Buyer для удалённой работы.",
                "Отклик принимают ещё 23 дня.",
                "По одной вакансии нельзя судить о росте найма или рынка Forex.",
                ("удалённой работы", "23 дня", "нельзя судить о росте найма или рынка Forex"),
                "A single vacancy is not evidence",
            ),
            (
                "Повідомлення про вразливість iPhone: виправлено в iOS 27.3.1, ризик лишається без оновлення.",
                "en", "English", "news", "What happened",
                "The advisory says the iPhone flaw was fixed in iOS 27.3.1.",
                "Devices without the update may still be exposed.",
                "The advisory does not establish widespread exploitation.",
                ("iOS 27.3.1", "may still be exposed", "does not establish widespread exploitation"),
                "remaining exposure and observed exploitation",
            ),
            (
                "Claude and scientific data: researcher claims, an Anthropic employee's opinion and separate METR results.",
                "uk", "Ukrainian", "analysis", "Що показує огляд",
                "Дослідники повідомили, що Claude допоміг опрацювати наукові дані.",
                "Працівник Anthropic висловив власну думку. METR окремо опублікувала результати своєї оцінки.",
                "Особиста думка працівника не підтверджує позицію компанії.",
                ("Дослідники повідомили", "власну думку", "METR окремо", "не підтверджує позицію компанії"),
                "Do not treat a personal view as a company statement",
            ),
            (
                "Exchange hack: a tracker estimates losses of $8 million and three affected wallets.",
                "ru", "Russian", "news", "Что произошло",
                "По оценке трекера, при взломе биржи могли пострадать три кошелька, а потери составить $8 млн.",
                "Затронуты кошельки этой биржи, по данным трекера.",
                "Биржа пока не подтвердила сумму. Данных о последующем падении рынка нет.",
                ("По оценке трекера", "три кошелька", "$8 млн", "Данных о последующем падении рынка нет"),
                "do not infer a later market decline",
            ),
            (
                "Навчальний матеріал: як працює фондовий індекс?",
                "en", "English", "educational_material", "What the material teaches",
                "The guide explains how a stock index tracks a group of companies.",
                "An index can rise even if some of its members fall.",
                "The guide does not specify which index it uses as an example.",
                ("tracks a group of companies", "some of its members fall"),
                "A source headline phrased as a question",
            ),
        )
        by_text = {case[0]: case for case in cases}
        calls = []

        def gemini(request):
            body = json.loads(request.content)
            text = body["contents"][0]["parts"][0]["text"]
            calls.append(text)
            _, _, provider_language, kind, _, happened, matters, unknown, _, prompt_rule = by_text[text]
            prompt = body["systemInstruction"]["parts"][0]["text"]
            self.assertIn(f"all user-facing text in {provider_language}", prompt)
            self.assertIn(prompt_rule, prompt)
            self.assertIn("Reading a URL is not independent confirmation", prompt)
            self.assertIn("Distinguish a possible price effect from an observed move", prompt)
            properties = body["generationConfig"]["responseJsonSchema"]["properties"]
            self.assertIn(kind, properties["kind"]["enum"])
            self.assertIn("broader crypto market", properties["crypto"]["description"])
            self.assertNotIn("tools", body)
            payload = {**news_payload(happened, matters, unknown), "kind": kind}
            if text.startswith("Exchange hack"):
                payload["asset"] = {
                    "relation": "direct", "basis": "observed_financial_effect",
                    "mechanism": "По оценке трекера, возможный убыток биржи составляет $8 млн.",
                }
            return structured_response(payload)

        app, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, app:
            explainer = GeminiNewsExplainer(client)
            app.bot_data["news_explainer"] = explainer
            await app.start()
            try:
                for user_id, (text, language, *_) in enumerate(cases, start=100):
                    app.bot_data["language_store"].set(user_id, language)
                    await self.message(app, text, user_id=user_id, locale="de")
            finally:
                await app.stop()

        self.assertCountEqual(calls, by_text.keys())
        self.assertEqual(len(explainer.budget.requests), len(cases))
        replies = {reply["chat_id"]: reply for reply in request.replies}
        self.assertEqual(len(replies), len(cases))
        for user_id, (text, language, _, _, heading, _, _, _, required, _) in enumerate(cases, start=100):
            with self.subTest(text=text):
                copy = NEWS_COPY[language]
                reply = replies[user_id]["text"]
                self.assertEqual(reply.splitlines()[0], heading)
                for fragment in (*required, *copy.headings[1:]):
                    self.assertIn(fragment, reply)
                self.assertNotIn(copy.read_sources, reply)
                for label in copy.market_labels:
                    self.assertIn(f"{label} — {copy.market_relations['not_established']}.", reply)
                if text.startswith("Exchange hack"):
                    self.assertIn("Отдельный актив или компания — прямое.", reply)
                else:
                    self.assertNotIn(copy.asset_label, reply)
                self.assertEqual(
                    replies[user_id]["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "book:save",
                )

    async def test_single_ukrainian_prize_word_requires_one_correction_and_preserves_material_kind(self):
        for changed_kind in (False, True):
            with self.subTest(changed_kind=changed_kind):
                app, request, _ = self.application()
                calls = []

                def gemini(http_request):
                    body = json.loads(http_request.content)
                    calls.append(body)
                    corrected = len(calls) == 2
                    prize = "призов" if corrected else "призів"
                    payload = news_payload(
                        "Binance × DOROFEEVA объявили результаты.",
                        f"Для получения {prize} заполни форму за 7 дней, иначе приз аннулируется.",
                        "Денежные призы выплатят в течение 7 дней. Дата получения неизвестна.",
                    )
                    payload["kind"] = "news" if corrected and changed_kind else "announcement"
                    return structured_response(payload)

                async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, app:
                    explainer = GeminiNewsExplainer(client)
                    app.bot_data["news_explainer"] = explainer
                    await app.start()
                    try:
                        await self.message(app, "Binance × DOROFEEVA. Форма та виплата протягом 7 днів.")
                    finally:
                        await app.stop()

                self.assertEqual(len(calls), 2)
                self.assertEqual(len(explainer.budget.requests), 2)
                correction = calls[1]["contents"][0]["parts"][0]["text"]
                self.assertEqual(json.loads(correction)["kind"], "announcement")
                self.assertNotIn("tools", calls[1])
                reply = request.replies[-1]["text"]
                self.assertNotIn("призів", reply)
                if changed_kind:
                    self.assertEqual(reply, NEWS_COPY["ru"].language_unavailable)
                else:
                    self.assertTrue(reply.startswith("Что объявили"))
                    self.assertIn("получения призов", reply)
                    self.assertIn("7 дней, иначе приз аннулируется", reply)
                    self.assertIn("Денежные призы выплатят в течение 7 дней", reply)

    async def test_article_details_and_negative_funding_use_one_generation_each(self):
        article = (
            "Индекс альтсезона снизился с 65 до 35 после максимума 72. "
            "Окно расчёта составляет 90 дней. Порог составляет 75% альткоинов, обогнавших BTC. "
            "Превосходство в сравнении с BTC не гарантирует роста портфеля в долларах. "
            "Показатель сравнивает относительную динамику, поэтому обе стороны могут потерять в цене. "
            "Автор оценивает изменение доли альткоинов, показавших более высокий результат, и отдельно обсуждает риск."
        )
        analysis = {
            **news_payload("Индекс альтсезона снизился с 65 до 35.",
                           "Опережение BTC не гарантирует роста портфеля в долларах.",
                           "Будущая доходность неизвестна."),
            "kind": "analysis",
            "key_facts": "Максимум 72.\nОкно расчёта 90 дней, порог 75%.\nИндекс альтсезона снизился с 65 до 35.",
        }
        cases = [
            ("Альтсезон закончился?\n\n" + article, "ru", analysis,
             ("65 до 35", "Максимум 72", "90 дней", "75%", "не гарантирует роста"), True),
            ("Обзор альтсезона\n\n" + article, "ru", analysis,
             ("65 до 35", "Максимум 72", "90 дней", "75%", "не гарантирует роста"), False),
            (
                "RollerCoin Epic Taste Test: all conditions, 4.5 billion GH/s, 36% bonus; no total cost reported.",
                "uk", {
                    **news_payload("RollerCoin оголосив Epic Taste Test.",
                                   "Нагорода лише за виконання всіх умов.",
                                   "Вартість проходження невідома."),
                    "kind": "announcement", "key_facts": "4,5 млрд GH/s (4,5 EH/s) і бонус 36%.",
                }, ("Epic Taste Test", "4,5 млрд GH/s (4,5 EH/s)", "36%", "всіх умов", "Вартість проходження невідома"), False,
            ),
            (
                "Claude/Proteo-R2: quality improved after data were restored; two models were trained on modified data.",
                "en", {
                    **news_payload("The researchers reported better quality after restoring the data.",
                                   "They trained two models on modified data.",
                                   "Their explanation for why the data were removed remains a hypothesis."),
                    "kind": "analysis",
                }, ("better quality after restoring", "two models on modified data", "remains a hypothesis"), False,
            ),
            (
                "Binance × DOROFEEVA: форму заповнити за 7 днів, інакше приз анулюють. Грошова виплата за 7 днів.",
                "ru", {
                    **news_payload("Binance × DOROFEEVA объявили акцию.",
                                   "Форму надо заполнить за 7 дней, иначе приз аннулируется.",
                                   "Финансовые последствия для Binance неизвестны."),
                    "kind": "announcement", "key_facts": "Денежные призы выплатят в течение 7 дней.",
                    "asset": {"relation": "direct", "basis": "association_only", "mechanism": "Акция проходит на Binance."},
                }, ("Binance × DOROFEEVA", "7 дней, иначе приз аннулируется", "в течение 7 дней"), False,
            ),
        ]
        for language, question, answer in (
            ("ru", "Кто платит при отрицательном funding?",
             "Шорты платят лонгам. Знак ставки может отличаться от знака разницы спотовой и фьючерсной цен."),
            ("uk", "Хто платить за від’ємного funding?",
             "Шорти платять лонгам. Знак ставки може відрізнятися від знака різниці між цінами споту й ф’ючерсу."),
            ("en", "Who pays when funding is negative?",
             "Shorts pay longs. Funding can have a different sign from the spot–futures price difference."),
        ):
            cases.append((question, language, {"kind": "education", "answer": answer}, (answer,), False))
        by_input = {case[0]: case for case in cases}
        calls = []

        def gemini(query):
            body = json.loads(query.content)
            text = body["contents"][0]["parts"][0]["text"]
            calls.append(text)
            _, language, payload, _, headline = by_input[text]
            prompt = body["systemInstruction"]["parts"][0]["text"]
            schema = body["generationConfig"]["responseJsonSchema"]["properties"]
            self.assertIn({"ru": "Russian", "uk": "Ukrainian", "en": "English"}[language], prompt)
            self.assertIn("assess the lead and body together", prompt)
            self.assertIn("with or without a question in its headline", prompt)
            self.assertEqual("substantial body" in prompt, headline)
            self.assertEqual("question" in schema["kind"]["enum"], not headline)
            self.assertEqual("education" in schema["kind"]["enum"], not headline)
            for rule in ("key_facts", "short position holders pay long position holders",
                         "does not establish the sign", "a hypothesis unless demonstrated", "association alone"):
                self.assertIn(rule, prompt)
            self.assertIn("basis", schema["asset"]["required"])
            return structured_response(payload)

        app, request, _ = self.application()
        async with app, httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client:
            explainer = GeminiNewsExplainer(client)
            app.bot_data["news_explainer"] = explainer
            await app.start()
            try:
                for user_id, (text, language, *_) in enumerate(cases, start=100):
                    app.bot_data["language_store"].set(user_id, language)
                    await self.message(app, text, user_id=user_id, locale="en")
            finally:
                await app.stop()

        self.assertCountEqual(calls, by_input.keys())
        self.assertEqual(len(explainer.budget.requests), len(cases))
        by_user = {item["chat_id"]: item["text"] for item in request.replies}
        self.assertEqual(by_user[100], by_user[101])
        for user_id, (text, language, payload, expected, _) in enumerate(cases, start=100):
            with self.subTest(text=text):
                reply = by_user[user_id]
                for fact in expected:
                    self.assertIn(fact, reply)
                copy = NEWS_COPY[language]
                if payload["kind"] == "education":
                    self.assertEqual(reply, payload["answer"])
                else:
                    self.assertTrue(reply.startswith(copy.material_headings[payload["kind"]]))
                    self.assertIn(copy.headings[3], reply)
                if text.startswith("Binance"):
                    self.assertNotIn(copy.asset_label, reply)
                    self.assertNotIn("Акция проходит на Binance.", reply)
                    for label in copy.market_labels:
                        self.assertIn(f"{label} — связь не установлена.", reply)
                if user_id in (100, 101):
                    self.assertEqual(reply.count("Индекс альтсезона снизился с 65 до 35."), 1)

    async def test_news_uses_saved_language_for_prompt_and_headings(self):
        cases = {
            "Ціна зросла після публікації": (51, "uk", "ru", "Russian", "Цена выросла после публикации данных."),
            "Цена выросла после публикации": (52, "ru", "uk", "Ukrainian", "Ціна зросла після публікації даних."),
            "Українська новина для третього чату": (53, "uk", "en", "English", "The market rose after the report."),
            "Русская новость для третьего чата": (53, "ru", "en", "English", "The report confirms the earlier estimate."),
            "Что такое CPI?": (54, "en-US", None, "English", "CPI measures prices for a basket of goods."),
        }
        calls = []

        def gemini(request):
            payload = json.loads(request.content)
            text = payload["contents"][0]["parts"][0]["text"]
            _, _, _, language, answer = cases[text]
            calls.append(text)
            self.assertIn(f"user-facing text in {language}", payload["systemInstruction"]["parts"][0]["text"])
            properties = payload["generationConfig"]["responseJsonSchema"]["properties"]
            for key in ("happened", "matters", "unknown", "answer"):
                self.assertIn(language, properties[key]["description"])
            for key in ("crypto", "stocks"):
                self.assertIn(language, properties[key]["properties"]["mechanism"]["description"])
            if text == "Что такое CPI?":
                return structured_response({"kind": "education", "answer": answer})
            return gemini_response(answer, answer, answer)

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await application.start()
            try:
                for text, (user_id, telegram, preferred, _, _) in cases.items():
                    if preferred:
                        await self.callback(application, f"language:{preferred}", user_id=user_id, chat_id=user_id)
                    await self.message(application, text, user_id=user_id, locale=telegram)
            finally:
                await application.stop()
        self.assertCountEqual(calls, list(cases))
        for text, (user_id, _, preferred, _, answer) in cases.items():
            with self.subTest(text=text):
                reply, = [item["text"] for item in request.replies if item["chat_id"] == user_id and answer in item["text"]]
                if preferred is None:
                    self.assertEqual(reply, answer)
                else:
                    sections = reply.split("\n\n")
                    self.assertEqual([section.splitlines()[0] for section in sections], list(NEWS_COPY[preferred].headings))

    async def test_wrong_language_in_one_market_mechanism_is_corrected_once_with_verified_sources(self):
        source = "https://www.iana.org/help/example-domains"
        wrong = "The market has reacted after the report."
        fixed = "На рынок повлияли новые данные."
        calls = []
        budgets = []

        def gemini(request):
            body = json.loads(request.content)
            calls.append(body)
            budgets.append(request.extensions["timeout"]["read"])
            news = news_payload("Цена выросла.", "Изменился спрос.", "Детали неизвестны.", stocks="indirect")
            news["stocks"]["mechanism"] = wrong if len(calls) == 1 else fixed
            response = structured_response(news).json()
            response["candidates"][0]["urlContextMetadata"] = {"urlMetadata": [{
                "retrievedUrl": source if len(calls) == 1 else "https://example.org/unverified",
                "urlRetrievalStatus": "URL_RETRIEVAL_STATUS_SUCCESS",
            }]}
            return httpx.Response(200, json=response)

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            explainer = GeminiNewsExplainer(client)
            application.bot_data["news_explainer"] = explainer
            await application.start()
            with patch("rvx_bot.news_urls._host_verdict", return_value="public"):
                try:
                    await self.callback(application, "language:ru")
                    await self.forward(application, photo=True, caption=f"Ціна зросла після новини. {source}")
                finally:
                    await application.stop()

        self.assertEqual(len(calls), 2)
        self.assertEqual(len(explainer.budget.requests), 2)
        self.assertIn("tools", calls[0])
        self.assertTrue(any("inlineData" in part for part in calls[0]["contents"][0]["parts"]))
        self.assertNotIn("tools", calls[1])
        draft, = calls[1]["contents"][0]["parts"]
        self.assertEqual(json.loads(draft["text"])["stocks"]["mechanism"], wrong)
        self.assertIn("Correct only the language", calls[1]["systemInstruction"]["parts"][0]["text"])
        self.assertLessEqual(budgets[1], budgets[0])
        reply = request.replies[-1]["text"]
        self.assertIn(fixed, reply)
        self.assertIn(source, reply)
        self.assertNotIn(wrong, reply)
        self.assertNotIn("https://example.org/unverified", reply)

    async def test_russian_paragraph_in_any_ukrainian_news_block_is_corrected(self):
        wrong = "Продажи автомобилей сократились. Экспорт увеличился"
        fixed = "Продажі автомобілів скоротилися. Експорт зріс."
        for block in ("happened", "matters", "unknown", "key_facts", "asset", "crypto", "stocks", "answer"):
            with self.subTest(block=block):
                calls = []

                def gemini(query):
                    calls.append(query)
                    paragraph = wrong if len(calls) == 1 else fixed
                    if block == "answer":
                        return structured_response({"kind": "question", "answer": paragraph})
                    fields = news_payload("Попит змінився.", "Відомі нові дані.", "Деталі невідомі.")
                    if block in {"asset", "crypto", "stocks"}:
                        fields[block] = {"relation": "indirect", "mechanism": paragraph}
                        if block == "asset":
                            fields[block]["basis"] = "documented_financial_exposure"
                    else:
                        fields[block] = paragraph
                    return structured_response(fields)

                app, request, _ = self.application()
                async with app, httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client:
                    app.bot_data["news_explainer"] = GeminiNewsExplainer(client)
                    await app.start()
                    try:
                        await self.callback(app, "language:uk")
                        await self.message(app, "Новина про продажі автомобілів")
                    finally:
                        await app.stop()
                answer = request.replies[-1]["text"]
                self.assertIn(fixed, answer)
                self.assertNotIn(wrong, answer)
                self.assertEqual(len(calls), 2)

    async def test_persistent_russian_paragraph_returns_ukrainian_error_with_arithmetic(self):
        wrong = "Продажи автомобилей сократились. Экспорт увеличился"
        calls = []

        def gemini(query):
            calls.append(query)
            return structured_response({"kind": "question", "answer": wrong})

        app, request, _ = self.application()
        async with app, httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client:
            app.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await app.start()
            try:
                await self.callback(app, "language:uk")
                await self.message(app, "Ціна зросла на 35% з $0,80 до $1,00")
            finally:
                await app.stop()
        self.assertEqual(len(calls), 2)
        answer = request.replies[-1]["text"]
        self.assertIn(NEWS_COPY["uk"].language_unavailable, answer)
        self.assertIn("+25%. У повідомленні заявлено: +35%.", answer)
        self.assertNotIn(wrong, answer)

    async def test_persistent_language_failure_returns_localized_error_and_keeps_arithmetic(self):
        calls = []

        def gemini(request):
            calls.append(request)
            return structured_response({"kind": "question", "answer": "The market has risen after the announcement."})

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await application.start()
            try:
                await self.callback(application, "language:ru")
                await self.message(application, "Токен вырос на 35% с $0,80 до $1,00", locale="en")
            finally:
                await application.stop()
        self.assertEqual(len(calls), 2)
        reply = request.replies[-1]["text"]
        self.assertIn(NEWS_COPY["ru"].language_unavailable, reply)
        self.assertIn("+25%. В сообщении заявлено: +35%.", reply)
        self.assertNotIn("The market", reply)

    async def test_channel_forward_uses_saved_language_without_starting_a_session(self):
        for code, language in (("ru", "Russian"), ("uk", "Ukrainian")):
            with self.subTest(code=code):
                calls = []

                def gemini(request):
                    calls.append(json.loads(request.content))
                    return gemini_response("one", "two", "three")

                application, request, _ = self.application()
                async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
                    application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
                    await application.start()
                    try:
                        await self.callback(application, f"language:{code}")
                        await self.forward(application, text="Private quote", kind="user")
                        await self.forward(application, text="English news https://example.invalid/?token=placeholder")
                    finally:
                        await application.stop()

                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[0]["contents"][0]["parts"], [{"text": "Private quote"}])
                self.assertEqual(calls[1]["contents"][0]["parts"], [{"text": "English news"}])
                self.assertIn(f"user-facing text in {language}", calls[1]["systemInstruction"]["parts"][0]["text"])
                self.assertIn("simple words for a beginner", calls[0]["systemInstruction"]["parts"][0]["text"])
                sections = request.replies[-1]["text"].split("\n\n")
                self.assertEqual([section.splitlines()[0] for section in sections], [
                    *NEWS_COPY[code].headings, NEWS_COPY[code].links_rejected.format(count=1),
                ])

    async def test_forwarded_photo_and_album_send_one_multimodal_request(self):
        for kind in ("photo", "direct_photo", "photo_only", "album", "oversized_photo"):
            with self.subTest(kind=kind):
                calls = []

                def gemini(request):
                    calls.append(json.loads(request.content))
                    return gemini_response("one", "two", "three")

                application, request, _ = self.application()
                async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
                    application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
                    await application.start()
                    try:
                        if kind == "album":
                            await self.forward(application, photo=True, album="test-album")
                            await self.forward(
                                application, photo=True, caption="Album news", album="test-album", message_id=21,
                            )
                            await self.forward(
                                application, photo=True, caption="Album news", album="test-album", message_id=21,
                            )
                        elif kind == "oversized_photo":
                            await self.forward(application, photo=True, caption="Caption", size=3 * 1024 * 1024)
                        else:
                            await self.forward(
                                application, photo=True, caption=None if kind == "photo_only" else "Caption",
                                kind=None if kind == "direct_photo" else "channel",
                            )
                    finally:
                        await application.stop()

                self.assertEqual(len(calls), 1)
                parts = calls[0]["contents"][0]["parts"]
                image = {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(TEST_PHOTO).decode()}}
                if kind == "album":
                    self.assertEqual(parts, [{"text": "Album news"}, image, image])
                elif kind == "photo_only":
                    self.assertEqual(parts, [image])
                elif kind == "oversized_photo":
                    self.assertEqual(parts, [{"text": "Caption"}])
                    self.assertIn(NEWS_COPY["en"].image_skipped, request.replies[-1]["text"])
                else:
                    self.assertEqual(parts, [{"text": "Caption"}, image])

    async def test_second_message_waits_and_uses_new_language_in_settings(self):
        processing_first = asyncio.Event()
        release_first = asyncio.Event()
        calls = []

        async def gemini(request):
            payload = json.loads(request.content)
            calls.append(payload)
            text = payload["contents"][0]["parts"][0]["text"]
            if text == "First news":
                processing_first.set()
                await release_first.wait()
                return gemini_response("Цена выросла после публикации.", "Контекст", "Детали")
            return gemini_response("Ціна зросла після публікації.", "Контекст", "Деталі")

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as client, application:
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)
            await application.start()
            try:
                await self.message(application, "First news")
                await asyncio.wait_for(processing_first.wait(), timeout=2)
                await self.command(application, "/settings")
                await self.callback(application, "language:uk")
                await self.message(application, "Second news", locale="en")
                self.assertEqual(len(calls), 1)
                self.assertEqual(application.user_data[42]["news_inbox"].pending, 2)
            finally:
                release_first.set()
                await application.stop()

        self.assertEqual(len(calls), 2)
        self.assertIn("user-facing text in Russian", calls[0]["systemInstruction"]["parts"][0]["text"])
        self.assertIn("user-facing text in Ukrainian", calls[1]["systemInstruction"]["parts"][0]["text"])
        self.assertIn("Что произошло\nЦена выросла", request.replies[-2]["text"])
        self.assertIn("Що сталося\nЦіна зросла", request.replies[-1]["text"])
