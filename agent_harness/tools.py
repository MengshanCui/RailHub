"""The model can request only operations registered here."""
from dataclasses import dataclass
import json


class ToolError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    properties: dict
    required: tuple[str, ...]
    handler: object

    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": self.properties,
                    "required": list(self.required),
                },
            },
        }


class Registry:
    def __init__(self, tools):
        self.tools = {tool.name: tool for tool in tools}

    def definitions(self):
        return [tool.schema() for tool in self.tools.values()]

    def invoke(self, name, arguments):
        if not isinstance(name, str) or name not in self.tools:
            raise ToolError("unknown_tool", "Choose one of the tools in the tool definitions.")
        tool = self.tools[name]
        if not isinstance(arguments, dict):
            raise ToolError("invalid_arguments", "Arguments must be a JSON object.")
        missing = set(tool.required) - arguments.keys()
        extra = arguments.keys() - tool.properties.keys()
        if missing or extra:
            raise ToolError(
                "invalid_arguments", f"Missing fields: {sorted(missing)}. Unknown fields: {sorted(extra)}."
            )
        for key, value in arguments.items():
            rule = tool.properties[key]
            if rule["type"] == "string":
                valid = isinstance(value, str) and rule.get("minLength", 0) <= len(value) <= rule["maxLength"]
            else:
                valid = type(value) is int and rule["minimum"] <= value <= rule["maximum"]
            if not valid:
                raise ToolError("invalid_arguments", f"Field '{key}' must match its declared schema.")
        return tool.handler(**arguments)


def parse_arguments(raw):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result

    try:
        return json.loads(raw, object_pairs_hook=unique_pairs)
    except (ValueError, TypeError, RecursionError):
        raise ToolError("invalid_arguments", "Send a JSON object with unique keys.") from None


def text(maximum, minimum=1):
    return {"type": "string", "minLength": minimum, "maxLength": maximum}


def integer(maximum, minimum=1):
    return {"type": "integer", "minimum": minimum, "maximum": maximum}


def build_registry(workspace, run_tests):
    return Registry([
        Tool("list_files", "List the task's editable snapshot files.", {}, (), workspace.list_files),
        Tool("read_file", "Read a 1-indexed range from a snapshot file.",
             {"path": text(120), "start_line": integer(1000), "end_line": integer(1000)},
             ("path",), workspace.read),
        Tool("search_code", "Search for literal text in the snapshot.", {"query": text(160)},
             ("query",), workspace.search),
        Tool("edit_file", "Replace exactly one matching text block in an editable file.",
             {"path": text(120), "old": text(8000), "new": text(8000, 0)},
             ("path", "old", "new"), workspace.edit),
        Tool("run_tests", "Run the task's approved visible tests. No shell arguments.",
             {}, (), run_tests),
        Tool("get_diff", "Return the current unified diff against the snapshot.",
             {}, (), workspace.diff),
        Tool("finish_task", "Report what was done and hand the result to verification.",
             {"summary": text(1000)}, ("summary",), lambda summary: {"summary": summary}),
    ])
