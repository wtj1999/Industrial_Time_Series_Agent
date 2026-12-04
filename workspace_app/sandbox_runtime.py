"""File and command runtime inside the workspace image."""

import base64
import io
import json
import os
import runpy
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import warnings
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import BinaryIO

MIB = 1024 * 1024
MAX_FILES = 256
MAX_WHEEL_BYTES = 128 * MIB
MAX_WHEELS = 256
DEFAULT_PIP_DOWNLOAD_SECONDS = 240
PIP_DOWNLOAD_TIMEOUT_ENV = 'WORKSPACE_PIP_DOWNLOAD_TIMEOUT_SECONDS'
VISION_MAX_BYTES = 2 * MIB
VISION_MAX_EDGE = 8000
VISION_COMPRESSED_EDGE = 1568
VISION_MAX_SOURCE_PIXELS = 40_000_000
IMAGE_FORMATS = {'.png': 'PNG', '.jpg': 'JPEG', '.jpeg': 'JPEG', '.webp': 'WEBP', '.gif': 'GIF'}
WORKSPACE = Path('/workspace')
TEMP_DIR = Path('/tmp')
AGENT_CACHE = TEMP_DIR / 'deepagents'
WHEEL_DOWNLOAD_DIR = TEMP_DIR / 'workspace-wheels'
PACKAGE_ROOT = Path('/opt/workspace-packages')
PACKAGE_USER_BASE = PACKAGE_ROOT / 'current'
LEASE_FILE = PACKAGE_ROOT / '.lease'
IGNORED_DIRS = {'__pycache__', '.pytest_cache'}


def valid_path(path: str) -> str:
    parts = path.split('/')
    if (
        len(path.encode('utf-8')) > 512
        or any(part in ('', '.', '..') or len(part.encode('utf-8')) > 255 for part in parts)
        or '\\' in path
        or any(ord(char) < 32 or ord(char) == 127 for char in path)
    ):
        raise ValueError('文件路径无效')
    return path


def pack_files(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w') as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(valid_path(name))
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def file_members(archive: tarfile.TarFile):
    names = set()
    for member in archive:
        name = valid_path(member.name)
        if not member.isreg() or member.sparse is not None or name in names or member.size < 0:
            raise ValueError('工作区文件快照无效')
        if len(names) >= MAX_FILES:
            raise ValueError('已达到工作区文件数量上限')
        names.add(name)
        with archive.extractfile(member) as entry:
            yield name, entry


def unpack_files(data: bytes) -> dict[str, bytes]:
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:') as archive:
        return {name: entry.read() for name, entry in file_members(archive)}


def keepalive(seconds: int):
    if os.getpid() != 1:
        raise PermissionError('容器初始化进程必须以 PID 1 运行')
    signal.signal(signal.SIGCHLD, signal.SIG_IGN)
    deadline = time.monotonic() + seconds
    last_lease = None
    while (remaining := deadline - time.monotonic()) > 0:
        time.sleep(min(5, remaining))
        with suppress(FileNotFoundError):
            lease = LEASE_FILE.lstat().st_mtime_ns
            if lease != last_lease:
                last_lease = lease
                deadline = time.monotonic() + seconds


def stop_task_processes():
    # Only signal processes inside a workspace container started by this runtime.
    init_args = Path('/proc/1/cmdline').read_bytes().rstrip(b'\0').split(b'\0')
    if init_args[-3:-1] != [b'/opt/workspace_runtime.py', b'keepalive']:
        raise PermissionError('无法确认工作空间容器的进程边界')
    protected = {1, os.getpid()}
    deadline = time.monotonic() + 2
    while True:
        processes = [int(pid) for pid in os.listdir('/proc') if pid.isdecimal() and int(pid) not in protected]
        if not processes:
            return
        for pid in processes:
            with suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
        if time.monotonic() >= deadline:
            raise TimeoutError('工作空间容器的任务进程未退出')
        time.sleep(0.02)


def restore(stream: BinaryIO):
    stop_task_processes()
    with tempfile.TemporaryDirectory(prefix='.workspace-restore-', dir=WORKSPACE) as pending:
        staging = Path(pending)
        with tarfile.open(fileobj=stream, mode='r|') as archive:
            for name, entry in file_members(archive):
                destination = staging / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open('xb') as file:
                    shutil.copyfileobj(entry, file)
        for directory in (WORKSPACE, TEMP_DIR):
            for item in directory.iterdir():
                if item == staging:
                    continue
                if not item.is_symlink() and item.is_dir():
                    shutil.rmtree(item)
                else:
                    item.unlink()
        for item in staging.iterdir():
            item.rename(WORKSPACE / item.name)
    LEASE_FILE.touch()


def snapshot(stream: BinaryIO):
    count = 0
    with tarfile.open(fileobj=stream, mode='w|') as archive:
        for folder, dirs, names, fd in os.fwalk(WORKSPACE, follow_symlinks=False):
            dirs[:] = [name for name in dirs if name not in IGNORED_DIRS]
            for name in names:
                if not stat.S_ISREG(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
                    continue
                path = valid_path((Path(folder) / name).relative_to(WORKSPACE).as_posix())
                with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), 'rb') as file:
                    info = os.fstat(file.fileno())
                    if not stat.S_ISREG(info.st_mode):
                        continue
                    if count >= MAX_FILES:
                        raise ValueError('已达到工作区文件数量上限')
                    member = tarfile.TarInfo(path)
                    member.size = info.st_size
                    archive.addfile(member, file)
                    count += 1


def transfer_path(path: str) -> Path:
    candidate = Path(path).resolve()
    if not any(candidate != root and candidate.is_relative_to(root) for root in (WORKSPACE, AGENT_CACHE)):
        raise PermissionError('文件必须位于 /workspace 或智能体临时目录')
    return candidate


@contextmanager
def open_regular_file(path: Path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise ValueError('只支持读取普通文件')
        yield file


def read_file(path: Path, stream: BinaryIO):
    with open_regular_file(path) as file:
        shutil.copyfileobj(file, stream)


def fit_image(source: BinaryIO, image_format: str) -> bytes:
    """Fit an image to the model's preview budget while keeping its file format."""
    from PIL import Image, ImageOps

    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(source, formats=[image_format]) as image:
                if image.width * image.height > VISION_MAX_SOURCE_PIXELS:
                    raise ValueError('图片像素数超过预览解码上限，请分块读取。')
                edge = max(image.size)
                if edge <= VISION_MAX_EDGE:
                    source.seek(0)
                    original = source.read(VISION_MAX_BYTES + 1)
                    if len(original) <= VISION_MAX_BYTES:
                        return original

                side = VISION_MAX_EDGE if edge > VISION_MAX_EDGE else VISION_COMPRESSED_EDGE
                image.thumbnail((side, side), Image.Resampling.LANCZOS)
                ImageOps.exif_transpose(image, in_place=True)
                has_alpha = 'A' in image.getbands() or 'transparency' in image.info
                preview = image.convert('RGBA' if has_alpha and image_format != 'JPEG' else 'RGB')
                preview.info.clear()
                save_options = {'quality': 85} if image_format in ('JPEG', 'WEBP') else {}
                while True:
                    with io.BytesIO() as buffer:
                        preview.save(buffer, image_format, **save_options)
                        if buffer.tell() <= VISION_MAX_BYTES:
                            return buffer.getvalue()
                    side = min(VISION_COMPRESSED_EDGE, max(preview.size) * 3 // 4)
                    if side < 1:
                        raise ValueError('图片无法压缩到视觉预览上限。')
                    preview.thumbnail((side, side), Image.Resampling.LANCZOS)
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError('图片像素数超过预览解码上限，请分块读取。') from exc


def read_image_preview(path: str) -> dict[str, str]:
    try:
        with open_regular_file(transfer_path(path)) as source:
            preview = fit_image(source, IMAGE_FORMATS[Path(path).suffix.lower()])
    except FileNotFoundError:
        return {'error': '找不到图片文件。'}
    except PermissionError:
        return {'error': '无法访问图片文件。'}
    except (OSError, SyntaxError):
        return {'error': '图片无法解码，请检查文件内容与扩展名。'}
    except ValueError as exc:
        return {'error': str(exc)}
    return {'content': base64.b64encode(preview).decode('ascii')}


def write_file(path: Path, stream: BinaryIO, size: int):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Replace the file only after all bytes have been received.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        pending = Path(file.name)
        try:
            shutil.copyfileobj(stream, file)
            if file.tell() != size:
                raise ValueError('文件传输长度不一致')
            file.close()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def run_command(args: list[str], seconds: int, limit: int, *, env: dict[str, str]) -> dict:
    deadline = time.monotonic() + seconds
    output = bytearray()
    timed_out = False
    with subprocess.Popen(
        args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, start_new_session=True, env=env,
    ) as proc, selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ)
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise TimeoutError
                chunk = os.read(proc.stdout.fileno(), 8192)
                if not chunk:
                    break
                output.extend(chunk[:limit + 1 - len(output)])
            exit_code = proc.wait(timeout=max(0, deadline - time.monotonic()))
        except (TimeoutError, subprocess.TimeoutExpired):
            timed_out = True
            exit_code = 124
        finally:
            with suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
    text = output[:limit].decode('utf-8', errors='replace')
    if len(output) > limit:
        text += '\n[输出已截断，请将完整结果写入文件]'
    if timed_out:
        text += '\n[命令执行超时]'
    return {'output': text, 'exit_code': exit_code, 'truncated': len(output) > limit}


def execute(command: str, seconds: int, limit: int) -> dict:
    shell = ['/bin/bash', '-o', 'pipefail', '-c'] if Path('/bin/bash').is_file() else ['/bin/sh', '-c']
    env = os.environ.copy()
    if user_base := env.get('PYTHONUSERBASE'):
        env['PATH'] = f'{user_base}/bin:{env["PATH"]}'
    return run_command([*shell, command], seconds, limit, env=env)


def pip_download_timeout() -> int:
    try:
        seconds = int(os.getenv(PIP_DOWNLOAD_TIMEOUT_ENV, ''))
    except ValueError:
        return DEFAULT_PIP_DOWNLOAD_SECONDS
    return seconds if seconds > 0 else DEFAULT_PIP_DOWNLOAD_SECONDS


def run_pip(command: str, options: list[str], requirements: list[str], seconds: int, *,
            cache_dir: str | None = None, **env_overrides: str) -> dict:
    cache = ['--cache-dir', cache_dir] if cache_dir else ['--no-cache-dir']
    return run_command([
        sys.executable, '-I', __file__, 'wheel_pip', '--isolated', '--no-input', '--no-color',
        '--disable-pip-version-check', *cache, '--quiet', '--timeout=12', '--retries=1',
        command, '--only-binary=:all:', *options, '--', *requirements,
    ], seconds, 8000, env={**os.environ, 'PIP_CONFIG_FILE': os.devnull, **env_overrides})


def wheel_pip(args: list[str]):
    # Direct references in dependency metadata can bypass pip's wheel-only index filter.
    # Block pip's build subprocesses as well as selecting only wheels from the index.
    def block_external_commands(event, _args):
        if event in ('subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn', 'os.fork'):
            raise PermissionError('Python 依赖安装只支持已构建的 wheel')

    sys.addaudithook(block_external_commands)
    sys.argv = ['pip', *args]
    runpy.run_module('pip', run_name='__main__')


def download_wheels(index_url: str, requirements: list[str]) -> dict:
    WHEEL_DOWNLOAD_DIR.mkdir()
    # The download and execution containers use the same image. Resolve against
    # its preinstalled packages so that, for example, numpy is fetched only if needed.
    seconds = pip_download_timeout()
    deadline = time.monotonic() + seconds
    report = WHEEL_DOWNLOAD_DIR.parent / 'workspace-pip-report.json'
    index = ['--index-url', index_url]
    with tempfile.TemporaryDirectory(prefix='pip-cache-', dir=report.parent) as cache_dir:
        planned = run_pip('install', ['--user', '--dry-run', '--report', str(report), *index],
                          requirements, seconds, cache_dir=cache_dir)
        if planned['exit_code'] != 0:
            return {**planned, 'output': f"解析依赖失败。\n{planned['output']}"}
        installs = json.loads(report.read_text(encoding='utf-8'))['install']
        if any(entry['is_direct'] for entry in installs):
            return {**planned, 'output': '依赖列表包含直接地址，请使用软件包镜像提供的版本。', 'exit_code': 1}
        pinned = [f"{entry['metadata']['name']}=={entry['metadata']['version']}" for entry in installs]
        if not pinned:
            return planned
        remaining = int(deadline - time.monotonic())
        if remaining < 1:
            return {**planned, 'output': '依赖解析耗尽下载时限。', 'exit_code': 124}
        downloaded = run_pip('download', ['--no-deps', '--dest', str(WHEEL_DOWNLOAD_DIR), *index],
                             pinned, remaining, cache_dir=cache_dir)
        if downloaded['exit_code'] != 0:
            downloaded['output'] = f"下载 wheel 失败。\n{downloaded['output']}"
        return downloaded


def export_wheels():
    wheels = list(WHEEL_DOWNLOAD_DIR.iterdir())
    if any(not file.is_file() or file.is_symlink() or file.suffix != '.whl' for file in wheels):
        raise ValueError('依赖下载目录包含无效文件')
    if len(wheels) > MAX_WHEELS or sum(wheel.stat().st_size for wheel in wheels) > MAX_WHEEL_BYTES:
        raise ValueError('下载的 Python 依赖超过工作区限额')
    with tarfile.open(fileobj=sys.stdout.buffer, mode='w|') as archive:
        for wheel in wheels:
            archive.add(wheel, arcname=wheel.name, recursive=False)


def extract_wheels(directory: Path):
    names = set()
    total = 0
    with tarfile.open(fileobj=sys.stdin.buffer, mode='r|') as archive:
        for member in archive:
            name = valid_path(member.name)
            if '/' in name or not name.endswith('.whl') or name in names or not member.isreg() or member.sparse is not None:
                raise ValueError('Python 依赖包快照无效')
            total += member.size
            if len(names) >= MAX_WHEELS or total > MAX_WHEEL_BYTES:
                raise ValueError('下载的 Python 依赖超过工作区限额')
            names.add(name)
            with archive.extractfile(member) as source, (directory / name).open('xb') as dest:
                shutil.copyfileobj(source, dest)


def install_wheels(requirements: list[str]) -> dict:
    with tempfile.TemporaryDirectory(prefix='wheels-', dir=PACKAGE_ROOT) as directory:
        wheels = Path(directory)
        extract_wheels(wheels)
        user_base = Path(tempfile.mkdtemp(prefix='python-', dir=PACKAGE_ROOT))
        activated = False
        try:
            result = run_pip(
                'install', ['--user', '--no-index', '--find-links', directory, '--no-compile', '--no-warn-script-location'],
                requirements, 60, PYTHONUSERBASE=str(user_base), TMPDIR=directory,
            )
            if result['exit_code'] != 0:
                return result
            link = wheels / 'current'
            link.symlink_to(user_base.name)
            link.replace(PACKAGE_USER_BASE)
            activated = True
        finally:
            if not activated:
                shutil.rmtree(user_base, ignore_errors=True)
    for previous in PACKAGE_ROOT.glob('python-*'):
        if previous != user_base:
            shutil.rmtree(previous, ignore_errors=True)
    return result


def main():
    operation, *args = sys.argv[1:]
    if operation == 'keepalive':
        keepalive(int(args[0]))
    elif operation == 'execute':
        seconds, limit = map(int, args)
        command = sys.stdin.buffer.read(256 * 1024 + 1).decode('utf-8')
        print(json.dumps(execute(command, seconds, limit), ensure_ascii=False))
    elif operation == 'snapshot':
        stop_task_processes()
        snapshot(sys.stdout.buffer)
        LEASE_FILE.touch()
    elif operation == 'restore':
        restore(sys.stdin.buffer)
    elif operation == 'read':
        read_file(transfer_path(args[0]), sys.stdout.buffer)
    elif operation == 'read_image':
        print(json.dumps(read_image_preview(args[0]), ensure_ascii=False))
    elif operation == 'write':
        write_file(transfer_path(args[0]), sys.stdin.buffer, int(args[1]))
    elif operation == 'download_wheels':
        index_url, *requirements = args
        print(json.dumps(download_wheels(index_url, requirements), ensure_ascii=False))
    elif operation == 'export_wheels':
        export_wheels()
    elif operation == 'install_wheels':
        print(json.dumps(install_wheels(args), ensure_ascii=False))
    elif operation == 'wheel_pip':
        wheel_pip(args)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, tarfile.TarError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
