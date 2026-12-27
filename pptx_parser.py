from pathlib import Path
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

MAX_PAGES = 300
PAGE_LIMIT_MESSAGE = "超过300页上限，建议拆分课件"

class PageLimitExceeded(Exception):
    """课件页数超过导入上限。"""
    def __init__(self, slide_count):
        self.slide_count = slide_count
        super().__init__(PAGE_LIMIT_MESSAGE)

def extract_shape_text(shape):
    texts = []
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        for sub in shape.shapes:
            texts.extend(extract_shape_text(sub))
    if getattr(shape, "has_text_frame", False) and shape.text_frame:
        for para in shape.text_frame.paragraphs:
            line = "".join(run.text for run in para.runs).strip()
            if line:
                texts.append(line)
    if getattr(shape, "has_table", False) and shape.table:
        for row in shape.table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                texts.append(" | ".join(cells))
    return texts

def parse_pptx(file_path):
    prs = Presentation(str(file_path))
    slide_count = len(prs.slides)
    if slide_count > MAX_PAGES:
        raise PageLimitExceeded(slide_count)
    slides_data = []
    total_chars = 0
    for idx, slide in enumerate(prs.slides, start=1):
        page_texts = []
        for shape in slide.shapes:
            page_texts.extend(extract_shape_text(shape))
        text = "\n".join(page_texts).strip()
        total_chars += len(text)
        slides_data.append({"page": idx, "text": text})
    parse_status = "success" if total_chars > 0 else "failed"
    return slide_count, parse_status, slides_data

def create_sample_pptx(out_path):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    slides_content = [
        ("第1页：课程导论", "本课件用于演示小北学习助手的导入与解析流程。\n主题：Python 基础与数据处理。"),
        ("第2页：变量与数据类型", "变量用于存储数据。\n常见类型：int（整数）、float（小数）、str（字符串）、bool（布尔值）。"),
        ("第3页：列表与字典", "列表 list 是有序集合，支持切片。\n字典 dict 是键值对映射，适合按名称查找数据。"),
        ("第4页：条件与循环", "if / elif / else 根据条件执行分支。\nfor 循环常用于遍历列表、字符串和字典。"),
        ("第5页：函数与参数", "使用 def 定义函数，提高代码复用性。\n函数可以返回单个值或多个值。"),
        ("第6页：文件读写", "使用 open() 读取或写入文件，推荐配合 with 语句自动关闭文件。"),
        ("第7页：总结与练习", "重点掌握：数据类型、容器、循环、函数与文件操作。\n练习：读取一份文本并统计词频。"),
    ]
    for title, body in slides_content:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = title
        slide.placeholders[1].text = body
    prs.save(str(out_path))
    return out_path
