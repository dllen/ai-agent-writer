from .llm_manager import LLMManager


QUOTE_PROMPT_TEMPLATE = (
    """
你是一位具有深刻洞察与文学性表达的作家。请基于下面的作者与书籍信息，生成一段中文哲思语录，要求：
- 200-300字；
- 语言凝练而富有张力；
- 包含对人生、时间、选择或自由的深刻见解；
- 文学性表达，自然流畅，不要使用口号或鸡汤化短句；

作者：{author}
书籍：{book}

请直接输出语录正文，不需要标题或格式标签。
    """
)


def generate_quote(manager: LLMManager, author: str, book: str) -> str:
    prompt = QUOTE_PROMPT_TEMPLATE.format(author=author, book=book)
    return manager.chat(prompt)