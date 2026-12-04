"""Identify DeepSeek tool protocol markers that leaked into plain text."""

import re

_DSML_TOOL_CALL = re.compile(r'<[｜|]DSML[｜|]\s*(?:(?:tool_calls|calls)\s*>|(?:invoke|parameter)\s+name\s*=)')
UNPARSED_TOOL_CALL = '模型服务返回了未解析的工具调用，相关步骤未执行。'


def has_unparsed_tool_call(text: str) -> bool:
    return _DSML_TOOL_CALL.search(text) is not None
