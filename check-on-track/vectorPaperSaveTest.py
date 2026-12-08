# 功能说明：将PDF文件进行向量计算并持久化存储到向量数据库（chroma）

# 相关依赖库
# pip install openai chromadb


# 引入相关库
import os
import pandas as pd
import logging
from openai import OpenAI
import chromadb
import uuid
from PyPDF2 import PdfReader
import numpy as np
from tools import pdfSplitTest_Ch
from tools import pdfSplitTest_En
from pathlib import Path
import time
from tenacity import retry, wait_exponential, stop_after_attempt
from email import message_from_bytes
from bs4 import BeautifulSoup  # 用于解析 HTML


# 设置日志模版
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


# 模型设置相关  根据自己的实际情况进行调整
API_TYPE = "oneapi"  # openai:调用gpt模型；oneapi:调用oneapi方案支持的模型(这里调用通义千问)

# openai模型相关配置 根据自己的实际情况进行调整
OPENAI_API_BASE = os.environ.get("OPENAI_API_BASE", "https://api.openai.com/v1")
OPENAI_EMBEDDING_API_KEY = os.environ.get("OPENAI_EMBEDDING_API_KEY")
OPENAI_EMBEDDING_MODEL = os.environ.get("OPENAI_EMBEDDING_MODEL", "mistral-embed")
# oneapi相关配置(通义千问为例) 根据自己的实际情况进行调整
ONEAPI_API_BASE = os.environ.get("ONEAPI_API_BASE", "https://api.mistral.ai/v1")
ONEAPI_EMBEDDING_API_KEY = os.environ.get("ONEAPI_EMBEDDING_API_KEY")
ONEAPI_EMBEDDING_MODEL = os.environ.get("ONEAPI_EMBEDDING_MODEL", "mistral-embed")

# 设置测试文本类型
#TEXT_LANGUAGE = 'Chinese'  #Chinese 或 English
TEXT_LANGUAGE = 'English'  #Chinese 或 English
# 测试的pdf文件路径
BASE_DIR = Path(__file__).resolve().parent.parent  # 获取当前文件的父目录

PAPER_DIR = BASE_DIR / "railsInput"  # 假设文件夹名为 "railsInput"
WEB_DIR = BASE_DIR / "infoGetter/info"  # 假设文件夹名为 "infoGetter/info"

INPUT = []

# 检查 PAPER_DIR 是否存在并读取文件
if not PAPER_DIR.exists():
    logger.warning(f"📂 The directory {PAPER_DIR} does not exist. Please create it and add files.")
else:
    paper_files = [str(file) for file in PAPER_DIR.glob("*") if file.is_file()]
    INPUT.extend(paper_files)
    logger.info(f"📂 Found {len(paper_files)} files in the directory: {PAPER_DIR}")

# 检查 WEB_DIR 是否存在并读取文件
if not WEB_DIR.exists():
    logger.warning(f"📂 The directory {WEB_DIR} does not exist. Please create it and add files.")
else:
    web_files = [str(file) for file in WEB_DIR.glob("*") if file.is_file()]
    INPUT.extend(web_files)
    logger.info(f"📂 Found {len(web_files)} files in the directory: {WEB_DIR}")

logger.info(f"📂 Total files found: {len(INPUT)}")

# 指定文件中待处理的页码，全部页码则填None
PAGE_NUMBERS=None
# PAGE_NUMBERS=[2, 3]

# 指定向量数据库chromaDB的存储位置和集合 根据自己的实际情况进行调整
CHROMADB_DIRECTORY = "paperChroma_db"  # chromaDB向量数据库的持久化路径db是新的测试集对应test
CHROMADB_COLLECTION_NAME = "railPaper"  # 待查询的chromaDB向量数据库的集合名称
# CHROMADB_COLLECTION_NAME = "demo002"  # 待查询的chromaDB向量数据库的集合名称

# 自动检测可能的文本列
def find_text_column(df):
    """ 选择一个最可能包含文本数据的列 """
    common_text_columns = ["content", "text", "description", "body", "message"]

    # 1️⃣ 优先选择常见的文本列
    for col in common_text_columns:
        if col in df.columns:
            return col

    # 2️⃣ 如果没有常见列，选择字符串最多的列
    text_col = None
    max_str_length = 0
    for col in df.columns:
        if df[col].dtype == "object":  # 只考虑字符串列
            avg_length = df[col].astype(str).str.len().mean()
            if avg_length > max_str_length:
                max_str_length = avg_length
                text_col = col

    return text_col  # 返回找到的列名


# get_embeddings方法计算向量
def get_embeddings(texts):
    global API_TYPE, ONEAPI_API_BASE, ONEAPI_EMBEDDING_API_KEY, ONEAPI_EMBEDDING_MODEL, OPENAI_API_BASE, OPENAI_EMBEDDING_API_KEY, ONEAPI_EMBEDDING_MODEL
    logger.info(f"开始生成向量，输入文本数量: {len(texts)}")
    if API_TYPE == 'oneapi':
        try:
            # 检查每个文本的长度
            valid_texts = [text for text in texts if len(text.split()) <= 8192]
            if not valid_texts:
                logger.error("❌ 所有输入文本都超过了最大 token 限制！")
                raise ValueError("❌ 所有输入文本都超过了最大 token 限制！")

            logger.info(f"有效文本数量: {len(valid_texts)}，开始调用 OneAPI 生成向量...")
            # 初始化非OpenAI的Embedding模型,这里使用的是oneapi方案
            client = OpenAI(
                base_url=ONEAPI_API_BASE,
                api_key=ONEAPI_EMBEDDING_API_KEY
            )
            data = client.embeddings.create(input=valid_texts, model=ONEAPI_EMBEDDING_MODEL).data
            logger.info(f"✅ 成功生成向量，数量: {len(data)}")
            return [x.embedding for x in data]
        except Exception as e:
            logger.error(f"❌ 生成向量时出错: {e}")
            return []

    elif API_TYPE == 'openapi':
        try:
            logger.info(f"开始调用 OpenAI 生成向量...")
            # 初始化OpenAI的Embedding模型
            client = OpenAI(
                base_url=OPENAI_API_BASE,
                api_key=OPENAI_EMBEDDING_API_KEY
            )
            data = client.embeddings.create(input=texts, model=OPENAI_EMBEDDING_MODEL).data
            logger.info(f"✅ 成功生成向量，数量: {len(data)}")
            return [x.embedding for x in data]
        except Exception as e:
            logger.error(f"❌ 生成向量时出错: {e}")
            return []


# 对文本按批次进行向量计算
def generate_vectors(data, max_batch_size=25, max_tokens=8192):
    logger.info(f"开始生成向量，总文本数量: {len(data)}，最大批次大小: {max_batch_size}")
    results = []
    for i in range(0, len(data), max_batch_size):
        batch = data[i:i + max_batch_size]
        logger.info(f"📌 处理批次 {i // max_batch_size + 1}，批次大小: {len(batch)}")
        split_batches = []
        for text in batch:
            split_batches.extend(split_text_into_chunks(text, max_tokens=max_tokens))
        logger.info(f"批次 {i // max_batch_size + 1} 分割后文本数量: {len(split_batches)}")
        response = get_embeddings(split_batches)
        results.extend(response)
    logger.info(f"✅ 向量生成完成，总向量数量: {len(results)}")
    return results

def read_csv_data(file):
    logger.info(f"开始读取 CSV 文件: {file}")
    try:
        df = pd.read_csv(file)
        if df.empty:
            logger.error("❌ CSV 文件为空")
            raise ValueError("❌ CSV 文件为空")
        df["combined_text"] = df.astype(str).apply(lambda row: " | ".join(row), axis=1)
        logger.info(f"✅ 处理 CSV 文件完成，总行数: {len(df)}")
        return df["combined_text"].tolist()
    except Exception as e:
        logger.error(f"❌ 读取 CSV 文件失败: {e}")
        return []  # 返回空列表，防止后续出错

# 读取 PDF 文件
def read_pdf_data(file_path):
    logger.info(f"开始读取 PDF 文件: {file_path}")
    texts = []
    try:
        reader = PdfReader(file_path)
        for page in reader.pages:
            texts.append(page.extract_text())
        logger.info(f"✅ 读取 PDF 文件完成，总页数: {len(reader.pages)}")
        return texts
    except Exception as e:
        logger.error(f"❌ 读取 PDF 文件失败: {e}")
        return []
    
    # 读取 PDF 文件
def read_pdf_first_page(file_path):
    logger.info(f"开始读取 PDF 文件: {file_path}")
    texts = []
    try:
        reader = PdfReader(file_path)
        texts.append(reader.pages[0].extract_text())
        logger.info(f"✅ 读取 PDF 文件第一页完成")
        return texts
    except Exception as e:
        logger.error(f"❌ 读取 PDF 文件失败: {e}")
        return []


# 读取 TXT 文件
def read_txt_data(file_path):
    logger.info(f"开始读取 TXT 文件: {file_path}")
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
            logger.info(f"✅ 读取 TXT 文件完成，文本长度: {len(content)} 字符")
            return [content]
    except Exception as e:
        logger.error(f"❌ 读取 TXT 文件失败: {e}")
        return []

def read_mhtml_data(file_path):
    """
    读取 .mhtml 文件并提取 HTML 内容
    """
    logger.info(f"开始读取 MHTML 文件: {file_path}")
    try:
        with open(file_path, "rb") as f:
            mhtml_content = f.read()

        # 使用 email 模块解析 .mhtml 文件
        msg = message_from_bytes(mhtml_content)
        logger.info("✅ 成功解析 MHTML 文件为 MIME 格式")

        # 提取 HTML 内容
        html_content = None
        for part in msg.walk():
            content_type = part.get_content_type()
            if (content_type == "text/html") and (html_content is None):
                html_content = part.get_payload(decode=True).decode("utf-8")
                logger.info("✅ 成功提取 HTML 内容")
                break

        if not html_content:
            logger.error("❌ 未找到 HTML 内容")
            return []

        soup = BeautifulSoup(html_content, "html.parser")
        logger.info("✅ 成功解析 HTML 内容")

        texts = [soup.get_text().replace("\n", " ").strip()]
        logger.info(f"✅ 提取文本完成，文本长度: {len(texts[0])} 字符")
        logger.info(f"✅ 提取文本: {texts}")
        return texts

    except Exception as e:
        logger.error(f"❌ 读取 MHTML 文件失败: {e}")
        return []


# 封装向量数据库chromadb类，提供两种方法
class MyVectorDBConnector:
    def __init__(self, collection_name, embedding_fn):
        self.collection = chromadb.PersistentClient(path=CHROMADB_DIRECTORY).get_or_create_collection(
            name=collection_name)
        self.embedding_fn = embedding_fn

    @retry(wait=wait_exponential(multiplier=1, max=10), stop=stop_after_attempt(3))
    def add_documents(self, documents, metadatas=None, batch_size=16):  # Start with a reasonable batch size
        total_docs = len(documents)
        print(f"📌 Processing {total_docs} documents, initial batch size: {batch_size}")

        for i in range(0, total_docs, batch_size):
            batch_docs = documents[i:i + batch_size]
            batch_metadatas = metadatas[i:i + batch_size] if metadatas else [{}] * len(batch_docs)

            while batch_size > 0:
                try:
                    # Generate embeddings for the current batch
                    embeddings = self.embedding_fn(batch_docs)
                    if not embeddings or len(embeddings) == 0:
                        raise ValueError("❌ Embedding generation failed!")

                    print(f"✅ Batch {i // batch_size + 1}: Generated {len(embeddings)} embeddings, each of length: {len(embeddings[0])}")
                    self.collection.add(
                        embeddings=embeddings,
                        documents=batch_docs,
                        metadatas=batch_metadatas,
                        ids=[str(uuid.uuid4()) for _ in range(len(batch_docs))]
                    )
                    print(f"✅ Batch {i // batch_size + 1} stored in ChromaDB!")
                    time.sleep(0.5)  # Add a delay to control request rate
                    break  # Exit the loop if successful
                except Exception as e:
                    print(f"❌ Batch {i // batch_size + 1} failed: {e}")
                    if "Too many inputs" in str(e):
                        batch_size = max(batch_size // 2, 1)  # Reduce batch size but ensure it’s at least 1
                        print(f"⚠️ Reducing batch size to {batch_size} and retrying...")
                    else:
                        raise e  # Raise other exceptions

    # 检索向量数据库，返回包含查询结果的对象或列表，这些结果包括最相似的向量及其相关信息
    # query：查询文本
    # top_n：返回与查询向量最相似的前 n 个向量
    def search(self, query, top_n):
        try:
            results = self.collection.query(
                # 计算查询文本的向量，然后将查询文本生成的向量在向量数据库中进行相似度检索
                query_embeddings=self.embedding_fn([query]),
                n_results=top_n
            )
            return results
        except Exception as e:
            logger.info(f"检索向量数据库时出错: {e}")
            return []

def split_text_into_chunks(text, max_tokens=512):
    """将文本分割为不超过 max_tokens 的小块，并去除空字符串"""
    words = text.split()
    chunks = []
    current_chunk = []

    for word in words:
        if len(" ".join(current_chunk + [word])) > max_tokens:
            if current_chunk:  # 确保当前块不为空
                chunks.append(" ".join(current_chunk))
            current_chunk = [word]
        else:
            current_chunk.append(word)

    if current_chunk:  # 确保最后一块不为空
        chunks.append(" ".join(current_chunk))

    # 去除空字符串的块
    chunks = [chunk for chunk in chunks if chunk.strip()]
    return chunks

if __name__ == "__main__":
    # 先测试 CSV 读取
    test_csv = "/input/Cleaned_Station_Data.csv"
    try:
        df = pd.read_csv(test_csv , quoting=3, on_bad_lines='skip', encoding='utf-8')
        # df = pd.read_csv(test_csv, quoting=3, error_bad_lines=False, encoding="utf-8")
        print("📌 CSV 前几行：\n", df.head())  # ✅ 显示前几行数据，检查是否正确解析
    except Exception as e:
        print(f"❌ 读取 CSV 失败: {e}")


# 处理多个文件并存入 ChromaDB
def process_files_and_store():
    logger.info("📌 开始处理文件并存储到 ChromaDB")
    all_texts = []
    metadata = []

    for file in INPUT:
        logger.info(f"开始处理文件: {file}")
        if not os.path.exists(file):
            logger.warning(f"❌ 文件不存在: {file}")
            continue

        ext = os.path.splitext(file)[-1].lower()
        logger.info(f"文件扩展名: {ext}")

        if ext == ".csv":
            texts = read_csv_data(file)
            source = "CSV"
        elif ext == ".pdf":
            texts = read_pdf_first_page(file)
            source = "PDF"
        elif ext == ".txt":
            texts = read_txt_data(file)
            source = "TXT"
        elif ext == ".mhtml":
            texts = read_mhtml_data(file)
            source = "MHTML"
        else:
            logger.warning(f"❌ 不支持的文件格式: {file}")
            continue

        if texts:
            logger.info(f"文件 {file} 提取文本数量: {len(texts)}")
            split_texts = []
            for text in texts:
                split_texts.extend(split_text_into_chunks(text, max_tokens=8192))
            logger.info(f"文件 {file} 分割后文本数量: {len(split_texts)}")
            all_texts.extend(split_texts)
            metadata.extend([{"source": source, "filename": str(file)}] * len(split_texts))

    if all_texts:
        logger.info(f"📌 开始将文本存储到 ChromaDB，总文本数量: {len(all_texts)}")
        vector_db = MyVectorDBConnector(CHROMADB_COLLECTION_NAME, get_embeddings)
        vector_db.add_documents(all_texts, metadata, batch_size=16)
        logger.info("✅ 所有文件数据成功存储到 ChromaDB！")
    else:
        logger.warning("⚠️ 没有可存储的数据")

if __name__ == "__main__":
    logger.info("📌 开始执行主程序")
    process_files_and_store()
    logger.info("✅ 主程序执行完成")

