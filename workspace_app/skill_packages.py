"""Validate uploaded skill bundles without extracting them on the host."""

import json
import stat
import zlib
from base64 import b64decode, b64encode
from io import BytesIO
from pathlib import PurePosixPath, PureWindowsPath
from typing import Annotated
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from pydantic import AfterValidator

from .sandbox_runtime import MIB, valid_path

MAX_SKILL_PACKAGE_FILES = 2048
MAX_SKILL_PACKAGE_BYTES = 64 * MIB
MAX_ENCODED_BYTES = 4 * ((MAX_SKILL_PACKAGE_BYTES + 2) // 3 + MAX_SKILL_PACKAGE_FILES)
MAX_SKILL_UPLOAD_BYTES = MAX_ENCODED_BYTES + MAX_SKILL_PACKAGE_FILES * 1024
HTTP_OPERATIONS_FILE = 'http_operations.json'
TOO_MANY_FILES = f'技能包最多包含 {MAX_SKILL_PACKAGE_FILES} 个文件'
PACKAGE_TOO_LARGE = f'技能包大小不能超过 {MAX_SKILL_PACKAGE_BYTES // MIB} MB'


def skill_file_text(data: bytes) -> str | None:
    if b'\0' in data:
        return None
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return None


def _validate_paths(files: dict):
    names = set()
    for path in files:
        valid_path(path)
        if any(char in path for char in ':*?"<>|') or any(
            part.endswith((' ', '.')) or PureWindowsPath(part).is_reserved() for part in path.split('/')
        ):
            raise ValueError('技能包内文件路径无效')
        name = path.casefold()
        if name in names:
            raise ValueError('技能包内文件名重复')
        names.add(name)
    if any(parent.as_posix() in names for name in names for parent in PurePosixPath(name).parents):
        raise ValueError('技能包内文件与目录同名')


def _decode_files(files: dict[str, str]) -> dict[str, bytes]:
    if len(files) > MAX_SKILL_PACKAGE_FILES:
        raise ValueError(TOO_MANY_FILES)
    if sum(len(data) for data in files.values()) > MAX_ENCODED_BYTES:
        raise ValueError(PACKAGE_TOO_LARGE)
    try:
        decoded = {path: b64decode(data, validate=True) for path, data in files.items()}
    except ValueError as exc:
        raise ValueError('技能包内文件编码无效') from exc
    if sum(len(data) for data in decoded.values()) > MAX_SKILL_PACKAGE_BYTES:
        raise ValueError(PACKAGE_TOO_LARGE)
    return decoded


def _validate_asset_paths(files: dict):
    if len(files) >= MAX_SKILL_PACKAGE_FILES:
        raise ValueError(TOO_MANY_FILES)
    _validate_paths(files)
    for path in files:
        root_name = path.partition('/')[0].casefold()
        if root_name == 'skill.md':
            raise ValueError('技能包的 SKILL.md 需作为主文件上传')
        if root_name == HTTP_OPERATIONS_FILE:
            raise ValueError('自定义技能包不能声明平台 HTTP 连接')


def validate_skill_assets(files: dict[str, str]) -> dict[str, str]:
    _validate_asset_paths(files)
    _decode_files(files)
    return files


SkillAssets = Annotated[dict[str, str], AfterValidator(validate_skill_assets)]


def _read_zip(raw: bytes) -> dict[str, bytes]:
    if len(raw) > MAX_SKILL_PACKAGE_BYTES:
        raise ValueError(PACKAGE_TOO_LARGE)
    files = {}
    size = 0
    try:
        with ZipFile(BytesIO(raw)) as archive:
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                path = entry.orig_filename
                if path in files:
                    raise ValueError('技能包内文件名重复')
                if len(files) >= MAX_SKILL_PACKAGE_FILES:
                    raise ValueError(TOO_MANY_FILES)
                file_type = stat.S_IFMT(entry.external_attr >> 16)
                if file_type not in (0, stat.S_IFREG) or entry.flag_bits & 1:
                    raise ValueError('技能包只支持普通文件及未加密的 ZIP')
                if entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                    raise ValueError('技能包 ZIP 需使用标准存储或 Deflate 压缩')
                size += entry.file_size
                if size > MAX_SKILL_PACKAGE_BYTES:
                    raise ValueError(PACKAGE_TOO_LARGE)
                files[path] = archive.read(entry)
    except (BadZipFile, EOFError, RuntimeError, zlib.error) as exc:
        raise ValueError('无法读取技能包 ZIP') from exc
    return files


def read_skill_package(raw: bytes, *, zipped: bool) -> tuple[str, dict[str, str]]:
    if zipped:
        files = _read_zip(raw)
    else:
        try:
            bundle = json.loads(raw)
        except (ValueError, RecursionError) as exc:
            raise ValueError('技能包文件格式无效') from exc
        if not isinstance(bundle, dict) or any(not isinstance(data, str) for data in bundle.values()):
            raise ValueError('技能包文件格式无效')
        files = _decode_files(bundle)
    files = {path: data for path, data in files.items()
             if not path.startswith('__MACOSX/') and path.rsplit('/', 1)[-1] != '.DS_Store'}
    _validate_paths(files)
    manifests = [path for path in files if path.rsplit('/', 1)[-1] == 'SKILL.md']
    if len(manifests) != 1:
        raise ValueError('请上传包含一份 SKILL.md 的技能包')
    manifest = manifests[0]
    try:
        content = files.pop(manifest).decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValueError('SKILL.md 需使用 UTF-8 编码') from exc
    prefix = manifest.removesuffix('SKILL.md')
    if any(not path.startswith(prefix) for path in files):
        raise ValueError('技能包文件需放在 SKILL.md 所在目录内')
    assets = {path.removeprefix(prefix): b64encode(data).decode('ascii') for path, data in files.items()}
    _validate_asset_paths(assets)
    return content, assets
