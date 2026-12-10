"""Visible, bounded execution records for the coordinator and its experts."""

from urllib.parse import urlsplit

from langchain_core.messages import AIMessage, ToolMessage

from .model_output import has_unparsed_tool_call
from .tool_settings import SEARCH_KNOWLEDGE_TOOL


class Progress:
    def __init__(self):
        self.todos = []
        self.steps = {}
        self.delegations = {}
        self.answer = ''
        self.question: dict | None = None

    def update(self, event: dict, *, delegation: str | None = None) -> bool:
        changed = False
        for node, update in event.items():
            # Context repair and compaction can emit historical messages again.
            if node not in ('model', 'tools') or not isinstance(update, dict):
                continue
            if 'todos' in update and delegation is None:
                self.todos = update['todos'][:40]
                changed = True
            for message in update.get('messages') or []:
                if isinstance(message, AIMessage):
                    for call in message.tool_calls:
                        if not call.get('id') or call['name'] == 'write_todos':
                            continue
                        args = call['args']
                        target = (args.get('command') or args.get('file_path') or args.get('path')
                                  or args.get('requirements') or args.get('description') or '')
                        if call['name'] == SEARCH_KNOWLEDGE_TOOL:
                            target = args.get('query', '')
                        if call['name'] in ('web_fetch', 'browser_use'):
                            target = str(args.get('action', ''))
                            try:
                                host = urlsplit(str(args.get('url', ''))).hostname
                            except ValueError:
                                host = None
                            if host:
                                target = ' · '.join(part for part in (target, host) if part)
                        step_id = f"{delegation}:{call['id']}" if delegation else call['id']
                        self.steps[step_id] = {
                            'id': step_id, 'tool': call['name'], 'target': str(target)[:1200], 'state': 'running',
                        }
                        if delegation:
                            self.steps[step_id]['delegation_id'] = delegation
                        changed = True
                    if not message.tool_calls and not message.invalid_tool_calls and message.text:
                        answer = str(message.text).strip()
                        if answer and not has_unparsed_tool_call(answer):
                            if delegation:
                                self.delegations[delegation]['result'] = answer[:10000]
                            else:
                                self.answer = answer[:40000]
                elif isinstance(message, ToolMessage):
                    step_id = f'{delegation}:{message.tool_call_id}' if delegation else message.tool_call_id
                    step = self.steps.get(step_id)
                    if step is None:
                        continue
                    artifact = message.artifact if isinstance(message.artifact, dict) else {}
                    exit_code = artifact.get('exit_code')
                    step['state'] = 'failed' if message.status == 'error' or exit_code not in (None, 0) else 'completed'
                    if step['tool'] in ('execute', 'install_python_packages'):
                        step.update(output=str(message.text)[:6000], exit_code=exit_code)
                    elif step['tool'] == 'browser_use' and artifact.get('path'):
                        step['output'] = str(artifact['path'])
                    elif step['state'] == 'failed':
                        step['output'] = str(message.text)[:1200]
                    changed = True
        return changed

    def finish_pending(self, status: str):
        for step in self.steps.values():
            if step['state'] == 'running':
                step.update(state='failed', output='本轮结束前未收到工具结果。')
        for record in self.delegations.values():
            if record['state'] in ('queued', 'running'):
                record['state'] = 'stopped' if status == 'stopped' else 'failed'

    def snapshot(self) -> dict:
        # A copy is necessary because SQLite writes run on a thread while experts are still emitting updates.
        result = {'todos': self.todos[:], 'steps': [dict(step) for step in list(self.steps.values())[-40:]]}
        if self.delegations:
            result['delegations'] = [dict(record) for record in self.delegations.values()]
        if self.question is not None:
            result['question'] = self.question
        return result
