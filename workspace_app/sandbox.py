"""Deep Agents filesystem and shell backend backed by a workspace-scoped Docker container."""

import asyncio
import io
import json
import logging
import os
import re
import subprocess
import tarfile
import threading
from contextlib import suppress
from pathlib import PurePosixPath
from urllib.parse import urlsplit
from uuid import uuid4

from deepagents.backends.protocol import ExecuteResponse, FileDownloadResponse, FileUploadResponse, ReadResult
from deepagents.backends.sandbox import BaseSandbox
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

from .sandbox_runtime import (
    AGENT_CACHE, IMAGE_FORMATS, MAX_WHEEL_BYTES, MIB, PACKAGE_ROOT, PACKAGE_USER_BASE, PIP_DOWNLOAD_TIMEOUT_ENV,
    WORKSPACE, pack_files, pip_download_timeout, unpack_files,
)

logger = logging.getLogger(__name__)
DEFAULT_RUN_SECONDS = 3600
COMMAND_SECONDS = 60
DEFAULT_IDLE_SECONDS = 1800
SANDBOX_IMAGE = 'its-workspace-sandbox:local'
PIP_INDEX = 'https://pypi.org/simple'
MAX_REQUIREMENTS = 24
CONTAINER_OPTIONS = (
    '--detach', '--rm', '--pull=never', '--log-driver=none',
    '--read-only', '--cap-drop=ALL', '--security-opt=no-new-privileges',
    '--user=10001:10001', '--cpus=1',
    '--ulimit=nofile=512:512', '--ulimit=core=0:0',
)


class SandboxError(RuntimeError):
    pass


class DockerUnavailable(SandboxError):
    pass


def docker_call(
    args: list[str], *, seconds: int, data: bytes | None = None, limit: int | None = 2 * MIB,
    env: dict[str, str] | None = None,
) -> bytes:
    """Read Docker output, with a byte budget for command output."""
    buffer = io.BytesIO()
    try:
        with subprocess.Popen(
            ['docker', *args], stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            env={**os.environ, **env} if env else None,
        ) as proc:
            def read_output():
                while chunk := proc.stdout.read1(65536):
                    buffer.write(chunk if limit is None else chunk[:limit + 1 - buffer.tell()])
                    if limit is not None and buffer.tell() > limit:
                        with suppress(OSError):
                            proc.kill()
                        break

            def send_input():
                with suppress(OSError), proc.stdin:
                    proc.stdin.write(data)

            reader = threading.Thread(target=read_output, daemon=True)
            reader.start()
            writer = threading.Thread(target=send_input, daemon=True) if data is not None else None
            if writer:
                writer.start()
            try:
                proc.wait(timeout=seconds)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                raise DockerUnavailable('Docker 引擎响应超时，请检查 Docker 服务状态') from exc
            finally:
                reader.join()
                if writer:
                    writer.join()
            output = buffer.getvalue()
            if limit is not None and len(output) > limit:
                raise SandboxError('沙箱返回的数据超过限制')
            if proc.returncode:
                logger.debug('Docker %s exited with status %d', args[0], proc.returncode)
                message = output.decode('utf-8', errors='replace').lower()
                if any(hint in message for hint in ('cannot connect to the docker daemon', 'error during connect',
                                                     'failed to connect to the docker api', 'docker desktop is unable to start')):
                    raise DockerUnavailable('无法连接 Docker 引擎，请检查 Docker 服务状态')
                if 'no such image' in message or 'unable to find image' in message:
                    raise SandboxError('找不到工作空间沙箱镜像，请先构建或同步镜像')
                if re.search(r'network [^\r\n]+ not found', message):
                    raise SandboxError('找不到沙箱网络，请检查 WORKSPACE_SANDBOX_NETWORK 配置')
                raise SandboxError('Docker 沙箱操作失败')
    except FileNotFoundError as exc:
        raise DockerUnavailable('未找到 Docker 命令，请检查工作空间后端的 Docker 配置') from exc
    except OSError as exc:
        raise SandboxError('无法启动 Docker 客户端') from exc
    return output


def package_requirements(requirements: list[str]) -> dict[str, list[str]]:
    if not 1 <= len(requirements) <= MAX_REQUIREMENTS:
        raise SandboxError(f'请提供 1 到 {MAX_REQUIREMENTS} 条 Python 依赖')
    by_name: dict[str, list[str]] = {}
    for text in requirements:
        spec = text.strip()
        if not spec.isprintable() or len(spec) > 160:
            raise SandboxError('Python 依赖必须是包名或带版本条件的包名')
        try:
            requirement = Requirement(spec)
        except InvalidRequirement as exc:
            raise SandboxError('Python 依赖必须是包名或带版本条件的包名') from exc
        if requirement.url is not None:
            raise SandboxError('请用包名和版本条件指定依赖，软件包来源由服务配置')
        name = canonicalize_name(requirement.name)
        by_name.setdefault(name, []).append(str(requirement))
    return by_name


class DockerSandbox(BaseSandbox):
    def __init__(self, space_id: str, *, idle_seconds: int = DEFAULT_IDLE_SECONDS, run_seconds: int = DEFAULT_RUN_SECONDS):
        self._space_id = space_id
        self._name = f'its-workspace-{space_id}-{uuid4().hex[:12]}'
        self._lease_seconds = idle_seconds + run_seconds + 30
        self._image = os.getenv('WORKSPACE_SANDBOX_IMAGE', SANDBOX_IMAGE)
        self.network = os.getenv('WORKSPACE_SANDBOX_NETWORK') or 'bridge'
        self._lifecycle = threading.RLock()
        self._package_lock = threading.Lock()
        self._packages: dict[str, list[str]] = {}
        self._downloader = f'{self._name}-pip'
        self._download_started = False
        self._closed = False
        self._started = False
        self._pending_files: dict[str, bytes] | None = None
        self._skill_files: dict[str, bytes] = {}
        self._skill_env: dict[str, str] = {}
        self._skills_installed = False
        self.used_this_run = False
        self.startup_error: str | None = None

    @property
    def id(self) -> str:
        return self._name

    @property
    def has_container(self) -> bool:
        return self._started

    def stage_run(self, files: dict[str, bytes]):
        self._pending_files = files
        self._skills_installed = False
        self.used_this_run = False
        self.startup_error = None

    def release_staged_files(self):
        self._pending_files = None

    def stage_skill_files(self, files: dict[str, bytes], environment: dict[str, str]):
        with self._lifecycle:
            self._skill_files.update(files)
            self._skill_env.update(environment)
            self._skills_installed = False

    def release_skill_files(self):
        with self._lifecycle:
            self._skill_files.clear()
            self._skill_env.clear()
            self._skills_installed = False

    def _activate(self):
        # A turn can start more than one file-reading tool concurrently.
        with self._lifecycle:
            if self._closed:
                raise SandboxError('Docker 沙箱已停止')
            if self.startup_error:
                raise SandboxError(self.startup_error)
            if self._pending_files is None:
                return
            files = self._pending_files
            reused = self._started
            try:
                try:
                    self.start(files)
                except DockerUnavailable:
                    raise
                except SandboxError:
                    if not reused:
                        raise
                    self._remove_containers()
                    self._name = f'its-workspace-{self._space_id}-{uuid4().hex[:12]}'
                    self._downloader = f'{self._name}-pip'
                    self._packages.clear()
                    self.start(files)
            except SandboxError as exc:
                self.startup_error = str(exc)
                raise
            finally:
                self.release_staged_files()
            self.used_this_run = True

    def start(self, files: dict[str, bytes]):
        if not self._image or self._image.startswith('-'):
            raise SandboxError('Docker 沙箱镜像配置无效')
        with self._lifecycle:
            if self._closed:
                raise SandboxError('Docker 沙箱已停止')
            if not self._started:
                self._started = True
                try:
                    docker_call([
                        'run', *CONTAINER_OPTIONS,
                        '--name', self.id, '--label', 'industrial-ts.workspace=true',
                        '--label', f'industrial-ts.workspace.space={self._space_id}',
                        f'--network={self.network}',
                        *(['--add-host=host.docker.internal:host-gateway'] if os.name != 'nt' and self.network != 'none' else []),
                        '--pids-limit=1024', '--memory=2g', '--memory-swap=2g', '--shm-size=16m',
                        '--mount=type=volume,destination=/workspace',
                        '--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=256m,mode=1777,nr_inodes=4096',
                        f'--tmpfs={PACKAGE_ROOT.as_posix()}:rw,nosuid,nodev,exec,size=1g,uid=10001,gid=10001,mode=0700,nr_inodes=65536',
                        '--workdir=/workspace', '--env=HOME=/tmp', '--env=MPLBACKEND=Agg',
                        '--env=OPENBLAS_NUM_THREADS=1', '--env=OMP_NUM_THREADS=1',
                        f'--env=PYTHONUSERBASE={PACKAGE_USER_BASE.as_posix()}',
                        '--entrypoint=python', self._image, '-I', '/opt/workspace_runtime.py', 'keepalive', str(self._lease_seconds),
                    ], seconds=25)
                except DockerUnavailable:
                    raise
                except SandboxError as exc:
                    raise SandboxError(f'Docker 沙箱无法启动。{exc}') from exc
        self._call_runtime('restore', data=pack_files(files), seconds=COMMAND_SECONDS)

    def close(self):
        with self._lifecycle:
            self._closed = True
            self.release_staged_files()
            self._remove_containers()

    def _remove_containers(self):
        self._close_downloader()
        if self._started:
            # The in-container lease also allows --rm to clean up after API crashes.
            with suppress(SandboxError):
                docker_call(['rm', '-f', '-v', self.id], seconds=10)
            self._started = False

    def _runtime(
        self, operation: str, *args: str, data: bytes | None = None, seconds: int = 15,
        limit: int | None = 2 * MIB, container: str | None = None,
    ) -> bytes:
        self._activate()
        return self._call_runtime(operation, *args, data=data, seconds=seconds, limit=limit, container=container)

    def _call_runtime(
        self, operation: str, *args: str, data: bytes | None = None, seconds: int = 15,
        limit: int | None = 2 * MIB, container: str | None = None, environment: dict[str, str] | None = None,
    ) -> bytes:
        if self._closed:
            raise SandboxError('Docker 沙箱已停止')
        interactive = ['-i'] if data is not None else []
        variables = [f'--env={name}={value}' for name, value in (environment or {}).items()]
        return docker_call([
            'exec', *interactive, *variables, container or self.id, 'python', '-I', '/opt/workspace_runtime.py', operation, *args,
        ], seconds=seconds, data=data, limit=limit)

    def execute(self, command: str, *, timeout: int | None = None) -> ExecuteResponse:
        data = command.encode('utf-8')
        if len(data) > 256 * 1024:
            return ExecuteResponse('命令过长，请将代码保存为文件后执行', exit_code=1)
        seconds = min(max(timeout or COMMAND_SECONDS, 1), COMMAND_SECONDS)
        self._activate()
        with self._lifecycle:
            if self._skill_files and not self._skills_installed:
                for path, content in self._skill_files.items():
                    self._call_runtime('write', path, str(len(content)), data=content)
                self._skills_installed = True
            environment = self._skill_env.copy()
        output = self._call_runtime('execute', str(seconds), str(MIB), data=data, seconds=seconds + 8,
                                    limit=8 * MIB, environment=environment)
        return ExecuteResponse(**json.loads(output))

    def _close_downloader(self):
        if self._download_started:
            with suppress(SandboxError):
                docker_call(['rm', '-f', self._downloader], seconds=10)
            self._download_started = False

    def install_python_packages(self, requirements: list[str]) -> ExecuteResponse:
        requested = package_requirements(requirements)
        self._activate()
        with self._package_lock:
            packages = self._packages | requested
            combined = [spec for versions in packages.values() for spec in versions]
            if len(combined) > MAX_REQUIREMENTS:
                raise SandboxError(f'当前工作空间最多可指定 {MAX_REQUIREMENTS} 条 Python 依赖')
            if packages != self._packages:
                failure = self._prepare_packages(combined)
                if failure is not None:
                    return failure
                self._packages = packages
            return ExecuteResponse(f"已为当前工作空间准备 Python 依赖 {', '.join(combined)}。可以直接运行 Python 脚本。", exit_code=0)

    def _prepare_packages(self, requirements: list[str]) -> ExecuteResponse | None:
        index_url = os.getenv('WORKSPACE_PIP_INDEX_URL') or PIP_INDEX
        download_seconds = pip_download_timeout()
        proxy = os.getenv('WORKSPACE_PIP_PROXY')
        if proxy is None:
            # Docker Desktop can reach package indexes through its daemon proxy even when direct DNS is unavailable.
            with suppress(SandboxError):
                proxy = docker_call(['info', '--format', '{{.HTTPSProxy}}'], seconds=5, limit=8192).decode().strip()
        try:
            with self._lifecycle:
                if self._closed or not self._started:
                    raise SandboxError('Docker 沙箱未运行')
                self._download_started = True
                self._start_downloader(proxy, download_seconds)
            output = self._runtime('download_wheels', index_url, *requirements, container=self._downloader,
                                   seconds=download_seconds + 10)
            downloaded = ExecuteResponse(**json.loads(output))
            if downloaded.exit_code != 0:
                source = urlsplit(index_url).hostname or '配置的软件包源'
                return ExecuteResponse(f'依赖下载失败，软件包源为 {source}，总时限 {download_seconds} 秒。\n{downloaded.output}',
                                       exit_code=downloaded.exit_code)
            wheels = self._runtime('export_wheels', container=self._downloader, seconds=25, limit=MAX_WHEEL_BYTES + MIB)
        finally:
            with self._lifecycle:
                self._close_downloader()

        output = self._runtime('install_wheels', *requirements, data=wheels, seconds=75)
        installed = ExecuteResponse(**json.loads(output))
        if installed.exit_code != 0:
            return ExecuteResponse(f'在任务沙箱中安装 Python 依赖失败。\n{installed.output}', exit_code=installed.exit_code)
        return None

    def _start_downloader(self, proxy: str | None, download_seconds: int):
        env = {PIP_DOWNLOAD_TIMEOUT_ENV: str(download_seconds)}
        if proxy:
            proxy_url = proxy if '://' in proxy else f'http://{proxy}'
            env.update({key: proxy_url for key in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy')})
        # Use the image of the running task even if a local tag changes during the run.
        image = docker_call(['inspect', '--format', '{{.Image}}', self.id], seconds=8, limit=256).decode().strip()
        docker_call([
            'run', *CONTAINER_OPTIONS, '--init', '--name', self._downloader, '--label', 'industrial-ts.workspace.pip=true',
            '--network=bridge', '--pids-limit=64', '--memory=1536m', '--memory-swap=1536m',
            '--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=1g,mode=1777,nr_inodes=8192',
            '--workdir=/tmp', '--env=HOME=/tmp', *(f'--env={key}' for key in env),
            '--entrypoint=/bin/sleep', image, str(download_seconds + 40),
        ], seconds=25, env=env)

    def read(self, file_path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        path = PurePosixPath(file_path)
        in_workspace = any(path.is_relative_to(root.as_posix()) for root in (WORKSPACE, AGENT_CACHE))
        if path.suffix.lower() not in IMAGE_FORMATS or not in_workspace:
            return super().read(file_path, offset=offset, limit=limit)
        try:
            payload = json.loads(self._runtime('read_image', file_path, limit=3 * MIB, seconds=COMMAND_SECONDS))
            if error := payload.get('error'):
                return ReadResult(error=f"File '{file_path}': {error}")
            return ReadResult(file_data={'encoding': 'base64', 'content': payload['content']})
        except (SandboxError, ValueError, KeyError):
            return ReadResult(error=f"File '{file_path}': 无法生成图片预览。")

    async def aread(self, file_path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        return await asyncio.to_thread(self.read, file_path, offset, limit)

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        results = []
        for path, content in files:
            try:
                self._runtime('write', path, str(len(content)), data=content, seconds=COMMAND_SECONDS)
                results.append(FileUploadResponse(path))
            except SandboxError as exc:
                results.append(FileUploadResponse(path, error=str(exc)))
        return results

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        results = []
        for path in paths:
            try:
                data = self._runtime('read', path, limit=None, seconds=COMMAND_SECONDS)
                results.append(FileDownloadResponse(path, content=data))
            except SandboxError:
                results.append(FileDownloadResponse(path, error='无法读取该沙箱文件'))
        return results

    def snapshot(self) -> dict[str, bytes]:
        try:
            return unpack_files(self._runtime('snapshot', seconds=COMMAND_SECONDS, limit=None))
        except (SandboxError, ValueError, tarfile.TarError) as exc:
            raise SandboxError('无法保存任务产物，请检查文件路径、文件数量和磁盘空间') from exc
