import base64
import os
import re
import shutil
import stat
import tempfile
import subprocess

from app.errors import InvalidInputError, RepoTooLargeError, UserFacingError
from app.logger import log

CLONE_TIMEOUT = 120  # seconds


def clean_token(token: str | None) -> str | None:
    """Trim the token and refuse one that can't be a real token."""
    token = (token or "").strip()
    if not token:
        return None
    # printable ASCII only: no spaces, line breaks or control characters
    if len(token) > 500 or not re.fullmatch(r"[\x21-\x7e]+", token):
        raise InvalidInputError("The access token contains invalid characters")
    return token


def _basic_auth(token: str) -> str:
    return base64.b64encode(f"x-access-token:{token}".encode()).decode()


def _git_env(token: str | None) -> dict:
    """Environment for git: never prompt, and carry the token if there is one.

    The token goes through the environment (Git 2.31+) rather than the URL,
    so it isn't in the process list or in the clone's .git/config.
    """
    env = os.environ.copy()
    env.update({
        "GIT_TERMINAL_PROMPT": "0",  # fail instead of waiting for a login
        "GIT_ASKPASS": "",
        "GIT_LFS_SKIP_SMUDGE": "1",
    })
    if token:
        n = int(env.get("GIT_CONFIG_COUNT") or 0)
        env.update({
            "GIT_CONFIG_COUNT": str(n + 1),
            f"GIT_CONFIG_KEY_{n}": "http.https://github.com/.extraheader",
            f"GIT_CONFIG_VALUE_{n}": f"Authorization: Basic {_basic_auth(token)}",
        })
    return env


def _redact(text: str, token: str | None) -> str:
    if token:
        text = text.replace(token, "[token]").replace(_basic_auth(token), "[token]")
    return text


def clone_repo(repo_url: str, token: str | None = None) -> str:
    """Clone a GitHub repo to a temp directory and return the path."""

    token = clean_token(token)
    log.info(f"Cloning repo: {repo_url}")

    tmp_dir = tempfile.mkdtemp(prefix="git-ask-")

    try:
        subprocess.run(
            [
                # check symlinks out as plain text files, so they can't point anywhere
                "git", "-c", "core.symlinks=false",
                "clone", "--depth", "1", "--no-tags", "--", repo_url, tmp_dir,
            ],
            capture_output=True,
            text=True,
            errors="replace",
            check=True,
            timeout=CLONE_TIMEOUT,
            env=_git_env(token),
        )

    except subprocess.CalledProcessError as e:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        stderr = _redact(e.stderr.strip(), token)
        log.error(f"Clone failed: {stderr}")
        if "not found" in stderr.lower() or e.returncode == 128:
            raise UserFacingError("Repository not found. Check the URL and make sure the repo exists. For private repos, provide an access token.") from None
        raise UserFacingError("Failed to clone the repository. See the server log for details.") from None

    except subprocess.TimeoutExpired:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        log.error(f"Clone timed out after {CLONE_TIMEOUT} seconds")
        raise UserFacingError(f"Clone timed out after {CLONE_TIMEOUT} seconds") from None

    except Exception:
        # e.g. git isn't installed
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise

    log.info(f"Cloned to {tmp_dir}")
    return tmp_dir


# File extensions we care about
CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".go", ".rs",
    ".cpp", ".c", ".h", ".cs", ".rb", ".php", ".swift", ".kt",
}

DOC_EXTENSIONS = {".md", ".txt", ".rst", ".yaml", ".yml", ".json", ".toml", ".cfg", ".ini"}

ALLOWED_EXTENSIONS = CODE_EXTENSIONS | DOC_EXTENSIONS

SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv",
    "dist", "build", ".next", ".cache", "vendor",
}

MAX_FILE_SIZE = 100_000  # 100KB

# limits for a whole repo, counting only the files we would index
MAX_FILES = 5_000
MAX_TOTAL_BYTES = 25_000_000  # 25MB


def _is_safe_file(filepath: str, repo_root: str) -> bool:
    """True for a regular file that really lives inside the repo.

    A symlink in a cloned repo could point at any file on this machine.
    """
    if not stat.S_ISREG(os.lstat(filepath).st_mode):
        return False
    real_path = os.path.realpath(filepath)
    return os.path.commonpath([repo_root, real_path]) == repo_root


def collect_files(repo_path: str) -> list[dict]:
    """go through the repo and collect relevant files with their content."""

    log.info(f"Collecting files from {repo_path}")
    repo_root = os.path.realpath(repo_path)
    files = []
    total_bytes = 0

    for root, dirs, filenames in os.walk(repo_path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]

        for fname in filenames:
            ext = os.path.splitext(fname)[1].lower()
            if ext not in ALLOWED_EXTENSIONS:
                continue

            filepath = os.path.join(root, fname)
            rel_path = os.path.relpath(filepath, repo_path)

            try:
                if not _is_safe_file(filepath, repo_root):
                    log.debug(f"Skipping link or special file: {rel_path}")
                    continue
                size = os.path.getsize(filepath)
                if size > MAX_FILE_SIZE:
                    log.debug(f"Skipping large file: {rel_path}")
                    continue
            except OSError:
                continue

            try:
                with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
            except (OSError, UnicodeDecodeError):
                continue

            if not content.strip():
                continue

            total_bytes += size
            if len(files) >= MAX_FILES or total_bytes > MAX_TOTAL_BYTES:
                raise RepoTooLargeError(
                    f"Repository is too large. The limit is {MAX_FILES:,} files "
                    f"or {MAX_TOTAL_BYTES // 1_000_000} MB of code and docs."
                )

            files.append({
                "path": rel_path,
                "content": content,
                "extension": ext,
            })

    log.info(f"Collected {len(files)} files")
    return files


def cleanup_repo(repo_path: str):
    """Remove the cloned repo directory."""
    shutil.rmtree(repo_path, ignore_errors=True)
    log.info(f"Cleaned up {repo_path}")
