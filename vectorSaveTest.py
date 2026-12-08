# 功能说明：将PDF文件进行向量计算并持久化存储到向量数据库（chroma）

# 相关依赖库
# pip install openai chromadb


# 引入相关库
import os
from argparse import ArgumentParser
from dotenv import load_dotenv
import pandas as pd
import logging
from openai import OpenAI
import chromadb
import uuid
from PyPDF2 import PdfReader
import numpy as np
from tools import pdfSplitTest_Ch
from tools import pdfSplitTest_En


# 设置日志模版
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


load_dotenv()
API_TYPE = os.environ.get("API_TYPE", "openai")
OPENAI_API_BASE = os.environ.get("OPENAI_EMBEDDING_API_BASE") or os.environ.get(
    "OPENAI_API_BASE", "https://api.openai.com/v1"
)
OPENAI_EMBEDDING_API_KEY = os.environ.get("OPENAI_EMBEDDING_API_KEY") or os.environ.get("OPENAI_API_KEY")
OPENAI_EMBEDDING_MODEL = os.environ.get("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
ONEAPI_API_BASE = os.environ.get("ONEAPI_API_BASE")
ONEAPI_EMBEDDING_API_KEY = os.environ.get("ONEAPI_EMBEDDING_API_KEY")
ONEAPI_EMBEDDING_MODEL = os.environ.get("ONEAPI_EMBEDDING_MODEL")

TEXT_LANGUAGE = os.environ.get("RAG_DOCUMENT_LANGUAGE", "English")
PAGE_NUMBERS = None
CHROMADB_DIRECTORY = os.environ.get("CHROMADB_DIRECTORY", "chromaDB")
CHROMADB_COLLECTION_NAME = os.environ.get("CHROMADB_COLLECTION_NAME", "demo_cleaned")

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
    if API_TYPE == 'oneapi':
        try:
            # 初始化非OpenAI的Embedding模型,这里使用的是oneapi方案
            client = OpenAI(
                base_url=ONEAPI_API_BASE,
                api_key=ONEAPI_EMBEDDING_API_KEY
            )
            data = client.embeddings.create(input=texts,model=ONEAPI_EMBEDDING_MODEL).data
            return [x.embedding for x in data]
        except Exception as e:
            logger.info(f"生成向量时出错: {e}")
            return []

    elif API_TYPE in {"openai", "openapi"}:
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



# 封装向量数据库chromadb类，提供两种方法
class MyVectorDBConnector:
    # def __init__(self, collection_name, embedding_fn):
    #     # 申明使用全局变量
    #    # global CHROMADB_DIRECTORY
    #     # 实例化一个chromadb对象
    #     # 设置一个文件夹进行向量数据库的持久化存储  路径为当前文件夹下chromaDB文件夹
    #     chroma_client = chromadb.PersistentClient(path=CHROMADB_DIRECTORY)
    #     # 创建一个collection数据集合
    #     # get_or_create_collection()获取一个现有的向量集合，如果该集合不存在，则创建一个新的集合
    #     self.collection = chroma_client.get_or_create_collection(
    #         name=collection_name)
    #     # embedding处理函数
    #     self.embedding_fn = embedding_fn
    def __init__(self, collection_name, embedding_fn):
        self.collection = chromadb.PersistentClient(path=CHROMADB_DIRECTORY).get_or_create_collection(
            name=collection_name)
        self.embedding_fn = embedding_fn

    def add_documents(self, documents, metadatas=None, batch_size=5):  # ✅ 添加 metadata 参数
        total_docs = len(documents)
        print(f"📌 需要处理 {total_docs} 个文档，按批次存入 ChromaDB，批大小 {batch_size}")

        for i in range(0, total_docs, batch_size):
            batch_docs = documents[i:i + batch_size]
            batch_metadatas = metadatas[i:i + batch_size] if metadatas else [{}] * len(batch_docs)
        while batch_size > 0:
            try:
                embeddings = self.embedding_fn(batch_docs)
                if not embeddings or len(embeddings) == 0:
                    raise ValueError("❌ 嵌入生成失败！")

                print(f"✅ 批次 {i // batch_size + 1}: 生成 {len(embeddings)} 个向量，每个长度: {len(embeddings[0])}")
                self.collection.add(
                    embeddings=embeddings,
                    documents=batch_docs,
                    metadatas=batch_metadatas,
                    ids=[str(uuid.uuid4()) for _ in range(len(batch_docs))]
                )
                print(f"✅ 批次 {i // batch_size + 1} 存入 ChromaDB！")
                break  # ✅ 成功存入，跳出循环
            except Exception as e:
                print(f"⚠️ 批次 {i // batch_size + 1} 失败，尝试减少 batch_size：{batch_size} → {batch_size // 2}")
                batch_size //= 2  # **动态减少 batch_size**
                if batch_size < 1:
                    print("❌ 批次太小仍然失败，跳过此批数据！")
                    break  # **完全失败，跳过**

        # 计算 embedding
        embeddings = self.embedding_fn(documents)

        # ✅ 确保嵌入向量正确生成
        if not embeddings or len(embeddings) == 0:
            print("❌ 嵌入向量生成失败，无法存入数据库！")
            exit(1)

        # ✅ 打印部分嵌入数据，确保无误
        print(f"✅ 生成 {len(embeddings)} 个向量，每个长度: {len(embeddings[0])}")
        print(f"🔢 向量示例: {embeddings[0][:5]}...")  # 仅显示前 5 维


        self.collection.add(
            embeddings=self.embedding_fn(documents),

            documents=documents,
            metadatas=metadatas if metadatas else [{}] * len(documents),  # ✅ 处理 metadata
            ids=[str(uuid.uuid4()) for _ in range(len(documents))]
        )
    # # 添加文档到集合
    # # 文档通常包括文本数据和其对应的向量表示，这些向量可以用于后续的搜索和相似度计算
    # def add_documents(self, documents):
    #     self.collection.add(
    #         embeddings=self.embedding_fn(documents),  # 调用函数计算出文档中文本数据对应的向量
    #         documents=documents,  # 文档的文本数据
    #         ids=[str(uuid.uuid4()) for i in range(len(documents))]  # 文档的唯一标识符 自动生成uuid,128位
    #     )
        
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

# 处理多个文件并存入 ChromaDB
def process_files_and_store(files):
    all_texts = []
    metadata = []

    for file in files:
        if not os.path.exists(file):
            logger.warning(f"文件不存在: {file}")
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

        else:
            logger.warning(f"不支持的文件格式: {file}")
            continue

        if texts:
            all_texts.extend(texts)
            metadata.extend([{"source": source, "filename": file}] * len(texts))

    if all_texts:
        vector_db = MyVectorDBConnector(CHROMADB_COLLECTION_NAME, get_embeddings)
        vector_db.add_documents(all_texts, metadata, batch_size=5)  # ✅ 传递 batch_size
        logger.info("✅ 所有文件数据已成功存入 ChromaDB！")

        # **新增：存入数据后立即测试查询**
        user_query = "示例问题：什么是LangChain?"
        search_results = vector_db.search(user_query, 5)
        logger.info(f"🔍 查询测试结果: {search_results}")

    else:
        logger.warning("⚠️ 没有可用的数据存入 ChromaDB。")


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
    parser = ArgumentParser(description="Index local railway documents in Chroma")
    parser.add_argument("files", nargs="+", help="Paths to PDF, CSV, or TXT files")
    args = parser.parse_args()
    process_files_and_store(args.files)

