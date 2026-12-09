"""RailHub ASGI entrypoint; imports never call providers or open Chroma."""
from pathlib import Path
from railhub_runtime.api import create_app

frontend_dist = Path(__file__).resolve().parent / "frontend" / "dist"
frontend_index = frontend_dist / "index.html"
app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=4000)
