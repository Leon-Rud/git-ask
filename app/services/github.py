import os
import shutil
import tempfile
import subprocess

from app.logger import log


def clone_repo(repo_url: str, token: str = None) -> str:
    """Clone a GitHub repo to a temp directory and return the path."""

    log.info(f"Cloning repo: {repo_url}")

    if token:
        url = repo_url.replace("https://", f"https://{token}@")
    else:
        url = repo_url

    tmp_dir = tempfile.mkdtemp(prefix="git-ask-")

    try:
        subprocess.run(
            ["git", "clone", "--depth", "1", url, tmp_dir],
            capture_output=True,
            text=True,
            check=True,
            timeout=120,
        )

    except subprocess.CalledProcessError as e:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        stderr = e.stderr.strip()
        log.error(f"Clone failed: {stderr}")
        if "not found" in stderr.lower() or e.returncode == 128:
            raise RuntimeError(f"Repository not found. Check the URL and make sure the repo exists. For private repos, provide an access token.")
        raise RuntimeError(f"Failed to clone repo: {stderr}")

    except subprocess.TimeoutExpired:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        log.error("Clone timed out after 120 seconds")
        raise RuntimeError("Clone timed out after 120 seconds")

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


def collect_files(repo_path: str) -> list[dict]:
    """go through the repo and collect relevant files with their content."""

    log.info(f"Collecting files from {repo_path}")
    files = []

    for root, dirs, filenames in os.walk(repo_path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]

        for fname in filenames:
            ext = os.path.splitext(fname)[1].lower()
            if ext not in ALLOWED_EXTENSIONS:
                continue

            filepath = os.path.join(root, fname)
            rel_path = os.path.relpath(filepath, repo_path)

            try:
                if os.path.getsize(filepath) > MAX_FILE_SIZE:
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
