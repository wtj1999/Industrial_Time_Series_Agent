"""Authenticated proxy for the QMS query and confirmation API."""

import os

import httpx
from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import ValidationError

from ..config import get_settings
from ..session_store import get_bi_sessions, scope
from ..sessions import failed_operation
from .analysis import attach_qms_analysis
from .schemas import QmsRequest, qms_response

router = APIRouter(prefix="/api/bi/qms", tags=["QMS"])
DEFAULT_QMS_QUERY_URL = "http://10.2.96.249:8768/api/query"
_active_sessions: set[tuple[str, str]] = set()


async def query_remote(payload: dict) -> object:
    settings = get_settings()
    url = os.getenv("QMS_QUERY_URL", "").strip() or DEFAULT_QMS_QUERY_URL
    timeout = httpx.Timeout(settings.request_timeout_seconds, connect=settings.connect_timeout_seconds)
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()
    except (httpx.InvalidURL, httpx.UnsupportedProtocol) as exc:
        raise HTTPException(503, "QMS 服务地址配置有误，请检查 QMS_QUERY_URL") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "QMS 服务响应超时，请稍后重试") from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"QMS 服务返回异常状态（{exc.response.status_code}）") from exc
    except httpx.RequestError as exc:
        raise HTTPException(502, "暂时无法连接 QMS 服务") from exc
    try:
        return response.json()
    except ValueError as exc:
        raise HTTPException(502, "QMS 服务响应格式不正确") from exc


@router.post("/query")
async def query_qms(
    request: QmsRequest,
    response: Response,
    x_user_id: str = Header(alias="X-User-Id"),
) -> dict:
    # Keep each conversation serial even when the browser aborts or submits from two tabs.
    key = (x_user_id, request.session_id)
    if key in _active_sessions:
        raise HTTPException(409, "当前 QMS 会话有请求正在处理，请稍后继续")
    _active_sessions.add(key)
    try:
        history = get_bi_sessions()
        operation = history.begin(
            x_user_id,
            request.session_id,
            scope("qms-analysis"),
            query=request.query or "",
            selection=request.confirm.model_dump() if request.confirm is not None else None,
        )
        response.headers["X-BI-Session-ID"] = operation["session_id"]
        payload = request.model_dump(exclude_none=True)
        # The persisted, owner-scoped UUID is stable across confirmation rounds.
        payload["session_id"] = operation["session_id"]
        try:
            raw = await query_remote(payload)
            try:
                result = qms_response.validate_python(raw).model_dump(exclude_none=True)
            except ValidationError as exc:
                raise HTTPException(502, "QMS 服务响应缺少必要字段或格式不正确") from exc
            result["session_id"] = result["thread_id"] = request.session_id
            if result["status"] == "error":
                history.fail(operation, f"查询未完成：{result['message'] or 'QMS 查询失败'}")
            else:
                if result["status"] == "success":
                    result = await attach_qms_analysis(result, x_user_id, operation["analysis_query"])
                history.finish(operation, result, option_query=True)
            return result
        except Exception as exc:
            failed_operation(history, operation, exc)
            raise
    finally:
        _active_sessions.remove(key)
