"""Ownership, original files and published snapshots in workspace storage."""

import json
import sqlite3
from uuid import uuid4

from ..storage import MARKET_PAGE_SIZE, WorkspaceError, WorkspaceStore, timestamp
from .models import MAX_DOCUMENTS, KnowledgeDefinition

MAX_BASES = 64
BASES = '''SELECT b.id, b.author, b.title, b.description, b.installed_from, b.updated_at, p.id AS publication_id,
           (SELECT count(*) FROM knowledge_base_documents r WHERE r.base_id=b.id) AS document_count,
           (SELECT count(*) FROM knowledge_base_documents r JOIN knowledge_documents d ON d.id=r.document_id
            WHERE r.base_id=b.id AND d.status='ready') AS ready_count
           FROM knowledge_bases b LEFT JOIN knowledge_publications p ON p.base_id=b.id'''
MARKET = '''SELECT p.id, p.title, p.description, p.author, p.updated_at,
            (SELECT count(*) FROM knowledge_publication_documents r WHERE r.publication_id=p.id) AS document_count,
            (SELECT id FROM knowledge_bases b WHERE b.owner=? AND (b.id=p.base_id OR b.installed_from=p.id)) AS installed_id
            FROM knowledge_publications p'''
DOCUMENT_FIELDS = 'd.id, d.filename, length(d.original) AS size, d.status, d.chunk_count, d.error, d.created_at'
BASE_DOCUMENTS = ''' FROM knowledge_base_documents r JOIN knowledge_documents d ON d.id=r.document_id
                    WHERE r.base_id=?'''
UNREFERENCED = '''NOT EXISTS (SELECT 1 FROM knowledge_base_documents r WHERE r.document_id=d.id)
                  AND NOT EXISTS (SELECT 1 FROM knowledge_publication_documents p WHERE p.document_id=d.id)'''


class KnowledgeStore:
    def __init__(self, workspace: WorkspaceStore):
        self.workspace = workspace

    @staticmethod
    def _builtin_data(base_id: str, collection: str) -> dict:
        return {'id': base_id, 'title': collection, 'description': '', 'collection': collection}

    @staticmethod
    def _owned_base(db: sqlite3.Connection, owner: str, base_id: str, *, editable: bool = False) -> sqlite3.Row:
        row = db.execute(BASES + ' WHERE b.id=? AND b.owner=?', (base_id, owner)).fetchone()
        if row is None:
            raise WorkspaceError(404, '知识库不存在或当前账号没有访问权限')
        if editable and row['installed_from']:
            raise WorkspaceError(403, '市场安装的知识库内容为只读')
        return row

    @staticmethod
    def _publication(db: sqlite3.Connection, owner: str, publication_id: str) -> sqlite3.Row:
        row = db.execute(MARKET + ' WHERE p.id=?', (owner, publication_id)).fetchone()
        if row is None:
            raise WorkspaceError(404, '该知识库已从市场下架或不存在')
        return row

    def list_bases(self, owner: str, scope: str, query: str, offset: int) -> dict:
        needle = query.strip().lower()
        if scope == 'builtin':
            matches = [(base_id, collection) for base_id, collection in self.workspace.builtin_knowledge.items()
                       if needle in collection.lower()]
            page = matches[offset:offset + MARKET_PAGE_SIZE]
            return {'items': [self._builtin_data(base_id, collection) for base_id, collection in page],
                    'has_more': offset + MARKET_PAGE_SIZE < len(matches)}
        with self.workspace.connect() as db:
            if scope == 'market':
                rows = db.execute(f'''{MARKET} WHERE instr(lower(p.title || ' ' || p.description || ' ' || p.author), ?) > 0
                                     ORDER BY p.updated_at DESC, p.id LIMIT ? OFFSET ?''',
                                  (owner, needle, MARKET_PAGE_SIZE + 1, offset)).fetchall()
                return {'items': [dict(row) for row in rows[:MARKET_PAGE_SIZE]], 'has_more': len(rows) > MARKET_PAGE_SIZE}
            rows = db.execute(f'''{BASES} WHERE b.owner=?
                                  AND instr(lower(b.title || ' ' || b.description || ' ' || b.author), ?) > 0
                                  ORDER BY b.updated_at DESC, b.id LIMIT ? OFFSET ?''',
                              (owner, needle, MARKET_PAGE_SIZE + 1, offset)).fetchall()
            return {'items': [dict(row) for row in rows[:MARKET_PAGE_SIZE]], 'has_more': len(rows) > MARKET_PAGE_SIZE}

    def selected_builtin(self, ids: list[str]) -> dict[str, str]:
        catalog = self.workspace.builtin_knowledge
        return {base_id: catalog[base_id] for base_id in ids if base_id in catalog}

    def selected(self, owner: str, ids: list[str]) -> list[dict]:
        with self.workspace.connect() as db:
            rows = db.execute(f'{BASES} JOIN json_each(?) j ON j.value=b.id WHERE b.owner=?',
                              (json.dumps(ids), owner))
            items = {row['id']: dict(row) for row in rows}
        items.update({base_id: self._builtin_data(base_id, collection)
                      for base_id, collection in self.selected_builtin(ids).items()})
        return [items[base_id] for base_id in ids if base_id in items]

    def read(self, owner: str, base_id: str) -> dict:
        if collection := self.workspace.builtin_knowledge.get(base_id):
            return {**self._builtin_data(base_id, collection), 'documents': []}
        with self.workspace.connect() as db:
            base = dict(self._owned_base(db, owner, base_id))
            docs = db.execute('SELECT ' + DOCUMENT_FIELDS + BASE_DOCUMENTS + ' ORDER BY d.created_at, d.id', (base_id,))
            return {**base, 'documents': [dict(doc) for doc in docs]}

    def read_publication(self, owner: str, publication_id: str) -> dict:
        with self.workspace.connect() as db:
            publication = dict(self._publication(db, owner, publication_id))
            docs = db.execute(f'''SELECT {DOCUMENT_FIELDS} FROM knowledge_publication_documents r
                                  JOIN knowledge_documents d ON d.id=r.document_id
                                  WHERE r.publication_id=? ORDER BY d.created_at, d.id''', (publication_id,))
            return {**publication, 'documents': [dict(doc) for doc in docs]}

    @staticmethod
    def _check_base_limit(db: sqlite3.Connection, owner: str):
        count = db.execute('SELECT count(*) FROM knowledge_bases WHERE owner=?', (owner,)).fetchone()[0]
        if count >= MAX_BASES:
            raise WorkspaceError(409, f'每个账号最多保留 {MAX_BASES} 个知识库')

    def save(self, owner: str, author: str, values: KnowledgeDefinition, base_id: str | None = None) -> dict:
        with self.workspace.connect(write=True) as db:
            now = timestamp()
            if base_id is None:
                self._check_base_limit(db, owner)
                base_id = uuid4().hex
                db.execute('''INSERT INTO knowledge_bases(id,owner,author,title,description,updated_at)
                              VALUES (?,?,?,?,?,?)''',
                           (base_id, owner, author, values.title, values.description, now))
            else:
                self._owned_base(db, owner, base_id, editable=True)
                db.execute('UPDATE knowledge_bases SET title=?,description=?,updated_at=? WHERE id=?',
                           (values.title, values.description, now, base_id))
            return dict(self._owned_base(db, owner, base_id))

    def delete(self, owner: str, base_id: str):
        with self.workspace.connect(write=True) as db:
            self._owned_base(db, owner, base_id)
            db.execute('DELETE FROM knowledge_bases WHERE id=?', (base_id,))

    def require_editable(self, owner: str, base_id: str):
        with self.workspace.connect() as db:
            self._owned_base(db, owner, base_id, editable=True)

    def upload(self, owner: str, base_id: str, filename: str, original: bytes) -> dict:
        with self.workspace.connect(write=True) as db:
            row = self._owned_base(db, owner, base_id, editable=True)
            if row['document_count'] >= MAX_DOCUMENTS:
                raise WorkspaceError(409, f'每个知识库最多添加 {MAX_DOCUMENTS} 个文件')
            if db.execute('SELECT 1' + BASE_DOCUMENTS + ' AND d.filename=? COLLATE NOCASE', (base_id, filename)).fetchone():
                raise WorkspaceError(409, '已有同名文件，请先移除原文件或重新命名')
            doc_id, now = uuid4().hex, timestamp()
            db.execute('''INSERT INTO knowledge_documents(id,filename,original,status,created_at) VALUES (?,?,?,'queued',?)''',
                       (doc_id, filename, original, now))
            db.execute('INSERT INTO knowledge_base_documents(base_id,document_id) VALUES (?,?)', (base_id, doc_id))
            db.execute('UPDATE knowledge_bases SET updated_at=? WHERE id=?', (now, base_id))
            return dict(self._document(db, base_id, doc_id))

    @staticmethod
    def _document(db: sqlite3.Connection, base_id: str, doc_id: str, *, original: bool = False) -> sqlite3.Row:
        fields = 'd.filename, d.original' if original else DOCUMENT_FIELDS
        row = db.execute('SELECT ' + fields + BASE_DOCUMENTS + ' AND d.id=?', (base_id, doc_id)).fetchone()
        if row is None:
            raise WorkspaceError(404, '知识文件不存在')
        return row

    def download(self, owner: str, base_id: str, doc_id: str) -> tuple[str, bytes]:
        with self.workspace.connect() as db:
            self._owned_base(db, owner, base_id)
            doc = self._document(db, base_id, doc_id, original=True)
            return doc['filename'], doc['original']

    def remove_document(self, owner: str, base_id: str, doc_id: str):
        with self.workspace.connect(write=True) as db:
            self._owned_base(db, owner, base_id, editable=True)
            self._document(db, base_id, doc_id)
            db.execute('DELETE FROM knowledge_base_documents WHERE base_id=? AND document_id=?', (base_id, doc_id))
            db.execute('UPDATE knowledge_bases SET updated_at=? WHERE id=?', (timestamp(), base_id))

    def retry(self, owner: str, base_id: str, doc_id: str) -> dict:
        with self.workspace.connect(write=True) as db:
            self._owned_base(db, owner, base_id, editable=True)
            doc = self._document(db, base_id, doc_id)
            if doc['status'] == 'failed':
                db.execute("UPDATE knowledge_documents SET status='queued',error=NULL WHERE id=?", (doc_id,))
                doc = self._document(db, base_id, doc_id)
            return dict(doc)

    def publish(self, owner: str, base_id: str) -> dict:
        with self.workspace.connect(write=True) as db:
            base = self._owned_base(db, owner, base_id, editable=True)
            if not base['document_count'] or base['ready_count'] != base['document_count']:
                raise WorkspaceError(409, '请添加文件并等待全部文件完成索引后再发布')
            publication_id = base['publication_id'] or uuid4().hex
            db.execute('''INSERT INTO knowledge_publications(id,base_id,title,description,author,updated_at)
                          VALUES (?,?,?,?,?,?) ON CONFLICT(base_id) DO UPDATE SET title=excluded.title,
                          description=excluded.description, author=excluded.author, updated_at=excluded.updated_at''',
                       (publication_id, base_id, base['title'], base['description'], base['author'], timestamp()))
            db.execute('DELETE FROM knowledge_publication_documents WHERE publication_id=?', (publication_id,))
            db.execute('''INSERT INTO knowledge_publication_documents(publication_id,document_id)
                          SELECT ?,document_id FROM knowledge_base_documents WHERE base_id=?''', (publication_id, base_id))
            return dict(self._owned_base(db, owner, base_id))

    def unpublish(self, owner: str, base_id: str) -> dict:
        with self.workspace.connect(write=True) as db:
            self._owned_base(db, owner, base_id, editable=True)
            db.execute('DELETE FROM knowledge_publications WHERE base_id=?', (base_id,))
            return dict(self._owned_base(db, owner, base_id))

    def install(self, owner: str, publication_id: str) -> dict:
        with self.workspace.connect(write=True) as db:
            market = self._publication(db, owner, publication_id)
            if market['installed_id']:
                return dict(self._owned_base(db, owner, market['installed_id']))
            self._check_base_limit(db, owner)
            base_id = uuid4().hex
            db.execute('''INSERT INTO knowledge_bases(id,owner,author,title,description,installed_from,updated_at)
                          VALUES (?,?,?,?,?,?,?)''',
                       (base_id, owner, market['author'], market['title'], market['description'], publication_id, timestamp()))
            db.execute('''INSERT INTO knowledge_base_documents(base_id,document_id)
                          SELECT ?,document_id FROM knowledge_publication_documents WHERE publication_id=?''',
                       (base_id, publication_id))
            return dict(self._owned_base(db, owner, base_id))

    def claim_document(self) -> sqlite3.Row | None:
        with self.workspace.connect(write=True) as db:
            document = db.execute('''SELECT d.id,d.filename,d.original FROM knowledge_documents d WHERE d.status='queued'
                                     AND EXISTS (SELECT 1 FROM knowledge_base_documents r WHERE r.document_id=d.id)
                                     ORDER BY d.created_at,d.id LIMIT 1''').fetchone()
            if document:
                db.execute("UPDATE knowledge_documents SET status='indexing' WHERE id=?", (document['id'],))
            return document

    def finish_document(self, doc_id: str, *, chunks: int = 0, error: str | None = None):
        with self.workspace.connect(write=True) as db:
            db.execute("UPDATE knowledge_documents SET status=?,chunk_count=?,error=? WHERE id=? AND status='indexing'",
                       ('failed' if error else 'ready', chunks, error, doc_id))

    def orphaned(self) -> list[str]:
        with self.workspace.connect() as db:
            rows = db.execute(f"SELECT id FROM knowledge_documents d WHERE {UNREFERENCED} AND d.status<>'indexing' LIMIT 100")
            return [row['id'] for row in rows]

    def clear_orphans(self, ids: list[str]):
        with self.workspace.connect(write=True) as db:
            db.execute(f'''DELETE FROM knowledge_documents AS d WHERE {UNREFERENCED}
                           AND d.id IN (SELECT value FROM json_each(?))''', (json.dumps(ids),))

    def searchable_documents(self, owner: str, base_ids: list[str]) -> dict[str, tuple[str, str]]:
        with self.workspace.connect() as db:
            rows = db.execute('''SELECT d.id,b.title,d.filename FROM json_each(?) selection
                                  JOIN knowledge_bases b ON b.id=selection.value
                                  JOIN knowledge_base_documents r ON r.base_id=b.id
                                  JOIN knowledge_documents d ON d.id=r.document_id
                                  WHERE b.owner=? AND d.status='ready' ORDER BY selection.key''',
                              (json.dumps(base_ids), owner))
            documents = {}
            for row in rows:
                documents.setdefault(row['id'], (row['title'], row['filename']))
            return documents
