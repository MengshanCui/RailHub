import os
import json
import base64
import logging
from email import message_from_bytes
from bs4 import BeautifulSoup  # 用于解析 HTML
from urllib.parse import unquote  # 用于解码 URL

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

def parse_mhtml_to_json(mhtml_file, output_json):
    """
    解析 .mhtml 文件并将其内容按标题层级分组为 JSON 格式
    """
    try:
        # 读取 .mhtml 文件
        with open(mhtml_file, "rb") as f:
            mhtml_content = f.read()

        # 使用 email 模块解析 .mhtml 文件
        msg = message_from_bytes(mhtml_content)

        # 提取 HTML 和资源
        html_content = None
        resources = {}

        for part in msg.walk():
            content_type = part.get_content_type()
            content_disposition = part.get("Content-Disposition", "")

            # 提取 HTML 内容
            if content_type == "text/html" and html_content is None:
                html_content = part.get_payload(decode=True).decode("utf-8")

            # 提取资源文件（如图片、CSS、JS）
            elif "attachment" in content_disposition:
                filename = part.get_param("filename", header="Content-Disposition")
                if filename:
                    resources[filename] = base64.b64encode(part.get_payload(decode=True)).decode("utf-8")

        # 使用 BeautifulSoup 解析 HTML 内容
        soup = BeautifulSoup(html_content, "html.parser")

        # 按标题层级分组内容
        def parse_sections(tags):
            stack = []  # 用于存储标题层级
            sections = []  # 最终的分组结果

            for tag in tags:
                tag_name = tag.name
                if tag_name in ["h1", "h2", "h3", "h4", "h5", "h6"]:
                    # 创建新的标题节点
                    new_section = {"title": tag.get_text(strip=True), "content": []}
                    level = int(tag_name[1])  # 获取标题级别（1-6）

                    # 将新标题插入到正确的层级
                    while stack and stack[-1]["level"] >= level:
                        stack.pop()  # 弹出比当前级别高或相同的标题

                    if stack:
                        stack[-1]["section"]["content"].append(new_section)
                    else:
                        sections.append(new_section)

                    # 将新标题压入堆栈
                    stack.append({"level": level, "section": new_section})
                elif tag_name == "p":
                    # 处理段落内容，包括可能的链接
                    paragraph_content = {"type": "p", "content": tag.get_text(strip=True)}
                    links = [{"href": a.get("href"), "text": a.get_text(strip=True)} for a in tag.find_all("a") if a.get("href")]
                    if links:
                        paragraph_content["links"] = links
                    if stack:
                        stack[-1]["section"]["content"].append(paragraph_content)
                elif tag_name in ["ul", "ol"]:
                    # 添加列表内容到最近的标题
                    list_items = [li.get_text(strip=True) for li in tag.find_all("li") if li.get_text(strip=True)]
                    if stack:
                        stack[-1]["section"]["content"].append({"type": tag_name, "content": list_items})
                elif tag_name == "img":
                    # 处理图片内容
                    img_src = tag.get("src")
                    img_alt = tag.get("alt", "")
                    if img_src and stack:
                        stack[-1]["section"]["content"].append({"type": "img", "src": img_src, "alt": img_alt})

            return sections

        # 提取所有相关标签
        tags = soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "img"])
        sections = parse_sections(tags)

        # 构建 JSON 数据
        compressed_data = {
            "sections": sections,
            "resources": resources
        }

        # 保存为 JSON 文件
        with open(output_json, "w", encoding="utf-8") as f:
            json.dump(compressed_data, f, indent=4, ensure_ascii=False)
        print(f"✅ 成功将 {mhtml_file} 转换为 {output_json}")

    except Exception as e:
        print(f"❌ 解析 .mhtml 文件失败: {e}")

def process_folder(input_folder, output_folder):
    """
    读取文件夹中的所有 .mhtml 文件，并生成对应的 JSON 文件
    """
    # 确保输出文件夹存在
    if not os.path.exists(output_folder):
        os.makedirs(output_folder)

    # 遍历输入文件夹中的所有文件
    for filename in os.listdir(input_folder):
        if filename.endswith(".mhtml"):
            input_file = os.path.join(input_folder, filename)
            output_file = os.path.join(output_folder, f"{os.path.splitext(filename)[0]}.json")
            print(f"📄 正在处理文件: {input_file}")
            parse_mhtml_to_json(input_file, output_file)

def transform_news_json(input_json, output_json):
    """
    将初始 JSON 文件转换为目标格式 JSON 文件
    """
    try:
        logger.info(f"开始转换文件: {input_json}")

        # 读取初始 JSON 文件
        with open(input_json, "r", encoding="utf-8") as f:
            data = json.load(f)

        sections = data.get("sections", [])
        news_items = []

        # 遍历 sections，提取内容
        for section in sections:
            category = section.get("title", "Unknown Category")
            content = section.get("content", [])

            # 初始化新闻项字段
            date, image, description, link = "", "", "", "#"
            p_count = 0  # 记录 type == "p" 的次数

            for item in content:
                item_type = item.get("type")
                item_content = item.get("content", "")

                if item_type == "p":
                    p_count += 1
                    # 第一个段落作为日期
                    if p_count == 1:
                        date = item_content
                    # 第二个段落作为描述
                    elif p_count == 2:
                        description = item_content
                elif item_type == "img":
                    # 提取图片链接并生成标题
                    raw_image = item.get("src", "")
                    if not raw_image:
                        logger.info("跳过空的 img 标签")
                        continue  # 如果 img 为空，跳过当前项

                    image = unquote(raw_image)  # 解码 URL 中的 %20 等字符
                    title = os.path.basename(image).replace("_", " ").replace(".jpeg", "").replace(".jpg", "").replace(".JPG", "")
                else:
                    continue

                # 如果所有字段都已填充，生成新闻项
                if date and description and (image or not raw_image):
                    news_item = {
                        "date": date,
                        "title": title if image else "",
                        "category": category,
                        "image": image if image else "",
                        "description": description,
                        "link": link
                    }
                    news_items.append(news_item)
                    logger.info(f"成功生成新闻项: {news_item}")

                    # 重置字段，准备下一条新闻
                    date, image, description, link = "", "", "", "#"
                    p_count = 0  # 重置计数器

        # 保存为目标 JSON 文件
        with open(output_json, "w", encoding="utf-8") as f:
            json.dump(news_items, f, indent=4, ensure_ascii=False)
        logger.info(f"成功将目标 JSON 保存到文件: {output_json}")

    except Exception as e:
        logger.error(f"转换文件失败: {e}")

# 示例：解析 news.mhtml 文件
mhtml_file = "infoGetter/info/news.mhtml"  # 替换为你的 news.mhtml 文件路径
output_json = "infoGetter/output/newsItems.json"  # 输出为 JavaScript 文件
parse_mhtml_to_json(mhtml_file, output_json)


# 示例：转换 JSON 文件
input_json = "infoGetter/output/newsItems.json"  # 初始 JSON 文件路径
output_json = "infoGetter/output/newsItems_transformed.json"  # 目标 JSON 文件路径
transform_news_json(input_json, output_json)
