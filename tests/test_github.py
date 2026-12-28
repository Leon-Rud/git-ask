import base64
import logging
import os
import subprocess

import pytest

from app.errors import InvalidInputError, RepoTooLargeError, UserFacingError
from app.services import github

TOKEN = "ghp_exampletoken123"
TOKEN_B64 = base64.b64encode(f"x-access-token:{TOKEN}".encode()).decode()


@pytest.fixture
def logs(caplog):
    # works whether or not the app logger propagates
    github.log.addHandler(caplog.handler)
    caplog.set_level(logging.DEBUG, logger=github.log.name)
    yield caplog
    github.log.removeHandler(caplog.handler)


@pytest.fixture
def repo_with_links(tmp_path):
    """A real git repo with one normal file and symlinks that leave the repo."""
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET-VALUE")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "inner.md").write_text("TOP-SECRET-VALUE")

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "main.py").write_text("print('hello')\n")
    (repo / "notes.txt").symlink_to(secret)
    (repo / "relative.md").symlink_to("../secret.txt")
    (repo / "docs").symlink_to(outside)
    (repo / "broken.txt").symlink_to("/does/not/exist")

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                       cwd=repo, check=True, capture_output=True)
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "init")
    return repo


@pytest.fixture
def fake_git(monkeypatch):
    """Record the git call instead of running it. Set .error to make it fail."""
    class Fake:
        error = None

        def __call__(self, cmd, **kwargs):
            self.cmd, self.env = cmd, kwargs["env"]
            if self.error:
                raise self.error
    fake = Fake()
    monkeypatch.setattr(github.subprocess, "run", fake)
    return fake


# --- collecting files ---

def test_collect_skips_symlinks(repo_with_links):
    files = github.collect_files(str(repo_with_links))
    assert [f["path"] for f in files] == ["main.py"]


def test_collect_skips_special_files(tmp_path):
    os.mkfifo(tmp_path / "pipe.txt")  # opening this would block forever
    (tmp_path / "a.py").write_text("x = 1")
    assert [f["path"] for f in github.collect_files(str(tmp_path))] == ["a.py"]


def test_safe_file_check_needs_the_real_path_inside_the_repo(tmp_path):
    (tmp_path / "repo").mkdir()
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "a.txt").write_text("x")
    (tmp_path / "repo" / "link").symlink_to(tmp_path / "outside")
    root = str(tmp_path / "repo")
    assert not github._is_safe_file(os.path.join(root, "link", "a.txt"), root)


def test_clone_checks_symlinks_out_as_plain_text(repo_with_links):
    path = github.clone_repo(f"file://{repo_with_links}")
    try:
        assert not os.path.islink(os.path.join(path, "notes.txt"))
        contents = [f["content"] for f in github.collect_files(path)]
        assert "print('hello')\n" in contents
        assert not any("TOP-SECRET-VALUE" in c for c in contents)
    finally:
        github.cleanup_repo(path)


def test_collect_limits_number_of_files(tmp_path, monkeypatch):
    monkeypatch.setattr(github, "MAX_FILES", 3)
    for i in range(3):
        (tmp_path / f"{i}.py").write_text("x = 1")
    assert len(github.collect_files(str(tmp_path))) == 3
    (tmp_path / "3.py").write_text("x = 1")
    with pytest.raises(RepoTooLargeError):
        github.collect_files(str(tmp_path))


def test_collect_limits_total_size(tmp_path, monkeypatch):
    monkeypatch.setattr(github, "MAX_TOTAL_BYTES", 100)
    (tmp_path / "a.py").write_text("x" * 100)
    assert len(github.collect_files(str(tmp_path))) == 1
    (tmp_path / "b.py").write_text("x")
    with pytest.raises(RepoTooLargeError):
        github.collect_files(str(tmp_path))


# --- token handling ---

def test_token_is_passed_only_through_the_environment(fake_git, logs):
    path = github.clone_repo("https://github.com/owner/repo", token=f" {TOKEN}\n")
    github.cleanup_repo(path)

    argv = " ".join(fake_git.cmd)
    assert TOKEN not in argv and TOKEN_B64 not in argv
    assert TOKEN not in logs.text and TOKEN_B64 not in logs.text

    n = int(fake_git.env["GIT_CONFIG_COUNT"]) - 1
    assert fake_git.env[f"GIT_CONFIG_KEY_{n}"] == "http.https://github.com/.extraheader"
    assert fake_git.env[f"GIT_CONFIG_VALUE_{n}"] == f"Authorization: Basic {TOKEN_B64}"


def test_git_reads_the_auth_header_from_the_environment():
    """Ask the real git, so a typo in the variable names would show."""
    def header_for(url):
        return subprocess.run(["git", "config", "--get-urlmatch", "http.extraheader", url],
                              env=github._git_env(TOKEN), capture_output=True, text=True).stdout.strip()
    assert header_for("https://github.com/owner/repo") == f"Authorization: Basic {TOKEN_B64}"
    assert header_for("https://example.com/owner/repo") == ""


def test_token_is_not_saved_in_the_clone(repo_with_links):
    path = github.clone_repo(f"file://{repo_with_links}", token=TOKEN)
    try:
        with open(os.path.join(path, ".git", "config")) as f:
            config = f.read()
        assert TOKEN not in config and TOKEN_B64 not in config
    finally:
        github.cleanup_repo(path)


def test_git_config_already_in_the_environment_is_kept(monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "http.proxy")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "http://proxy")
    env = github._git_env(TOKEN)
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert env["GIT_CONFIG_KEY_0"] == "http.proxy"
    assert "GIT_CONFIG_VALUE_1" in env


@pytest.mark.parametrize("token", ["abc def", "abc\ndef", "abc\r\nX-Other: 1", "abc\x00", "t\u00f6ken", "x" * 501])
def test_bad_tokens_are_rejected(token, fake_git):
    with pytest.raises(InvalidInputError):
        github.clone_repo("https://github.com/owner/repo", token=token)
    assert not hasattr(fake_git, "cmd")


@pytest.mark.parametrize("token", [None, "", "  "])
def test_no_token_means_no_auth_header(token, fake_git, monkeypatch):
    monkeypatch.delenv("GIT_CONFIG_COUNT", raising=False)
    github.cleanup_repo(github.clone_repo("https://github.com/owner/repo", token=token))
    assert "GIT_CONFIG_COUNT" not in fake_git.env


def test_git_never_prompts_and_url_is_not_an_option(fake_git):
    github.cleanup_repo(github.clone_repo("https://github.com/owner/repo"))
    assert fake_git.env["GIT_TERMINAL_PROMPT"] == "0"
    assert fake_git.env["GIT_ASKPASS"] == ""
    assert fake_git.env["GIT_LFS_SKIP_SMUDGE"] == "1"
    assert "--no-tags" in fake_git.cmd
    assert fake_git.cmd[-3:-1] == ["--", "https://github.com/owner/repo"]


@pytest.mark.parametrize("code", [1, 128])
def test_clone_errors_hide_details_and_redact_the_token(code, fake_git, logs, tmp_path, monkeypatch):
    monkeypatch.setattr(github.tempfile, "tempdir", str(tmp_path))
    fake_git.error = subprocess.CalledProcessError(
        code, "git", stderr=f"fatal: internal.host said no to {TOKEN} / {TOKEN_B64}")
    with pytest.raises(UserFacingError) as e:
        github.clone_repo("https://github.com/owner/repo", token=TOKEN)
    assert "internal.host" not in str(e.value) and TOKEN not in str(e.value)
    assert "internal.host" in logs.text
    assert TOKEN not in logs.text and TOKEN_B64 not in logs.text
    assert os.listdir(tmp_path) == []


@pytest.mark.parametrize("error", [subprocess.TimeoutExpired("git", 1), FileNotFoundError("git")])
def test_temp_folder_is_removed_when_git_cannot_run(error, fake_git, tmp_path, monkeypatch):
    monkeypatch.setattr(github.tempfile, "tempdir", str(tmp_path))
    fake_git.error = error
    with pytest.raises((UserFacingError, FileNotFoundError)):
        github.clone_repo("https://github.com/owner/repo")
    assert os.listdir(tmp_path) == []
