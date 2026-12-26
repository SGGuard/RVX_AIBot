import json
import socket
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from telegram import Message

from rvx_bot.news import GeminiNewsExplainer, NewsUnavailable
from rvx_bot.news_budget import RPD_LIMIT, RPM_LIMIT, TPM_LIMIT, NewsBudget
from rvx_bot.news_urls import canonical_public_url, select_public_links, split_message_links, verified_sources


SOURCE = "https://www.iana.org/help/example-domains"


class LinkPolicyTests(unittest.IsolatedAsyncioTestCase):
    def test_rejects_private_or_secret_urls_before_dns(self):
        refused = (
            "http://localhost/page", "http://10.0.0.1/", "http://[::1]/",
            "https://portal.internal/", "https://user:pass@example.org/article",
            "https://example.org/?access_token=placeholder", "https://example.org/#token",
            "https://example.org/reset/placeholder", "https://example.org/%74oken",
            "https://example.org:8443/", "ftp://example.org/article",
            "https://example.org/0123456789abcdef0123456789abcdef",
        )
        for url in refused:
            with self.subTest(url=url):
                self.assertIsNone(canonical_public_url(url))
        self.assertEqual(canonical_public_url("HTTPS://WWW.IANA.ORG:443/help/example-domains"), SOURCE)

    async def test_rejects_mixed_dns_and_never_resolves_private_literal_or_third_link(self):
        async def resolve(host, *args, **kwargs):
            if host == "missing.example.org":
                raise socket.gaierror()
            return [(None, None, None, None, ("1.1.1.1", 443)), (None, None, None, None, ("192.168.1.2", 443))]

        dns = AsyncMock(side_effect=resolve)
        with patch("asyncio.BaseEventLoop.getaddrinfo", new=dns):
            links = await select_public_links([
                "https://example.org/news", "https://missing.example.org/news", "http://127.0.0.1/",
            ])
        self.assertEqual((links.urls, links.rejected, links.unreachable, links.excess), ((), 1, 1, 1))
        self.assertEqual(dns.await_count, 2)

    def test_strips_hidden_caption_link_using_utf16_offsets(self):
        message = Message.de_json({
            "message_id": 1, "date": 0, "chat": {"id": 42, "type": "private"},
            "caption": "📰 Читать — новость",
            "caption_entities": [{"type": "text_link", "offset": 3, "length": 6, "url": SOURCE}],
        }, None)
        text, urls = split_message_links(message)
        self.assertEqual(text.split(), ["📰", "—", "новость"])
        self.assertEqual(urls, [SOURCE])

    def test_metadata_requires_success_for_the_requested_url(self):
        metadata = {"url_metadata": [
            {"retrieved_url": SOURCE, "url_retrieval_status": "URL_RETRIEVAL_STATUS_ERROR"},
            {"retrieved_url": "https://example.org/", "url_retrieval_status": "URL_RETRIEVAL_STATUS_SUCCESS"},
        ]}
        self.assertEqual(verified_sources(metadata, (SOURCE,)), ())
        metadata["url_metadata"][0]["url_retrieval_status"] = "URL_RETRIEVAL_STATUS_SUCCESS"
        self.assertEqual(verified_sources(metadata, (SOURCE,)), (SOURCE,))


class NewsBudgetTests(unittest.TestCase):
    def test_rolling_request_and_token_limits_and_daily_limit(self):
        with patch("rvx_bot.news_budget.time.monotonic", return_value=0) as clock:
            budget = NewsBudget()
            for _ in range(RPM_LIMIT):
                self.assertIsNotNone(budget.reserve(1))
            self.assertIsNone(budget.reserve(1))
            clock.return_value = 60
            entry = budget.reserve(TPM_LIMIT - 1)
            self.assertIsNotNone(entry)
            self.assertIsNone(budget.reserve(2))
            budget.reconcile(entry, {"totalTokenCount": 1, "toolUsePromptTokenCount": 3})
            self.assertEqual(entry.tokens, 3)
            self.assertIsNotNone(budget.reserve(2))

            daily = NewsBudget()
            for index in range(RPD_LIMIT):
                clock.return_value = index * 60
                self.assertIsNotNone(daily.reserve(1))
            clock.return_value = RPD_LIMIT * 60
            self.assertIsNone(daily.reserve(1))
            clock.return_value = 86_400
            self.assertIsNotNone(daily.reserve(1))


class GeminiLinkTests(unittest.IsolatedAsyncioTestCase):
    async def test_language_correction_respects_remaining_deadline_and_budget(self):
        wrong = {"kind": "news", "happened": "The market has risen after the report.", "matters": "Context", "unknown": "Details",
                 "crypto": {"relation": "not_established"}, "stocks": {"relation": "not_established"}}
        for setting in ("deadline", "budget"):
            with self.subTest(setting=setting):
                calls = []

                def respond(request):
                    calls.append(request)
                    return httpx.Response(200, json={"candidates": [{
                        "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(wrong)}]},
                    }]})

                limit = patch("rvx_bot.news.TEXT_DEADLINE", 0.8) if setting == "deadline" else patch(
                    "rvx_bot.news_budget.RPM_LIMIT", 1,
                )
                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    explainer = GeminiNewsExplainer(client)
                    with limit, self.assertRaisesRegex(NewsUnavailable, "^language_mismatch$"):
                        await explainer.explain("Новость", "Russian")
                self.assertEqual(len(calls), 1)
                self.assertEqual(len(explainer.budget.requests), 1)

    async def test_language_correction_never_retries_a_gateway_error_or_changes_answer_kind(self):
        def prepared(kind, answer):
            return httpx.Response(200, json={"candidates": [{
                "finishReason": "STOP",
                "content": {"parts": [{"text": json.dumps({"kind": kind, "answer": answer})}]},
            }]})

        for failure in ("503", "shape"):
            with self.subTest(failure=failure):
                calls = []

                def respond(request):
                    calls.append(request)
                    if len(calls) == 1:
                        return prepared("education", "The fee is paid by the buyer.")
                    if failure == "503":
                        return httpx.Response(503)
                    return prepared("trade", "Комиссию платит покупатель.")

                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    explainer = GeminiNewsExplainer(client)
                    with self.assertRaisesRegex(NewsUnavailable, "^language_mismatch$"):
                        await explainer.explain("Запитання", "Russian")
                self.assertEqual(len(calls), 2)
                self.assertEqual(len(explainer.budget.requests), 2)

    async def test_structured_news_requires_two_valid_market_assessments(self):
        news = {"kind": "news", "happened": "Event", "matters": "Context", "unknown": "Details"}
        absent = {"relation": "not_established", "mechanism": "Unsupported speculation"}
        payloads = [
            {**news, "crypto": absent},
            {**news, "crypto": {"relation": "certain", "mechanism": "Claim"}, "stocks": absent},
            {**news, "crypto": {"relation": "direct", "mechanism": ""}, "stocks": absent},
            {**news, "crypto": absent, "stocks": absent},
        ]
        responses = iter(payloads)

        def respond(request):
            return httpx.Response(200, json={"candidates": [{
                "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(next(responses))}]},
            }]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            explainer = GeminiNewsExplainer(client)
            for _ in payloads[:-1]:
                with self.assertRaisesRegex(NewsUnavailable, "^invalid_response$"):
                    await explainer.explain("News", "English")
            result = await explainer.explain("News", "English")

        self.assertEqual(result.explanation.crypto.mechanism, "")
        self.assertEqual(result.explanation.stocks.mechanism, "")

    async def test_unread_sources_discard_first_output_and_fall_back_without_tools(self):
        requests = []

        def respond(request):
            requests.append((json.loads(request.content), request.extensions["timeout"]["read"]))
            fake = not bool(requests[-1][0].get("tools"))
            payload = dict.fromkeys(("happened", "matters", "unknown"), "text only" if fake else "unverified page")
            payload.update(
                kind="news",
                crypto={"relation": "not_established", "mechanism": ""},
                stocks={"relation": "not_established", "mechanism": ""},
            )
            return httpx.Response(200, json={"candidates": [{
                "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(payload)}]},
            }]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            result = await GeminiNewsExplainer(client).explain("Given text", "English", urls=(SOURCE,))
        self.assertEqual(result.sources, ())
        self.assertEqual(result.explanation.happened, "text only")
        self.assertGreater(requests[0][1], 39)
        self.assertLessEqual(requests[0][1], 40)
        self.assertEqual(requests[1][1], 20)
        self.assertNotIn("tools", requests[1][0])
        self.assertEqual(requests[1][0]["contents"][0]["parts"], [{"text": "Given text"}])

    async def test_503_retries_once_and_charges_both_requests_within_original_deadline(self):
        requests = []

        def respond(request):
            requests.append(request.extensions["timeout"]["read"])
            if len(requests) == 1:
                return httpx.Response(503, json={"error": "private diagnostic"})
            payload = {"kind": "education", "answer": "Periodic payments"}
            return httpx.Response(200, json={"candidates": [{
                "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(payload)}]},
            }]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            explainer = GeminiNewsExplainer(client)
            with self.assertLogs("rvx_bot") as logs:
                result = await explainer.explain("Private question", "English")

        self.assertEqual(result.explanation.text, "Periodic payments")
        self.assertEqual(len(requests), 2)
        self.assertEqual(len(explainer.budget.requests), 2)
        self.assertLessEqual(requests[0], 20)
        self.assertLessEqual(requests[1], requests[0] - 1)
        output = "\n".join(logs.output)
        self.assertIn("Gemini request outcome=http_503 duration_ms=", output)
        self.assertIn("Gemini request retry reason=http_503", output)
        self.assertIn("Gemini request outcome=http_200 duration_ms=", output)
        self.assertNotIn("Private question", output)
        self.assertNotIn("private diagnostic", output)

    async def test_gateway_errors_retry_at_most_once(self):
        for status in (502, 503, 504):
            with self.subTest(status=status):
                requests = []

                def respond(request):
                    requests.append(request)
                    return httpx.Response(status)

                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    explainer = GeminiNewsExplainer(client)
                    with patch("rvx_bot.news.RETRY_DELAY", 0), self.assertRaisesRegex(
                        NewsUnavailable, f"^http_{status}$",
                    ):
                        await explainer.explain("News", "English")
                self.assertEqual(len(requests), 2)
                self.assertEqual(len(explainer.budget.requests), 2)

    async def test_url_context_and_text_fallback_share_one_gateway_retry(self):
        had_tools = []

        def respond(request):
            had_tools.append("tools" in json.loads(request.content))
            if len(had_tools) == 2:
                return httpx.Response(200, json={"candidates": [{}]})
            return httpx.Response(503)

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            explainer = GeminiNewsExplainer(client)
            with patch("rvx_bot.news.RETRY_DELAY", 0), self.assertRaisesRegex(NewsUnavailable, "^http_503$"):
                await explainer.explain("Given text", "English", urls=(SOURCE,))

        self.assertEqual(had_tools, [True, True, False])
        self.assertEqual(len(explainer.budget.requests), 3)

    async def test_503_does_not_retry_when_remaining_deadline_or_budget_is_too_small(self):
        for setting in ("deadline", "budget"):
            with self.subTest(setting=setting):
                requests = []

                def respond(request):
                    requests.append(request)
                    return httpx.Response(503)

                limit = patch("rvx_bot.news.TEXT_DEADLINE", 1.5) if setting == "deadline" else patch(
                    "rvx_bot.news_budget.RPM_LIMIT", 1,
                )
                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    explainer = GeminiNewsExplainer(client)
                    with limit, self.assertRaisesRegex(NewsUnavailable, "^http_503$"):
                        await explainer.explain("News", "English")
                self.assertEqual(len(requests), 1)
                self.assertEqual(len(explainer.budget.requests), 1)

    async def test_429_sets_cooldown_without_retry(self):
        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(429, headers={"Retry-After": "65"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            explainer = GeminiNewsExplainer(client)
            with self.assertRaisesRegex(NewsUnavailable, "^http_429$"):
                await explainer.explain("One", "English")
            with self.assertRaisesRegex(NewsUnavailable, "^rate_limit$"):
                await explainer.explain("Two", "English")
        self.assertEqual(len(requests), 1)
