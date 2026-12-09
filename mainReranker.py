# # 功能说明：实现使用langchain框架，使用LCEL构建一个完整的LLM应用程序用于RAG知识库的查询，并使用fastapi进行发布
# # 包含：langchain框架的使用，langsmith跟踪检测
#
# # 相关依赖库
# # pip install langchain langchain-openai langchain-chroma
#
# import os
# import re
# import json
# import asyncio
# import uuid
# import time
# import logging
# from contextlib import asynccontextmanager
# from pydantic import BaseModel, Field
# from typing import List, Optional, Dict
# from langchain_openai import ChatOpenAI
# from langchain.chains import create_retrieval_chain
# # prompt模版
# from langchain_core.prompts import ChatPromptTemplate
# from langchain_core.prompts import PromptTemplate
# from langchain.chains import LLMChain
# # 部署REST API相关
# from fastapi import FastAPI, HTTPException, Request
# from fastapi.responses import JSONResponse, StreamingResponse
# import uvicorn
# # 向量数据库chroma相关
# from langchain_chroma import Chroma
# # openai的向量模型
# from langchain_openai import OpenAIEmbeddings
# # RAG相关
# from langchain_core.runnables import RunnablePassthrough
# from sentence_transformers import CrossEncoder
# from langchain_core.runnables import RunnableLambda
#
# # 设置langsmith环境变量
# os.environ["LANGCHAIN_TRACING_V2"] = "true"
# os.environ["LANGCHAIN_API_KEY"] = "<set via environment LANGCHAIN_API_KEY>"
#
# # 设置日志模版
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)
#
#
# # 向量数据库chromaDB设置相关 根据自己的实际情况进行调整
# CHROMADB_DIRECTORY = "chromaDB"  # chromaDB向量数据库的持久化路径
# CHROMADB_COLLECTION_NAME = "demo_cleaned"  # 待查询的chromaDB向量数据库的集合名称
#
# # re-rank模型设置相关 根据自己的实际情况进行调整
# RERANK_MODEL = '../bge-reranker-large'  # re-rank模型,也可使用ms-marco-MiniLM-L-6-v2模型
#
# # prompt模版设置相关 根据自己的实际情况进行调整
# PROMPT_TEMPLATE_TXT = "prompt_template.txt"
#
# # 模型设置相关  根据自己的实际情况进行调整
# API_TYPE = "oneapi"  # openai:调用gpt模型；oneapi:调用oneapi方案支持的模型(这里调用通义千问)
# # openai模型相关配置 根据自己的实际情况进行调整
# OPENAI_API_BASE = os.environ.get("OPENAI_API_BASE")
# OPENAI_CHAT_API_KEY = os.environ.get("OPENAI_CHAT_API_KEY")
# OPENAI_CHAT_MODEL = "gpt-4o-mini"
# OPENAI_EMBEDDING_API_KEY = os.environ.get("OPENAI_EMBEDDING_API_KEY")
# OPENAI_EMBEDDING_MODEL = "text-embedding-3-small"
# ONEAPI_API_BASE = os.environ.get("ONEAPI_API_BASE")
# ONEAPI_CHAT_API_KEY = os.environ.get("ONEAPI_CHAT_API_KEY")
# ONEAPI_CHAT_MODEL = "open-mistral-7b"
# ONEAPI_EMBEDDING_API_KEY = os.environ.get("ONEAPI_EMBEDDING_API_KEY")
# ONEAPI_EMBEDDING_MODEL = "mistral-embed"
#
# # API服务设置相关  根据自己的实际情况进行调整
# PORT = 8888  # 服务访问的端口
#
# # 正确的 LLM 初始化
# model = ChatOpenAI(
#     base_url=ONEAPI_API_BASE,  # 你的 OneAPI 基地址
#     api_key=ONEAPI_CHAT_API_KEY,  # 你的 API Key
#     model=ONEAPI_CHAT_MODEL  # 你的大模型名称，比如 "open-mistral-7b"
# )
#
# # 正确的 Embedding 初始化
# embeddings = OpenAIEmbeddings(
#     base_url=ONEAPI_API_BASE,  # 你的 OneAPI 基地址
#     api_key=ONEAPI_EMBEDDING_API_KEY,  # 你的 Embedding API Key
#     model=ONEAPI_EMBEDDING_MODEL,  # 你的嵌入模型，比如 "mistral-embed"
#     check_embedding_ctx_length=False  # ✅ 关键修改：关闭 token 长度检查，避免 400 错误
# )
#
# # 向量数据库初始化（如果需要）
# vectorstore = Chroma(
#     persist_directory=CHROMADB_DIRECTORY,
#     collection_name=CHROMADB_COLLECTION_NAME,
#     embedding_function=embeddings
# )
# retriever = vectorstore.as_retriever(
#     search_type="mmr",  # ✅ 启用 Rerank
#     search_kwargs={"k": 10}  # 取 10 个最相关的文档
# )
#
# # 重新定义 `prompt_template`
# # prompt_template = ChatPromptTemplate.from_template(
# #     "You are an intelligent travel assistant. Answer the following question:\n\nUser asks: {input}"
# # )
# prompt_template = ChatPromptTemplate.from_messages([
#     ("human", "{messages}")  # ✅ 让它支持 messages
# ])
#
#
# # 定义Message类
# class Message(BaseModel):
#     role: str
#     content: str
#
# # 定义ChatCompletionRequest类
# class ChatCompletionRequest(BaseModel):
#     messages: List[Message]
#     stream: Optional[bool] = False
#
# # 定义ChatCompletionResponseChoice类
# class ChatCompletionResponseChoice(BaseModel):
#     index: int
#     message: Message
#     finish_reason: Optional[str] = None
#
# # 定义ChatCompletionResponse类
# class ChatCompletionResponse(BaseModel):
#     id: str = Field(default_factory=lambda: f"chatcmpl-{uuid.uuid4().hex}")
#     object: str = "chat.completion"
#     created: int = Field(default_factory=lambda: int(time.time()))
#     choices: List[ChatCompletionResponseChoice]
#     system_fingerprint: Optional[str] = None
#
#
# # # 获取用户输入的内容，重置全局变量query_content，方便format_docs()函数中排序算法调用
# # def getQueryContent(query):
# #     # 申明使用全局变量query_content
# #     global query_content
# #     # 将chain中传递的用户输入的信息赋值到query_content
# #     query_content = query
# #     logger.info(f"chain中传递的用户输入的信息为: {query_content}\n")
# #     # 返回query_content
# #     return query_content
#
#
# # 对retriever检索器返回的数据进行处理后返回
# # 调用re-rank模型对获取的结果再进行一次相似度计算及排序
# def format_docs(docs,input_text):
#     # 申明使用全局变量query_content(用户输入的消息)、RERANK_MODEL(排序模型)
#     global RERANK_MODEL
#     # 初始化模型
#     model = CrossEncoder(RERANK_MODEL, max_length=512)
#     logger.info(f"chain中retriever检索器返回的数据:")
#     for doc in docs:
#         logger.info(f"{doc}\n\n")
#     # 将检索出的5个近似的结果，再进行重新打分进行排序
#    # scores = model.predict([(query_content, doc.page_content) for doc in docs])
#     # 计算相似度分数（传递 input_text 而不是 query_content）
#     scores = model.predict([(input_text, doc.page_content) for doc in docs])
#
#     # zip()将相似度分数与对应的文档组合成元组，并创建一个新的列表，并根据scores进行降序排序
#     sorted_list = sorted(
#         zip(scores, docs), key=lambda x: x[0], reverse=True)
#     # 打印出前5条排序结果
#     for score, doc in sorted_list:
#         logger.info(f"重新排序的数据: {score}\t{doc}\n")
#
#     # 取出排序后打分最高的前两条文本进行拼接，给到prompt模版
#     documents = '\n\n'.join([item[1].page_content for item in sorted_list[:2]])
#     # 打印出拼接处理后的文本
#     logger.info(f"返回排序靠前的两条: {documents}")
#     return documents
#
#
# # 获取prompt在chain中传递的prompt最终的内容
# def getPrompt(prompt):
#     logger.info(f"最后给到LLM的prompt的内容: {prompt}")
#     return prompt
#
#
# # 格式化响应，对输入的文本进行段落分隔、添加适当的换行符，以及在代码块中增加标记，以便生成更具可读性的输出
# def format_response(response):
#     # 使用正则表达式 \n{2, }将输入的response按照两个或更多的连续换行符进行分割。这样可以将文本分割成多个段落，每个段落由连续的非空行组成
#     paragraphs = re.split(r'\n{2,}', response)
#     # 空列表，用于存储格式化后的段落
#     formatted_paragraphs = []
#     # 遍历每个段落进行处理
#     for para in paragraphs:
#         # 检查段落中是否包含代码块标记
#         if '```' in para:
#             # 将段落按照```分割成多个部分，代码块和普通文本交替出现
#             parts = para.split('```')
#             for i, part in enumerate(parts):
#                 # 检查当前部分的索引是否为奇数，奇数部分代表代码块
#                 if i % 2 == 1:  # 这是代码块
#                     # 将代码块部分用换行符和```包围，并去除多余的空白字符
#                     parts[i] = f"\n```\n{part.strip()}\n```\n"
#             # 将分割后的部分重新组合成一个字符串
#             para = ''.join(parts)
#         else:
#             # 否则，将句子中的句点后面的空格替换为换行符，以便句子之间有明确的分隔
#             para = para.replace('. ', '.\n')
#         # 将格式化后的段落添加到formatted_paragraphs列表
#         # strip()方法用于移除字符串开头和结尾的空白字符（包括空格、制表符 \t、换行符 \n等）
#         formatted_paragraphs.append(para.strip())
#     # 将所有格式化后的段落用两个换行符连接起来，以形成一个具有清晰段落分隔的文本
#     return '\n\n'.join(formatted_paragraphs)
#
#
# # 定义了一个异步函数 lifespan，它接收一个FastAPI应用实例app作为参数。这个函数将管理应用的生命周期，包括启动和关闭时的操作
# # 函数在应用启动时执行一些初始化操作，如设置搜索引擎、加载上下文数据、以及初始化问题生成器
# # 函数在应用关闭时执行一些清理操作
# # @asynccontextmanager 装饰器用于创建一个异步上下文管理器，它允许你在 yield 之前和之后执行特定的代码块，分别表示启动和关闭时的操作
# @asynccontextmanager
# async def lifespan(app: FastAPI):
#     # 启动时执行
#     # 申明引用全局变量，在函数中被初始化，并在整个应用中使用
#     global model, embeddings, vectorstore, prompt, chain, API_TYPE, CHROMADB_DIRECTORY, CHROMADB_COLLECTION_NAME, PROMPT_TEMPLATE_TXT
#     global ONEAPI_API_BASE, ONEAPI_CHAT_API_KEY, ONEAPI_CHAT_MODEL, ONEAPI_EMBEDDING_API_KEY, ONEAPI_EMBEDDING_MODEL
#     global OPENAI_API_BASE, OPENAI_CHAT_API_KEY, OPENAI_CHAT_MODEL, OPENAI_EMBEDDING_API_KEY, OPENAI_EMBEDDING_MODEL
#     # 根据自己实际情况选择调用model和embedding模型类型
#     try:
#         logger.info("正在初始化模型、实例化Chroma对象、提取prompt模版、定义chain...")
#         # （1）根据API_TYPE选择初始化对应的模型
#         if API_TYPE == "oneapi":
#             # 实例化一个oneapi客户端对象
#             model = ChatOpenAI(
#                 base_url=ONEAPI_API_BASE,
#                 api_key=ONEAPI_CHAT_API_KEY,
#                 model=ONEAPI_CHAT_MODEL,  # 本次使用的模型
#                 # temperature=0,# 发散的程度，一般为0
#                 # timeout=None,# 服务请求超时
#                 # max_retries=2,# 失败重试最大次数
#             )
#             # 实例化embeddings处理模型
#             embeddings = OpenAIEmbeddings(
#                 base_url=ONEAPI_API_BASE,
#                 api_key=ONEAPI_EMBEDDING_API_KEY,
#                 model=ONEAPI_EMBEDDING_MODEL,
#                 deployment=ONEAPI_EMBEDDING_MODEL
#             )
#         elif API_TYPE == "openai":
#             # 实例化一个ChatOpenAI客户端对象
#             model = ChatOpenAI(
#                 base_url=OPENAI_API_BASE,# 请求的API服务地址
#                 api_key=OPENAI_CHAT_API_KEY,# API Key
#                 model=OPENAI_CHAT_MODEL,# 本次使用的模型
#                 # temperature=0,# 发散的程度，一般为0
#                 # timeout=None,# 服务请求超时
#                 # max_retries=2,# 失败重试最大次数
#             )
#             # 实例化embeddings处理模型
#             embeddings = OpenAIEmbeddings(
#                 base_url=OPENAI_API_BASE,# 请求的API服务地址
#                 api_key=OPENAI_EMBEDDING_API_KEY,# API Key
#                 model=OPENAI_EMBEDDING_MODEL,
#                 )
#
#         # （2）实例化Chroma对象
#         # 根据自己的实际情况调整persist_directory和collection_name
#
#         # 初始化 Chroma 向量存储，指定集合名称、嵌入函数和持久化目录
#         vectorstore = Chroma(
#             collection_name="my_collection",
#             embedding_function=embeddings,
#             persist_directory="./chromaDB"  # 本地保存向量数据的路径
#         )
#         # （3）提取prompt模版
#         prompt_template = PromptTemplate.from_file(PROMPT_TEMPLATE_TXT)
#         # 测试返回的prompt_template对象中提取template的内容
#         logger.info(f"prompt_template的内容: {prompt_template.template}\n")
#         prompt = ChatPromptTemplate.from_messages([("human", str(prompt_template.template))])
#
#
#         # （4）定义chain
#         # 将RAG检索放到LangChain的LCEL的chain中执行
#         # 这段代码是使用Langchain框架中的`as_retriever`方法创建一个检索器对象
#         # LangChain VectorStore对象不是 Runnable 的子类，因此无法集成到LangChain的LCEL的chain中
#         # LangChain Retrievers是Runnable，实现了一组标准方法可集成到LCEL的chain中
#         # `vectorstore`是一个向量存储对象，用于存储和检索文本数据
#         # `as_retriever`方法将向量存储对象转换为一个检索器对象，该对象可以用于搜索与给定查询最相似的文本
#         # `search_type`参数设置为"similarity"，表示使用相似度搜索算法
#         # `search_kwargs`参数是一个字典，包含搜索算法的参数，这里的`k`参数设置为5，表示只返回与查询最相似的5个结果
#         retriever = vectorstore.as_retriever(
#             search_type="similarity",
#             search_kwargs={"k": 5},
#         )
#
#
#         combine_docs_chain = RunnableLambda(
#             lambda inputs: {
#                 logger.info(f"[Lambda Input] messages = {inputs['messages']}, input = {inputs['input']}"),
#                 {"messages": [
#                     {
#                         "role": "user",
#                         "content": f"{format_docs(inputs['context'], inputs['messages'][-1].content)}\n\nUser: {inputs['messages'][-1].content}"
#                     }
#                 ]}
#             }
#         ) | prompt_template | model
#
#         # 定义chain
#         # 先构建prompt模版，将用户输入消息直接赋值给prompt模版中的{query}
#         # 将根据用户的输入消息调用进行数据检索并将检索结果传递给format_docs函数进行处理，返回值赋值给prompt模版中的{context}
#         # 将完整的prompt给到model执行
#         chain = create_retrieval_chain(
#             retriever=retriever,
#             combine_docs_chain=combine_docs_chain
#         )
#
#         logger.info("初始化完成")
#
#     except Exception as e:
#         logger.error(f"初始化过程中出错: {str(e)}")
#         # raise 关键字重新抛出异常，以确保程序不会在错误状态下继续运行
#         raise
#
#     # yield 关键字将控制权交还给FastAPI框架，使应用开始运行
#     # 分隔了启动和关闭的逻辑。在yield 之前的代码在应用启动时运行，yield 之后的代码在应用关闭时运行
#     yield
#     # 关闭时执行
#     logger.info("正在关闭...")
#
#
# # lifespan 参数用于在应用程序生命周期的开始和结束时执行一些初始化或清理工作
# app = FastAPI(lifespan=lifespan)
#
#
# # POST请求接口，与大模型进行知识问答
# # @app.post("/v1/chat/completions")
# # async def chat_completions(request: ChatCompletionRequest):
# #     # 申明引用全局变量，在函数中被初始化，并在整个应用中使用
# #     if not model or not embeddings or not vectorstore or not prompt or not chain:
# #         logger.error("服务未初始化")
# #         raise HTTPException(status_code=500, detail="服务未初始化")
# #
# #     try:
# #         logger.info(f"收到聊天完成请求: {request}")
# #         #query_prompt = request.messages[-1].content
# #         logger.info(f"用户问题是: {request.messages[-1].content}")  # ✅ 直接从 messages 取用户输入
# #
# #         filtered_messages = [m for m in request.messages if m.role != "system"]
# #         result = chain.invoke({
# #             "messages": [m.model_dump() for m in filtered_messages]
# #         })
# #         formatted_response = str(format_response(result.content))
# #         logger.info(f"格式化的搜索结果: {formatted_response}")
# #
# #         # 处理流式响应
# #         if request.stream:
# #             # 定义一个异步生成器函数，用于生成流式数据
# #             async def generate_stream():
# #                 # 为每个流式数据片段生成一个唯一的chunk_id
# #                 chunk_id = f"chatcmpl-{uuid.uuid4().hex}"
# #                 # 将格式化后的响应按行分割
# #                 lines = formatted_response.split('\n')
# #                 # 历每一行，并构建响应片段
# #                 for i, line in enumerate(lines):
# #                     # 创建一个字典，表示流式数据的一个片段
# #                     chunk = {
# #                         "id": chunk_id,
# #                         "object": "chat.completion.chunk",
# #                         "created": int(time.time()),
# #                         # "model": request.model,
# #                         "choices": [
# #                             {
# #                                 "index": 0,
# #                                 "delta": {"content": line + '\n'}, # if i > 0 else {"role": "assistant", "content": ""},
# #                                 "finish_reason": None
# #                             }
# #                         ]
# #                     }
# #                     # 将片段转换为JSON格式并生成
# #                     yield f"{json.dumps(chunk)}\n"
# #                     # 每次生成数据后，异步等待0.5秒
# #                     await asyncio.sleep(0.5)
# #                 # 生成最后一个片段，表示流式响应的结束
# #                 final_chunk = {
# #                     "id": chunk_id,
# #                     "object": "chat.completion.chunk",
# #                     "created": int(time.time()),
# #                     "choices": [
# #                         {
# #                             "index": 0,
# #                             "delta": {},
# #                             "finish_reason": "stop"
# #                         }
# #                     ]
# #                 }
# #                 yield f"{json.dumps(final_chunk)}\n"
# #
# #             # 返回fastapi.responses中StreamingResponse对象，流式传输数据
# #             # media_type设置为text/event-stream以符合SSE(Server-SentEvents) 格式
# #             return StreamingResponse(generate_stream(), media_type="text/event-stream")
# #
# #         # 处理非流式响应处理
# #         else:
# #             response = ChatCompletionResponse(
# #                 choices=[
# #                     ChatCompletionResponseChoice(
# #                         index=0,
# #                         message=Message(role="assistant", content=formatted_response),
# #                         finish_reason="stop"
# #                     )
# #                 ]
# #             )
# #             logger.info(f"发送响应内容: \n{response}")
# #             # 返回fastapi.responses中JSONResponse对象
# #             # model_dump()方法通常用于将Pydantic模型实例的内容转换为一个标准的Python字典，以便进行序列化
# #             return JSONResponse(content=response.model_dump())
# #
# #     except Exception as e:
# #         logger.error(f"处理聊天完成时出错:\n\n {str(e)}")
# #         raise HTTPException(status_code=500, detail=str(e))
# #
# from fastapi import Request
# from fastapi.responses import JSONResponse, StreamingResponse
#
# @app.post("/v1/chat/ranker")
# async def chat_rerank(raw_request: Request):
#     if not model or not embeddings or not vectorstore or not prompt or not chain:
#         logger.error("服务未初始化")
#         raise HTTPException(status_code=500, detail="服务未初始化")
#
#     try:
#         body = await raw_request.json()
#         logger.info(f"📥 请求体: {body}")
#         chat_request = ChatCompletionRequest(**body)
#
#         # 检查 message 合法性
#         if not chat_request.messages or not isinstance(chat_request.messages, list):
#             raise HTTPException(status_code=400, detail="Invalid request: `messages` 不能为空")
#
#         # 取最后一条用户输入作为主查询 input
#         query_prompt = chat_request.messages[-1].content  # ✅ 保证是 string
#         logger.info(f"🎯 用户输入: {query_prompt}")
#
#         # 构造 chain 输入：过滤掉 system 消息，仅保留 user & assistant 历史
#         filtered_messages = [
#             m.model_dump() for m in chat_request.messages if m.role != "system"
#         ]
#         retriever.invoke(chat_request.messages[-1].content)  # ✅ 明确传 string
#
#         chain_input = {
#             "messages": filtered_messages,
#             # "input": query_prompt
#         }
#         logger.info(f"[DEBUG] input before invoke: {chain_input['input']} ({type(chain_input['input'])})")
#
#         logger.info(f"[CHECK] input type: {type(chain_input['input'])}")
#         logger.info(f"[CHECK] input value: {chain_input['input']}")
#
#         result = chain.invoke(chain_input)
#
#         if isinstance(result, dict) and "answer" in result and "text" in result["answer"]:
#             formatted_response = str(format_response(result["answer"]["text"]))
#         else:
#             formatted_response = str(format_response(str(result)))
#
#         # 流式输出
#         if chat_request.stream:
#             async def generate_stream():
#                 chunk_id = f"chatcmpl-{uuid.uuid4().hex}"
#                 lines = formatted_response.split('\n')
#                 for line in lines:
#                     chunk = {
#                         "id": chunk_id,
#                         "object": "chat.completion.chunk",
#                         "created": int(time.time()),
#                         "choices": [
#                             {
#                                 "index": 0,
#                                 "delta": {"content": line + '\n'},
#                                 "finish_reason": None
#                             }
#                         ]
#                     }
#                     yield f"{json.dumps(chunk)}\n"
#                     await asyncio.sleep(0.5)
#
#                 final_chunk = {
#                     "id": chunk_id,
#                     "object": "chat.completion.chunk",
#                     "created": int(time.time()),
#                     "choices": [
#                         {
#                             "index": 0,
#                             "delta": {},
#                             "finish_reason": "stop"
#                         }
#                     ]
#                 }
#                 yield f"{json.dumps(final_chunk)}\n"
#
#             return StreamingResponse(generate_stream(), media_type="text/event-stream")
#
#         # 非流式响应
#         else:
#             response = ChatCompletionResponse(
#                 choices=[
#                     ChatCompletionResponseChoice(
#                         index=0,
#                         message=Message(role="assistant", content=formatted_response),
#                         finish_reason="stop"
#                     )
#                 ]
#             )
#             return JSONResponse(content=response.model_dump())
#
#     except Exception as e:
#         logger.error(f"❌ Rerank接口报错: {str(e)}")
#         raise HTTPException(status_code=500, detail=str(e))
#
#
#
# if __name__ == "__main__":
#     logger.info(f"在端口 {PORT} 上启动服务器")
#     # uvicorn是一个用于运行ASGI应用的轻量级、超快速的ASGI服务器实现
#     # 用于部署基于FastAPI框架的异步PythonWeb应用程序
#     uvicorn.run(app, host="0.0.0.0", port=PORT)
#
#
# mainReranker.py

import os
import threading
import importlib.metadata
import json
import math
from pathlib import Path

MODEL_NAME = os.environ.get("RAG_RERANKER_MODEL", "BAAI/bge-reranker-large")
_models = {}
_model_lock = threading.Lock()


def reranker_readiness(model_name):
    """Inspect local prerequisites without importing torch or downloading files."""
    missing = []
    for dependency in ("torch", "transformers", "huggingface-hub"):
        try:
            importlib.metadata.version(dependency)
        except importlib.metadata.PackageNotFoundError:
            missing.append(dependency)
    if missing:
        return {"ready": False, "status": "RERANKER_DEPENDENCY_UNAVAILABLE", "missing_dependencies": missing}
    folder = Path(model_name).expanduser()
    if not folder.is_dir():
        try:
            from huggingface_hub import try_to_load_from_cache
            config = try_to_load_from_cache(model_name, "config.json")
            folder = Path(config).parent if isinstance(config, str) else None
        except Exception:
            folder = None
    if folder is None or not (folder / "config.json").is_file():
        return {"ready": False, "status": "RERANKER_WEIGHTS_UNAVAILABLE"}
    token_files = ("tokenizer.json", "sentencepiece.bpe.model", "spiece.model", "vocab.txt")
    if not any((folder / name).is_file() for name in token_files):
        return {"ready": False, "status": "RERANKER_TOKENIZER_UNAVAILABLE"}
    weights = [folder / name for name in ("model.safetensors", "pytorch_model.bin") if (folder / name).is_file()]
    for name in ("model.safetensors.index.json", "pytorch_model.bin.index.json"):
        index = folder / name
        if not index.is_file():
            continue
        try:
            shards = set(json.loads(index.read_text())["weight_map"].values())
            if shards and all((folder / name).is_file() for name in shards):
                weights.extend(folder / name for name in shards)
        except (OSError, ValueError, KeyError, TypeError):
            pass
    if not weights:
        return {"ready": False, "status": "RERANKER_WEIGHTS_UNAVAILABLE"}
    # A Git LFS pointer is not the model it names.
    try:
        for path in weights:
            with path.open("rb") as stream:
                if stream.read(80).startswith(b"version https://git-lfs.github.com/spec/"):
                    return {"ready": False, "status": "RERANKER_WEIGHTS_UNAVAILABLE"}
    except OSError:
        return {"ready": False, "status": "RERANKER_WEIGHTS_UNAVAILABLE"}
    return {"ready": True, "status": "local_prerequisites_available", "execution_tested": False}


def _score_pairs(query, texts, model_name):
    """Import and load the selected model only when reranking is requested."""
    import torch
    from transformers import AutoTokenizer, AutoModelForSequenceClassification

    with _model_lock:
        if model_name not in _models:
            tokenizer = AutoTokenizer.from_pretrained(model_name, local_files_only=True)
            model = AutoModelForSequenceClassification.from_pretrained(model_name, local_files_only=True)
            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            model.to(device).eval()
            _models[model_name] = (tokenizer, model, device)
        tokenizer, model, device = _models[model_name]
        inputs = tokenizer([query] * len(texts), texts, return_tensors="pt",
                           padding=True, truncation=True, max_length=512).to(device)
        with torch.no_grad():
            return model(**inputs).logits.reshape(-1).detach().cpu().tolist()


def rerank_documents(docs, query, top_k=2, model_name=None, *, scorer=None):
    """Return ranked copies retaining IDs, sources, distances, and model scores."""
    if not docs:
        return []
    records = [dict(doc) if isinstance(doc, dict) else
               {"text": doc.page_content, "metadata": dict(getattr(doc, "metadata", {}))} for doc in docs]
    texts = [row["text"] for row in records]
    scores = (scorer(query, texts) if scorer is not None else
              _score_pairs(query, texts, model_name or MODEL_NAME))
    if len(scores) != len(records):
        raise ValueError("Reranker returned a different number of scores")
    if any(not math.isfinite(float(score)) for score in scores):
        raise ValueError("Reranker returned a nonfinite score")
    ranked = sorted(zip(records, scores), key=lambda item: -float(item[1]))
    result, seen = [], set()
    for record, score in ranked:
        if record["text"] in seen:
            continue
        seen.add(record["text"])
        record["rerank_score"] = float(score)
        record["rank"] = len(result) + 1
        result.append(record)
        if len(result) >= top_k:
            break
    return result


def format_docs(docs, query):
    """Compatibility wrapper for the original LCEL RAG chain."""
    return "\n\n".join(row["text"] for row in rerank_documents(docs, query, top_k=2))

