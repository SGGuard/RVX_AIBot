import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from telegram import Update
from telegram.ext import Application
from telegram.request import BaseRequest

from rvx_bot.__main__ import build_application, log_update_error
from rvx_bot.config import ConfigurationError, Settings
from rvx_bot.locales import COPY, LANGUAGE_NAMES


class TelegramStub(BaseRequest):
    def __init__(self):
        self.replies = []
        self.command_languages = []
        self.closed = False

    async def initialize(self):
        pass

    async def shutdown(self):
        self.closed = True

    async def do_request(self, url, method, request_data=None, **timeouts):
        endpoint = url.rsplit("/", 1)[-1]
        if endpoint == "getMe":
            result = {"id": 1, "is_bot": True, "first_name": "RVX", "username": "rvx_testbot"}
        elif endpoint in {"sendMessage", "editMessageText"}:
            self.replies.append(request_data.parameters)
            result = {
                "message_id": 10,
                "date": 0,
                "chat": {"id": 42, "type": "private"},
                "text": self.replies[-1]["text"],
            }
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

    async def command(self, application, command, *, user_id=42, locale="ru"):
        await application.process_update(Update.de_json({
            "update_id": 1,
            "message": {
                "message_id": 10,
                "date": 0,
                "from": {"id": user_id, "is_bot": False, "first_name": "User", "language_code": locale},
                "chat": {"id": user_id, "type": "private"},
                "text": command,
                "entities": [{"type": "bot_command", "offset": 0, "length": len(command)}],
            },
        }, application.bot))

    async def callback(self, application, data, *, user_id=42, chat_id=42):
        await application.process_update(Update.de_json({
            "update_id": 2,
            "callback_query": {
                "id": "offline-click",
                "chat_instance": "offline-chat",
                "from": {"id": user_id, "is_bot": False, "first_name": "User", "language_code": "ru"},
                "message": {
                    "message_id": 10, "date": 0, "chat": {"id": chat_id, "type": "private"},
                    "text": "Previous message",
                },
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
        self.assertEqual(request.replies[0]["text"], COPY["ru"].welcome)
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
                    self.assertEqual(request.replies[-1]["text"], COPY[expected].welcome)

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
            self.assertEqual(request.replies[-1]["text"], COPY["uk"].welcome)
            await self.command(restarted, "/start", user_id=51, locale="ru")
            self.assertEqual(request.replies[-1]["text"], COPY["ru"].welcome)
            await self.callback(restarted, "language:en")
            await self.command(restarted, "/start")
            self.assertEqual(request.replies[-1]["text"], COPY["en"].welcome)

    async def test_handler_error_logs_only_exception_type(self):
        context = type("Context", (), {"error": RuntimeError("private payload")})()
        with self.assertLogs("rvx_bot", level="ERROR") as logs:
            await log_update_error(None, context)
        self.assertEqual(logs.output, ["ERROR:rvx_bot:Telegram handler failed (RuntimeError)"])
