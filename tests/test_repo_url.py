import pytest

from app.errors import InvalidInputError
from app.services.repo_url import collection_name, is_valid_collection_name, parse_repo_url


@pytest.mark.parametrize("url, expected", [
    ("https://github.com/Leon-Rud/git-ask", ("Leon-Rud", "git-ask")),
    ("  https://github.com/owner/repo/  ", ("owner", "repo")),
    ("https://github.com/owner/repo.git", ("owner", "repo")),
    ("https://github.com/owner/repo.git/", ("owner", "repo")),
    ("https://github.com/owner/repo/tree/main/src/app", ("owner", "repo")),
    ("https://github.com/vercel/next.js", ("vercel", "next.js")),
    ("https://github.com/vercel/next.js.git", ("vercel", "next.js")),
    ("https://github.com/owner/.github", ("owner", ".github")),
    ("https://github.com/user_company/repo", ("user_company", "repo")),
])
def test_parse_accepts_github_urls(url, expected):
    assert parse_repo_url(url) == expected


@pytest.mark.parametrize("url", [
    "",
    "not-a-url",
    "http://github.com/owner/repo",
    "https://github.com.example.com/owner/repo",
    "https://github.com@example.com/owner/repo",
    "https://example.com/https://github.com/owner/repo",
    "https://user:pass@github.com/owner/repo",
    "https://github.com/",
    "https://github.com/owner",
    "https://github.com/owner/",
    "https://github.com//repo",
    "https://github.com/owner/..",
    "https://github.com/owner/.git",
    "https://github.com/../repo",
    "https://github.com/-owner/repo",
    "https://github.com/owner-/repo",
    "https://github.com/own--er/repo",
    "https://github.com/owner/repo/issues/1",
    "https://github.com/owner/repo?x=1",
    "https://github.com/owner/repo --upload-pack=x",
    "https://github.com/owner/repo\nhttps://github.com/a/b",
])
def test_parse_rejects_everything_else(url):
    with pytest.raises(InvalidInputError):
        parse_repo_url(url)


def test_collection_names_do_not_collide():
    assert collection_name("a-b", "c") == "a-b--c"
    assert collection_name("a", "b-c") == "a--b-c"
    assert collection_name("a", "-b") != collection_name("a", "b")


@pytest.mark.parametrize("owner, repo", [
    ("vercel", "next.js"),
    ("a", "b"),
    ("owner", "repo-"),
    ("owner", "_"),
    ("owner", "a..b"),
    ("owner", ".github"),
    ("o" * 39, "r" * 100),
])
def test_collection_names_are_valid_for_chromadb(owner, repo):
    name = collection_name(owner, repo)
    assert is_valid_collection_name(name)
    assert len(name) <= 63
    assert name.startswith(f"{owner}--")


def test_shortened_names_stay_different():
    a, b = collection_name("owner", "r" * 99 + "a"), collection_name("owner", "r" * 99 + "b")
    assert a != b
    assert collection_name("owner", "repo-") != collection_name("owner", "repo_")


def test_names_saved_by_older_versions_are_still_valid():
    assert is_valid_collection_name("Leon-Rud-git-ask")
