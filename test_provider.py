"""Offline integration tests with KiraAI core on PYTHONPATH."""

import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx
from provider import provider as q

from core.provider import ModelInfo, ModelType, RemoteModelInfo
from core.provider.model_sources.models_dev import _parse_catalog


class ProviderTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.provider = q.QwenTokenPlanProvider("test", "test", {"api_key": "test"})
        self.requests = []
        self.responses = []

        def respond(request):
            self.requests.append(request)
            return self.responses.pop(0)

        factory = httpx.AsyncClient
        self.clients = self.enterContext(
            patch.object(
                httpx,
                "AsyncClient",
                side_effect=lambda **kw: factory(
                    transport=httpx.MockTransport(respond), **kw
                ),
            )
        )
        self.load = self.enterContext(
            patch.object(q.models_dev_client, "_load", return_value={})
        )

    async def test_catalog(self):
        raw = {
            "id": "qwen-test",
            "limit": {"context": 100, "input": 80, "output": 20},
            "tool_call": True,
            "modalities": {"input": ["text", "image"]},
            "reasoning_options": [{"type": "toggle"}],
        }
        self.load.return_value = _parse_catalog(
            json.dumps({"alibaba-cn": {"models": {"qwen-test": raw}}}).encode()
        )
        self.responses.append(
            httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "qwen-test",
                            "name": "Remote",
                            "metadata": {"limits": {"input": 70}},
                        },
                        {"id": "new-tts"},
                    ]
                },
            )
        )
        (model,) = await self.provider.get_model_list(ModelType.LLM)
        self.assertIsInstance(model, RemoteModelInfo)
        self.assertIs(model.model_type, ModelType.LLM)
        self.assertEqual(model.name, "Remote")
        metadata = model.to_public_dict()["metadata"]
        self.assertEqual(
            metadata["limits"], {"context": 100, "input": 70, "output": 20}
        )
        self.assertTrue(metadata["capabilities"]["tool_call"])
        self.assertTrue(model.metadata.capabilities.vision)
        self.assertTrue(metadata["reasoning_options"]["toggle"])
        (tts,) = await self.provider.get_model_list(ModelType.TTS)
        self.assertEqual(tts.to_public_dict()["id"], "new-tts")
        self.assertFalse(tts.metadata.to_dict())
        self.assertEqual(len(self.requests), 1)

    async def test_fallback(self):
        self.responses.append(httpx.Response(503))
        self.load.side_effect = OSError("offline")
        with self.assertLogs(level="WARNING"):
            models = await self.provider.get_model_list(ModelType.LLM)
        self.assertTrue(models)
        self.assertTrue(
            all(
                m.model_type is ModelType.LLM and m.to_public_dict()["id"]
                for m in models
            )
        )

    async def test_lifecycle(self):
        for kind, cls in self.provider.models.items():
            if kind is ModelType.LLM:
                continue
            client = cls(ModelInfo(kind, "test", "test", "test"))
            self.assertIsNone(client.client)
            await client.initialize()
            first = client.client
            await client.initialize()
            self.assertIs(client.client, first)
            updated = ModelInfo(
                kind, "test", "test", "test", {"api_key": "new"}, model_name="new"
            )
            self.assertTrue(client.reload(updated))
            await client.terminate()
            self.assertTrue(first.is_closed)
            await client.initialize()
            self.assertIsNot(first, client.client)
            self.assertIs(client.model, updated)
            await client.terminate()

    async def test_tts_reload_and_download(self):
        client = q.QwenTokenPlanTTSClient(
            ModelInfo(ModelType.TTS, "old", "test", "test")
        )
        await client.initialize()
        client.reload(
            ModelInfo(
                ModelType.TTS,
                "old",
                "test",
                "test",
                {"api_key": "new", "region": "singapore"},
                {"voice": "new-voice"},
                "new-model",
            )
        )
        await client.terminate()
        await client.initialize()
        self.addAsyncCleanup(client.terminate)
        self.responses.extend(
            [
                httpx.Response(
                    200, json={"output": {"audio": {"url": "https://media.test/file"}}}
                ),
                httpx.Response(200, content=b"audio"),
            ]
        )
        await client.text_to_speech("test")
        post, download = self.requests
        self.assertIn("ap-southeast-1", post.url.host)
        self.assertEqual(post.headers["authorization"], "Bearer new")
        self.assertEqual(json.loads(post.content)["model"], "new-model")
        self.assertEqual(json.loads(post.content)["input"]["voice"], "new-voice")
        self.assertNotIn("authorization", download.headers)
        self.assertEqual(self.clients.call_count, 2)

    async def test_video_polling(self):
        client = q.QwenTokenPlanVideoClient(
            ModelInfo(ModelType.VIDEO, "test-t2v", "test", "test", {"api_key": "test"})
        )
        await client.initialize()
        self.addAsyncCleanup(client.terminate)
        for output in [
            {"task_id": "123"},
            {"task_status": "RUNNING"},
            {"task_status": "SUCCEEDED", "video_url": "https://media.test/video"},
        ]:
            self.responses.append(httpx.Response(200, json={"output": output}))
        with patch.object(q.asyncio, "sleep"):
            await client.generate_video("test")
        self.assertEqual([r.method for r in self.requests], ["POST", "GET", "GET"])
        self.clients.assert_called_once()
