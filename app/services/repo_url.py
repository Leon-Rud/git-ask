import hashlib
import re

from app.errors import InvalidInputError

# https://github.com/owner/repo, with an optional .git, trailing slash or
# /tree/branch/path tail (what you get when copying from the browser)
_REPO_URL = re.compile(
    r"https://github\.com/"
    r"(?P<owner>[A-Za-z0-9][A-Za-z0-9_-]{0,38})/"
    r"(?P<repo>[A-Za-z0-9._-]{1,100}?)"
    r"(?:\.git)?/?(?:/tree/[^\s?#]*)?"
)

# ChromaDB collection names: 3-512 characters, but older versions stop at 63.
# Existing names from older versions of this app also fit this pattern.
_COLLECTION_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{1,510}[A-Za-z0-9]")
MAX_NEW_NAME = 63


def parse_repo_url(repo_url: str) -> tuple[str, str]:
    """Return (owner, repo) from a GitHub HTTPS URL, or raise InvalidInputError."""
    url = repo_url.strip()
    if not url.startswith("https://github.com/"):
        raise InvalidInputError("Only GitHub HTTPS URLs are supported")

    match = _REPO_URL.fullmatch(url)
    if match:
        owner, repo = match["owner"], match["repo"]
        # GitHub owners can't contain "--" or end with "-"
        if "--" not in owner and not owner.endswith("-") and repo not in (".", "..", ".git"):
            return owner, repo

    raise InvalidInputError(
        "Couldn't read that GitHub URL. Use the form https://github.com/owner/repo"
    )


def is_valid_collection_name(name: str) -> bool:
    return bool(_COLLECTION_NAME.fullmatch(name)) and ".." not in name


def collection_name(owner: str, repo: str) -> str:
    """Name of the ChromaDB collection that holds a repo.

    Owner and repo are joined with "--". Owners can't contain it, so two
    different repos never share a collection. A single "-" would mix up
    a-b/c and a/b-c. Names ChromaDB wouldn't accept get a short hash.
    """
    name = f"{owner}--{repo}"
    if len(name) <= MAX_NEW_NAME and is_valid_collection_name(name):
        return name

    digest = hashlib.sha256(name.encode()).hexdigest()[:10]
    room = MAX_NEW_NAME - len(owner) - len("--") - len("-") - len(digest)
    readable = re.sub(r"\.{2,}", ".", repo)[:room].rstrip("._-")
    return f"{owner}--{readable}-{digest}" if readable else f"{owner}--{digest}"
