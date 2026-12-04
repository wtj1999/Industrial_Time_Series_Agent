"""Page and tab actions for a Workspace Chromium session."""

import asyncio
import json
from collections import deque
from contextlib import suppress
from urllib.parse import parse_qsl, urlsplit

from playwright.async_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeout

SCREENSHOT_LIMIT = 3 * 1024 * 1024
NAVIGATION_SECONDS = 60
DOM_RENDER_SECONDS = 8
ACTION_TIMEOUT_MS = 9000
JS_RESULT_LIMIT = 16000
VIEWPORT = {'width': 1280, 'height': 800}
NAVIGATION_ACTIONS = {'navigate', 'new_tab', 'go_back', 'go_forward', 'reload'}
PAGE_RESOURCES = {'document', 'script', 'stylesheet', 'xhr', 'fetch'}

DOM_TREE = r"""({query, offset, level}) => {
    const interactive = [
        'a[href]', 'button', 'input:not([type=hidden])', 'select', 'textarea', 'summary',
        '[contenteditable]:not([contenteditable=false])', '[onclick]', '[tabindex]:not([tabindex="-1"])',
        '[role=button]', '[role=link]', '[role=tab]', '[role=menuitem]',
        '[role=option]', '[role=combobox]', '[role=checkbox]', '[role=radio]', '[role=switch]',
    ].join(',');
    const key = Symbol.for('workspace.browser.refs');
    const references = window[key] ||= new WeakMap();
    const candidates = document.querySelectorAll(interactive + ',div,span,li,tr');
    const elements = [];
    let scanned = 0;
    for (const el of candidates) {
        if (elements.length >= 80) break;
        scanned++;
        if (!el.getClientRects().length) continue;
        const style = getComputedStyle(el);
        if (style.visibility !== 'visible') continue;
        const explicit = el.matches(interactive);
        if (!explicit && (style.cursor !== 'pointer' ||
            (el.parentElement && getComputedStyle(el.parentElement).cursor === 'pointer'))) continue;
        const labelledBy = (el.getAttribute('aria-labelledby') || '').split(/\s+/)
            .map(id => document.getElementById(id)?.textContent || '').join(' ').trim();
        const label = (el.getAttribute('aria-label') || labelledBy || el.labels?.[0]?.innerText ||
            el.getAttribute('placeholder') || el.innerText || el.getAttribute('title') || '')
            .replace(/\s+/g, ' ').trim();
        if ((!explicit && !label) || (query && !label.toLowerCase().includes(query))) continue;
        const tag = el.tagName.toLowerCase();
        const role = el.getAttribute('role') || tag;
        const signature = JSON.stringify([role, label]);
        const previous = references.get(el);
        const ref = previous?.signature === signature ? previous.ref : 'e' + (++offset);
        el.setAttribute('data-workspace-browser-ref', ref);
        references.set(el, {ref, signature});
        elements.push({
            ref, role,
            label: label.slice(0, 160), disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true',
            ...(level === 'structured' ? {
                tag,
                ...(el.id ? {id: el.id.slice(0, 120), selectorCandidates: ['#' + CSS.escape(el.id)]} : {}),
                ...(el.getAttribute('type') ? {type: el.getAttribute('type')} : {}),
                ...(el.getAttribute('placeholder') ? {placeholder: el.getAttribute('placeholder').slice(0, 120)} : {}),
                ...(el instanceof HTMLInputElement && ['radio','checkbox'].includes(el.type) ? {checked: el.checked} : {}),
                ...(el.hasAttribute('aria-selected') ? {selected: el.getAttribute('aria-selected') === 'true'} : {}),
            } : {}),
        });
    }
    const headings = level === 'full' ? Array.from(document.querySelectorAll('h1,h2,h3,[role=heading]'))
        .filter(el => el.getClientRects().length).slice(0, 24).map(el => el.innerText.trim().slice(0, 200)) : [];
    return {text: (document.body?.innerText || '').trim().slice(0, 12000), elements,
            headings, scanned, offset, ready_state: document.readyState};
}"""

WAIT_CONDITION = """({url, text, selector}) =>
    (!url || location.href.includes(url)) &&
    (!text || (document.body?.innerText || '').includes(text)) &&
    (!selector || Boolean(document.querySelector(selector)))"""

# JavaScript runs in the current Chromium page. Serialize there so large results
# do not cross the DevTools connection.
EVALUATE_SCRIPT = """async (source, limit) => {
    const value = await (0, eval)(source);
    const json = JSON.stringify(value ?? null) ?? 'null';
    return json.length <= limit
        ? {content: JSON.parse(json)}
        : {content: json.slice(0, limit), truncated: true};
}"""

# Retain alerts that appear briefly after a click or a keypress.
PAGE_FEEDBACK = """(watchMs) => {
    const key = Symbol.for('workspace.browser.feedback');
    const selector = '[role=alert],[role=status],[role=alertdialog],[aria-live]:not([aria-live=off])';
    const visible = () => Array.from(document.querySelectorAll(selector)).filter(el =>
        el.getClientRects().length && getComputedStyle(el).visibility === 'visible');
    const message = el => (el.innerText || el.textContent || '').trim().slice(0, 400);
    if (watchMs) {
        window[key]?.stop();
        const before = new WeakMap(visible().map(el => [el, message(el)]));
        const messages = [];
        const observer = new MutationObserver(() => {
            for (const el of visible()) {
                const text = message(el);
                if (text && text !== before.get(el) && !messages.includes(text)) {
                    if (messages.length === 6) messages.shift();
                    messages.push(text);
                }
            }
        });
        observer.observe(document.documentElement, {subtree:true, childList:true, characterData:true,
            attributes:true, attributeFilter:['role','aria-live','aria-hidden','class','style','hidden']});
        const timer = setTimeout(() => observer.disconnect(), watchMs);
        window[key] = {messages, stop:() => {observer.disconnect(); clearTimeout(timer);}};
        return [];
    }
    return Array.from(new Set([...(window[key]?.messages || []), ...visible().map(message).filter(Boolean)])).slice(0, 6);
}"""

TARGET_STATE = """el => {
    const r = el.getBoundingClientRect();
    const x = Math.max(r.left, 0) + (Math.min(r.right, innerWidth) - Math.max(r.left, 0)) / 2;
    const y = Math.max(r.top, 0) + (Math.min(r.bottom, innerHeight) - Math.max(r.top, 0)) / 2;
    const shown = r.width > 0 && r.height > 0 && getComputedStyle(el).visibility === 'visible';
    const hit = shown && r.right > 0 && r.bottom > 0 && r.left < innerWidth && r.top < innerHeight
        ? document.elementFromPoint(x, y) : null;
    return {
        shown, disabled: el.matches(':disabled') || !!el.closest('[aria-disabled=true],[inert]'),
        blocker: hit && !el.contains(hit) ? {
            tag: hit.tagName.toLowerCase(),
            class: (hit.getAttribute('class') || '').slice(0, 120),
            text: (hit.innerText || '').trim().slice(0, 160),
        } : null,
    };
}"""


def action_target(page, data: dict):
    if ref := data['ref'] or data.get('element_ref'):
        return page.locator(f'css=[data-workspace-browser-ref="{ref}"]')
    if selector := data['selector']:
        return page.locator('css=' + selector)
    if label := data['label']:
        if data['role']:
            return page.get_by_role(data['role'], name=label, exact=True)
        if data['action'] in ('type', 'fill', 'select'):
            return page.get_by_label(label, exact=True).or_(page.get_by_placeholder(label, exact=True))
        return page.get_by_text(label, exact=True)
    raise ValueError('请提供 label、CSS 选择器或当前页面的元素引用。')


def requested_tab(url: str, pages: dict) -> str | None:
    def parts(value: str):
        parsed = urlsplit(value)
        return (parsed.scheme, parsed.netloc.lower(), parsed.path.rstrip('/') or '/',
                sorted(parse_qsl(parsed.query, keep_blank_values=True)), parsed.fragment)

    requested = parts(url)
    same_origin = None
    for tab_id, page in pages.items():
        existing = parts(page.url)
        if existing == requested:
            return tab_id
        if same_origin is None and existing[:2] == requested[:2] and requested[2:] == ('/', [], ''):
            same_origin = tab_id
    return same_origin


def dom_result(tree: dict, level: str) -> dict:
    common = {'ready_state': tree['ready_state'], 'element_count': len(tree['elements']),
              'nodes_scanned': tree['scanned']}
    if not level:
        return {**common, 'text': tree['text'], 'elements': tree['elements']}
    if level == 'minimal':
        return {**common, 'content': f'当前页面有 {len(tree["elements"])} 个可见控件。'}
    if level == 'structured':
        return {**common, 'content': {'elements': tree['elements'], 'text': tree['text']}}
    rows = [f'[{el["ref"]}] {el["role"]} {el["label"]}' + ('（不可用）' if el['disabled'] else '')
            for el in tree['elements']]
    if level == 'full':
        rows = [*tree['headings'], tree['text'], *rows]
    return {**common, 'content': '\n'.join(rows)}


async def target_error(target, *, timed_out: bool) -> dict:
    result = {'error': '浏览器等待元素超时。' if timed_out else '浏览器无法操作该元素。'}
    with suppress(PlaywrightError, TimeoutError):
        async with asyncio.timeout(0.8):
            count = await target.count()
            if count == 0:
                return {'error': '当前页面找不到目标元素，请用 dom_tree 重新定位。', 'reason': 'not_found'}
            if count > 1:
                return {'error': '有多个元素匹配，请用元素引用或更精确的选择器。', 'reason': 'ambiguous', 'matches': count}
            state = await target.evaluate(TARGET_STATE, timeout=600)
            if not state['shown']:
                return {'error': '目标元素当前不可见。', 'reason': 'hidden'}
            if state['disabled']:
                return {'error': '目标元素当前不可用，请检查前置输入和页面提示。', 'reason': 'disabled'}
            if state['blocker']:
                return {'error': '目标元素被页面上的其他元素遮挡。', 'reason': 'blocked', 'blocked_by': state['blocker']}
    return result


async def evaluate_page(context, page, data: dict) -> dict:
    if urlsplit(page.url).scheme not in ('http', 'https'):
        raise ValueError('请先在当前标签页打开 HTTP 或 HTTPS 网页。')
    if not data['expression'].strip():
        raise ValueError('eval_js 需要 expression。')
    cdp = await context.new_cdp_session(page)
    timeout = data['timeout_ms']
    expression = f'({EVALUATE_SCRIPT})({json.dumps(data["expression"])}, {JS_RESULT_LIMIT})'
    try:
        async with asyncio.timeout(timeout / 1000 + 0.25):
            value = await cdp.send('Runtime.evaluate', {
                'expression': expression, 'returnByValue': True, 'awaitPromise': True, 'timeout': timeout,
            })
        if 'exceptionDetails' in value:
            kind = value['exceptionDetails'].get('exception', {}).get('className', 'Error')
            return {'error': f'页面 JavaScript 执行失败（{kind}）。'}
        return value['result'].get('value', {'content': None})
    except (TimeoutError, asyncio.CancelledError):
        with suppress(TimeoutError, PlaywrightError):
            async with asyncio.timeout(0.5):
                await cdp.send('Runtime.terminateExecution')
        raise
    finally:
        with suppress(TimeoutError, PlaywrightError):
            async with asyncio.timeout(0.5):
                await cdp.detach()


class BrowserRuntime:
    def __init__(self, context):
        self.context = context
        self.pages = {}
        self.active = None
        self.requests = set()
        self.resource_errors = deque(maxlen=6)
        self.sequence = 0
        self.ref_offset = 0
        self.initial_page = context.pages[0] if context.pages else None
        for page in context.pages:
            self.track_page(page)
        context.on('page', self.track_page)
        context.on('request', lambda request: self.requests.add(request))
        context.on('requestfinished', lambda request: self.requests.discard(request))
        context.on('requestfailed', self.request_failed)
        context.on('response', self.response_received)

    def track_page(self, page):
        self.list_tabs()
        if len(self.pages) >= 6:
            asyncio.create_task(page.close())
            return
        self.sequence += 1
        self.active = f'tab-{self.sequence}'
        self.pages[self.active] = page

    def record_resource_error(self, url: str, message: str):
        target = urlsplit(url)
        item = {'resource': ((target.hostname or '') + target.path)[:160], 'message': message}
        if item not in self.resource_errors:
            self.resource_errors.append(item)

    def request_failed(self, request):
        self.requests.discard(request)
        if request.resource_type in PAGE_RESOURCES and request.failure != 'net::ERR_ABORTED':
            self.record_resource_error(request.url, request.failure or '网页资源加载失败。')

    def response_received(self, response):
        if response.status >= 400 and response.request.resource_type in {'document', 'script', 'stylesheet'}:
            self.record_resource_error(response.url, f'HTTP {response.status}。')

    def list_tabs(self) -> dict:
        self.pages = {key: page for key, page in self.pages.items() if not page.is_closed()}
        if self.active not in self.pages:
            self.active = next(reversed(self.pages), None)
        return {'active_tab': self.active, 'tabs': [
            {'tab_id': key, 'url': page.url[:2048]} for key, page in self.pages.items()
        ]}

    async def perform(self, data: dict) -> dict:
        action = data['action']
        self.list_tabs()
        if action in ('list_tabs', 'start'):
            return self.list_tabs()
        if action in ('switch_tab', 'close_tab'):
            tab_id = data['tab_id'] or (self.active if action == 'close_tab' else None)
            if (page := self.pages.get(tab_id)) is None:
                raise ValueError('请先用 list_tabs 获取有效的标签页编号。')
            if action == 'switch_tab':
                self.active = tab_id
                await page.bring_to_front()
            else:
                await page.close()
            return self.list_tabs()
        if action in ('navigate', 'new_tab') and data['url'] and not data['force_new']:
            if tab_id := requested_tab(data['url'], self.pages):
                self.active = tab_id
                page = self.pages[tab_id]
                await page.bring_to_front()
                return {'url': page.url[:2048], 'title': (await page.title())[:200], 'tab_id': tab_id,
                        'reused_existing_tab': True}
        if action == 'new_tab' and len(self.pages) >= 6:
            raise ValueError('当前浏览器最多打开 6 个标签页。')
        if action in NAVIGATION_ACTIONS:
            self.resource_errors.clear()
        page = self.pages.get(self.active)
        if page is None and action not in ('navigate', 'new_tab'):
            raise ValueError('请先用 navigate 打开网页。')
        if page is None or (action == 'new_tab' and (data['force_new'] or page != self.initial_page)):
            page = await self.context.new_page()
        self.initial_page = None
        result = {}
        timeout = data['timeout_ms']
        previous_url = page.url
        previous_tab = self.active
        observe = action in ('click', 'press', 'fill', 'select', 'eval_js')
        if observe:
            with suppress(PlaywrightError):
                await page.evaluate(PAGE_FEEDBACK, timeout + 6000)
        if action in ('navigate', 'new_tab') and data['url']:
            response = await page.goto(data['url'], wait_until='domcontentloaded')
            if response is not None:
                result['http_status'] = response.status
        elif action == 'dom_tree':
            loop = asyncio.get_running_loop()
            deadline = loop.time() + DOM_RENDER_SECONDS
            query = data['label'].strip().lower()
            level = data['level']
            while True:
                tree = await page.evaluate(DOM_TREE, {'query': query, 'offset': self.ref_offset, 'level': level})
                loaded_text = tree['text'] and tree['ready_state'] == 'complete' and not self.requests
                if tree['elements'] or loaded_text or page.url == 'about:blank' or loop.time() >= deadline:
                    self.ref_offset = tree['offset']
                    result.update(dom_result(tree, level))
                    break
                await asyncio.sleep(0.25)
        elif action == 'eval_js':
            result.update(await evaluate_page(self.context, page, data))
        elif action == 'wait':
            await page.wait_for_function(WAIT_CONDITION, arg={
                'url': data['url_contains'], 'text': data['text'], 'selector': data['selector'],
            }, polling=100, timeout=timeout)
            result['content'] = '等待条件已满足。'
        elif action in ('click', 'type', 'fill', 'select', 'hover', 'wait_for'):
            addressed = data['selector'] or data['ref'] or data['element_ref'] or data['label']
            if action == 'click' and not addressed and data['x'] is not None and data['y'] is not None:
                x, y = data['x'], data['y']
                viewport = page.viewport_size or VIEWPORT
                if not (0 <= x < viewport['width'] and 0 <= y < viewport['height']):
                    raise ValueError('点击坐标必须位于当前浏览器视口内。')
                await page.mouse.click(x, y)
                result['clicked'] = True
            elif action == 'type' and not addressed:
                await page.keyboard.insert_text(data['text'])
            else:
                target = page.locator(':focus') if action == 'fill' and not addressed else action_target(page, data)
                try:
                    if action == 'type':
                        await target.click(timeout=timeout)
                        await page.keyboard.insert_text(data['text'])
                    elif action == 'fill':
                        await target.fill(data['text'], timeout=timeout)
                    elif action == 'select':
                        result['selected'] = await target.select_option(value=data['value'], timeout=timeout)
                    elif action == 'hover':
                        await target.hover(timeout=timeout)
                    elif action == 'wait_for' and data['state'] != 'clickable':
                        await target.wait_for(state=data['state'], timeout=timeout)
                    else:
                        await target.click(timeout=timeout, trial=action == 'wait_for')
                except PlaywrightError as exc:
                    result.update(await target_error(target, timed_out=isinstance(exc, PlaywrightTimeout)))
                else:
                    if action == 'click':
                        result['clicked'] = True
                    elif action == 'wait_for':
                        result['state'] = data['state']
        elif action == 'press':
            await page.keyboard.press(data['key'])
        elif action == 'scroll':
            await page.mouse.wheel(0, data['amount'] * (-1 if data['direction'] == 'up' else 1))
        elif action in ('go_back', 'go_forward', 'reload'):
            await getattr(page, action)(wait_until='domcontentloaded')
        elif action == 'screenshot':
            if data['crop']:
                target = action_target(page, data)
                box = await target.bounding_box(timeout=timeout)
                if box is None:
                    raise ValueError('截图目标当前不可见。')
                width, height = box['width'], box['height']
            elif data['full_page']:
                width, height = await page.evaluate('() => [document.body.scrollWidth, document.body.scrollHeight]')
            else:
                width, height = VIEWPORT['width'], VIEWPORT['height']
            if width * height > 8_000_000 or max(width, height) > 8000:
                raise ValueError('截图尺寸过大，请缩小截图范围。')
            if data['crop']:
                image = await target.screenshot(timeout=timeout)
            else:
                image = await page.screenshot(full_page=data['full_page'], timeout=timeout)
            if len(image) > SCREENSHOT_LIMIT:
                raise ValueError('截图超过 3 MiB，请缩小页面范围。')
            result['png'] = image
        if action in ('click', 'press', 'eval_js'):
            self.list_tabs()
            page = self.pages.get(self.active) or page
            result['page_changed'] = page.url != previous_url or self.active != previous_tab
        if observe or action in ('dom_tree', 'wait', 'wait_for'):
            with suppress(PlaywrightError):
                if feedback := await page.evaluate(PAGE_FEEDBACK, 0):
                    result['feedback'] = feedback
        return {**result, 'url': page.url[:2048], 'title': (await page.title())[:200], 'tab_id': self.active}
