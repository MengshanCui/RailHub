"""Scripted decisions for an offline control-flow experiment."""
import json

from agent_harness.model_interface import Reply
from .reference import reference_source


class MockModel:
    name = "scripted-rail-fixture"
    source = "mock"
    redaction_values = ()

    def __init__(self, task):
        self.task = task

    def respond(self, messages, tools, *, timeout, max_output_tokens):
        turn = sum(message["role"] == "assistant" for message in messages)
        last = next((message for message in reversed(messages) if message["role"] == "tool"), None)
        tool = json.loads(last["content"]) if last else {}
        if turn == 0:
            name, args = "list_files", {}
        elif turn == 1:
            name, args = "read_file", {"path": "target.py"}
        elif turn == 2:
            name, args = "edit_file", {"path": "target.py", "old": self.task.source}
        elif turn == 3 and tool.get("error_code") == "invalid_arguments":
            name, args = "edit_file", {"path": "target.py", "old": self.task.source,
                                      "new": reference_source(self.task.task_id)}
        elif turn == 4:
            name, args = "run_tests", {}
        else:
            summary = ("Visible checks passed. Submit the edit."
                       if tool.get("data", {}).get("passed") else "Submit the current snapshot for independent checking.")
            name, args = "finish_task", {"summary": summary}
        message = {
            "role": "assistant", "content": None,
            "tool_calls": [{"id": f"scripted-{turn}", "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}],
        }
        return Reply(message, model_version="mock-1")
