"""Non-blocking GitHub Release update check, verified download, and safe self-update."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from .appearance import preference_path

REPO_SLUG = 'Situ-zzz/RoboMaster-Dual'
RELEASES_PAGE_URL = f'https://github.com/{REPO_SLUG}/releases'
LATEST_RELEASE_PAGE_URL = f'{RELEASES_PAGE_URL}/latest'
LATEST_RELEASE_API_URL = f'https://api.github.com/repos/{REPO_SLUG}/releases/latest'

_VERSION_RE = re.compile(r'^[vV]?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.(\d+))?')
_SHA256_LINE_RE = re.compile(r'^([0-9a-fA-F]{64})\s+\*?(.+)$')


class UpdateCancelled(Exception):
    """Raised when the user cancels an in-progress update download."""


@dataclass(frozen=True)
class UpdateInfo:
    phase: str  # 'available' | 'up_to_date' | 'error'
    current_version: str
    latest_version: str = ''
    release_url: str = LATEST_RELEASE_PAGE_URL
    message: str = ''
    notes: str = ''


@dataclass(frozen=True)
class InstallEnvironment:
    platform: str  # 'windows' | 'linux' | 'unsupported'
    mode: str      # 'windows_portable' | 'ubuntu_source' | 'dev_checkout' | 'unsupported'
    install_dir: Path | None
    can_auto_update: bool
    reason: str = ''


@dataclass(frozen=True)
class ReleaseAssets:
    version: str
    tag: str
    platform: str
    asset_name: str
    asset_url: str
    checksums_url: str


@dataclass(frozen=True)
class PreparedUpdate:
    version: str
    platform: str
    archive_path: Path
    staged_dir: Path
    staging_root: Path
    sha256: str


def parse_version(value: str) -> tuple[int, ...] | None:
    if not isinstance(value, str):
        return None
    match = _VERSION_RE.match(value.strip())
    if not match:
        return None
    parts = [int(group) for group in match.groups() if group is not None]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer_version(latest: str, current: str) -> bool:
    latest_tuple = parse_version(latest)
    current_tuple = parse_version(current)
    if latest_tuple is None or current_tuple is None:
        return False
    width = max(len(latest_tuple), len(current_tuple))
    padded_latest = latest_tuple + (0,) * (width - len(latest_tuple))
    padded_current = current_tuple + (0,) * (width - len(current_tuple))
    return padded_latest > padded_current


def safe_release_url(url: str | None) -> str:
    if isinstance(url, str):
        candidate = url.strip()
        if candidate.startswith(f'https://github.com/{REPO_SLUG}/'):
            return candidate
    return LATEST_RELEASE_PAGE_URL


def safe_download_url(url: str | None) -> str:
    if isinstance(url, str):
        candidate = url.strip()
        prefix = f'https://github.com/{REPO_SLUG}/releases/download/'
        if candidate.startswith(prefix):
            return candidate
    raise ValueError('下载地址不在受信任的 GitHub 发布路径内')


def _is_dir_writable(path: Path) -> bool:
    try:
        if not path.is_dir():
            return False
        with tempfile.NamedTemporaryFile(dir=path, prefix='.rm-write-probe-', delete=True):
            return True
    except OSError:
        return False


def detect_install_environment(
    *,
    platform: str | None = None,
    frozen: bool | None = None,
    executable: str | os.PathLike[str] | None = None,
    package_root: str | os.PathLike[str] | None = None,
) -> InstallEnvironment:
    """Detect whether this runtime can safely perform in-app self-update."""
    plat = platform if platform is not None else sys.platform
    is_frozen = bool(getattr(sys, 'frozen', False)) if frozen is None else bool(frozen)
    exe_path = Path(executable if executable is not None else sys.executable).resolve()
    pkg_root = Path(package_root if package_root is not None else Path(__file__).resolve().parent).resolve()

    if plat == 'win32':
        if is_frozen:
            install_dir = exe_path.parent
            if not (install_dir / 'RoboMaster-Dual.exe').is_file():
                return InstallEnvironment(
                    platform='windows', mode='unsupported', install_dir=install_dir,
                    can_auto_update=False,
                    reason='未找到标准便携版入口，请前往 GitHub 手动下载压缩包更新',
                )
            if not _is_dir_writable(install_dir) or not _is_dir_writable(install_dir.parent):
                return InstallEnvironment(
                    platform='windows', mode='windows_portable', install_dir=install_dir,
                    can_auto_update=False,
                    reason='当前程序目录无写入权限，请移至可写目录或前往 GitHub 手动下载更新',
                )
            return InstallEnvironment(
                platform='windows', mode='windows_portable', install_dir=install_dir,
                can_auto_update=True,
            )
        repo_root = pkg_root.parent
        if (repo_root / '.git').exists():
            return InstallEnvironment(
                platform='windows', mode='dev_checkout', install_dir=repo_root,
                can_auto_update=False,
                reason='当前为源码开发目录，请使用 git pull 或前往 GitHub 手动下载便携包',
            )
        return InstallEnvironment(
            platform='windows', mode='unsupported', install_dir=repo_root,
            can_auto_update=False,
            reason='当前为 Python 源码运行模式，请前往 GitHub 下载便携包或拉取最新源码',
        )

    if plat.startswith('linux'):
        project_root = pkg_root.parent
        if (project_root / '.git').exists():
            return InstallEnvironment(
                platform='linux', mode='dev_checkout', install_dir=project_root,
                can_auto_update=False,
                reason='当前为 Git 源码仓库，请使用 git pull 或前往 GitHub 手动下载',
            )
        if (project_root / 'launch.sh').is_file() and (project_root / 'robomaster_dual').is_dir():
            if not _is_dir_writable(project_root):
                return InstallEnvironment(
                    platform='linux', mode='ubuntu_source', install_dir=project_root,
                    can_auto_update=False,
                    reason='当前安装目录无写入权限，请前往 GitHub 手动下载更新',
                )
            return InstallEnvironment(
                platform='linux', mode='ubuntu_source', install_dir=project_root,
                can_auto_update=True,
            )
        return InstallEnvironment(
            platform='linux', mode='unsupported', install_dir=project_root,
            can_auto_update=False,
            reason='非标准 Ubuntu 安装目录，请前往 GitHub 手动下载更新',
        )

    return InstallEnvironment(
        platform='unsupported', mode='unsupported', install_dir=None,
        can_auto_update=False,
        reason='当前系统暂不支持应用内自动安装，请前往 GitHub 手动下载',
    )


def release_asset_urls(version: str, platform: str, *, base_url: str | None = None) -> ReleaseAssets:
    """Build deterministic GitHub Release archive and SHA256SUMS URLs for a version."""
    clean = version.strip().lstrip('vV')
    if parse_version(clean) is None:
        raise ValueError(f'无效版本号：{version}')
    tag = f'v{clean}'
    if platform == 'windows':
        asset_name = f'RoboMaster-Dual-Windows-x64-{clean}.zip'
    elif platform == 'linux':
        asset_name = f'RoboMaster-Dual-Ubuntu-{clean}.tar.gz'
    else:
        raise ValueError(f'不支持自动更新的平台：{platform}')
    root = (base_url.rstrip('/') if base_url else f'https://github.com/{REPO_SLUG}/releases/download/{tag}')
    return ReleaseAssets(
        version=clean,
        tag=tag,
        platform=platform,
        asset_name=asset_name,
        asset_url=f'{root}/{asset_name}',
        checksums_url=f'{root}/SHA256SUMS.txt',
    )


def parse_sha256sums(text: str) -> dict[str, str]:
    """Parse standard SHA256SUMS.txt text into {filename: lowercase_sha256}."""
    entries: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        match = _SHA256_LINE_RE.match(stripped)
        if not match:
            continue
        digest, name = match.group(1).lower(), match.group(2).strip()
        entries[Path(name).name] = digest
        entries[name] = digest
    return entries


def file_sha256(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest().lower()


def update_staging_root(version: str) -> Path:
    clean = version.strip().lstrip('vV')
    return preference_path().parent / 'updates' / f'v{clean}'


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _HttpsOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        if parsed.scheme.lower() != 'https':
            raise urllib.error.URLError('拒绝非 HTTPS 下载重定向')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _info_from_tag(current_version: str, tag: str, release_url: str, notes: str = '') -> UpdateInfo:
    latest_clean = tag.strip().lstrip('vV')
    if parse_version(latest_clean) is None:
        raise ValueError(f'无法解析远程版本号：{tag or "空"}')
    safe_url = safe_release_url(release_url)
    if is_newer_version(latest_clean, current_version):
        return UpdateInfo(
            phase='available',
            current_version=current_version,
            latest_version=latest_clean,
            release_url=safe_url,
            message=f'发现新版本 v{latest_clean}（当前 v{current_version}）',
            notes=notes[:600],
        )
    return UpdateInfo(
        phase='up_to_date',
        current_version=current_version,
        latest_version=latest_clean,
        release_url=safe_url,
        message=f'当前已是最新版本（v{current_version}）',
    )


def _check_via_redirect(current_version: str, *, timeout: float = 8.0,
                        latest_url: str = LATEST_RELEASE_PAGE_URL) -> UpdateInfo | None:
    """Resolve GitHub /releases/latest 302 Location without consuming REST API quota."""
    opener = urllib.request.build_opener(_NoRedirect)
    request = urllib.request.Request(
        latest_url,
        method='HEAD',
        headers={'User-Agent': f'RoboMaster-Dual/{current_version}'},
    )
    location = ''
    try:
        with opener.open(request, timeout=timeout) as response:
            location = response.geturl() or ''
    except urllib.error.HTTPError as error:
        try:
            if error.code in (301, 302, 303, 307, 308):
                location = error.headers.get('Location') or ''
            else:
                return None
        finally:
            error.close()
    except (urllib.error.URLError, TimeoutError, OSError):
        return None
    marker = f'https://github.com/{REPO_SLUG}/releases/tag/'
    if not location.startswith(marker):
        return None
    tag = urllib.parse.unquote(location[len(marker):].split('?', 1)[0].strip('/'))
    try:
        return _info_from_tag(current_version, tag, location)
    except ValueError:
        return None


def check_for_updates(current_version: str, *, timeout: float = 8.0,
                      api_url: str = LATEST_RELEASE_API_URL,
                      opener=None, redirect_checker=None) -> UpdateInfo:
    """Query GitHub latest release metadata; never raises on expected network errors."""
    if opener is None:
        redirect = redirect_checker or _check_via_redirect
        fast = redirect(current_version, timeout=timeout)
        if fast is not None:
            return fast
    request = urllib.request.Request(
        api_url,
        headers={
            'Accept': 'application/vnd.github+json',
            'User-Agent': f'RoboMaster-Dual/{current_version}',
            'X-GitHub-Api-Version': '2022-11-28',
        },
    )
    fetch = opener or urllib.request.urlopen
    try:
        with fetch(request, timeout=timeout) as response:
            raw = response.read(512 * 1024)
        data = json.loads(raw.decode('utf-8'))
        if not isinstance(data, dict):
            raise ValueError('无效的 GitHub 发布响应')
        if data.get('draft') or data.get('prerelease'):
            return UpdateInfo(
                phase='up_to_date',
                current_version=current_version,
                latest_version=current_version,
                release_url=LATEST_RELEASE_PAGE_URL,
                message=f'当前已是最新正式版（v{current_version}）',
            )
        tag = str(data.get('tag_name') or data.get('name') or '').strip()
        notes = str(data.get('body') or '').strip()
        return _info_from_tag(current_version, tag, data.get('html_url'), notes=notes)
    except urllib.error.HTTPError as error:
        code = error.code
        error.close()
        if code in (403, 429):
            text = 'GitHub 请求频率受限，请稍后重试或直接前往 GitHub 查看'
        elif code == 404:
            text = '未在 GitHub 找到可用正式版本'
        else:
            text = f'GitHub 返回异常（HTTP {code}）'
        return UpdateInfo(phase='error', current_version=current_version,
                          release_url=LATEST_RELEASE_PAGE_URL, message=text)
    except (urllib.error.URLError, TimeoutError, OSError):
        return UpdateInfo(
            phase='error',
            current_version=current_version,
            release_url=LATEST_RELEASE_PAGE_URL,
            message='无法连接 GitHub，请检查网络后重试',
        )
    except (ValueError, UnicodeDecodeError) as error:
        return UpdateInfo(
            phase='error',
            current_version=current_version,
            release_url=LATEST_RELEASE_PAGE_URL,
            message=f'解析更新信息失败：{error}',
        )


def _safe_relative_member(member_name: str, expected_prefix: str) -> Path | None:
    normalized = member_name.replace('\\', '/')
    if normalized.startswith('/') or normalized.startswith('..'):
        raise RuntimeError(f'安装包包含非法路径：{member_name}')
    parts = [p for p in normalized.split('/') if p]
    if not parts or any(p in ('.', '..') or ':' in p for p in parts):
        raise RuntimeError(f'安装包包含不安全路径：{member_name}')
    if parts[0] != expected_prefix:
        raise RuntimeError(f'安装包目录结构异常：{member_name}')
    if len(parts) == 1:
        return None
    return Path(*parts[1:])


def _extract_windows_zip(archive_path: Path, staged_dir: Path) -> None:
    if staged_dir.exists():
        shutil.rmtree(staged_dir)
    staged_dir.mkdir(parents=True, exist_ok=True)
    staged_resolved = staged_dir.resolve()
    prefix = 'RoboMaster-Dual-Windows-x64'
    with zipfile.ZipFile(archive_path, 'r') as archive:
        for info in archive.infolist():
            rel = _safe_relative_member(info.filename, prefix)
            if rel is None:
                continue
            target = (staged_dir / rel).resolve()
            if not target.is_relative_to(staged_resolved):
                raise RuntimeError(f'安装包路径越界：{info.filename}')
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info, 'r') as src, target.open('wb') as dst:
                    shutil.copyfileobj(src, dst, length=256 * 1024)
    if not (staged_dir / 'RoboMaster-Dual.exe').is_file():
        raise RuntimeError('解压后的便携包缺少 RoboMaster-Dual.exe')
    manifest = staged_dir / 'MANIFEST.sha256'
    if manifest.is_file():
        for line in manifest.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line:
                continue
            digest, rel_name = line.split('  ', 1)
            rel_path = Path(rel_name)
            if rel_path.is_absolute() or '..' in rel_path.parts:
                raise RuntimeError(f'MANIFEST 包含非法条目：{rel_name}')
            file_path = (staged_dir / rel_path).resolve()
            if not file_path.is_relative_to(staged_resolved) or not file_path.is_file():
                raise RuntimeError(f'安装包缺少清单文件：{rel_name}')
            if file_sha256(file_path) != digest.lower():
                raise RuntimeError(f'安装包内文件校验失败：{rel_name}')


def _extract_ubuntu_tar(archive_path: Path, staged_dir: Path, version: str) -> None:
    if staged_dir.exists():
        shutil.rmtree(staged_dir)
    staged_dir.mkdir(parents=True, exist_ok=True)
    staged_resolved = staged_dir.resolve()
    prefix = f'RoboMaster-Dual-Ubuntu-{version}'
    with tarfile.open(archive_path, 'r:gz') as archive:
        for member in archive.getmembers():
            if not (member.isreg() or member.isdir()):
                raise RuntimeError(f'安装包包含不支持的条目类型：{member.name}')
            rel = _safe_relative_member(member.name, prefix)
            if rel is None:
                continue
            target = (staged_dir / rel).resolve()
            if not target.is_relative_to(staged_resolved):
                raise RuntimeError(f'安装包路径越界：{member.name}')
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                src = archive.extractfile(member)
                if src is None:
                    raise RuntimeError(f'无法读取压缩包条目：{member.name}')
                with src, target.open('wb') as dst:
                    shutil.copyfileobj(src, dst, length=256 * 1024)
                if target.suffix == '.sh':
                    try:
                        target.chmod(0o755)
                    except OSError:
                        pass
    if not (staged_dir / 'launch.sh').is_file() or not (staged_dir / 'robomaster_dual/__init__.py').is_file():
        raise RuntimeError('解压后的 Ubuntu 安装包缺少核心文件')


def download_and_verify_update(
    version: str,
    platform: str,
    *,
    current_version: str = '0.0.0',
    staging_root: Path | None = None,
    base_url: str | None = None,
    allow_custom_url: bool = False,
    cancel_event: threading.Event | None = None,
    on_progress=None,
    timeout: float = 30.0,
    max_attempts: int = 3,
) -> PreparedUpdate:
    """Stream release archive from GitHub, verify SHA-256, and safely extract to staging."""
    assets = release_asset_urls(version, platform, base_url=base_url)
    if not allow_custom_url:
        safe_download_url(assets.checksums_url)
        safe_download_url(assets.asset_url)
        opener = urllib.request.build_opener(_HttpsOnlyRedirectHandler)
    else:
        opener = urllib.request.build_opener()

    root = Path(staging_root) if staging_root is not None else update_staging_root(assets.version)
    root.mkdir(parents=True, exist_ok=True)
    part_path = root / f'{assets.asset_name}.part'
    archive_path = root / assets.asset_name
    staged_dir = root / 'staged'

    def check_cancelled():
        if cancel_event is not None and cancel_event.is_set():
            raise UpdateCancelled('已取消自动更新下载')

    def cleanup_part():
        if part_path.exists():
            try:
                part_path.unlink()
            except OSError:
                pass

    def notify(stage: str, downloaded: int, total: int, speed_bps: float):
        if on_progress is not None:
            on_progress(stage, downloaded, total, speed_bps)

    check_cancelled()
    notify('downloading', 0, 0, 0.0)
    ua = f'RoboMaster-Dual/{current_version}'

    # 1. Fetch and parse SHA256SUMS.txt
    try:
        req = urllib.request.Request(assets.checksums_url, headers={'User-Agent': ua})
        with opener.open(req, timeout=timeout) as resp:
            sums_text = resp.read(256 * 1024).decode('utf-8')
    except urllib.error.HTTPError as err:
        code = err.code
        err.close()
        raise RuntimeError(f'无法获取 SHA256SUMS.txt（HTTP {code}），请改用手动下载') from None
    except (urllib.error.URLError, TimeoutError, OSError, UnicodeDecodeError) as err:
        raise RuntimeError(f'下载校验文件失败：{err}') from None

    sums = parse_sha256sums(sums_text)
    expected_sha = sums.get(assets.asset_name)
    if not expected_sha:
        raise RuntimeError(f'SHA256SUMS.txt 中缺少 {assets.asset_name} 的校验值')

    # Reuse already-verified archive in staging if present
    if archive_path.is_file() and file_sha256(archive_path) == expected_sha:
        total_size = archive_path.stat().st_size
        notify('verifying', total_size, total_size, 0.0)
    else:
        # 2. Stream archive with automatic HTTP Range resume on transient disconnects
        if part_path.exists():
            part_path.unlink()
        downloaded = 0
        total_bytes = 0
        started_at = time.monotonic()
        last_report = 0.0
        for attempt in range(1, max_attempts + 1):
            check_cancelled()
            headers = {'User-Agent': ua}
            if downloaded > 0:
                headers['Range'] = f'bytes={downloaded}-'
            req = urllib.request.Request(assets.asset_url, headers=headers)
            try:
                with opener.open(req, timeout=timeout) as resp:
                    status = getattr(resp, 'status', 200)
                    content_len = resp.headers.get('Content-Length')
                    if downloaded > 0 and status == 206:
                        mode = 'ab'
                        if content_len and content_len.isdigit():
                            total_bytes = downloaded + int(content_len)
                    else:
                        downloaded = 0
                        mode = 'wb'
                        total_bytes = int(content_len) if (content_len and content_len.isdigit()) else 0
                    with part_path.open(mode) as out:
                        while True:
                            check_cancelled()
                            chunk = resp.read(128 * 1024)
                            if not chunk:
                                break
                            out.write(chunk)
                            downloaded += len(chunk)
                            now = time.monotonic()
                            if now - last_report >= 0.1 or (total_bytes and downloaded >= total_bytes):
                                elapsed = max(0.05, now - started_at)
                                notify('downloading', downloaded, total_bytes, downloaded / elapsed)
                                last_report = now
                if total_bytes and downloaded < total_bytes:
                    raise OSError(f'下载提前中断（{downloaded}/{total_bytes} 字节）')
                break
            except UpdateCancelled:
                cleanup_part()
                raise
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as err:
                if isinstance(err, urllib.error.HTTPError):
                    code = err.code
                    err.close()
                    if code == 404:
                        raise RuntimeError(f'发布页未找到安装包 {assets.asset_name}，请前往 GitHub 手动查看') from None
                if attempt >= max_attempts:
                    raise RuntimeError(f'下载安装包失败（已重试 {max_attempts} 次），可改去 GitHub 手动下载') from None
                time.sleep(min(2.0, 0.5 * attempt))

        check_cancelled()
        os.replace(part_path, archive_path)
        total_size = archive_path.stat().st_size
        notify('verifying', total_size, total_size, 0.0)
        actual_sha = file_sha256(archive_path)
        if actual_sha != expected_sha:
            try:
                archive_path.unlink()
            except OSError:
                pass
            raise RuntimeError('安装包 SHA-256 校验失败，文件可能受损，请重试或前往 GitHub 手动下载')

    check_cancelled()
    total_size = archive_path.stat().st_size
    notify('extracting', total_size, total_size, 0.0)
    if platform == 'windows':
        _extract_windows_zip(archive_path, staged_dir)
    else:
        _extract_ubuntu_tar(archive_path, staged_dir, assets.version)

    return PreparedUpdate(
        version=assets.version,
        platform=platform,
        archive_path=archive_path,
        staged_dir=staged_dir,
        staging_root=root,
        sha256=expected_sha,
    )


_WINDOWS_APPLY_PS1 = r'''param(
    [Parameter(Mandatory=$true)][string]$ConfigFile
)
$ErrorActionPreference = "Stop"

$cfg = Get-Content -Raw -Encoding UTF8 -Path $ConfigFile | ConvertFrom-Json
$TargetPid = [int]$cfg.target_pid
$InstallDir = [string]$cfg.install_dir
$StagedDir = [string]$cfg.staged_dir
$StagingRoot = [string]$cfg.staging_root
$LogFile = [string]$cfg.log_file
$ExeName = [string]$cfg.exe_name
$NoRelaunch = [bool]$cfg.no_relaunch

function Write-Log([string]$msg) {
    $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $msg"
    try {
        $dir = Split-Path -Parent $LogFile
        if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
        Add-Content -Path $LogFile -Value $line -Encoding UTF8
    } catch {}
}

Write-Log "Updater started: pid=$TargetPid install=$InstallDir staged=$StagedDir"

# Wait up to 20s for the running application to exit cleanly
for ($i = 0; $i -lt 130; $i++) {
    if (-not (Get-Process -Id $TargetPid -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 150
}
if (Get-Process -Id $TargetPid -ErrorAction SilentlyContinue) {
    Write-Log "ERROR: Target process $TargetPid did not exit in time; aborting update."
    exit 1
}
Start-Sleep -Milliseconds 300

$parent = Split-Path -Parent $InstallDir
$leaf = Split-Path -Leaf $InstallDir
$backupDir = Join-Path $parent "$leaf.updating-backup-$(Get-Date -Format 'yyyyMMddHHmmss')"
$backupCreated = $false
$copiedNew = $false

try {
    New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
    $backupCreated = $true
    $existingItems = Get-ChildItem -Force -Path $InstallDir
    foreach ($item in $existingItems) {
        $moved = $false
        for ($attempt = 0; $attempt -lt 8; $attempt++) {
            try {
                Move-Item -Force -Path $item.FullName -Destination (Join-Path $backupDir $item.Name)
                $moved = $true
                break
            } catch {
                Start-Sleep -Milliseconds 250
            }
        }
        if (-not $moved) { throw "Failed to move existing item: $($item.Name)" }
    }
    Write-Log "Moved previous installation items to $backupDir"

    $copiedNew = $true
    $newItems = Get-ChildItem -Force -Path $StagedDir
    foreach ($item in $newItems) {
        Copy-Item -Recurse -Force -Path $item.FullName -Destination (Join-Path $InstallDir $item.Name)
    }
    $exePath = Join-Path $InstallDir $ExeName
    if (-not (Test-Path $exePath)) {
        throw "Updated executable missing: $exePath"
    }
    Write-Log "Copied staged release into $InstallDir"

    try { Remove-Item -Recurse -Force -Path $backupDir } catch { Write-Log "Cleanup backup warning: $_" }
    try { Remove-Item -Recurse -Force -Path $StagingRoot } catch { Write-Log "Cleanup staging warning: $_" }
    try { Remove-Item -Force -Path $ConfigFile } catch {}

    try {
        Add-Type -Namespace Win32Upd -Name Shell -MemberDefinition '[DllImport("shell32.dll")] public static extern void SHChangeNotify(int wEventId, int uFlags, IntPtr dwItem1, IntPtr dwItem2);'
        [Win32Upd.Shell]::SHChangeNotify(0x08000000, 0x0000, [IntPtr]::Zero, [IntPtr]::Zero)
    } catch {}

    Write-Log "Update applied successfully."
    if (-not $NoRelaunch) {
        Start-Process -FilePath $exePath -WorkingDirectory $InstallDir
        Write-Log "Relaunched $exePath"
    }
    exit 0
} catch {
    $errText = $_.ToString()
    Write-Log "ERROR during update: $errText"
    if ($backupCreated -and (Test-Path $backupDir)) {
        Write-Log "Rolling back to previous installation..."
        try {
            if ($copiedNew) {
                Get-ChildItem -Force -Path $InstallDir | ForEach-Object {
                    try { Remove-Item -Recurse -Force -Path $_.FullName } catch {}
                }
            }
            Get-ChildItem -Force -Path $backupDir | ForEach-Object {
                Move-Item -Force -Path $_.FullName -Destination (Join-Path $InstallDir $_.Name)
            }
            Remove-Item -Recurse -Force -Path $backupDir -ErrorAction SilentlyContinue
            Write-Log "Rollback succeeded."
        } catch {
            Write-Log "CRITICAL rollback error: $_"
        }
    }
    try { Remove-Item -Force -Path $ConfigFile } catch {}
    if (-not $NoRelaunch) {
        try {
            Add-Type -AssemblyName System.Windows.Forms
            [System.Windows.Forms.MessageBox]::Show(
                "自动更新未能完成，已自动恢复原版本。`n请查看日志：$LogFile`n或前往 GitHub 手动下载压缩包更新。",
                "RoboMaster Dual 自动更新",
                [System.Windows.Forms.MessageBoxButtons]::OK,
                [System.Windows.Forms.MessageBoxIcon]::Warning
            ) | Out-Null
        } catch {}
    }
    exit 1
}
'''


_UBUNTU_APPLY_SH = r'''#!/usr/bin/env bash
set -euo pipefail
TARGET_PID="$1"
INSTALL_DIR="$2"
STAGED_DIR="$3"
STAGING_ROOT="$4"
LOG_FILE="$5"
NO_RELAUNCH="${6:-0}"

mkdir -p "$(dirname "$LOG_FILE")"
exec >>"$LOG_FILE" 2>&1
echo "$(date '+%Y-%m-%d %H:%M:%S') Updater started: pid=$TARGET_PID install=$INSTALL_DIR"

for _ in $(seq 1 130); do
  if ! kill -0 "$TARGET_PID" 2>/dev/null; then
    break
  fi
  sleep 0.15
done
if kill -0 "$TARGET_PID" 2>/dev/null; then
  echo "ERROR: Target process $TARGET_PID did not exit in time"
  exit 1
fi

BACKUP_DIR="$(dirname "$INSTALL_DIR")/$(basename "$INSTALL_DIR").updating-backup-$(date '+%Y%m%d%H%M%S')"
REQ_CHANGED=0
if [[ -f "$INSTALL_DIR/requirements.txt" && -f "$STAGED_DIR/requirements.txt" ]]; then
  if ! cmp -s "$INSTALL_DIR/requirements.txt" "$STAGED_DIR/requirements.txt"; then
    REQ_CHANGED=1
  fi
fi

mkdir -p "$BACKUP_DIR"
rollback() {
  echo "Rolling back from $BACKUP_DIR..."
  shopt -s dotglob nullglob
  for item in "$INSTALL_DIR"/*; do
    base="$(basename "$item")"
    [[ "$base" == ".venv-qt" || "$base" == ".venv" || "$base" == ".git" ]] && continue
    rm -rf "$item"
  done
  for item in "$BACKUP_DIR"/*; do
    mv "$item" "$INSTALL_DIR/"
  done
  rm -rf "$BACKUP_DIR"
  echo "Rollback completed."
}

shopt -s dotglob nullglob
for item in "$INSTALL_DIR"/*; do
  base="$(basename "$item")"
  [[ "$base" == ".venv-qt" || "$base" == ".venv" || "$base" == ".git" ]] && continue
  mv "$item" "$BACKUP_DIR/"
done

if ! cp -a "$STAGED_DIR"/. "$INSTALL_DIR"/; then
  rollback
  exit 1
fi
chmod +x "$INSTALL_DIR"/*.sh 2>/dev/null || true

if [[ "$REQ_CHANGED" == "1" && -x "$INSTALL_DIR/.venv-qt/bin/python" ]]; then
  echo "requirements.txt changed; syncing Python wheels..."
  if ! "$INSTALL_DIR/.venv-qt/bin/python" -m pip install --only-binary=:all: -r "$INSTALL_DIR/requirements.txt"; then
    rollback
    exit 1
  fi
fi

if [[ -x "$INSTALL_DIR/.venv-qt/bin/python" && -f "$INSTALL_DIR/scripts/install-desktop.py" ]]; then
  "$INSTALL_DIR/.venv-qt/bin/python" "$INSTALL_DIR/scripts/install-desktop.py" || true
fi

rm -rf "$BACKUP_DIR" "$STAGING_ROOT"
echo "Update applied successfully."
if [[ "$NO_RELAUNCH" != "1" ]]; then
  nohup bash "$INSTALL_DIR/launch.sh" >/dev/null 2>&1 &
fi
'''


def _update_log_path() -> Path:
    if sys.platform == 'win32':
        log_root = Path(
            os.environ.get('ROBOMASTER_LOG_DIR')
            or str(Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'RoboMasterDual/logs')
        )
    else:
        log_root = preference_path().parent / 'logs'
    log_root.mkdir(parents=True, exist_ok=True)
    return log_root / 'update-apply.log'


def apply_prepared_update(
    prepared: PreparedUpdate,
    env: InstallEnvironment,
    *,
    current_pid: int | None = None,
    no_relaunch: bool = False,
    log_file: Path | None = None,
) -> subprocess.Popen:
    """Spawn detached platform updater script that waits for exit, swaps files atomically, and relaunches."""
    if not env.can_auto_update or env.install_dir is None:
        raise RuntimeError(env.reason or '当前环境不支持自动安装更新')
    pid = os.getpid() if current_pid is None else int(current_pid)
    log_path = Path(log_file) if log_file is not None else _update_log_path()

    if env.mode == 'windows_portable':
        stamp = f'{prepared.version}-{pid}-{int(time.time() * 1000) % 100000}'
        script_path = Path(tempfile.gettempdir()) / f'robomaster-dual-update-{stamp}.ps1'
        config_path = Path(tempfile.gettempdir()) / f'robomaster-dual-update-{stamp}.json'
        # Write UTF-8 WITH BOM so Windows PowerShell 5.1 always decodes Chinese text cleanly.
        script_path.write_text(_WINDOWS_APPLY_PS1, encoding='utf-8-sig')
        config_path.write_text(json.dumps({
            'target_pid': pid,
            'install_dir': str(env.install_dir),
            'staged_dir': str(prepared.staged_dir),
            'staging_root': str(prepared.staging_root),
            'log_file': str(log_path),
            'exe_name': 'RoboMaster-Dual.exe',
            'no_relaunch': bool(no_relaunch),
        }, ensure_ascii=False, indent=2), encoding='utf-8')
        cmd = [
            'powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
            '-WindowStyle', 'Hidden', '-File', str(script_path),
            '-ConfigFile', str(config_path),
        ]
        # CREATE_NO_WINDOW and DETACHED_PROCESS are mutually exclusive on Windows; use CREATE_NO_WINDOW only.
        flags = (
            getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0x00000200)
            | getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
        )
        return subprocess.Popen(cmd, creationflags=flags, close_fds=True)

    if env.mode == 'ubuntu_source':
        script_path = Path(tempfile.gettempdir()) / f'robomaster-dual-update-{prepared.version}-{pid}.sh'
        script_path.write_text(_UBUNTU_APPLY_SH, encoding='utf-8', newline='\n')
        script_path.chmod(0o755)
        cmd = [
            'bash', str(script_path),
            str(pid), str(env.install_dir), str(prepared.staged_dir),
            str(prepared.staging_root), str(log_path), '1' if no_relaunch else '0',
        ]
        return subprocess.Popen(cmd, start_new_session=True, close_fds=True)

    raise RuntimeError(f'不支持的自动更新安装模式：{env.mode}')
