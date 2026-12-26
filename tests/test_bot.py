import json
import os
import unittest
from unittest.mock import patch

from telegram import Update
from telegram.ext import Application
from telegram.request import BaseRequest

from rvx_bot.__main__ import build_application, log_update_error
from rvx_bot.config import ConfigurationError, Settings


class TelegramStub(BaseRequest):
    def __init__(self):
        self.replies = []
        self.closed = False

    async def initialize(self):
        pass

    async def shutdown(self):
        self.closed = True

    async def do_request(self, url, method, request_data=None, **timeouts):
        endpoint = url.rsplit("/", 1)[-1]
        if endpoint == "getMe":
            result = {"id": 1, "is_bot": True, "first_name": "RVX", "username": "rvx_testbot"}
        elif endpoint == "sendMessage":
            self.replies.append(request_data.parameters["text"])
            result = {
                "message_id": 10,
                "date": 0,
                "chat": {"id": 42, "type": "private"},
                "text": self.replies[-1],
            }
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


class BotTests(unittest.IsolatedAsyncioTestCase):
    async def test_commands_and_application_shutdown(self):
        request = TelegramStub()
        polling_request = TelegramStub()
        builder = Application.builder().request(request).get_updates_request(polling_request)
        with patch.object(Application, "builder", return_value=builder):
            application = build_application(Settings("1:offline-placeholder"))
        async with application:
            await application.start()
            try:
                for update_id, command in enumerate(("/start", "/help"), start=1):
                    update = Update.de_json({
                        "update_id": update_id,
                        "message": {
                            "message_id": update_id,
                            "date": 0,
                            "chat": {"id": 42, "type": "private"},
                            "text": command,
                            "entities": [{"type": "bot_command", "offset": 0, "length": len(command)}],
                        },
                    }, application.bot)
                    await application.process_update(update)
            finally:
                await application.stop()
        self.assertEqual(len(request.replies), 2)
        self.assertIn("Привет", request.replies[0])
        self.assertIn("/start", request.replies[1])
        self.assertIn("/help", request.replies[1])
        self.assertTrue(request.closed)
        self.assertTrue(polling_request.closed)
        self.assertFalse(application.running)

    async def test_handler_error_logs_only_exception_type(self):
        context = type("Context", (), {"error": RuntimeError("private payload")})()
        with self.assertLogs("rvx_bot", level="ERROR") as logs:
            await log_update_error(None, context)
        self.assertEqual(logs.output, ["ERROR:rvx_bot:Telegram handler failed (RuntimeError)"])
