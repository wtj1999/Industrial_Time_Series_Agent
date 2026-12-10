"""Authenticated knowledge library, documents and market endpoints."""

import asyncio
from pathlib import PurePosixPath
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request, Response

from ..sandbox_runtime import valid_path
from ..storage import WorkspaceError
from .documents import SUPPORTED_SUFFIXES
from .models import MAX_EXPERT_KNOWLEDGE, MAX_UPLOAD_BYTES, KnowledgeDefinition, KnowledgeId
from .service import KnowledgeService


def knowledge_service(request: Request) -> KnowledgeService:
    return request.app.state.knowledge


Service = Annotated[KnowledgeService, Depends(knowledge_service)]


def knowledge_router(require_owner) -> APIRouter:
    router = APIRouter(prefix='/api/workspace/knowledge', tags=['工作区知识库'])
    Owner = Annotated[str, Depends(require_owner)]

    @router.get('')
    def list_bases(owner: Owner, service: Service, scope: Literal['mine', 'builtin', 'market'] = 'mine',
                   q: Annotated[str, Query(max_length=200)] = '', offset: Annotated[int, Query(ge=0)] = 0):
        return service.store.list_bases(owner, scope, q, offset)

    @router.post('', status_code=201)
    def create_base(body: KnowledgeDefinition, request: Request, owner: Owner, service: Service):
        return service.store.save(owner, request.state.workspace_username or '平台用户', body)

    @router.get('/selection')
    def list_selection(owner: Owner, service: Service,
                       ids: Annotated[list[KnowledgeId], Query(max_length=MAX_EXPERT_KNOWLEDGE)]):
        return service.store.selected(owner, ids)

    @router.get('/market/{publication_id}')
    def market_detail(publication_id: KnowledgeId, owner: Owner, service: Service):
        return service.store.read_publication(owner, publication_id)

    @router.post('/market/{publication_id}/install', status_code=201)
    def install(publication_id: KnowledgeId, owner: Owner, service: Service):
        return service.store.install(owner, publication_id)

    @router.get('/{base_id}')
    def read_base(base_id: KnowledgeId, owner: Owner, service: Service):
        return service.store.read(owner, base_id)

    @router.put('/{base_id}')
    def update_base(base_id: KnowledgeId, body: KnowledgeDefinition, owner: Owner, service: Service):
        return service.store.save(owner, '', body, base_id)

    @router.delete('/{base_id}', status_code=204)
    def delete_base(base_id: KnowledgeId, owner: Owner, service: Service):
        service.store.delete(owner, base_id)
        return Response(status_code=204)

    @router.post('/{base_id}/documents', status_code=202)
    async def upload(base_id: KnowledgeId, filename: Annotated[str, Query(min_length=1, max_length=255)],
                     request: Request, owner: Owner, service: Service):
        try:
            if '/' in filename or ':' in filename:
                raise ValueError
            valid_path(filename)
        except ValueError as exc:
            raise WorkspaceError(422, '知识文件名无效') from exc
        if PurePosixPath(filename).suffix.lower() not in SUPPORTED_SUFFIXES:
            raise WorkspaceError(422, '暂不支持此文件格式，请选择文本、PDF 或 Office 文件')
        if not service.vectors.configured:
            raise WorkspaceError(503, '工作空间尚未配置 Milvus 和 embedding 服务')
        await asyncio.to_thread(service.store.require_editable, owner, base_id)
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_UPLOAD_BYTES:
                raise WorkspaceError(413, '单个知识文件大小不能超过 20 MiB')
            data.extend(chunk)
        if not data:
            raise WorkspaceError(422, '请选择非空文件')
        return await asyncio.to_thread(service.store.upload, owner, base_id, filename, bytes(data))

    @router.get('/{base_id}/documents/{doc_id}/download')
    def download(base_id: KnowledgeId, doc_id: KnowledgeId, owner: Owner, service: Service):
        filename, data = service.store.download(owner, base_id, doc_id)
        return Response(data, media_type='application/octet-stream', headers={
            'Content-Disposition': f"attachment; filename*=UTF-8''{quote(filename, safe='')}",
            'X-Content-Type-Options': 'nosniff',
            'Cache-Control': 'no-store',
        })

    @router.delete('/{base_id}/documents/{doc_id}', status_code=204)
    def delete_document(base_id: KnowledgeId, doc_id: KnowledgeId, owner: Owner, service: Service):
        service.store.remove_document(owner, base_id, doc_id)
        return Response(status_code=204)

    @router.post('/{base_id}/documents/{doc_id}/retry', status_code=202)
    def retry(base_id: KnowledgeId, doc_id: KnowledgeId, owner: Owner, service: Service):
        if not service.vectors.configured:
            raise WorkspaceError(503, '工作空间尚未配置 Milvus 和 embedding 服务')
        return service.store.retry(owner, base_id, doc_id)

    @router.put('/{base_id}/publication')
    def publish(base_id: KnowledgeId, owner: Owner, service: Service):
        return service.store.publish(owner, base_id)

    @router.delete('/{base_id}/publication')
    def unpublish(base_id: KnowledgeId, owner: Owner, service: Service):
        return service.store.unpublish(owner, base_id)

    return router
