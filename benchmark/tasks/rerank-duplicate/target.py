def format_docs(docs, query):
    if not docs:
        return ""

    # 构造输入对：query + doc 内容
    inputs = [f"{query} [SEP] {doc.page_content}" for doc in docs]

    # Tokenization
    encodings = tokenizer(inputs, return_tensors="pt", padding=True, truncation=True).to(device)

    # 推理获取 logits
    with torch.no_grad():
        outputs = model(**encodings).logits.squeeze(-1)

    # 排序 + 拼接文本（最多返回 top 2）
    sorted_docs = sorted(zip(docs, outputs), key=lambda x: -x[1].item())

    # for score, doc in sorted_docs:
    #     logger.info(f"[RERANK] score: {score.item():.4f} | content: {doc.page_content[:80]}...")
    for doc, score in sorted_docs:
        logger.info(f"[RERANK] score: {score.item():.4f} | content: {doc.page_content[:80]}...")

    return "\n\n".join(doc.page_content for doc, _ in sorted_docs[:2])
