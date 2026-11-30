"""Structured artifact document model and Markdown conversion."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from markdown_it import MarkdownIt
from markdown_it.token import Token

_HEADING = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_CITATION = re.compile(r"（《([^》]{1,120})》(?:[^）]{0,80}?第\s*(\d+)(?:[–-]\d+)?\s*页)?[^）]*）")
# Models often cite without the surrounding parentheses ("根据《教材》第 8 页").
# Accept that form too, but deduplicate against the stricter match above.
_CITATION_BARE = re.compile(
    r"《([^》]{1,120})》(?:[：:][^。；\n]{0,40}?)?第\s*(\d+)(?:[–-]\d+)?\s*页"
)
_TOTAL = re.compile(r"总分\s*[:：]?\s*(\d{1,3})\s*分?")


@dataclass(slots=True)
class ArtifactBlock:
    kind: str
    text: str = ""
    level: int = 1
    items: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ArtifactSection:
    title: str
    level: int
    id: str = ""
    blocks: list[ArtifactBlock] = field(default_factory=list)
    children: list[ArtifactSection] = field(default_factory=list)


@dataclass(slots=True)
class ArtifactDocument:
    title: str
    sections: list[ArtifactSection]
    sources: list[dict[str, Any]] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "meta": self.meta,
            "sources": self.sources,
            "sections": [_section_to_dict(section) for section in self.sections],
        }

    def iter_sections(self):
        for section in self.sections:
            yield section
            yield from _walk(section)

    def plain_text(self) -> str:
        parts: list[str] = [self.title]
        for section in self.iter_sections():
            parts.append(section.title)
            for block in section.blocks:
                if block.text:
                    parts.append(block.text)
                parts.extend(block.items)
                for row in block.rows:
                    parts.append(" | ".join(row))
        return "\n".join(part for part in parts if part)


def _walk(section: ArtifactSection):
    for child in section.children:
        yield child
        yield from _walk(child)


def _section_to_dict(section: ArtifactSection) -> dict[str, Any]:
    return {
        "id": section.id,
        "title": section.title,
        "level": section.level,
        "blocks": [
            {
                "kind": block.kind,
                "text": block.text,
                "level": block.level,
                "items": block.items,
                "rows": block.rows,
                "meta": block.meta,
            }
            for block in section.blocks
        ],
        "children": [_section_to_dict(child) for child in section.children],
    }


def parse_artifact(markdown: str, *, fallback_title: str = "未命名成果") -> ArtifactDocument:
    md = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
    tokens = md.parse(markdown or "")
    roots: list[ArtifactSection] = []
    stack: list[ArtifactSection] = []
    title: str | None = None
    sources: list[dict[str, Any]] = []
    section_counter = 0

    def next_section_id() -> str:
        nonlocal section_counter
        section_id = f"s{section_counter}"
        section_counter += 1
        return section_id

    def ensure_section() -> ArtifactSection:
        nonlocal stack
        if not stack:
            implicit = ArtifactSection(title="正文", level=1, id=next_section_id())
            roots.append(implicit)
            stack = [implicit]
        return stack[-1]

    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.type == "heading_open":
            level = _HEADING.get(token.tag, 1)
            inline = tokens[index + 1] if index + 1 < len(tokens) else None
            text = _inline_text(inline)
            if level == 1 and title is None and not roots:
                title = text or title
                index += 2
                continue
            while stack and stack[-1].level >= level:
                stack.pop()
            section = ArtifactSection(title=text or "未命名章节", level=level, id=next_section_id())
            if stack:
                stack[-1].children.append(section)
            else:
                roots.append(section)
            stack.append(section)
            if title is None and level == 1 and text:
                title = text
            index += 2
            continue

        if token.type == "paragraph_open":
            inline = tokens[index + 1] if index + 1 < len(tokens) else None
            text = _inline_text(inline)
            if text:
                ensure_section().blocks.append(ArtifactBlock("paragraph", text=text))
            index += 2
            continue

        if token.type in {"bullet_list_open", "ordered_list_open"}:
            ordered = token.type == "ordered_list_open"
            items: list[str] = []
            index += 1
            while index < len(tokens) and tokens[index].type not in {
                "bullet_list_close",
                "ordered_list_close",
            }:
                if tokens[index].type == "inline" and items is not None:
                    text = _inline_text(tokens[index])
                    if text:
                        items.append(text)
                index += 1
            index += 1
            if items:
                ensure_section().blocks.append(
                    ArtifactBlock("list", items=items, meta={"ordered": ordered})
                )
            continue

        if token.type == "table_open":
            rows: list[list[str]] = []
            row: list[str] | None = None
            index += 1
            while index < len(tokens) and tokens[index].type != "table_close":
                if tokens[index].type == "tr_open":
                    row = []
                elif tokens[index].type == "tr_close":
                    if row:
                        rows.append(row)
                    row = None
                elif tokens[index].type == "inline":
                    text = _inline_text(tokens[index])
                    if row is not None and text:
                        row.append(text)
                index += 1
            index += 1
            if rows:
                ensure_section().blocks.append(ArtifactBlock("table", rows=rows))
            continue

        if token.type in {"fence", "code_block"}:
            text = (token.content or "").strip("\n")
            if text:
                ensure_section().blocks.append(
                    ArtifactBlock("code", text=text, meta={"info": token.info or ""})
                )
            index += 1
            continue

        if token.type == "blockquote_open":
            texts: list[str] = []
            index += 1
            while index < len(tokens) and tokens[index].type != "blockquote_close":
                if tokens[index].type == "inline":
                    texts.append(_inline_text(tokens[index]))
                index += 1
            index += 1
            text = "\n".join(item for item in texts if item)
            if text:
                ensure_section().blocks.append(ArtifactBlock("quote", text=text))
            continue

        if token.type == "hr":
            ensure_section().blocks.append(ArtifactBlock("separator"))
            index += 1
            continue

        index += 1

    # Collect a trailing "来源" section into structured sources.
    for section in list(_all_sections(roots)):
        if section.title.strip() in {"来源", "参考来源", "参考资料", "Sources"}:
            for block in section.blocks:
                texts = block.items or ([block.text] if block.text else [])
                for text in texts:
                    sources.append({"text": text})

    document = ArtifactDocument(
        title=title or fallback_title,
        sections=roots,
        sources=sources,
    )
    if not roots:
        document.sections = [
            ArtifactSection(
                title="正文",
                level=1,
                id="s0",
                blocks=[ArtifactBlock("paragraph", text=markdown.strip() or "（空成果）")],
            )
        ]
    return document


def _all_sections(roots: list[ArtifactSection]):
    for root in roots:
        yield root
        yield from _walk(root)


def _inline_text(token: Token | None) -> str:
    if token is None:
        return ""
    if token.type == "inline":
        return token.content.strip()
    return (token.content or "").strip()


def citations(markdown: str) -> list[dict[str, Any]]:
    result = []
    seen: list[tuple[int, int]] = []
    for pattern in (_CITATION, _CITATION_BARE):
        for match in pattern.finditer(markdown or ""):
            span = (match.start(), match.end())
            if any(not (span[1] <= start or span[0] >= end) for start, end in seen):
                continue
            seen.append(span)
            result.append(
                {
                    "document": match.group(1),
                    "page": int(match.group(2)) if match.group(2) else None,
                }
            )
    return result


def strip_citations(markdown: str) -> str:
    text = _CITATION.sub("", markdown or "")
    return _CITATION_BARE.sub("", text)


def find_total_score(markdown: str) -> list[int]:
    return [int(match.group(1)) for match in _TOTAL.finditer(markdown or "")]


_CONTENT_BLOCK_TYPES = {
    "paragraph_open",
    "fence",
    "code_block",
    "table_open",
    "blockquote_open",
    "bullet_list_open",
    "ordered_list_open",
    "html_block",
}


def heading_sequence(markdown: str) -> list[tuple[int, str]]:
    """Real Markdown headings as (level, title), ignoring fenced code blocks."""
    md = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
    tokens = md.parse(markdown or "")
    headings: list[tuple[int, str]] = []
    for index, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        inline = tokens[index + 1] if index + 1 < len(tokens) else None
        headings.append((_HEADING.get(token.tag, 1), _inline_text(inline)))
    return headings


def _markdown_blocks(markdown: str) -> tuple[list[tuple[int, int, str]], list[tuple[int, int]]]:
    """Return real headings with line numbers and content block spans."""
    md = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
    tokens = md.parse(markdown or "")
    headings: list[tuple[int, int, str]] = []
    content_spans: list[tuple[int, int]] = []
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            inline = tokens[index + 1] if index + 1 < len(tokens) else None
            line = int(token.map[0]) if token.map else 0
            title = _inline_text(inline) or "未命名章节"
            headings.append((line, _HEADING.get(token.tag, 1), title))
        elif token.type in _CONTENT_BLOCK_TYPES and token.map:
            content_spans.append((int(token.map[0]), int(token.map[1])))
    return headings, content_spans


def section_locations(markdown: str) -> list[dict[str, Any]]:
    """Map section IDs (as assigned by parse_artifact) to Markdown line ranges.

    Headings are taken from markdown-it tokens, so ``#`` lines inside fenced
    code blocks are not mistaken for sections.  The end of a section is the next
    heading of *any* level, keeping child subsections when a parent is replaced.
    """
    lines = (markdown or "").splitlines()
    headings, content_spans = _markdown_blocks(markdown)

    first_heading_line = headings[0][0] if headings else len(lines)
    preamble = any(start < first_heading_line for start, _end in content_spans)
    title_consumed = bool(not preamble and headings and headings[0][1] == 1)

    entries: list[dict[str, Any]] = []
    counter = 0
    if preamble:
        entries.append(
            {
                "id": f"s{counter}",
                "title": "正文",
                "level": 1,
                "start": 0,
                "end": first_heading_line,
                "implicit": True,
            }
        )
        counter += 1
    elif title_consumed:
        # parse_artifact consumes the first H1 as the document title; body text
        # between that title and the next heading becomes an implicit section.
        next_heading_line = headings[1][0] if len(headings) > 1 else len(lines)
        region = [
            start
            for start, _end in content_spans
            if first_heading_line < start < next_heading_line
        ]
        if region:
            entries.append(
                {
                    "id": f"s{counter}",
                    "title": "正文",
                    "level": 1,
                    "start": min(region),
                    "end": next_heading_line,
                    "implicit": True,
                }
            )
            counter += 1

    for position, (line_number, level, title) in enumerate(headings):
        if position == 0 and title_consumed:
            continue
        end = headings[position + 1][0] if position + 1 < len(headings) else len(lines)
        entries.append(
            {
                "id": f"s{counter}",
                "title": title,
                "level": level,
                "start": line_number,
                "end": end,
                "implicit": False,
            }
        )
        counter += 1

    if not entries:
        # parse_artifact falls back to a single "正文" section for empty
        # documents and title-only documents; mirror that ID.
        start = first_heading_line + 1 if title_consumed else 0
        entries.append(
            {
                "id": "s0",
                "title": "正文",
                "level": 1,
                "start": start,
                "end": len(lines),
                "implicit": True,
            }
        )
    return entries


def _entry_by_id(markdown: str, section_id: str) -> dict[str, Any]:
    for entry in section_locations(markdown):
        if entry["id"] == section_id:
            return entry
    raise ValueError(f"未找到章节 ID：{section_id}")


def _entry_by_heading(markdown: str, heading: str) -> dict[str, Any]:
    target = heading.strip()
    for entry in section_locations(markdown):
        if not entry["implicit"] and entry["title"] == target:
            return entry
    raise ValueError(f"未找到章节：{heading}")


def extract_section_by_id(markdown: str, section_id: str) -> tuple[int, list[str]]:
    entry = _entry_by_id(markdown, section_id)
    lines = (markdown or "").splitlines()
    return int(entry["level"]), lines[int(entry["start"]) : int(entry["end"])]


def replace_section_by_id(markdown: str, section_id: str, new_content: str) -> str:
    entry = _entry_by_id(markdown, section_id)
    lines = (markdown or "").splitlines()
    replacement = new_content.strip("\n")
    replacement_lines = replacement.splitlines() if replacement else []

    if not entry["implicit"]:
        title = entry["title"]
        level = int(entry["level"])
        expected_heading = f"{'#' * level} {title}"
        if replacement_lines:
            match = re.match(r"^(#{1,6})\s+(.*)$", replacement_lines[0].strip())
            if match:
                heading_level = len(match.group(1))
                heading_title = match.group(2).strip()
                if heading_level == level and heading_title == title:
                    pass
                elif heading_level > level:
                    # Keep a deeper subheading as content; prepend the target.
                    replacement_lines = [expected_heading, ""] + replacement_lines
                else:
                    replacement_lines = [expected_heading, ""] + replacement_lines[1:]
            else:
                replacement_lines = [expected_heading, ""] + replacement_lines
        else:
            replacement_lines = [expected_heading]

    new_lines = (
        lines[: int(entry["start"])]
        + replacement_lines
        + ([""] if replacement_lines else [])
        + lines[int(entry["end"]) :]
    )
    return "\n".join(new_lines).strip() + "\n"


def replace_section(markdown: str, heading: str, new_content: str) -> str:
    """Backward-compatible heading-based replacement (first match only).

    New code should use stable section IDs via replace_section_by_id; duplicate
    titles cannot be disambiguated with this helper.
    """
    entry = _entry_by_heading(markdown, heading)
    return replace_section_by_id(markdown, entry["id"], new_content)


def extract_section(markdown: str, heading: str) -> tuple[int, list[str]]:
    """Return the heading level and lines of one section (heading included)."""
    entry = _entry_by_heading(markdown, heading)
    return extract_section_by_id(markdown, entry["id"])
