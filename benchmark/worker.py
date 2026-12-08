"""Container worker. Inputs contain public arguments only, never expected outputs."""
from contextlib import nullcontext, redirect_stdout, redirect_stderr
from types import SimpleNamespace
import io
import json
import sys
import logging


def run_case(source, task_id, inputs):
    calls = []
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            scope = {"__name__": "rail_candidate", "logger": logging.getLogger("worker")}
            if task_id == "embedding-batch":
                def embeddings(batch):
                    calls.append(list(batch))
                    return [f"vec:{word}" for word in batch][int(inputs.get("short", False)):]

                scope["get_embeddings"] = embeddings
            elif task_id == "rerank-duplicate":
                class Encoding(dict):
                    def to(self, device):
                        return self

                def tokenizer(pairs, **kwargs):
                    calls.append(len(pairs))
                    return Encoding(count=len(pairs))

                def model(count):
                    values = [SimpleNamespace(item=lambda s=score: s) for score in inputs["scores"]]
                    return SimpleNamespace(logits=SimpleNamespace(squeeze=lambda _: values))

                scope.update(tokenizer=tokenizer, model=model, torch=SimpleNamespace(no_grad=nullcontext),
                             device="cpu")
            exec(compile(source, "target.py", "exec"), scope)
            if task_id == "embedding-batch":
                value = scope["generate_vectors"](inputs["data"], inputs["size"])
            elif task_id == "rerank-duplicate":
                docs = [SimpleNamespace(page_content=text) for text in inputs["docs"]]
                value = scope["format_docs"](docs, "Which example matches this query?")
            else:
                value = scope["split_text"](inputs["paragraphs"], inputs["size"], inputs["overlap"])
        return {"value": value, "calls": calls, "exception": None}
    except Exception as exc:
        return {"value": None, "calls": calls, "exception": type(exc).__name__}


def main():
    payload = json.load(sys.stdin)
    result = [run_case(payload["source"], payload["task_id"], item) for item in payload["inputs"]]
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
