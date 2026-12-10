"""The tools a workspace expert can use and configure."""

from collections.abc import Collection
from typing import Annotated, Literal, get_args

from pydantic import Field

ASK_USER_TOOL = 'ask_user_question'
SEARCH_KNOWLEDGE_TOOL = 'search_knowledge'
READ_TOOLS = ('ls', 'read_file', 'glob', 'grep')
FILE_WRITE_TOOLS = ('write_file', 'edit_file', 'delete', 'execute')
WRITE_TOOLS = (*FILE_WRITE_TOOLS, 'install_python_packages')
AUTOMATION_TOOLS = (
    ('cronjob_list', '列出定时任务', '定时任务'),
    ('cronjob_get', '查看定时任务', '定时任务'),
    ('cronjob_create', '创建定时任务', '定时任务'),
    ('cronjob_update', '更新定时任务', '定时任务'),
    ('cronjob_delete', '删除定时任务', '定时任务'),
    ('cronjob_run_now', '立即执行定时任务', '定时任务'),
)
ToolSwitch = Literal[
    'write_file', 'edit_file', 'delete', 'execute', 'install_python_packages', 'ask_user_question',
    'web_fetch', 'browser_use', 'cronjob_list', 'cronjob_get', 'cronjob_create', 'cronjob_update',
    'cronjob_delete', 'cronjob_run_now',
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
    (SEARCH_KNOWLEDGE_TOOL, '检索知识库', '知识库'),
    (ASK_USER_TOOL, '向你提问', '用户交互'),
    *AUTOMATION_TOOLS,
)


def describe_tools(*, executes: bool, has_subagents: bool, disabled: Collection[str], has_knowledge: bool = False) -> list[dict]:
    settings = []
    for name, label, category in TOOL_CATALOG:
        reason = ''
        if not executes and name in (*WRITE_TOOLS, 'write_todos'):
            reason = '需要专家的沙箱执行权限'
        elif name == 'task' and not has_subagents:
            reason = '需要添加子智能体'
        elif name == SEARCH_KNOWLEDGE_TOOL and not has_knowledge:
            reason = '需要在专家中添加知识库'
        settings.append({
            'name': name, 'label': label, 'category': category,
            'configurable': name in CONFIGURABLE_TOOLS, 'reason': reason,
            'enabled': not reason and name not in disabled,
        })
    return settings
