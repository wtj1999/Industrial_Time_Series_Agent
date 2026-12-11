"""Expert, skill and subagent manifests for a workspace."""

import json
from base64 import b64decode, b64encode
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from functools import cached_property
from io import BytesIO
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from zipfile import ZIP_DEFLATED, ZipFile

import yaml
from pydantic import BaseModel, Discriminator, Field, PrivateAttr, StringConstraints, Tag, TypeAdapter, ValidationError, computed_field, model_validator

from .knowledge.models import MAX_EXPERT_KNOWLEDGE, KnowledgeId
from .skill_packages import HTTP_OPERATIONS_FILE, SkillAssets, validate_skill_assets
from .tool_settings import DisabledTools

LIBRARY = Path(__file__).resolve().parent / 'library'
CURATED_LIBRARY = LIBRARY / 'curated'
GENERAL_ASSISTANT_ID = 'general-assistant'
MAX_CUSTOM_EXPERTS = 8
MAX_EXPERT_PROFILES = 64
MAX_SKILL_DESCRIPTION_LENGTH = 4096
CatalogId = Annotated[str, StringConstraints(pattern=r'^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$', max_length=64)]


class ChatResourceRef(BaseModel):
    kind: Literal['skill', 'knowledge', 'subagent']
    id: CatalogId | KnowledgeId


@dataclass(frozen=True)
class Expert:
    id: str
    title: str
    description: str
    prompt: str
    executes: bool
    custom: bool = False
    profile: bool = False
    workspace: 'ExpertWorkspace | None' = None
    tools_disabled: frozenset[str] = frozenset()

    def summary(self) -> dict:
        result = {'id': self.id, 'title': self.title, 'description': self.description,
                  'executes': self.executes, 'custom': self.custom}
        if self.custom:
            result['prompt'] = self.prompt
        if self.profile:
            result['profile'] = True
        return result

    def subagents(self) -> dict[str, 'Expert']:
        if self.workspace is None:
            return {}
        return {
            agent.id: agent.as_expert(executes=self.executes, tools_disabled=self.tools_disabled)
            for agent in self.workspace.subagents
        }


@dataclass(frozen=True)
class Skill:
    id: str
    title: str
    description: str
    content: str
    custom: bool = False
    original_dir: Path | None = None
    reference_reason: str = ''
    source: Literal['workspace', 'octop'] = 'workspace'
    files: dict[str, str] = field(default_factory=dict)
    platform_operations: Path | None = None

    @property
    def has_package(self) -> bool:
        return self.custom or self.original_dir is not None

    def summary(self) -> dict:
        source = 'custom' if self.custom else self.source
        return {
            'id': self.id, 'title': self.title, 'description': self.description, 'custom': self.custom,
            'category': '自定义' if self.custom else '通用',
            'source': source, 'has_original': self.has_package,
            'availability': 'reference' if self.reference_reason else 'available',
        }

    def detail(self) -> dict:
        original = self.original_dir
        original_body = None
        if original is not None and not self.reference_reason:
            original_body = read_manifest((original / 'SKILL.md').read_text(encoding='utf-8'))[1]
        files = []
        if original is not None:
            files = [path.relative_to(original).as_posix() for path in self.package_files()]
        elif self.custom:
            files = ['SKILL.md', *sorted(self.files)]
        return {
            **self.summary(),
            'instructions': read_manifest(self.content)[1],
            'original_instructions': original_body,
            'reference_reason': self.reference_reason,
            'files': files,
        }

    def package_files(self) -> list[Path]:
        if self.original_dir is None:
            return []
        root = self.original_dir.resolve()
        return sorted(path for path in root.rglob('*')
                      if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root))

    def editable_copy(self) -> 'Skill':
        files = {}
        for path in self.package_files():
            name = path.relative_to(self.original_dir).as_posix()
            if name.casefold() not in ('skill.md', HTTP_OPERATIONS_FILE):
                files[name] = b64encode(path.read_bytes()).decode('ascii')
        return replace(self, custom=True, original_dir=None, files=validate_skill_assets(files))

    def original_archive(self) -> bytes:
        if not self.has_package:
            raise ValueError('该技能没有可下载的技能包')
        data = BytesIO()
        with ZipFile(data, 'w', compression=ZIP_DEFLATED) as archive:
            if self.original_dir is not None:
                for path in self.package_files():
                    archive.write(path, f'{self.id}/{path.relative_to(self.original_dir).as_posix()}')
            else:
                archive.writestr(f'{self.id}/SKILL.md', self.content)
                for path, encoded in self.files.items():
                    archive.writestr(f'{self.id}/{path}', b64decode(encoded))
        return data.getvalue()


def read_manifest(text: str) -> tuple[dict, str]:
    parts = text.removeprefix('\ufeff').replace('\r\n', '\n').split('\n')
    if parts[0] == '---' and '---' in parts[1:]:
        boundary = parts.index('---', 1)
        try:
            meta = yaml.safe_load('\n'.join(parts[1:boundary]))
        except yaml.YAMLError as exc:
            raise ValueError('Markdown 的 YAML 信息无法解析') from exc
        body = '\n'.join(parts[boundary + 1:]).strip()
        if isinstance(meta, dict) and body:
            return meta, body
    raise ValueError('需要包含 YAML 信息和正文的 Markdown 文件')


def required_text(meta: dict, key: str, max_length: int) -> str:
    value = meta.get(key)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > max_length:
        raise ValueError(f'{key} 必须是 1–{max_length} 个字符的文本')
    return value.strip()


def parse_skill(text: str, *, custom: bool = False) -> Skill:
    meta, body = read_manifest(text)
    name = required_text(meta, 'name', 64)
    try:
        TypeAdapter(CatalogId).validate_python(name)
    except ValidationError as exc:
        raise ValueError('技能 name 须以小写字母开头，使用小写字母、数字和连字符') from exc
    description = required_text(meta, 'description', MAX_SKILL_DESCRIPTION_LENGTH)
    title = required_text(meta, 'title', 80) if 'title' in meta else name
    # Imported Markdown supplies instructions. Tool registration remains server-owned.
    frontmatter = yaml.safe_dump({'name': name, 'description': description, 'title': title}, allow_unicode=True)
    return Skill(name, title, description, f'---\n{frontmatter}---\n\n{body}\n', custom)


def load_builtin_skills() -> dict[str, Skill]:
    skills = {}
    for path in sorted((CURATED_LIBRARY / 'skills').glob('*/SKILL.md')):
        content = path.read_text(encoding='utf-8')
        metadata, _ = read_manifest(content)
        skill = parse_skill(content)
        source = 'workspace' if metadata.get('source') == 'workspace' else 'octop'
        skills[skill.id] = replace(
            skill, original_dir=path.parent, reference_reason=metadata.get('reference_reason', ''), source=source,
        )
    return skills


BUILTIN_SKILLS = load_builtin_skills()


class ExpertSkillFile(BaseModel):
    id: CatalogId
    content: Annotated[str, StringConstraints(min_length=1)]
    custom: bool = False
    files: SkillAssets = Field(default_factory=dict)
    _resolved_skill: Skill | None = PrivateAttr(default=None)

    @cached_property
    def _parsed_skill(self) -> Skill:
        parsed = replace(parse_skill(self.content, custom=True), files=self.files)
        if self.custom or self.files:
            return parsed
        source = BUILTIN_SKILLS.get(self.id)
        if source is None:
            return parsed
        return replace(parsed, original_dir=source.original_dir, reference_reason=source.reference_reason)

    @property
    def skill(self) -> Skill:
        return self._resolved_skill or self._parsed_skill

    @model_validator(mode='after')
    def validate_name(self):
        if self.id != self.skill.id:
            raise ValueError('SKILL.md 的 name 必须与技能目录名一致')
        return self

    @computed_field
    @property
    def title(self) -> str:
        return self.skill.title

    @computed_field
    @property
    def reference_reason(self) -> str:
        return self.skill.reference_reason

    @classmethod
    def from_skill(cls, skill: Skill) -> 'ExpertSkillFile':
        # Some reference packages use a display name in place of a portable folder name.
        _, instructions = read_manifest(skill.content)
        header = yaml.safe_dump({
            'name': skill.id, 'title': skill.title[:80], 'description': skill.description[:MAX_SKILL_DESCRIPTION_LENGTH],
        }, allow_unicode=True)
        file = cls(id=skill.id, content=f'---\n{header}---\n\n{instructions}\n', custom=skill.custom, files=skill.files)
        if skill.custom and (skill.platform_operations is not None or skill.reference_reason):
            file._resolved_skill = replace(file._parsed_skill, platform_operations=skill.platform_operations,
                                           reference_reason=skill.reference_reason)
        return file


class ExpertSkillReference(BaseModel):
    id: CatalogId
    package_id: Annotated[str, StringConstraints(pattern=r'^[0-9a-f]{32}$')]


def _skill_selection_type(value) -> str:
    if isinstance(value, ExpertSkillReference) or isinstance(value, dict) and 'package_id' in value:
        return 'reference'
    return 'file'


ExpertSkillSelection = Annotated[
    Annotated[ExpertSkillReference, Tag('reference')] | Annotated[ExpertSkillFile, Tag('file')],
    Discriminator(_skill_selection_type),
]


class ExpertSubagentFile(BaseModel):
    id: CatalogId
    content: Annotated[str, StringConstraints(min_length=1, max_length=32000)]
    executes: bool = False

    @cached_property
    def manifest(self) -> tuple[str, str, str]:
        meta, prompt = read_manifest(self.content)
        return required_text(meta, 'name', 120), required_text(meta, 'description', 1300), prompt

    @model_validator(mode='after')
    def validate_manifest(self):
        _ = self.manifest
        return self

    @computed_field
    @property
    def title(self) -> str:
        return self.manifest[0]

    def as_expert(self, *, executes: bool, tools_disabled: frozenset[str]) -> Expert:
        title, description, prompt = self.manifest
        return Expert(self.id, title, description, prompt, executes and self.executes,
                      profile=True, tools_disabled=tools_disabled)


class ExpertWorkspace(BaseModel):
    action_guide: Annotated[str, StringConstraints(max_length=20000)] = ''
    skills: list[ExpertSkillSelection] | None = Field(default=None, max_length=32)
    subagents: list[ExpertSubagentFile] = Field(default_factory=list, max_length=12)
    knowledge_base_ids: list[KnowledgeId] = Field(default_factory=list, max_length=MAX_EXPERT_KNOWLEDGE)

    @model_validator(mode='after')
    def unique_files(self):
        for files in (self.skills or [], self.subagents):
            if len(files) != len({file.id for file in files}):
                raise ValueError('同一专家配置中的技能或子智能体名称不能重复')
        if len(self.knowledge_base_ids) != len(set(self.knowledge_base_ids)):
            raise ValueError('同一专家不能重复添加知识库')
        return self


def load_subagent_library() -> dict[str, tuple[str, ExpertSubagentFile]]:
    root = CURATED_LIBRARY / 'subagents'
    if not root.exists():
        return {}
    divisions = json.loads((root / 'divisions.json').read_text(encoding='utf-8'))['divisions']
    paths = sorted(root.glob('*/*.md'))
    counts = Counter(path.stem for path in paths)
    library = {}
    for path in paths:
        group = path.parent.name
        slug = path.stem
        if counts[slug] > 1 and not slug.startswith(f'{group}-'):
            slug = f'{group}-{slug}'
        content = path.read_text(encoding='utf-8')
        metadata, _ = read_manifest(content)
        agent = ExpertSubagentFile(id=slug, content=content, executes=metadata.get('executes') is True)
        library[slug] = (divisions.get(group, {}).get('label', group), agent)
    return library


SUBAGENT_LIBRARY = load_subagent_library()


class CollaborationSettings(BaseModel):
    mode: Literal['auto', 'solo', 'team'] = 'auto'
    expert_ids: list[CatalogId] = Field(default_factory=list, max_length=12)
    instructions: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] = ''


class ExpertDefinition(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]
    executes: bool = False


class ExpertQuickPrompt(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)]


class ExpertProfileDefinition(ExpertDefinition):
    welcome_message: Annotated[str, StringConstraints(strip_whitespace=True, max_length=512)] = ''
    quick_prompts: list[ExpertQuickPrompt] = Field(default_factory=list, max_length=3)
    workspace: ExpertWorkspace | None = None
    tools_disabled: DisabledTools = Field(default_factory=list)

    def as_expert(self, expert_id: str) -> Expert:
        return Expert(expert_id, self.title, self.description, self.prompt, self.executes,
                      profile=True, workspace=self.workspace, tools_disabled=frozenset(self.tools_disabled))


def load_expert_templates() -> dict[str, ExpertProfileDefinition]:
    templates = {}
    for soul in sorted((LIBRARY / 'experts').glob('*/SOUL.md')):
        metadata, prompt = read_manifest(soul.read_text(encoding='utf-8'))
        workspace = ExpertWorkspace(
            action_guide=(soul.parent / 'AGENTS.md').read_text(encoding='utf-8'),
            skills=[ExpertSkillFile.from_skill(BUILTIN_SKILLS[name]) for name in metadata.pop('skills', [])],
            subagents=[SUBAGENT_LIBRARY[name][1] for name in metadata.pop('subagents', [])],
        )
        templates[soul.parent.name] = ExpertProfileDefinition.model_validate(
            metadata | {'prompt': prompt, 'workspace': workspace},
        )
    return templates


EXPERT_TEMPLATES = load_expert_templates()


def expert_template(expert_id: str, *, details: bool = False) -> dict:
    definition = EXPERT_TEMPLATES[expert_id]
    return {
        'id': expert_id,
        'source': 'workspace',
        **definition.model_dump(exclude=set() if details else {'prompt', 'quick_prompts', 'welcome_message', 'workspace'}),
    }


@dataclass(frozen=True)
class WorkspaceCatalog:
    settings: CollaborationSettings
    experts: dict[str, Expert]

    def public(self) -> dict:
        return {
            'settings': self.settings.model_dump(),
            'experts': [expert.summary() for expert in self.experts.values()],
        }


def write_skills(root: Path, skills):
    for skill in skills:
        folder = root / skill.id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'SKILL.md').write_text(skill.content, encoding='utf-8')
        for name, encoded in skill.files.items():
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b64decode(encoded))
        if skill.original_dir is not None:
            for source in skill.package_files():
                relative = source.relative_to(skill.original_dir)
                if relative != Path('SKILL.md'):
                    target = folder / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    copyfile(source, target)
        operations = skill.platform_operations
        if operations is not None and operations.is_file() and not operations.is_symlink():
            copyfile(operations, folder / HTTP_OPERATIONS_FILE)


@contextmanager
def prepare_expert_workspace(expert: Expert):
    """Stage an expert's configuration and resolved skill packages for one run."""
    workspace = expert.workspace
    with TemporaryDirectory(prefix='expert-workspace-') as directory:
        root = Path(directory)
        config = root / 'expert'
        config.mkdir()
        (config / 'SOUL.md').write_text(expert.prompt, encoding='utf-8')
        (config / 'AGENTS.md').write_text(workspace.action_guide, encoding='utf-8')
        for file in workspace.subagents:
            agents = config / 'agents'
            agents.mkdir(exist_ok=True)
            (agents / f'{file.id}.md').write_text(file.content, encoding='utf-8')
        active = []
        for file in workspace.skills or []:
            if not isinstance(file, ExpertSkillFile):
                raise ValueError('专家技能包尚未解析')
            skill_path = config / 'skills' / file.id / 'SKILL.md'
            skill_path.parent.mkdir(parents=True, exist_ok=True)
            skill_path.write_text(file.content, encoding='utf-8')
            if not file.reference_reason:
                active.append(file.skill)
        enabled = root / 'skills'
        write_skills(enabled, active)
        yield config, enabled if active else None
