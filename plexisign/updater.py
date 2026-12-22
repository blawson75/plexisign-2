"""Check for, download and install PlexiSign updates.

PlexiSign is normally run from a git checkout.  When ``.git`` and ``git`` are
available the updater checks the configured branch on ``origin`` and installs
fast-forward updates with ``git merge --ff-only`` (so local changes are never
overwritten silently).  For packaged/source-archive installs it falls back to
the GitHub API, downloads the latest branch tarball and atomically replaces
the application files with rollback on failure.

Updates are applied on disk immediately; the running Python process keeps its
already-imported modules, so the UI prompts the user to save and restart.
"""

from __future__ import annotations

import dataclasses
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

from . import APP_NAME, __version__, preferences

UPDATE_REPO = os.environ.get("PLEXISIGN_UPDATE_REPO", "blawson75/plexisign-2")
UPDATE_BRANCH = os.environ.get("PLEXISIGN_UPDATE_BRANCH", "master")
GITHUB_API = "https://api.github.com"
REQUEST_TIMEOUT = 15
DOWNLOAD_TIMEOUT = 120
USER_AGENT = f"{APP_NAME}/{__version__}"


class UpdateError(RuntimeError):
    """Raised when an update cannot be checked, downloaded or installed."""


@dataclasses.dataclass(frozen=True)
class UpdateInfo:
    available: bool
    current: str
    latest: str
    source: str = ""
    message: str = ""
    download_url: str = ""
    html_url: str = ""

    @property
    def short_current(self):
        return (self.current or "unknown")[:7]

    @property
    def short_latest(self):
        return (self.latest or "unknown")[:7]


def app_root():
    """Return the directory containing the PlexiSign launcher and package."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def default_state_path():
    """Return the user-level file recording an installed archive revision."""
    override = os.environ.get("PLEXISIGN_UPDATE_STATE_PATH")
    if override:
        return os.path.abspath(os.path.expanduser(override))
    return os.path.join(os.path.dirname(preferences.default_path()),
                        "update_state.json")


def read_state(path=None):
    path = path or default_state_path()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def write_state(revision, path=None):
    """Atomically remember the revision installed from an archive."""
    if not isinstance(revision, str) or not revision.strip():
        return False
    path = path or default_state_path()
    payload = {
        "revision": revision.strip(),
        "installed_at": int(time.time()),
    }
    parent = os.path.dirname(path)
    tmp = path + ".tmp"
    try:
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=1, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False


def _git_available(root):
    return os.path.exists(os.path.join(root, ".git")) and bool(shutil.which("git"))


def _git(args, root, timeout=60):
    env = os.environ.copy()
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    try:
        proc = subprocess.run(
            ["git", *args], cwd=root, env=env, capture_output=True, text=True,
            timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpdateError(f"git {args[0]} failed: {exc}") from exc
    if proc.returncode != 0:
        lines = (proc.stderr or proc.stdout or "").strip().splitlines()
        detail = lines[-1] if lines else f"exit code {proc.returncode}"
        raise UpdateError(f"git {args[0]} failed: {detail}")
    return proc.stdout.strip()


def _git_succeeds(args, root, timeout=60):
    try:
        _git(args, root, timeout=timeout)
        return True
    except UpdateError:
        return False


def installed_revision(root=None, state_path=None):
    """Return the git HEAD or the recorded archive revision, if known."""
    root = root or app_root()
    if _git_available(root):
        try:
            return _git(["rev-parse", "HEAD"], root)
        except UpdateError:
            pass
    revision = read_state(state_path).get("revision")
    return revision.strip() if isinstance(revision, str) else ""


def _github_url(repo=None, branch=None):
    repo = repo or UPDATE_REPO
    branch = branch or UPDATE_BRANCH
    return f"{GITHUB_API}/repos/{repo}/commits/{branch}"


def _http_json(url, timeout=REQUEST_TIMEOUT):
    request = urllib.request.Request(
        url, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
        })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raise UpdateError(f"GitHub returned HTTP {exc.code}.") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        raise UpdateError(f"Could not reach GitHub: {reason}") from exc
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UpdateError("GitHub returned an invalid response.") from exc


def _download_file(url, destination, progress=None, timeout=DOWNLOAD_TIMEOUT):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            length = response.headers.get("Content-Length")
            total = int(length) if length and str(length).isdigit() else 0
            done = 0
            with open(destination, "wb") as out:
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if progress is not None:
                        progress(done, total)
    except urllib.error.HTTPError as exc:
        raise UpdateError(f"Update download failed with HTTP {exc.code}.") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        try:
            if os.path.exists(destination):
                os.remove(destination)
        except OSError:
            pass
        reason = getattr(exc, "reason", exc)
        raise UpdateError(f"Could not download the update: {reason}") from exc


def _check_git(root, timeout=REQUEST_TIMEOUT):
    current = _git(["rev-parse", "HEAD"], root)
    _git(["remote", "get-url", "origin"], root)
    _git(["fetch", "--quiet", "origin", f"refs/heads/{UPDATE_BRANCH}"],
         root, timeout=max(30, timeout))
    latest = _git(["rev-parse", "FETCH_HEAD"], root)
    if latest == current:
        return UpdateInfo(False, current, latest, source="git",
                          html_url=f"https://github.com/{UPDATE_REPO}")
    if not _git_succeeds(["merge-base", "--is-ancestor", current, latest], root):
        if _git_succeeds(["merge-base", "--is-ancestor", latest, current], root):
            return UpdateInfo(False, current, latest, source="git",
                              html_url=f"https://github.com/{UPDATE_REPO}")
        raise UpdateError(
            "The PlexiSign folder has diverged from the update branch and "
            "cannot be updated automatically.")
    try:
        message = _git(["log", "-1", "--format=%s", latest], root)
    except UpdateError:
        message = ""
    return UpdateInfo(
        True, current, latest, source="git", message=message,
        html_url=f"https://github.com/{UPDATE_REPO}/commit/{latest}")


def _check_github(root, timeout=REQUEST_TIMEOUT, state_path=None):
    data = _http_json(_github_url(), timeout=timeout)
    if not isinstance(data, dict):
        raise UpdateError("GitHub returned an unexpected response.")
    latest = data.get("sha")
    if not isinstance(latest, str) or not latest.strip():
        raise UpdateError("GitHub did not report the latest revision.")
    latest = latest.strip()
    commit = data.get("commit") if isinstance(data.get("commit"), dict) else {}
    message = commit.get("message") or ""
    message = message.splitlines()[0].strip() if isinstance(message, str) else ""
    current = installed_revision(root, state_path=state_path) or __version__
    html_url = data.get("html_url") or f"https://github.com/{UPDATE_REPO}"
    download_url = f"https://github.com/{UPDATE_REPO}/archive/{latest}.tar.gz"
    return UpdateInfo(latest != current, current, latest, source="github",
                      message=message, download_url=download_url,
                      html_url=html_url)


def check_for_update(root=None, timeout=REQUEST_TIMEOUT, state_path=None):
    """Return an :class:`UpdateInfo` describing whether an update is available."""
    root = root or app_root()
    if _git_available(root):
        return _check_git(root, timeout=timeout)
    return _check_github(root, timeout=timeout, state_path=state_path)


def _clear_pycache(root):
    package = os.path.join(root, "plexisign")
    if not os.path.isdir(package):
        return
    for dirpath, dirnames, _filenames in os.walk(package):
        for name in list(dirnames):
            if name == "__pycache__":
                shutil.rmtree(os.path.join(dirpath, name), ignore_errors=True)
                dirnames.remove(name)


def _install_git(info, root, progress=None):
    current = _git(["rev-parse", "HEAD"], root)
    status = _git(["status", "--porcelain", "--untracked-files=no"], root)
    if status:
        raise UpdateError(
            "Cannot install the update automatically because the PlexiSign "
            "folder has uncommitted changes. Save or commit them and try again.")
    _git(["fetch", "--quiet", "origin", f"refs/heads/{UPDATE_BRANCH}"],
         root, timeout=120)
    latest = _git(["rev-parse", "FETCH_HEAD"], root)
    if latest == current:
        return dataclasses.replace(info, available=False, current=current,
                                   latest=latest)
    if not _git_succeeds(["merge-base", "--is-ancestor", current, latest], root):
        raise UpdateError(
            "The PlexiSign folder has diverged from the update branch and "
            "cannot be updated automatically.")
    _git(["merge", "--ff-only", "--quiet", latest], root, timeout=120)
    installed = _git(["rev-parse", "HEAD"], root)
    if installed != latest:
        raise UpdateError("The update did not fast-forward cleanly.")
    _clear_pycache(root)
    if progress is not None:
        progress(1, 1)
    return dataclasses.replace(info, current=current, latest=latest,
                               available=True)


def _safe_extract_tar(archive_path, destination):
    dest_real = os.path.realpath(destination)
    try:
        with tarfile.open(archive_path, "r:*") as archive:
            for member in archive.getmembers():
                name = member.name
                if not name or name.startswith("/") or os.path.isabs(name):
                    raise UpdateError("The update archive contains an unsafe path.")
                if os.path.splitdrive(name)[0]:
                    raise UpdateError("The update archive contains an unsafe path.")
                normalized = os.path.normpath(name)
                if normalized == ".." or normalized.startswith(".." + os.sep):
                    raise UpdateError("The update archive contains an unsafe path.")
                target = os.path.realpath(os.path.join(dest_real, normalized))
                if os.path.commonpath([dest_real, target]) != dest_real:
                    raise UpdateError("The update archive contains an unsafe path.")
                if member.issym() or member.islnk() or member.isdev():
                    raise UpdateError("The update archive contains unsupported links.")
                if member.isdir():
                    os.makedirs(target, exist_ok=True)
                    continue
                if not member.isfile():
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                source = archive.extractfile(member)
                if source is None:
                    raise UpdateError("The update archive could not be read.")
                with source, open(target, "wb") as out:
                    shutil.copyfileobj(source, out)
                os.chmod(target, member.mode & 0o777)
    except UpdateError:
        raise
    except (tarfile.TarError, OSError, ValueError) as exc:
        raise UpdateError(f"Could not unpack the update: {exc}") from exc


def _copy_tree_atomic(source, root):
    backup_dir = tempfile.mkdtemp(prefix="plexisign-backup-")
    written = []
    try:
        for dirpath, dirnames, filenames in os.walk(source):
            dirnames[:] = [name for name in dirnames
                           if name not in (".git", ".venv", "__pycache__")]
            for filename in filenames:
                source_path = os.path.join(dirpath, filename)
                relative = os.path.relpath(source_path, source)
                if relative.startswith(".."):
                    raise UpdateError("The update contains an unsafe path.")
                target = os.path.join(root, relative)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                backup = None
                if os.path.exists(target):
                    if os.path.isdir(target):
                        raise UpdateError(
                            f"Cannot replace directory {relative} with an update file.")
                    backup = os.path.join(backup_dir, relative)
                    os.makedirs(os.path.dirname(backup), exist_ok=True)
                    shutil.copy2(target, backup)
                temporary = target + ".plexisign-update-tmp"
                shutil.copy2(source_path, temporary)
                os.replace(temporary, target)
                written.append((target, backup))
    except Exception as exc:
        for target, backup in reversed(written):
            try:
                if backup is not None:
                    shutil.copy2(backup, target)
                elif os.path.exists(target):
                    os.remove(target)
            except OSError:
                pass
        if isinstance(exc, UpdateError):
            raise
        raise UpdateError(f"Could not install the update: {exc}") from exc
    finally:
        shutil.rmtree(backup_dir, ignore_errors=True)


def _install_archive(info, root, state_path=None, progress=None):
    if not info.latest:
        raise UpdateError("No update revision was specified.")
    url = info.download_url or (
        f"https://github.com/{UPDATE_REPO}/archive/{info.latest}.tar.gz")
    with tempfile.TemporaryDirectory(prefix="plexisign-update-") as temp_dir:
        archive_path = os.path.join(temp_dir, "update.tar.gz")
        _download_file(url, archive_path, progress=progress)
        extract_dir = os.path.join(temp_dir, "extract")
        os.makedirs(extract_dir, exist_ok=True)
        _safe_extract_tar(archive_path, extract_dir)
        entries = [os.path.join(extract_dir, name)
                   for name in os.listdir(extract_dir)
                   if not name.startswith("__MACOSX")]
        if len(entries) == 1 and os.path.isdir(entries[0]):
            source = entries[0]
        else:
            source = extract_dir
        for required in ("run.py", os.path.join("plexisign", "__init__.py")):
            if not os.path.isfile(os.path.join(source, required)):
                raise UpdateError(
                    "The downloaded update is missing PlexiSign files and was not installed.")
        _copy_tree_atomic(source, root)
        write_state(info.latest, state_path)
        _clear_pycache(root)
        return dataclasses.replace(info, available=True)


def install_update(info, root=None, state_path=None, progress=None):
    """Download and install the update described by ``info``."""
    root = root or app_root()
    if not info.available:
        return info
    if _git_available(root):
        return _install_git(info, root, progress=progress)
    return _install_archive(info, root, state_path=state_path, progress=progress)


def restart_command(root=None, open_path=None, python=None):
    """Build the command used to launch a fresh PlexiSign process."""
    root = root or app_root()
    executable = python or sys.executable or "python3"
    command = [executable, os.path.join(root, "run.py")]
    if open_path and os.path.isfile(open_path):
        command.append(open_path)
    return command
