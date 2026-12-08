import os
from transformers import AutoTokenizer, AutoModelForSequenceClassification
import torch
import logging
from sentence_transformers import SentenceTransformer, util
import nltk
nltk.download('punkt')

# Initialize logger
logger = logging.getLogger(__name__)

# ✅ Replace with your preferred rerank model (e.g., bge-reranker / ms-marco, etc.)
#
# MODEL_NAME = "BAAI/bge-reranker-large"

MODEL_NAME = os.environ.get("CHECK_ON_TRACK_RERANKER_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

# ✅ Load tokenizer and model (recommended to load at the module level to avoid reloading each time)
tokenizer = AutoTokenizer.from_pretrained(
    "TinyLlama/TinyLlama-1.1B-Chat-v1.0",
    trust_remote_code=True,
    use_fast=True,
    padding_side="left", 
    truncation=True,
    max_length=2048,
)

model = AutoModelForSequenceClassification.from_pretrained(
    MODEL_NAME,
    num_labels=1,                # Regression scores
    problem_type="regression",   # Explicitly specify regression for Transformers
    trust_remote_code=True,
    device_map="auto",
    offload_buffers=True,
    low_cpu_mem_usage=True,
    attn_implementation="eager"
)

similarity_model = SentenceTransformer(MODEL_NAME)

# ✅ Optionally use GPU (if available)
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
model = model.to(device)

# ✅ Set maximum document length
MAX_DOC_LENGTH = 150  # Limit the maximum length of document content

# Set total token limit
max_total_tokens = 1000  # Adjust based on model constraints

# Utility function: Split document by token count
def chunk_by_tokens(text: str, tokenizer, max_tokens: int):
    ids = tokenizer(text)['input_ids']
    chunks = []
    current_chunk = []
    current_count = 0
    
    for token_id in ids:
        current_chunk.append(token_id)
        current_count += 1
        if current_count >= max_tokens:
            chunks.append(tokenizer.decode(current_chunk, skip_special_tokens=True))
            current_chunk = []
            current_count = 0
    
    if current_chunk:  # Handle remaining part
        chunks.append(tokenizer.decode(current_chunk, skip_special_tokens=True))
    
    return chunks

# ✅ Main rerank logic
def format_docs(docs, query):
    if not docs:
        return ""
    logger.info(f"[RERANK] docs: {docs}")
    logger.info(f"[RERANK] query: {query}")

    # Truncate document content to MAX_DOC_LENGTH
    formatted_docs = []
    for doc in docs:
        content = doc.page_content[:MAX_DOC_LENGTH]  # Truncate document content
        formatted_docs.append(content)

    # Construct input pairs: query + truncated doc content
    inputs = [f"{query} [SEP] {content}" for content in formatted_docs]
    logger.info(f"[RERANK] inputs: {inputs}")

    # Tokenization with adjustable truncation and max_length
    max_length = tokenizer.model_max_length  # Use the model's maximum sequence length
    encodings = tokenizer(
        inputs,
        return_tensors="pt",
        padding=True,
        truncation=True,
        max_length=max_length
    ).to(device)

    # Infer logits (Rerank scores)
    with torch.no_grad():
        outputs = model(**encodings).logits  # Keep the full logits tensor
        logger.info(f"[RERANK] Raw logits shape: {outputs.shape}")

        # Select the logits for the positive class (e.g., class 1 for binary classification)
        if outputs.size(-1) > 1:  # Multi-class logits
            outputs = outputs[:, 1]  # Select the second column (positive class)
        else:  # Single-class logits
            outputs = outputs.squeeze(-1)

    # Sort documents and get scores
    sorted_docs = sorted(zip(docs, outputs), key=lambda x: -x[1].item())

    processed_docs = []
    max_token_limit = 2048  # Set the maximum token count per chunk
    # Log scores and token counts for full documents
    for doc, score in sorted_docs:
        doc_token_count = len(tokenizer(doc.page_content)['input_ids'])
        logger.info(f"[RERANK] score: {score.item():.4f} | content: {doc.page_content[:80]}...")
        logger.info(f"[RERANK] full doc token count: {doc_token_count}")

        if doc_token_count > max_token_limit:
            # If the document exceeds the limit, split it into multiple chunks
            chunks = chunk_by_tokens(doc.page_content, tokenizer, max_token_limit)
            logger.info(f"[RERANK] Document split into {len(chunks)} chunks due to exceeding token limit.")
            
            for i, chunk in enumerate(chunks):
                chunk_token_count = len(tokenizer(chunk)['input_ids'])
                logger.info(f"[RERANK] Chunk {i+1} token count: {chunk_token_count} | content: {chunk[:80]}...")
                # Save each chunk as independent content, retaining the original score
                processed_docs.append((chunk, score))
        else:
            # If within the limit, retain the original document
            processed_docs.append((doc.page_content, score))

    # Calculate total score for proportional token allocation
    total_score = sum(abs(score.item()) for _, score in processed_docs[:3])  # Consider top 3 documents
    if total_score == 0:
        total_score = 1  # Prevent division by zero

    # Process top 3 documents, extract relevant segments, and allocate tokens
    allocated_contents = []
    remaining_tokens = max_total_tokens

    for doc, score in processed_docs[:3]:  # Process up to top 3 documents
        # Split document content into sentences or paragraphs
        paragraphs = doc.split('\n\n')  # Assume documents are divided by double newlines
        if not paragraphs:
            paragraphs = nltk.sent_tokenize(doc)  # Otherwise, split by sentences

        # Compute similarity between query and each paragraph/sentence
        query_embedding = similarity_model.encode(query)
        paragraph_embeddings = similarity_model.encode(paragraphs)
        similarities = util.cos_sim(query_embedding, paragraph_embeddings)[0]

        # Sort by similarity and select the most relevant segments
        sorted_paragraphs = sorted(zip(paragraphs, similarities), key=lambda x: -x[1].item())
        top_paragraphs = [para for para, _ in sorted_paragraphs[:3]]  # Select top 3 segments

        # Combine segments as candidate context
        candidate_content = "\n".join(top_paragraphs)
        candidate_tokens = tokenizer(candidate_content)['input_ids']
        logger.info(f"[RERANK] candidate snippet token count for doc: {len(candidate_tokens)}")

        # Allocate tokens proportionally based on score weight
        score_weight = abs(score.item()) / total_score
        allocated_tokens = int(remaining_tokens * score_weight)

        # Truncate candidate content to allocated token count
        if len(candidate_tokens) > allocated_tokens:
            candidate_tokens = candidate_tokens[:allocated_tokens]
            truncated_content = tokenizer.decode(candidate_tokens, skip_special_tokens=True)
        else:
            truncated_content = candidate_content

        # Update remaining token count
        actual_token_count = len(tokenizer(truncated_content)['input_ids'])
        remaining_tokens -= actual_token_count

        logger.info(f"[RERANK] Allocated tokens: {allocated_tokens} | Used tokens: {actual_token_count} | Score weight: {score_weight:.4f}")
        allocated_contents.append(truncated_content)

        # Stop processing if remaining tokens are insufficient
        if remaining_tokens <= 0:
            break

    # Log remaining tokens and final context token count
    logger.info(f"[RERANK] Remaining tokens after allocation: {remaining_tokens}")
    final_content = "\n\n".join(allocated_contents)
    final_token_count = len(tokenizer(final_content)['input_ids'])
    logger.info(f"[RERANK] Final combined content token count: {final_token_count}")

    # Return the final context
    return final_content

