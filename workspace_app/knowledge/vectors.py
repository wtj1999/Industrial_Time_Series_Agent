"""OpenAI-compatible embeddings and Milvus REST storage for knowledge passages."""

import asyncio
import json
import logging
import math
import os

import httpx

from .models import DEFAULT_MILVUS_COLLECTION, DEFAULT_MILVUS_DB

logger = logging.getLogger(__name__)
EMBEDDING_DIM = 1024
BATCH_SIZE = 24
QUERY_INSTRUCTION = '为这个句子生成表示以用于检索相关文章：'


class VectorServiceError(RuntimeError):
    pass


def document_filter(ids: list[str]) -> str:
    return 'document_id in ' + json.dumps(ids)


class KnowledgeVectors:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.milvus_url = os.getenv('WORKSPACE_MILVUS_URL', '').rstrip('/')
        self.milvus_db = os.getenv('WORKSPACE_MILVUS_DB', DEFAULT_MILVUS_DB)
        self.collection = os.getenv('WORKSPACE_MILVUS_COLLECTION', DEFAULT_MILVUS_COLLECTION)
        self.token = os.getenv('WORKSPACE_MILVUS_TOKEN', '')
        self.embedding_url = os.getenv('WORKSPACE_EMBEDDING_URL', '').rstrip('/')
        self.embedding_model = os.getenv('WORKSPACE_EMBEDDING_MODEL', 'bge-large-zh-v1.5')
        self.embedding_key = os.getenv('WORKSPACE_EMBEDDING_API_KEY', '')
        self._loaded: set[str] = set()
        self._load_lock = asyncio.Lock()

    @property
    def configured(self) -> bool:
        return bool(self.milvus_url and self.embedding_url)

    async def _milvus(self, route: str, *, collection: str | None = None, **data):
        if not self.milvus_url:
            raise VectorServiceError('工作空间尚未配置 Milvus 连接')
        headers = {'Request-Timeout': '25'}
        if self.token:
            headers['Authorization'] = f'Bearer {self.token}'
        try:
            response = await self.client.post(
                f'{self.milvus_url}/v2/vectordb/{route}', headers=headers,
                json={'dbName': self.milvus_db, 'collectionName': collection or self.collection, **data},
            )
            response.raise_for_status()
            payload = response.json()
            if isinstance(payload, dict) and payload.get('code') == 0:
                return payload.get('data')
            logger.warning('Milvus %s rejected the request (code=%s)', route,
                           payload.get('code') if isinstance(payload, dict) else None)
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning('Milvus %s request failed (%s)', route, type(exc).__name__)
        raise VectorServiceError('Milvus 暂时无法读写知识库，请检查工作空间的向量数据库连接')

    async def _embed(self, texts: list[str]) -> list[list[float]]:
        if not self.embedding_url:
            raise VectorServiceError('工作空间尚未配置 embedding 服务')
        headers = {'Authorization': f'Bearer {self.embedding_key}'} if self.embedding_key else {}
        try:
            response = await self.client.post(
                f'{self.embedding_url}/embeddings', headers=headers,
                json={'model': self.embedding_model, 'input': texts},
            )
            response.raise_for_status()
            entries = sorted(response.json()['data'], key=lambda entry: entry['index'])
            vectors = [entry['embedding'] for entry in entries]
            if [entry['index'] for entry in entries] == list(range(len(texts))) and all(
                len(vector) == EMBEDDING_DIM and all(math.isfinite(value) for value in vector)
                for vector in vectors
            ):
                return vectors
        except (httpx.HTTPError, ValueError, TypeError, KeyError, OverflowError) as exc:
            logger.warning('Knowledge embedding request failed (%s)', type(exc).__name__)
        raise VectorServiceError('embedding 服务暂不可用或返回的向量格式有误')

    async def _exists(self, collection: str) -> bool:
        data = await self._milvus('collections/has', collection=collection)
        if isinstance(data, dict) and isinstance(data.get('has'), bool):
            return data['has']
        raise VectorServiceError('Milvus 返回的集合状态无效')

    async def _ensure_loaded(self, collection: str, *, create: bool = False):
        async with self._load_lock:
            if collection in self._loaded:
                return
            if not await self._exists(collection):
                if not create:
                    raise VectorServiceError('Milvus 知识库集合不存在，请检查部署配置')
                await self._milvus('collections/create', collection=collection, schema={
                    'autoID': False,
                    'enableDynamicField': False,
                    'fields': [
                        {'fieldName': 'id', 'dataType': 'VarChar', 'isPrimary': True,
                         'elementTypeParams': {'max_length': '48'}},
                        {'fieldName': 'document_id', 'dataType': 'VarChar', 'elementTypeParams': {'max_length': '32'}},
                        {'fieldName': 'chunk_index', 'dataType': 'Int64'},
                        {'fieldName': 'text', 'dataType': 'VarChar', 'elementTypeParams': {'max_length': '2048'}},
                        {'fieldName': 'embedding', 'dataType': 'FloatVector',
                         'elementTypeParams': {'dim': str(EMBEDDING_DIM)}},
                    ],
                }, indexParams=[{
                    'fieldName': 'embedding', 'indexName': 'embedding_index', 'metricType': 'COSINE',
                    'indexType': 'AUTOINDEX', 'params': {'index_type': 'AUTOINDEX'},
                }])
            state = await self._milvus('collections/get_load_state', collection=collection)
            if (state or {}).get('loadState') == 'LoadStateNotLoad':
                await self._milvus('collections/load', collection=collection)
            for _ in range(15):
                if (state or {}).get('loadState') == 'LoadStateLoaded':
                    self._loaded.add(collection)
                    return
                await asyncio.sleep(1)
                state = await self._milvus('collections/get_load_state', collection=collection)
            raise VectorServiceError('Milvus 知识库集合仍在加载，请稍后重试')

    async def index(self, doc_id: str, chunks: list[str]):
        await self._ensure_loaded(self.collection, create=True)
        try:
            # A previous process may have written only part of this document.
            await self._milvus('entities/delete', filter=document_filter([doc_id]))
            for offset in range(0, len(chunks), BATCH_SIZE):
                batch = chunks[offset:offset + BATCH_SIZE]
                embeddings = await self._embed(batch)
                rows = [
                    {'id': f'{doc_id}-{index}', 'document_id': doc_id, 'chunk_index': index,
                     'text': text, 'embedding': vector}
                    for index, (text, vector) in enumerate(zip(batch, embeddings, strict=True), start=offset)
                ]
                await self._milvus('entities/upsert', data=rows)
        except VectorServiceError:
            self._loaded.discard(self.collection)
            raise

    async def delete(self, ids: list[str]):
        if await self._exists(self.collection):
            await self._milvus('entities/delete', filter=document_filter(ids))
        else:
            self._loaded.discard(self.collection)

    async def _search_collection(self, collection: str, vector: list[float], limit: int,
                                 ids: list[str] | None) -> list[dict]:
        await self._ensure_loaded(collection)
        fields = ['document_id', 'text', 'chunk_index'] if ids else ['text']
        filters = {'filter': document_filter(ids)} if ids else {}
        try:
            data = await self._milvus(
                'entities/search', collection=collection, data=[vector], annsField='embedding',
                limit=limit, outputFields=fields, consistencyLevel='Strong', **filters,
            )
        except VectorServiceError:
            self._loaded.discard(collection)
            raise
        if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
            raise VectorServiceError('Milvus 返回的检索结果格式无效')
        return data

    async def search(self, query: str, ids: list[str], limit: int, *,
                     builtin_collections: tuple[str, ...] = ()) -> list[tuple[str | None, dict]]:
        if {self.collection, DEFAULT_MILVUS_COLLECTION}.intersection(builtin_collections):
            raise VectorServiceError('个人知识库集合不能用作内置知识')
        sources = ([None] if ids else []) + list(builtin_collections)
        if not sources:
            return []
        vector, = await self._embed([QUERY_INSTRUCTION + query])
        batches = await asyncio.gather(*(
            self._search_collection(source or self.collection, vector, limit, ids if source is None else None)
            for source in sources
        ))
        matches = [(source, row) for source, batch in zip(sources, batches, strict=True) for row in batch]
        return sorted(matches, key=lambda hit: hit[1].get('distance', 0), reverse=True)[:limit]
