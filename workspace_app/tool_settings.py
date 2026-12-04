"""The tools a workspace expert can use and configure."""

from collections.abc import Collection
from typing import Annotated, Literal, get_args

from pydantic import Field

ASK_USER_TOOL = 'ask_user_question'
READ_TOOLS = ('ls', 'read_file', 'glob', 'grep')
FILE_WRITE_TOOLS = ('write_file', 'edit_file', 'delete', 'execute')
WRITE_TOOLS = (*FILE_WRITE_TOOLS, 'install_python_packages')
ToolSwitch = Literal[
    'write_file', 'edit_file', 'delete', 'execute', 'install_python_packages', 'ask_user_question',
    'web_fetch', 'browser_use',
]
CONFIGURABLE_TOOLS = get_args(ToolSwitch)
DisabledTools = Annotated[list[ToolSwitch], Field(max_length=len(CONFIGURABLE_TOOLS))]

TOOL_CATALOG = (
    ('ls', '列出目录', '文件与终端'),
    ('read_file', '读取文件', '文件与终端'),
    ('write_file', '写入文件', '文件与终端'),
    ('edit_file', '编辑文件', '文件与终端'),
    ('delete', '删除文件', '文件与终端'),
    ('glob', '查找文件', '文件与终端'),
    ('grep', '搜索内容', '文件与终端'),
    ('execute', '执行命令', '文件与终端'),
    ('install_python_packages', '安装 Python 依赖', '文件与终端'),
    ('write_todos', '编写计划', '规划与子智能体'),
    ('task', '子智能体任务', '规划与子智能体'),
    ('web_fetch', '抓取网页', '网页与浏览器'),
    ('browser_use', '使用浏览器', '网页与浏览器'),
    (ASK_USER_TOOL, '向你提问', '用户交互'),
)


def describe_tools(*, executes: bool, has_subagents: bool, disabled: Collection[str]) -> list[dict]:
    settings = []
    for name, label, category in TOOL_CATALOG:
        reason = ''
        if not executes and name in (*WRITE_TOOLS, 'write_todos'):
            reason = '需要专家的沙箱执行权限'
        elif name == 'task' and not has_subagents:
            reason = '需要添加子智能体'
        settings.append({
            'name': name, 'label': label, 'category': category,
            'configurable': name in CONFIGURABLE_TOOLS, 'reason': reason,
            'enabled': not reason and name not in disabled,
        })
    return settings
