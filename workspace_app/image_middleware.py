"""Materialize workspace image references at the model boundary."""

import asyncio
import base64

from langchain.agents.middleware import AgentMiddleware, ModelRequest
from langchain_core.messages import HumanMessage, ToolMessage

from .octop_images import (
    VISION_MAX_COUNT, attachment_path_hint, fit_attachment_image, make_image_url_block, make_workspace_image_ref,
    workspace_image_path,
)


def accepts_images(model) -> bool:
    return (model.profile or {}).get('image_inputs') is True


def user_message_with_images(query: str, paths: list[str]) -> HumanMessage:
    if not paths:
        return HumanMessage(content=query)
    return HumanMessage(content=[
        {'type': 'text', 'text': query},
        *(make_workspace_image_ref(path) for path in paths[:VISION_MAX_COUNT]),
        *({'type': 'text', 'text': attachment_path_hint(path)} for path in paths[VISION_MAX_COUNT:]),
    ])


class WorkspaceImageMiddleware(AgentMiddleware):
    def __init__(self, vision_model=None, attachments: dict[str, bytes] | None = None, *, attachment_message_id: str | None = None):
        self.vision_model = vision_model
        self._attachment_message_id = attachment_message_id
        self._attachment_sources = attachments or {}
        self._attachment_previews: dict[str, tuple[bytes, str] | None] = {}
        self._tool_previews: dict[str, dict] = {}

    async def awrap_tool_call(self, request, handler):
        result = await handler(request)
        tool_name = request.tool_call['name']
        if tool_name not in ('read_file', 'browser_use') or not isinstance(result, ToolMessage):
            return result
        if result.status != 'success' or not isinstance(result.content, list):
            return result
        image = next((block for block in result.content_blocks if block['type'] == 'image' and block.get('base64')), None)
        if image is None:
            return result
        self._tool_previews[result.tool_call_id] = make_image_url_block(image['base64'], image['mime_type'])
        if len(self._tool_previews) > VISION_MAX_COUNT:
            self._tool_previews.pop(next(iter(self._tool_previews)))

        path = result.additional_kwargs.get('read_file_path')
        caption = f'工作区图片 {path}' if path else '浏览器截图'
        return result.model_copy(update={
            'content': str(result.text) or f'已读取{caption}。',
            'additional_kwargs': {**result.additional_kwargs, 'workspace_image_caption': caption},
        })

    async def _attachment_preview(self, path: str) -> tuple[bytes, str] | None:
        if path not in self._attachment_previews:
            source = self._attachment_sources.get(path)
            self._attachment_previews[path] = (
                await asyncio.to_thread(fit_attachment_image, source, path) if source else None
            )
        return self._attachment_previews[path]

    async def _expand_attachments(self, messages: list, *, supports_images: bool, remaining: int) -> tuple[bool, int]:
        # The graph keeps Octop-style workspace:// references. Only this request
        # receives provider content blocks, including across interrupt/resume.
        changed, attached = False, 0
        for index, message in enumerate(messages):
            if not isinstance(message, HumanMessage) or not isinstance(message.content, list):
                continue
            content = []
            for block in message.content:
                if not (path := workspace_image_path(block)):
                    content.append(block)
                    continue
                hint = attachment_path_hint(path)
                if message.id != self._attachment_message_id:
                    content.append({'type': 'text', 'text': hint})
                    continue
                if not supports_images:
                    hint += ' 当前模型需要启用视觉输入才能识别画面。'
                elif attached < remaining:
                    if preview := await self._attachment_preview(path):
                        data, mime = preview
                        content.extend([
                            {'type': 'text', 'text': f'以下是随本条消息附带的视觉预览。{hint}'},
                            make_image_url_block(base64.b64encode(data).decode('ascii'), mime),
                        ])
                        attached += 1
                        continue
                    hint += ' 视觉预览无法生成，可按路径访问原图。'
                content.append({'type': 'text', 'text': hint})
            if content != message.content:
                messages[index] = message.model_copy(update={'content': content})
                changed = True
        return changed, attached

    async def awrap_model_call(self, request: ModelRequest, handler):
        messages = list(request.messages)
        batch_start = len(messages)
        while batch_start and isinstance(messages[batch_start - 1], ToolMessage):
            batch_start -= 1

        model = request.model if accepts_images(request.model) else self.vision_model
        images = []
        changed = False
        for index in range(batch_start, len(messages)):
            message = messages[index]
            if not (caption := message.additional_kwargs.get('workspace_image_caption')):
                continue
            if model is None:
                note = '当前模型需要启用视觉输入才能识别画面。可以用文件路径提供原图。'
            elif image := self._tool_previews.get(message.tool_call_id):
                images.extend([{'type': 'text', 'text': f'以下是工具返回的{caption}。'}, image])
                continue
            else:
                note = f'每次模型请求最多附带 {VISION_MAX_COUNT} 张图片，请分批读取。'
            messages[index] = message.model_copy(update={'content': f'{message.text}\n{note}'})
            changed = True
        expanded, attached = await self._expand_attachments(
            messages, supports_images=model is not None, remaining=VISION_MAX_COUNT - len(images) // 2,
        )
        if images:
            messages.append(HumanMessage(content=images))
        if images or attached:
            request = request.override(model=model, messages=messages)
        elif changed or expanded:
            request = request.override(messages=messages)
        return await handler(request)
