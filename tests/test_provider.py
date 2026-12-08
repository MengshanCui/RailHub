import importlib.util
import json
import os
import subprocess
import sys
from unittest import TestCase, mock, skipUnless

from agent_harness.model_interface import OpenAIModel
from benchmark.verifier import exchange


class ProcessTests(TestCase):
    def test_exchange_returns_fixed_payload(self):
        with subprocess.Popen([sys.executable, "-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            self.assertEqual(exchange(child, b"hello", 3), b"hello")

    def test_exchange_honors_deadline(self):
        with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            with self.assertRaises(subprocess.TimeoutExpired):
                exchange(child, b"", 0.15)
            child.kill()
            child.wait()


@skipUnless(importlib.util.find_spec("openai"), "Optional provider SDK is not installed in this interpreter")
class OpenAIAdapterTests(TestCase):
    def test_sdk_tool_call_and_usage_through_mock_transport(self):
        import httpx
        from openai import OpenAI

        def transport(request):
            body = json.loads(request.content)
            self.assertFalse(body["parallel_tool_calls"])
            self.assertEqual(body["tools"][0]["function"]["name"], "list_files")
            return httpx.Response(200, json={
                "id": "fixture-message", "object": "chat.completion", "created": 0, "model": "fixture-rev1",
                "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
                "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                    "role": "assistant", "content": None, "tool_calls": [
                        {"id": "sdk-tool-id", "type": "function", "function": {"name": "list_files", "arguments": "{}"}}
                    ]
                }}],
            })

        with mock.patch.dict(os.environ, {"HARNESS_OPENAI_API_KEY": "fake-test-only"}):
            model = OpenAIModel("fixture")
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            model.client = OpenAI(api_key="fake-test-only", http_client=client, max_retries=0)
            reply = model.respond([{"role": "user", "content": "List files."}], [
                {"type": "function", "function": {"name": "list_files", "parameters": {"type": "object"}}},
            ], timeout=2, max_output_tokens=40)
        self.assertEqual(reply.model_version, "fixture-rev1")
        self.assertEqual(reply.usage["total_tokens"], 18)
        self.assertEqual(reply.message["tool_calls"][0]["function"]["arguments"], "{}")
