"""Non-blocking GitHub Release update check for RoboMaster Dual."""
from dataclasses import dataclass
import json
import re
import urllib.error
import urllib.parse
import urllib.request

REPO_SLUG = 'Situ-zzz/RoboMaster-Dual'
RELEASES_PAGE_URL = f'https://github.com/{REPO_SLUG}/releases'
LATEST_RELEASE_PAGE_URL = f'{RELEASES_PAGE_URL}/latest'
LATEST_RELEASE_API_URL = f'https://api.github.com/repos/{REPO_SLUG}/releases/latest'

_VERSION_RE = re.compile(r'^[vV]?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.(\d+))?')


@dataclass(frozen=True)
class UpdateInfo:
    phase: str  # 'available' | 'up_to_date' | 'error'
    current_version: str
    latest_version: str = ''
    release_url: str = LATEST_RELEASE_PAGE_URL
    message: str = ''
    notes: str = ''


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


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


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
