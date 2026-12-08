"""Trusted, hand-written fixtures for testing the Mock runner only."""
from .tasks import load_task

CHUNK = """def split_text(paragraphs, chunk_size=800, overlap_size=200):
    sentences = [s.strip() for p in paragraphs for s in sent_tokenize(p)]
    chunks = []
    index = 0
    while index < len(sentences):
        current = sentences[index]
        start = index
        while start > 0:
            prefix = " ".join(sentences[start - 1:index])
            if len(prefix) > overlap_size or len(prefix) + 1 + len(current) > chunk_size:
                break
            start -= 1
        chunk = " ".join(sentences[start:index + 1])
        index += 1
        while index < len(sentences) and len(chunk) + 1 + len(sentences[index]) <= chunk_size:
            chunk += " " + sentences[index]
            index += 1
        chunks.append(chunk)
    return chunks
"""
EMBED = """def generate_vectors(data, max_batch_size=25):
    if type(max_batch_size) is not int or max_batch_size <= 0:
        raise ValueError("max_batch_size must be a positive integer")
    unique = list(dict.fromkeys(data))
    by_text = {}
    for start in range(0, len(unique), max_batch_size):
        batch = unique[start:start + max_batch_size]
        vectors = get_embeddings(batch)
        if len(vectors) != len(batch):
            raise ValueError("embedding result count differs from input count")
        by_text.update(zip(batch, vectors))
    return [by_text[text] for text in data]
"""
RERANK = """    selected = []
    for doc, _ in sorted_docs:
        if doc.page_content not in selected:
            selected.append(doc.page_content)
        if len(selected) == 2:
            break
    return "\\n\\n".join(selected)
"""


def reference_source(task_id):
    source = load_task(task_id).source
    if task_id == "chunk-budget":
        return source.split("def split_text(", 1)[0] + CHUNK
    if task_id == "embedding-batch":
        return EMBED
    return source.rsplit("\n    return ", 1)[0] + "\n" + RERANK
