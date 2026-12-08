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
from pathlib import Path
import time
from tenacity import retry, wait_exponential, stop_after_attempt
import torch
from langchain_community.embeddings import HuggingFaceEmbeddings

# 设置日志模版
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


# 模型设置相关  根据自己的实际情况进行调整
API_TYPE = "local"  # openai:调用gpt模型；oneapi:调用oneapi方案支持的模型(这里调用通义千问)

# openai模型相关配置 根据自己的实际情况进行调整
OPENAI_API_BASE = os.environ.get("OPENAI_API_BASE", "https://api.openai.com/v1")
OPENAI_EMBEDDING_API_KEY = os.environ.get("OPENAI_EMBEDDING_API_KEY")
OPENAI_EMBEDDING_MODEL = os.environ.get("OPENAI_EMBEDDING_MODEL", "mistral-embed")

localModel_name="sentence-transformers/all-MiniLM-L6-v2"


# 设置测试文本类型
#TEXT_LANGUAGE = 'Chinese'  #Chinese 或 English
TEXT_LANGUAGE = 'English'  #Chinese 或 English
# 测试的pdf文件路径
BASE_DIR = Path(__file__).resolve().parent

# 构建相对路径
INPUT = [
    BASE_DIR / "input/Cleaned_Station_Data.csv",
    BASE_DIR / "input/Amtrak-System-Map-020923.pdf",
    BASE_DIR / "input/Closed stations.csv",
    BASE_DIR / "input/Future stations.csv",
    BASE_DIR / "input/Suspended stations.csv",
    BASE_DIR / "input/How to Purchase Amtrak Tickets.txt",
    BASE_DIR / "input/Refunds and Cancellations.txt"
    # BASE_DIR / "input/llama2.pdf"
]


# 指定文件中待处理的页码，全部页码则填None
PAGE_NUMBERS=None
# PAGE_NUMBERS=[2, 3]

# 指定向量数据库chromaDB的存储位置和集合 根据自己的实际情况进行调整
# CHROMADB_DIRECTORY = "chroma_db"  # chromaDB向量数据库的持久化路径db是新的测试集对应test
CHROMADB_DIRECTORY = "localChroma_db"  # chromaDB向量数据库的持久化路径db是新的测试集对应test
CHROMADB_COLLECTION_NAME = "demo_cleaned"  # 待查询的chromaDB向量数据库的集合名称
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
    global API_TYPE, ONEAPI_API_BASE, ONEAPI_EMBEDDING_API_KEY, ONEAPI_EMBEDDING_MODEL, OPENAI_API_BASE, OPENAI_EMBEDDING_API_KEY, ONEAPI_EMBEDDING_MODEL, localModel_name
    if API_TYPE == 'oneapi':
        try:
            # 初始化非OpenAI的Embedding模型,这里使用的是oneapi方案
            client = OpenAI(
                base_url=ONEAPI_API_BASE,
                api_key=ONEAPI_EMBEDDING_API_KEY
            )
            data = client.embeddings.create(input=texts,model=ONEAPI_EMBEDDING_MODEL).data
            return [x.embedding for x in data]
            time.sleep(3-5)
        except Exception as e:
            logger.info(f"生成向量时出错: {e}")
            return []

    elif API_TYPE == 'openapi':
        try:
            # 初始化OpenAI的Embedding模型
            client = OpenAI(
                base_url=OPENAI_API_BASE,
                api_key=OPENAI_EMBEDDING_API_KEY
            )
            data = client.embeddings.create(input=texts,model=OPENAI_EMBEDDING_MODEL).data
            return [x.embedding for x in data]
        except Exception as e:
            logger.info(f"生成向量时出错: {e}")
            return []
        
    elif API_TYPE == 'local':
        try:
            # 使用本地模型进行向量计算
            model = HuggingFaceEmbeddings(
                model_name= localModel_name,
                model_kwargs={'device': 'cuda' if torch.cuda.is_available() else 'cpu'}
            )
            # 对单个文本使用 embed_query
            if isinstance(texts, str):
                embedding = model.embed_query(texts)
                return [embedding]
            
            # 对多个文本使用 embed_documents
            embeddings = model.embed_documents(texts)
            return embeddings  # 转换为列表格式
        except Exception as e:
            logger.info(f"生成向量时出错: {e}")
            return []


# 对文本按批次进行向量计算
def generate_vectors(data, max_batch_size=25):
    results = []
    for i in range(0, len(data), max_batch_size):
        batch = data[i:i + max_batch_size]
        # 调用向量生成get_embeddings方法  根据调用的API不同进行选择
        response = get_embeddings(batch)
        results.extend(response)
    return results

def read_csv_data(file):
    try:
        # df = pd.read_csv(file, quoting=3, on_bad_lines='skip', encoding='utf-8')  # 用参数 file
        #
        # df.dropna(how="all", inplace=True)  # ✅ 删除全空行

        df = pd.read_csv(file)

        # 确保数据不为空
        if df.empty:
            raise ValueError("❌ CSV 文件为空")

        # **组合所有列的数据**
        df["combined_text"] = df.astype(str).apply(lambda row: " | ".join(row), axis=1)

        logger.info(f"✅ 处理 CSV 文件: {file}, 总计 {len(df)} 行")
        return df["combined_text"].tolist()  # 返回所有行的文本

    except Exception as e:
        logger.error(f"❌ 读取 CSV 文件失败: {e}")
        return []  # 返回空列表，防止后续出错

# 读取 PDF 文件
def read_pdf_data(file_path):
    texts = []
    try:
        reader = PdfReader(file_path)
        for page in reader.pages:
            texts.append(page.extract_text())
        return texts
    except Exception as e:
        logger.error(f"读取 PDF 文件失败: {e}")
        return []


# 读取 TXT 文件
def read_txt_data(file_path):
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return [f.read()]
    except Exception as e:
        logger.error(f"读取 TXT 文件失败: {e}")
        return []


# 读取 JSON 文件
def read_json_data(file_path):
    try:
        import json
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                # Format each JSON object into "Key: Value" pairs
                return [
                    "\n".join(f"{key.capitalize()}: {value}" for key, value in item.items() if value)
                    for item in data if isinstance(item, dict)
                ]
            elif isinstance(data, dict):
                # Format a single JSON object into "Key: Value" pairs
                return [          
                    "\n".join(f"{key.capitalize()}: {value}" for key, value in data.items() if value)
                ]
            else:
                raise ValueError("Unsupported JSON structure")
    except Exception as e:
        logger.error(f"读取 JSON 文件失败: {e}")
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
    """Process files and store them in the vector database."""
    all_texts = []
    metadata = []

    for file in INPUT:
        if not os.path.exists(file):
            logger.warning(f"File does not exist: {file}")
            continue

        ext = os.path.splitext(file)[-1].lower()

        if ext == ".csv":
            texts = read_csv_data(file)
            source = "CSV"

        elif ext == ".pdf":
            texts = read_pdf_data(file)
            source = "PDF"

        elif ext == ".txt":
            texts = read_txt_data(file)
            source = "TXT"

        elif ext == ".json":
            texts = read_json_data(file)
            source = "JSON"

        else:
            logger.warning(f"Unsupported file format: {file}")
            continue

        if texts:
            all_texts.extend(texts)
            # Convert Path object to string for metadata
            metadata.extend([{"source": source, "filename": str(file)}] * len(texts))

    if all_texts:
        vector_db = MyVectorDBConnector(CHROMADB_COLLECTION_NAME, get_embeddings)
        vector_db.add_documents(all_texts, metadata, batch_size=5)
        logger.info("✅ All file data successfully stored in ChromaDB!")

        # Test query after storing data
        user_query = "Example question: How to refund my tickets?"
        search_results = vector_db.search(user_query, 5)
        logger.info(f"🔍 Query test results: {search_results}")
    else:
        logger.warning("⚠️ No data available to store in ChromaDB.")


# # 封装文本预处理及灌库方法  提供外部调用
# def vectorStoreSave():
#     global TEXT_LANGUAGE, CHROMADB_COLLECTION_NAME, INPUT_PDF, PAGE_NUMBERS
#     # 测试中文文本
#     if TEXT_LANGUAGE == 'Chinese':
#         # 1、获取处理后的文本数据
#         # 演示测试对指定的全部页进行处理，其返回值为划分为段落的文本列表
#         paragraphs = pdfSplitTest_Ch.getParagraphs(
#             filename=INPUT_PDF,
#             page_numbers=PAGE_NUMBERS,
#             min_line_length=1
#         )
#         # 2、将文本片段灌入向量数据库
#         # 实例化一个向量数据库对象
#         # 其中，传参collection_name为集合名称, embedding_fn为向量处理函数
#         vector_db = MyVectorDBConnector(CHROMADB_COLLECTION_NAME, generate_vectors)
#         # 向向量数据库中添加文档（文本数据、文本数据对应的向量数据）
#         vector_db.add_documents(paragraphs)
#         # 3、封装检索接口进行检索测试
#         user_query = "张三九的基本信息是什么"
#         # 将检索出的5个近似的结果
#         search_results = vector_db.search(user_query, 5)
#         logger.info(f"检索向量数据库的结果: {search_results}")
#
#
#     # 测试英文文本
#     elif TEXT_LANGUAGE == 'English':
#         # 1、获取处理后的文本数据
#         # 演示测试对指定的全部页进行处理，其返回值为划分为段落的文本列表
#         paragraphs = pdfSplitTest_En.getParagraphs(
#             filename=INPUT_PDF,
#             page_numbers=PAGE_NUMBERS,
#             min_line_length=1
#         )
#         # 2、将文本片段灌入向量数据库
#         # 实例化一个向量数据库对象
#         # 其中，传参collection_name为集合名称, embedding_fn为向量处理函数
#         vector_db = MyVectorDBConnector(CHROMADB_COLLECTION_NAME, generate_vectors)
#         # 向向量数据库中添加文档（文本数据、文本数据对应的向量数据）
#         vector_db.add_documents(paragraphs)
#         # 3、封装检索接口进行检索测试
#         user_query = "llama2安全性如何"
#         # 将检索出的5个近似的结果
#         search_results = vector_db.search(user_query, 5)
#         logger.info(f"检索向量数据库的结果: {search_results}")


if __name__ == "__main__":
    # 测试文本预处理及灌库
    process_files_and_store()

