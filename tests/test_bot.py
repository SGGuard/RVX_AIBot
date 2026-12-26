import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from telegram import Update
from telegram.ext import Application
from telegram.request import BaseRequest

from rvx_bot.__main__ import build_application, log_update_error
from rvx_bot.config import ConfigurationError, Settings
from rvx_bot.locales import COPY, LANGUAGE_NAMES, NEWS_COPY
from rvx_bot.news import GROQ_MODEL, GROQ_URL, NEWS_INPUT_LIMIT, GroqNewsExplainer


class TelegramStub(BaseRequest):
    def __init__(self):
        self.replies = []
        self.photos = []
        self.endpoints = []
        self.command_languages = []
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
        elif endpoint in {"sendMessage", "editMessageText", "sendPhoto"}:
            self.replies.append(request_data.parameters)
            result = {
                "message_id": 10,
                "date": 0,
                "chat": {"id": 42, "type": "private"},
            }
            if endpoint == "sendPhoto":
                self.photos.append(request_data.multipart_data["photo"][1])
                result["caption"] = self.replies[-1]["caption"]
                result["photo"] = [{"file_id": "test", "file_unique_id": "test", "width": 1, "height": 1}]
            else:
                result["text"] = self.replies[-1]["text"]
            if "reply_markup" in self.replies[-1]:
                result["reply_markup"] = self.replies[-1]["reply_markup"]
        elif endpoint == "answerCallbackQuery":
            result = True
        elif endpoint == "setMyCommands":
            self.command_languages.append(request_data.parameters.get("language_code"))
            result = True
        else:
            raise AssertionError(f"Unexpected Telegram endpoint: {endpoint}")
        return 200, json.dumps({"ok": True, "result": result}).encode()


class ConfigurationTests(unittest.TestCase):
    def test_missing_or_blank_token_fails(self):
        for env in ({}, {"TELEGRAM_BOT_TOKEN": "   "}):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                with self.assertRaisesRegex(ConfigurationError, "TELEGRAM_BOT_TOKEN"):
                    Settings.from_env()

    def test_settings_repr_omits_token(self):
        self.assertNotIn("offline-placeholder", repr(Settings("offline-placeholder")))
        self.assertNotIn("groq-placeholder", repr(Settings("bot", groq_api_key="groq-placeholder")))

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

    def application(self):
        request = TelegramStub()
        polling_request = TelegramStub()
        builder = Application.builder().request(request).get_updates_request(polling_request)
        with patch.object(Application, "builder", return_value=builder):
            application = build_application(Settings("1:offline-placeholder", self.db))
        return application, request, polling_request

    async def message(self, application, text, *, user_id=42, locale="ru", entities=None):
        await application.process_update(Update.de_json({
            "update_id": 1,
            "message": {
                "message_id": 10,
                "date": 0,
                "from": {"id": user_id, "is_bot": False, "first_name": "User", "language_code": locale},
                "chat": {"id": user_id, "type": "private"},
                "text": text,
                "entities": entities or [],
            },
        }, application.bot))

    async def command(self, application, command, *, user_id=42, locale="ru"):
        await self.message(application, command, user_id=user_id, locale=locale, entities=[
            {"type": "bot_command", "offset": 0, "length": len(command)},
        ])

    async def callback(self, application, data, *, user_id=42, chat_id=42, from_photo=False):
        message = {"message_id": 10, "date": 0, "chat": {"id": chat_id, "type": "private"}}
        if from_photo:
            message["caption"] = "RVX"
            message["photo"] = [{"file_id": "test", "file_unique_id": "test", "width": 1, "height": 1}]
        else:
            message["text"] = "Previous message"
        await application.process_update(Update.de_json({
            "update_id": 2,
            "callback_query": {
                "id": "offline-click",
                "chat_instance": "offline-chat",
                "from": {"id": user_id, "is_bot": False, "first_name": "User", "language_code": "ru"},
                "message": message,
                "data": data,
            },
        }, application.bot))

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
        self.assertEqual(request.replies[0]["caption"], f"<b>RVX</b>\n\n{COPY['ru'].welcome}")
        self.assertEqual(request.replies[0]["parse_mode"], "HTML")
        self.assertTrue(request.photos[0].startswith(b"\x89PNG\r\n\x1a\n"))
        keyboard = request.replies[0]["reply_markup"]["inline_keyboard"]
        self.assertEqual(keyboard[0][0]["callback_data"], "news:open")
        self.assertEqual(keyboard[1][0], {
            "text": COPY["ru"].settings_button, "callback_data": "language:open",
        })
        self.assertIn("/settings", request.replies[1]["text"])
        self.assertCountEqual(request.command_languages, ["ru", "uk", None])
        self.assertTrue(request.closed)
        self.assertTrue(polling_request.closed)
        self.assertFalse(application.running)

    async def test_profile_languages_and_unsupported_locale(self):
        application, request, _ = self.application()
        self.assertEqual(COPY.keys(), LANGUAGE_NAMES.keys())
        async with application:
            for locale, expected in (("ru-RU", "ru"), ("uk-UA", "uk"), ("en-US", "en"), ("de", "en")):
                with self.subTest(locale=locale):
                    await self.command(application, "/start", locale=locale)
                    self.assertIn(COPY[expected].welcome, request.replies[-1]["caption"])

    async def test_settings_button_on_photo_sends_a_separate_language_menu(self):
        application, request, _ = self.application()
        async with application:
            await self.command(application, "/start")
            await self.callback(application, "language:open", from_photo=True)
            self.assertEqual(len(request.photos), 1)
            self.assertEqual(request.endpoints[-2:], ["answerCallbackQuery", "sendMessage"])
            menu = request.replies[-1]
            self.assertEqual(menu["text"], COPY["ru"].language_prompt)
            self.assertEqual(len(menu["reply_markup"]["inline_keyboard"]), 3)
            await self.callback(application, "language:uk")
            await self.command(application, "/start")
            self.assertIn(COPY["uk"].welcome, request.replies[-1]["caption"])

    async def test_start_falls_back_to_text_when_logo_is_unavailable(self):
        application, request, _ = self.application()
        with patch("rvx_bot.handlers.WELCOME_IMAGE", self.db.with_name("missing.png")):
            async with application:
                await self.command(application, "/start")
        self.assertEqual(request.photos, [])
        self.assertIn(COPY["ru"].welcome, request.replies[-1]["text"])
        self.assertIn("reply_markup", request.replies[-1])

    async def test_settings_persist_across_instances_and_isolate_two_users(self):
        application, request, _ = self.application()
        async with application:
            await self.command(application, "/settings")
            self.assertEqual(request.replies[-1]["text"], COPY["ru"].language_prompt)
            keyboard = request.replies[-1]["reply_markup"]["inline_keyboard"]
            self.assertEqual([row[0]["text"] for row in keyboard], ["✓ Русский", "Українська", "English"])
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

    async def test_handler_error_logs_only_exception_type(self):
        context = type("Context", (), {"error": RuntimeError("private payload")})()
        with self.assertLogs("rvx_bot", level="ERROR") as logs:
            await log_update_error(None, context)
        self.assertEqual(logs.output, ["ERROR:rvx_bot:Telegram handler failed (RuntimeError)"])

    async def test_news_rejects_invalid_input_and_analyzes_one_message(self):
        calls = []

        def groq(request):
            calls.append(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{
                "finish_reason": "stop",
                "message": {"content": json.dumps({
                    "happened": "Событие", "matters": "Контекст", "unknown": "Детали",
                })},
            }]})

        application, request, _ = self.application()
        async with httpx.AsyncClient(transport=httpx.MockTransport(groq)) as client, application:
            application.bot_data["news_explainer"] = GroqNewsExplainer(client)
            await application.start()
            try:
                await self.message(application, "Unsolicited message")
                self.assertEqual(request.replies, [])
                await self.callback(application, "news:open", from_photo=True)
                self.assertIn("2000", request.replies[-1]["text"])

                await self.message(application, "а" * (NEWS_INPUT_LIMIT + 1))
                self.assertEqual(request.replies[-1]["text"], NEWS_COPY["ru"].invalid_length.format(limit=2000))
                await self.message(application, "https://example.invalid")
                self.assertEqual(request.replies[-1]["text"], NEWS_COPY["ru"].links)
                await self.message(application, "Читать", entities=[{
                    "type": "text_link", "offset": 0, "length": 6, "url": "https://example.invalid",
                }])
                self.assertEqual(request.replies[-1]["text"], NEWS_COPY["ru"].links)
                self.assertEqual(calls, [])

                article = "а" * NEWS_INPUT_LIMIT
                await self.message(application, article)
                await self.message(application, "Second unsolicited message")
            finally:
                await application.stop()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["messages"][1], {"role": "user", "content": article})
        self.assertEqual(calls[0]["model"], GROQ_MODEL)
        self.assertEqual(request.replies[-1]["text"], (
            "Что произошло\nСобытие\n\nПочему это важно\nКонтекст\n\nЧего пока не знаем\nДетали"
        ))

    async def test_news_provider_failure_is_localized_and_offers_manual_retry(self):
        for failure in ("503", "timeout", "malformed"):
            with self.subTest(failure=failure):
                calls = []

                def groq(request):
                    calls.append(str(request.url))
                    if failure == "timeout":
                        raise httpx.ReadTimeout("internal timeout", request=request)
                    if failure == "malformed":
                        return httpx.Response(200, json={"unexpected": True})
                    return httpx.Response(503, json={"error": "internal failure"})

                application, request, _ = self.application()
                async with httpx.AsyncClient(transport=httpx.MockTransport(groq)) as client, application:
                    application.bot_data["news_explainer"] = GroqNewsExplainer(client)
                    await application.start()
                    try:
                        await self.callback(application, "language:uk")
                        await self.callback(application, "news:open")
                        await self.message(application, "Текст новини", locale="en")
                    finally:
                        await application.stop()
                self.assertEqual(calls, [GROQ_URL])
                self.assertEqual(request.replies[-1]["text"], NEWS_COPY["uk"].unavailable)
                self.assertEqual(
                    request.replies[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"],
                    "news:open",
                )
                self.assertFalse(application.user_data[42].get("news_busy"))

    async def test_news_uses_saved_language_for_prompt_and_headings(self):
        languages = {"ru": "Russian", "uk": "Ukrainian", "en": "English"}
        for code, language in languages.items():
            with self.subTest(code=code):
                calls = []

                def groq(request):
                    calls.append(json.loads(request.content))
                    return httpx.Response(200, json={"choices": [{
                        "finish_reason": "stop",
                        "message": {"content": '{"happened":"one","matters":"two","unknown":"three"}'},
                    }]})

                application, request, _ = self.application()
                async with httpx.AsyncClient(transport=httpx.MockTransport(groq)) as client, application:
                    application.bot_data["news_explainer"] = GroqNewsExplainer(client)
                    await application.start()
                    try:
                        await self.callback(application, f"language:{code}")
                        await self.callback(application, "news:open")
                        await self.message(application, "A news item", locale="de")
                    finally:
                        await application.stop()
                self.assertIn(f"entirely in {language}", calls[0]["messages"][0]["content"])
                self.assertEqual(request.replies[-1]["text"].splitlines()[::3], list(NEWS_COPY[code].headings))
