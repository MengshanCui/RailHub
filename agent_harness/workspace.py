"""A task snapshot limited to explicitly versioned source files."""
from difflib import unified_diff
import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
import os

from .tools import ToolError

MAX_FILE_BYTES = 16384


class Workspace:
    def __init__(self, directory, originals, redactor, *, resume=False):
        self.root = Path(directory)
        self.originals = originals
        self.redactor = redactor
        if not resume:
            self.root.mkdir(mode=0o700)
            for name, source in originals.items():
                (self.root / name).write_text(source, encoding="utf-8")
        self.check()

    def path(self, name):
        if name not in self.originals or self.root.is_symlink():
            raise ToolError("path_not_allowed", "Use a file listed by list_files.")
        item = self.root / name
        if item.is_symlink() or not item.is_file() or item.stat().st_nlink != 1:
            raise ToolError("workspace_changed", "The snapshot contains an unexpected file.")
        return item

    def check(self):
        if self.root.is_symlink() or set(p.name for p in self.root.iterdir()) != set(self.originals):
            raise ToolError("workspace_changed", "The snapshot contains an unexpected path.")
        for path in self.originals:
            self.content(path)

    def content(self, path):
        item = self.path(path)
        if item.stat().st_size > MAX_FILE_BYTES:
            raise ToolError("file_too_large", "This file exceeds the snapshot file limit.")
        return item.read_text(encoding="utf-8")

    def list_files(self):
        return {"files": sorted(self.originals)}

    def read(self, path, start_line=1, end_line=None):
        lines = self.content(path).splitlines()
        stop = min(len(lines), end_line or start_line + 149)
        if (end_line is not None and end_line < start_line) or stop - start_line >= 150:
            raise ToolError("invalid_range", "Request up to 150 lines with start_line <= end_line.")
        return {
            "path": path, "total_lines": len(lines),
            "lines": [{"line": i, "text": value} for i, value in enumerate(lines[start_line - 1:stop], start_line)],
        }

    def search(self, query):
        matches = []
        for path in sorted(self.originals):
            for number, line in enumerate(self.content(path).splitlines(), 1):
                if query in line:
                    matches.append({"path": path, "line": number, "text": line})
        return {"matches": matches[:40], "truncated": len(matches) > 40}

    def edit(self, path, old, new):
        current = self.content(path)
        matches = current.count(old)
        if matches != 1:
            raise ToolError("edit_mismatch", f"Expected exactly one match, found {matches}. Read the current file again.")
        updated = current.replace(old, new, 1)
        if len(updated.encode()) > MAX_FILE_BYTES:
            raise ToolError("file_too_large", "The replacement would exceed the file limit.")
        if self.redactor(updated) != updated:
            raise ToolError("sensitive_content", "The replacement contains content blocked by the redactor.")
        destination = self.path(path)
        with NamedTemporaryFile("w", encoding="utf-8", dir=self.root, delete=False) as handle:
            temp = Path(handle.name)
            try:
                handle.write(updated)
                handle.flush()
                os.fsync(handle.fileno())
                os.replace(temp, destination)
            finally:
                temp.unlink(missing_ok=True)
        return {"path": path, "changed": updated != current}

    def digest(self):
        self.check()
        sha = hashlib.sha256()
        for name in sorted(self.originals):
            sha.update(name.encode() + b"\0" + self.content(name).encode() + b"\0")
        return sha.hexdigest()

    def diff(self):
        self.check()
        sections = []
        for name, original in sorted(self.originals.items()):
            current = self.content(name)
            for line in unified_diff(
                original.splitlines(keepends=True), current.splitlines(keepends=True),
                fromfile=f"a/{name}", tofile=f"b/{name}",
            ):
                sections.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
        return {"git_diff": "".join(sections)}
