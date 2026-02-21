from app.services.chunker import chunk_code, chunk_text, chunk_by_lines, make_chunk


def test_make_chunk_returns_dict():
    result = make_chunk(["def hello():", "    return 'hi'"], "main.py", ".py", 1)
    assert result is not None
    assert result["file_path"] == "main.py"
    assert result["start_line"] == 1
    assert result["end_line"] == 2
    assert "def hello" in result["content"]


def test_make_chunk_skips_empty():
    result = make_chunk(["", "  ", ""], "main.py", ".py", 1)
    assert result is None


def test_make_chunk_skips_tiny():
    result = make_chunk(["x = 1"], "main.py", ".py", 1)
    assert result is None


def test_chunk_code_splits_on_functions():
    code = (
        "import os\nimport sys\nimport re\n\n"
        "def foo():\n    x = 1\n    y = 2\n    z = 3\n    return x + y + z\n\n"
        "def bar():\n    a = 10\n    b = 20\n    c = 30\n    return a + b + c\n"
    )
    chunks = chunk_code(code, "app.py", ".py")
    assert len(chunks) == 3  # imports block + foo + bar
    assert "import" in chunks[0]["content"]
    assert "foo" in chunks[1]["content"]
    assert "bar" in chunks[2]["content"]


def test_chunk_code_single_function():
    code = "def only_one():\n    x = 1\n    return x\n"
    chunks = chunk_code(code, "app.py", ".py")
    assert len(chunks) == 1


def test_chunk_text_splits_markdown():
    md = "# Intro\nSome text here.\n\n## Details\nMore stuff here.\n"
    chunks = chunk_text(md, "README.md", ".md")
    assert len(chunks) == 2


def test_chunk_by_lines_fixed_size():
    lines = [f"line {i}" for i in range(120)]
    chunks = chunk_by_lines(lines, "big.txt", ".txt")
    assert len(chunks) == 2  # 60 + 60
