import json
import re

def fix_json_format(text):
    # 按行处理文本
    lines = text.splitlines()
    fixed_lines = []

    for line in lines:
        # 修复每行的键名，确保第一个冒号前的键名加上双引号
        fixed_line = re.sub(r'^(\s*)(\w+)(\s*):', r'\1"\2"\3:', line, count=1)

        # 替换键名
        fixed_line = re.sub(r'"date"', '"time"', fixed_line)
        fixed_line = re.sub(r'"description"', '"description"', fixed_line)
        fixed_line = re.sub(r'"journal":', '"subtitle1":', fixed_line)
        fixed_line = re.sub(r'"category": "Events"', '"navbar": "News"', fixed_line)
        fixed_line = re.sub(r'"type"', '"tab"', fixed_line)
        fixed_line = re.sub(r'"link"', '"link1"', fixed_line)
        fixed_line = re.sub(r'"image"', '"image_path"', fixed_line)

        # 如果是对象的起始行（以 { 开头），添加 "Navbar": "Publication"
        if re.match(r'^\s*{', fixed_line):
            fixed_line = fixed_line.rstrip() + ' "navbar": "Publications",'

        fixed_lines.append(fixed_line.strip())

    # 合并处理后的行
    fixed = '\n'.join(fixed_lines)

    # 自动补全最后一个闭合括号
    if not fixed.strip().endswith(']'):
        fixed = fixed.rstrip() + '\n]'

    return fixed

def convert_to_cmscontent(input_file, output_file):
    # 读取原始文本文件
    with open(input_file, 'r', encoding='utf-8') as f:
        raw_text = f.read()

    # 修复格式
    fixed_json = fix_json_format(raw_text)

    try:
        # 验证JSON有效性
        data = json.loads(fixed_json)
        
        # 转换为 CMS 内容格式
        cms_content = {"cmscontent": data}
        
        # 保存为新的JSON文件
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(cms_content, f, indent=2, ensure_ascii=False)
        
        print("JSON文件已成功生成！前100个字符：")
        print(json.dumps(cms_content, indent=2, ensure_ascii=False)[:100] + "...")
    
    except json.JSONDecodeError as e:
        print("修复后仍存在格式错误，请手动检查以下位置：")
        print(f"错误位置：第{e.lineno}行，第{e.colno}列")
        print("错误上下文：")
        print(fixed_json[max(0, e.pos-50):e.pos+50])  # 显示错误位置附近的上下文
        print("\n建议使用在线验证工具检查：https://jsonlint.com")

# 输入文件和输出文件路径
input_file = "d:\\codes\\Check-on-Track\\original.txt"
output_file = "d:\\codes\\Check-on-Track\\cmscontent.json"

# 执行转换
convert_to_cmscontent(input_file, output_file)