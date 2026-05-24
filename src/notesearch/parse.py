"""Parse markdown and neorg files into header-based chunks."""

import re
from typing import List, Dict
from pathlib import Path


def parse_file(file_path: str) -> List[Dict]:
    """
    Parse a file (markdown or neorg) and return a list of chunks.
    Each chunk is a dict with:
        - file_path: str
        - header_line: int (1-indexed)
        - header_text: str
        - header_level: int
        - header_breadcrumbs: str   (e.g., "Top##Subsection##Subsubsection")
        - chunk_text: str   (from the header line to the end of the chunk)
    """
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {file_path}")

    # Read file lines
    try:
        lines = path.read_text(encoding="utf-8").splitlines(keepends=False)
    except UnicodeDecodeError:
        # Skip binary files
        return []

    # Determine header pattern based on extension
    if path.suffix == ".md":
        # Markdown: ^#{1,6}\s+(.+)
        pattern = re.compile(r"^(#{1,6})\s+(.+)", re.UNICODE)
    elif path.suffix == ".norg":
        # Neorg: ^\*{1,}\s+(.+)
        pattern = re.compile(r"^(\*{1,})\s+(.+)", re.UNICODE)
    else:
        # Unsupported extension
        return []

    chunks = []
    # Stack to keep track of the header hierarchy: each element is (level, text)
    stack: List[tuple[int, str]] = []

    for i, line in enumerate(lines):
        match = pattern.match(line)
        if match:
            # Found a header
            header_marker = match.group(1)
            header_text = match.group(2).strip()
            header_level = len(header_marker)
            start_line = i  # 0-indexed

            # Pop from stack until we find a parent header (level < current level)
            while stack and stack[-1][0] >= header_level:
                stack.pop()
            # Now, if stack is not empty, the top is the parent
            parent_breadcrumbs = "##".join([text for _, text in stack]) if stack else ""
            if parent_breadcrumbs:
                header_breadcrumbs = f"{parent_breadcrumbs}##{header_text}"
            else:
                header_breadcrumbs = header_text
            # Push current header onto stack
            stack.append((header_level, header_text))

            # Find the end of this chunk: next header of same or higher level
            j = i + 1
            while j < len(lines):
                next_line = lines[j]
                next_match = pattern.match(next_line)
                if next_match:
                    next_level = len(next_match.group(1))
                    if next_level <= header_level:
                        break
                j += 1
            end_line = j - 1  # inclusive; if j == len(lines), end_line = last line

            # Chunk text includes lines from start_line to end_line
            chunk_lines = lines[start_line : end_line + 1]
            chunk_text = "\n".join(chunk_lines)

            chunks.append(
                {
                    "file_path": str(path),
                    "header_line": start_line + 1,  # convert to 1-indexed for editors
                    "header_text": header_text,
                    "header_level": header_level,
                    "header_breadcrumbs": header_breadcrumbs,
                    "chunk_text": chunk_text,
                }
            )

    return chunks
