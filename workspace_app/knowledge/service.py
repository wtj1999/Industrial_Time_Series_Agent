"""Process queued documents and bind knowledge search to an expert's allowed bases."""

import asyncio
import logging
import sqlite3
from typing import Annotated

from langchain_core.tools import BaseTool, tool
from pydantic import Field, StringConstraints

from ..tool_settings import SEARCH_KNOWLEDGE_TOOL
from .documents import DocumentError, document_chunks
from .store import KnowledgeStore
from .vectors import KnowledgeVectors, VectorServiceError

logger = logging.getLogger(__name__)


class KnowledgeService:
    def __init__(self, store: KnowledgeStore, vectors: KnowledgeVectors):
        self.store = store
        self.vectors = vectors

    async def _index(self, document: sqlite3.Row):
        doc_id = document['id']
        try:
            chunks = await asyncio.to_thread(document_chunks, document['filename'], document['original'])
            await self.vectors.index(doc_id, chunks)
        except (DocumentError, VectorServiceError) as exc:
            await asyncio.to_thread(self.store.finish_document, doc_id, error=str(exc))
        else:
            await asyncio.to_thread(self.store.finish_document, doc_id, chunks=len(chunks))

    async def serve(self):
        document = None
        while True:
            delay = 2
            try:
                if document is None:
                    document = await asyncio.to_thread(self.store.claim_document)
                if document is not None:
                    await self._index(document)
                    document = None
                    continue
                if ids := await asyncio.to_thread(self.store.orphaned):
                    await self.vectors.delete(ids)
                    await asyncio.to_thread(self.store.clear_orphans, ids)
                    continue
            except (sqlite3.Error, VectorServiceError) as exc:
                logger.warning('Knowledge maintenance will retry (%s)', type(exc).__name__)
                delay = 15
            await asyncio.sleep(delay)

    async def search(self, owner: str, selected: list[str], query: str, limit: int) -> str:
        builtin_collections = tuple(self.store.selected_builtin(selected).values())
        try:
            available = await asyncio.to_thread(self.store.searchable_documents, owner, selected)
            if not available and not builtin_collections:
                return '本专家选用的知识库暂无已索引且可访问的资料。'
            matches = await self.vectors.search(query, list(available), limit, builtin_collections=builtin_collections)
            # Documents and installations can be removed while the vector request is in flight.
            if available:
                available = await asyncio.to_thread(self.store.searchable_documents, owner, selected)
        except VectorServiceError as exc:
            return str(exc)

        excerpts = []
        for collection, match in matches:
            text = match.get('text')
            if not isinstance(text, str):
                continue
            if collection is not None:
                if collection in builtin_collections:
                    excerpts.append(f'来源《{collection}》 · 内置知识\n{text}')
                continue
            doc_id = match.get('document_id')
            if isinstance(doc_id, str) and doc_id in available:
                title, filename = available[doc_id]
                try:
                    number = int(match['chunk_index']) + 1
                except (ValueError, TypeError, KeyError):
                    continue
                excerpts.append(f'来源《{title}》 · {filename} · 片段 {number}\n{text}')
        return '\n\n'.join(excerpts) or '未检索到可访问的知识片段。'

    def search_tool(self, owner: str, selected: list[str]) -> BaseTool:
        @tool(SEARCH_KNOWLEDGE_TOOL)
        async def search_knowledge(
            query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)],
            limit: Annotated[int, Field(ge=1, le=12)] = 6,
        ) -> str:
            """在本专家已配置的知识库中检索资料。用当前问题的关键术语作为 query，回答时注明检索结果中的来源。"""
            return await self.search(owner, selected, query, limit)

        return search_knowledge
