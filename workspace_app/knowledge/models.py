import logging
import os
import re
from typing import Annotated
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, StringConstraints

MAX_EXPERT_KNOWLEDGE = 20
MAX_DOCUMENTS = 100
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
DEFAULT_MILVUS_DB = 'time_series_agent'
DEFAULT_MILVUS_COLLECTION = 'workspace_knowledge_chunks_v1'
KnowledgeId = Annotated[str, StringConstraints(pattern=r'^[0-9a-f]{32}$')]
logger = logging.getLogger(__name__)


class KnowledgeDefinition(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=512)] = ''


def load_builtin_knowledge() -> dict[str, str]:
    database = os.getenv('WORKSPACE_MILVUS_DB', DEFAULT_MILVUS_DB)
    private_collection = os.getenv('WORKSPACE_MILVUS_COLLECTION', DEFAULT_MILVUS_COLLECTION)
    configured = os.getenv('WORKSPACE_BUILTIN_KNOWLEDGE_COLLECTIONS', '')
    collections = {}
    for item in configured.split(','):
        collection = item.strip()
        if not collection:
            continue
        if collection in {DEFAULT_MILVUS_COLLECTION, private_collection} or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,254}', collection):
            logger.warning('Ignoring an invalid or reserved name in WORKSPACE_BUILTIN_KNOWLEDGE_COLLECTIONS')
            continue
        base_id = uuid5(NAMESPACE_URL, f'workspace-knowledge:{database}/{collection}').hex
        collections[base_id] = collection
    return collections
