"""Structured LLM responses and result cache shared by production BI, Control Plan and QMS."""

import asyncio
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Literal

import httpx
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, ConfigDict, Field

from .ng.config import get_ng_settings


class Finding(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    detail: str = Field(min_length=1, max_length=700)


class Recommendation(BaseModel):
    priority: Literal["高", "中", "低"]
    action: str = Field(min_length=1, max_length=700)
    verification: str = Field(min_length=1, max_length=500)


class Content(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(min_length=1, max_length=1000)
    findings: list[Finding] = Field(min_length=1, max_length=5)
    recommendations: list[Recommendation] = Field(min_length=1, max_length=5)


SECRET_FIELD = re.compile(
    r"password|secret|token|api_key|connection_string|密码|密钥", re.I
)


def cache_path():
    return Path(
        os.getenv(
            "BI_ANALYSIS_CACHE_PATH",
            str(Path(__file__).parent / ".state" / "bi_analysis.sqlite3"),
        )
    )


def cache(key, value=None):
    path = cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS analysis_cache (key TEXT PRIMARY KEY, value TEXT NOT NULL, expires REAL NOT NULL)"
        )
        db.execute("DELETE FROM analysis_cache WHERE expires < ?", (time.time(),))
        if value is not None:
            db.execute(
                "INSERT OR REPLACE INTO analysis_cache VALUES (?,?,?)",
                (key, json.dumps(value, ensure_ascii=False), time.time() + 86400),
            )
            db.execute(
                "DELETE FROM analysis_cache WHERE key NOT IN (SELECT key FROM analysis_cache ORDER BY expires DESC LIMIT 512)"
            )
        row = db.execute(
            "SELECT value FROM analysis_cache WHERE key=?", (key,)
        ).fetchone()
        return json.loads(row[0]) if row else None


class ResultAnalyzer:
    def __init__(self):
        settings = get_ng_settings()
        self.client = httpx.AsyncClient(trust_env=settings.llm_trust_env)
        self.timeout = min(settings.llm_timeout, 45)
        self.model = ChatOpenAI(
            model=settings.llm_model,
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key.get_secret_value(),
            temperature=0,
            timeout=self.timeout,
            max_retries=0,
            http_async_client=self.client,
        ).with_structured_output(Content, method="function_calling")

    async def close(self):
        await self.client.aclose()

    async def generate(self, prompt, context):
        """Use the shared model, timeout and structured response for grounded analyses."""
        content = await asyncio.wait_for(
            self.model.ainvoke(
                [
                    ("system", prompt),
                    (
                        "human",
                        json.dumps(
                            context,
                            ensure_ascii=False,
                            allow_nan=False,
                        ),
                    ),
                ]
            ),
            timeout=self.timeout,
        )
        if not isinstance(content, Content):
            raise ValueError("Invalid BI analysis response")
        return {
            "status": "success",
            **content.model_dump(mode="json"),
            "limitations": [],
        }


_analyzer = None
_init_lock = asyncio.Lock()


async def get_analyzer():
    global _analyzer
    async with _init_lock:
        if _analyzer is None:
            _analyzer = ResultAnalyzer()
    return _analyzer


async def close_analyzer():
    global _analyzer
    if _analyzer is not None:
        await _analyzer.close()
        _analyzer = None
