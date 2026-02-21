import re
from app.logger import log
from app.services.github import CODE_EXTENSIONS


# Patterns that indicate the start of a new code block
CODE_BLOCK_PATTERNS = {
    ".py": r"^(class |def |async def )",
    ".js": r"^(function |class |export )",
    ".ts": r"^(function |class |export |interface |type \w+ =)",
    ".jsx": r"^(function |class |export )",
    ".tsx": r"^(function |class |export |interface |type \w+ =)",
    ".java": r"^(\s*public |private |protected |static |class |interface )",
    ".go": r"^(func |type )",
    ".rs": r"^(fn |pub fn |impl |struct |enum |trait )",
    ".rb": r"^(def |class |module )",
    ".php": r"^(function |class |public |private |protected )",
}

# fallback line count for languages without regex patterns
FALLBACK_CHUNK_SIZE = 60
MIN_CHUNK_LINES = 5
# nomic-embed-text has 8192 token limit — keep chunks well under that
MAX_CHUNK_CHARS = 2000


def chunk_files(files: list[dict]) -> list[dict]:
    """Take collected files and split them into chunks for embedding."""

    log.info(f"Chunking {len(files)} files")
    all_chunks = []

    for file_info in files:
        ext = file_info["extension"]
        content = file_info["content"]
        path = file_info["path"]

        if ext in CODE_EXTENSIONS:
            chunks = chunk_code(content, path, ext)
        else:
            chunks = chunk_text(content, path, ext)

        all_chunks.extend(chunks)

    log.info(f"Created {len(all_chunks)} chunks total")
    return all_chunks


def chunk_code(content: str, file_path: str, ext: str) -> list[dict]:
    """Split code files by function/class boundaries."""

    lines = content.split("\n")
    pattern = CODE_BLOCK_PATTERNS.get(ext)

    # if we don't have a pattern for this language, fall back to fixed-size
    if not pattern:
        return chunk_by_lines(lines, file_path, ext)

    chunks = []
    current_chunk_lines = []
    chunk_start = 1  # 1-indexed line numbers

    for i, line in enumerate(lines):
        # check if this line starts a new block
        if re.match(pattern, line) and current_chunk_lines:
            # save the current chunk
            chunk = make_chunk(current_chunk_lines, file_path, ext, chunk_start)
            if chunk:
                _append_chunk(chunks, chunk)
            current_chunk_lines = [line]
            chunk_start = i + 1
        else:
            current_chunk_lines.append(line)

    # last chunk
    if current_chunk_lines:
        chunk = make_chunk(current_chunk_lines, file_path, ext, chunk_start)
        if chunk:
            _append_chunk(chunks, chunk)

    # if regex didn't split anything useful, fall back
    if len(chunks) <= 1 and len(lines) > FALLBACK_CHUNK_SIZE:
        return chunk_by_lines(lines, file_path, ext)

    return chunks


def chunk_text(content: str, file_path: str, ext: str) -> list[dict]:
    """Split text/doc files by headings or double newlines."""

    # for markdown, split on headings
    if ext == ".md":
        sections = re.split(r"\n(?=#{1,3} )", content)
    else:
        # for other text files, split on double newlines (paragraphs)
        sections = re.split(r"\n\n+", content)

    chunks = []
    line_num = 1

    for section in sections:
        section = section.strip()
        if not section:
            continue

        section_lines = section.split("\n")
        chunk = make_chunk(section_lines, file_path, ext, line_num)
        if chunk:
            _append_chunk(chunks, chunk)

        # track line position (section lines + the blank lines between)
        line_num += len(section_lines) + 1

    # if nothing got split, just return the whole file as one chunk
    if not chunks and content.strip():
        chunk = make_chunk(content.split("\n"), file_path, ext, 1)
        if chunk:
            _append_chunk(chunks, chunk)

    return chunks


def chunk_by_lines(lines: list[str], file_path: str, ext: str) -> list[dict]:
    """Fallback: split into fixed-size line chunks."""

    chunks = []
    for row in range(0, len(lines), FALLBACK_CHUNK_SIZE):
        chunk_lines = lines[row:row + FALLBACK_CHUNK_SIZE]
        chunk = make_chunk(chunk_lines, file_path, ext, row + 1)
        if chunk:
            _append_chunk(chunks, chunk)

    return chunks


def _append_chunk(chunks: list, chunk):
    """Append a chunk or list of sub-chunks to the chunks list."""
    if isinstance(chunk, list):
        chunks.extend(chunk)
    else:
        chunks.append(chunk)


def make_chunk(lines: list[str], file_path: str, ext: str, start_line: int) -> dict | list[dict] | None:
    """Create a chunk dict from lines, skipping if too small/empty."""

    text = "\n".join(lines).strip()
    if not text:
        return None

    line_count = len(lines)

    # skip chunks that are both very short AND have barely any text
    if line_count < MIN_CHUNK_LINES and len(text) < 20:
        return None

    # if the chunk is too long for the embedding model, split it
    if len(text) > MAX_CHUNK_CHARS:
        return _split_oversized(lines, file_path, ext, start_line)

    return {
        "content": text,
        "file_path": file_path,
        "extension": ext,
        "start_line": start_line,
        "end_line": start_line + line_count - 1,
    }


def _split_oversized(lines, file_path, ext, start_line):
    """Break an oversized chunk into smaller pieces that fit the embedding model."""
    sub_chunks = []
    for row in range(0, len(lines), FALLBACK_CHUNK_SIZE):
        sub_lines = lines[row:row + FALLBACK_CHUNK_SIZE]
        text = "\n".join(sub_lines).strip()
        if text:
            sub_chunks.append({
                "content": text,
                "file_path": file_path,
                "extension": ext,
                "start_line": start_line + row,
                "end_line": start_line + row + len(sub_lines) - 1,
            })
    return sub_chunks
