"""Deterministic artifact checks.

These checks are intentionally mechanical: structure, citation resolvability
and explicitly requested numeric constraints.  Content quality is still the
user's review responsibility; the checker never claims otherwise.
"""

from __future__ import annotations

import re
from typing import Any

from markdown_it import MarkdownIt

from backend.core.artifacts.model import ArtifactDocument, citations, find_total_score

_PLACEHOLDERS = ("待补充", "TODO", "TBD", "此处省略", "示例文本")
_TOTAL_REQUEST = re.compile(r"总分\s*[:：]?\s*(\d{1,3})")

# -- lesson hours ---------------------------------------------------------
# Requests must express a total.  A bare "N 课时" is accepted, but not the
# ordinal "第 N 课时" and never the duration in "每课时 45 分钟".
_LESSONS_REQUEST_TOTAL = re.compile(
    r"(?:共|共计|合计|总计|安排|计划|需要)\s*[:：]?\s*(\d{1,3})\s*个?\s*(?:课时|学时)"
)
_LESSONS_REQUEST_PLAIN = re.compile(r"(\d{1,3})\s*个?\s*(?:课时|学时)")

# Declarations likewise only count total semantics.  Strong prefixes may omit
# the unit; generic 合计/总计/共 always require a unit to avoid score tables.
_LESSONS_DECLARED_STRONG = re.compile(
    r"(?:课时合计|总课时数?|课时总数)\s*[:：]?\s*(\d{1,3})\s*个?\s*(?:课时|学时)?"
)
_LESSONS_DECLARED_TOTAL = re.compile(
    r"(?:合计|总计|共计|共)\s*[:：]?\s*(\d{1,3})\s*个?\s*(?:课时|学时)"
)
_LESSONS_DECLARED_COLON = re.compile(r"课时\s*[:：]\s*(\d{1,3})")
_DURATION_AFTER = re.compile(r"^\s*(?:分钟|小时)")

# -- question count -------------------------------------------------------
_QUESTIONS_REQUEST = re.compile(
    r"(\d{1,3})\s*道题"
    r"|(?:题量|总题数)\s*[:：]?\s*(\d{1,3})"
    r"|共\s*(\d{1,3})\s*(?:道)?\s*题"
)
_QUESTIONS_DECLARED = (
    re.compile(r"题量\s*[:：]\s*(\d{1,3})"),
    re.compile(r"总题数\s*[:：]\s*(\d{1,3})"),
    # Only a line that *starts* with 共 is a total declaration.  A sentence
    # such as "本大题共 5 题" is a section note, not the paper total.
    re.compile(r"(?m)^[ \t]*共\s*(\d{1,3})\s*(?:道)?\s*题"),
)

_ANSWER_SECTION_MARKERS = (
    "参考答案",
    "试题解析",
    "答案与解析",
    "答案解析",
    "评分标准",
    "解析答案",
)
_NON_QUESTION_SECTION_MARKERS = ("注意事项", "考试说明", "考生须知")
_QUESTION_SECTION_MARKERS = (
    "选择题",
    "材料题",
    "非选择题",
    "填空题",
    "判断题",
    "简答题",
    "论述题",
    "计算题",
    "综合题",
    "解答题",
    "主观题",
    "客观题",
    "试题",
)
_QUESTION_NUMBERING = re.compile(r"^[（(]?[一二三四五六七八九十]+[）)、.．]")
_QUESTION_PART = re.compile(
    r"第\s*(?:\d+|[一二三四五六七八九十]+|[IVXⅠⅡⅢⅣⅤ]+)\s*部分"
)
_ITEM_HEADING = re.compile(r"第\s*\d+\s*题")


def _first_int(pattern: re.Pattern[str], text: str) -> int | None:
    match = pattern.search(text or "")
    if not match:
        return None
    for group in match.groups():
        if group:
            return int(group)
    return None


def _lesson_request(text: str) -> int | None:
    """Return the requested total lesson hours, if the instruction states one."""
    text = text or ""
    match = _LESSONS_REQUEST_TOTAL.search(text)
    if match:
        return int(match.group(1))
    for match in _LESSONS_REQUEST_PLAIN.finditer(text):
        # "第 2 课时" is an ordinal reference, not a total.
        if text[: match.start()].rstrip().endswith("第"):
            continue
        return int(match.group(1))
    return None


def _lesson_declarations(markdown: str) -> list[int]:
    """Return explicitly declared total lesson hours from the artifact."""
    # Models often bold the label ("**总课时：** 6 课时"); remove inline
    # emphasis markers before matching, otherwise the colon is separated from
    # the label and the declaration is missed.
    text = re.sub(r"[*_`]+", "", markdown or "")
    values: list[int] = []
    for pattern in (
        _LESSONS_DECLARED_STRONG,
        _LESSONS_DECLARED_TOTAL,
        _LESSONS_DECLARED_COLON,
    ):
        for match in pattern.finditer(text):
            if _DURATION_AFTER.match(text[match.end() :]):
                continue
            values.append(int(match.group(1)))
    return values


def _is_lesson_section(section, document: ArtifactDocument) -> bool:
    markers = ("课时", "学时", "进度", "安排")
    if any(marker in section.title for marker in markers):
        return True
    # A table directly under an H1 document title belongs to the implicit
    # "正文" section; inherit the document title's context in that case only.
    if section.level == 1 and section.title.strip() in {"正文", ""}:
        return any(marker in document.title for marker in markers)
    return False


def sum_lesson_hours(document: ArtifactDocument) -> int | None:
    """Sum lesson-hour table columns, ignoring subtotal rows.

    Only tables under a lesson/schedule-like section are considered, and rows
    that contain 合计/总计/小计 in any cell are skipped so a "2 + 4 + 合计 6"
    table is summed as 6 rather than 12.
    """
    total = 0.0
    found = False
    for section in document.iter_sections():
        if not _is_lesson_section(section, document):
            continue
        for block in section.blocks:
            if block.kind != "table" or len(block.rows) < 2:
                continue
            header = block.rows[0]
            columns = [
                index
                for index, title in enumerate(header)
                if "课时" in title or "学时" in title
            ]
            if not columns:
                continue
            for row in block.rows[1:]:
                if any(
                    marker in cell
                    for cell in row
                    for marker in ("合计", "总计", "小计")
                ):
                    continue
                for column in columns:
                    if column >= len(row):
                        continue
                    match = re.search(r"\d+(?:\.\d+)?", row[column])
                    if match:
                        total += float(match.group())
                        found = True
    return int(round(total)) if found else None


def _is_answer_section(title: str) -> bool:
    text = (title or "").strip()
    return text in {"答案", "参考答案"} or any(
        marker in text for marker in _ANSWER_SECTION_MARKERS
    )


def _is_non_question_section(title: str) -> bool:
    return any(marker in (title or "") for marker in _NON_QUESTION_SECTION_MARKERS)


def _is_question_section(title: str) -> bool:
    text = (title or "").strip()
    if not text:
        return False
    if any(marker in text for marker in _QUESTION_SECTION_MARKERS):
        return True
    return bool(_QUESTION_NUMBERING.search(text) or _QUESTION_PART.search(text))


def _iter_question_sections(sections):
    """Yield sections recursively, pruning answer/instruction subtrees."""
    for section in sections:
        if _is_answer_section(section.title) or _is_non_question_section(section.title):
            continue
        yield section
        yield from _iter_question_sections(section.children)


def _count_question_headings(document: ArtifactDocument) -> int:
    return sum(
        1
        for section in _iter_question_sections(document.sections)
        if _ITEM_HEADING.search(section.title)
    )


def _count_question_lists_from_markdown(
    markdown: str, *, skip_first_h1: bool = False
) -> int:
    """Count top-level ordered-list items inside question-like sections.

    Markdown-it tokens retain nesting information, unlike the flattened block
    model, so nested sub-questions are not counted as separate questions.  If
    the first H1 was consumed as the document title, it is not a section and
    must not make every list in the document look question-like.
    """
    md = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
    tokens = md.parse(markdown or "")
    heading_stack: list[tuple[int, str]] = []
    list_stack: list[str] = []
    count = 0
    seen_heading = False
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            level = int(token.tag[1:])
            inline = tokens[index + 1] if index + 1 < len(tokens) else None
            title = (inline.content if inline is not None else "").strip()
            is_document_title = skip_first_h1 and not seen_heading and level == 1
            seen_heading = True
            if is_document_title:
                continue
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, title))
            continue
        if token.type == "ordered_list_open":
            list_stack.append("ordered")
            continue
        if token.type == "bullet_list_open":
            list_stack.append("bullet")
            continue
        if token.type in {"ordered_list_close", "bullet_list_close"}:
            if list_stack:
                list_stack.pop()
            continue
        if token.type != "list_item_open":
            continue
        # Only items of an outermost ordered list in this section count.
        if not list_stack or list_stack[-1] != "ordered" or len(list_stack) != 1:
            continue
        titles = [title for _level, title in heading_stack]
        if any(
            _is_answer_section(title) or _is_non_question_section(title)
            for title in titles
        ):
            continue
        # A "第 N 题" heading already counts as one question; lists below it
        # are sub-questions rather than additional top-level questions.
        if any(_ITEM_HEADING.search(title) for title in titles):
            continue
        if not any(_is_question_section(title) for title in titles):
            continue
        count += 1
    return count


def _count_question_lists_from_document(document: ArtifactDocument) -> int:
    """Fallback for callers that only have a parsed document."""
    count = 0
    for section in _iter_question_sections(document.sections):
        if _ITEM_HEADING.search(section.title) or not _is_question_section(section.title):
            continue
        for block in section.blocks:
            if block.kind == "list" and block.meta.get("ordered"):
                count += len(block.items)
    return count


def count_questions(
    document: ArtifactDocument, markdown: str | None = None
) -> tuple[int, int] | None:
    """Count questions from headings and top-level ordered lists.

    Returns ``(heading_count, list_count)`` or ``None`` when the structure does
    not look like an exam artifact.  Answer sections (and their whole subtree)
    are excluded; ordinary headings such as 解析几何 are not.
    """
    heading_count = _count_question_headings(document)
    if markdown and markdown.strip():
        root_titles = {section.title for section in document.sections}
        skip_first_h1 = bool(document.title.strip()) and document.title not in root_titles
        list_count = _count_question_lists_from_markdown(
            markdown, skip_first_h1=skip_first_h1
        )
    else:
        list_count = _count_question_lists_from_document(document)
    if heading_count == 0 and list_count == 0:
        return None
    return heading_count, list_count


def _lesson_check(add, *, instruction: str, markdown: str, document: ArtifactDocument) -> None:
    requested = _lesson_request(instruction)
    explicit = _lesson_declarations(markdown)
    computed = sum_lesson_hours(document)

    # A table total is the strongest evidence.  If the artifact also states a
    # different explicit total, that self-contradiction is a failure.
    if computed is not None:
        declared = sorted(set(explicit))
        if declared and declared != [computed]:
            add(
                "lessons",
                "课时合计",
                "fail",
                f"表格课时合计 {computed} 与成果声明 {declared} 不一致",
            )
            return
        if requested is not None:
            status = "pass" if computed == requested else "fail"
            detail = (
                f"表格课时合计 {computed}，与要求 {requested} 课时一致"
                if status == "pass"
                else f"任务要求 {requested} 课时，表格合计为 {computed} 课时"
            )
            add("lessons", "课时合计", status, detail)
        return

    if requested is None:
        return

    if explicit:
        declared = sorted(set(explicit))
        status = "pass" if requested in declared else "fail"
        detail = (
            f"成果声明课时与要求一致（{requested}）"
            if status == "pass"
            else f"任务要求 {requested} 课时，成果中声明为 {declared}"
        )
        add("lessons", "课时合计", status, detail)
        return

    # Only section-level descriptions such as "本课 2 课时" are ambiguous, not
    # a total; warn instead of failing.
    add(
        "lessons",
        "课时合计",
        "warn",
        f"任务要求 {requested} 课时，成果中未找到可核算的课时总量",
    )


def _question_declarations(markdown: str) -> list[int]:
    values: list[int] = []
    for pattern in _QUESTIONS_DECLARED:
        for match in pattern.finditer(markdown or ""):
            values.append(int(match.group(1)))
    return values


def _question_check(
    add,
    *,
    instruction: str,
    markdown: str,
    document: ArtifactDocument,
    kind: str,
) -> None:
    requested = _first_int(_QUESTIONS_REQUEST, instruction)
    if kind != "exam" and requested is None and not any(
        word in (instruction or "") for word in ("题量", "试卷", "出卷")
    ):
        return

    explicit = _question_declarations(markdown)
    counted = count_questions(document, markdown=markdown)
    counted_total = sum(counted) if counted is not None else None

    if requested is not None:
        if counted_total is not None:
            status = "pass" if counted_total == requested else "fail"
            detail = (
                f"按章节/列表计数得到 {counted_total} 题，与要求一致"
                if status == "pass"
                else f"任务要求 {requested} 题，成果实际可计数为 {counted_total} 题"
            )
            add("question_count", "题量核对", status, detail)
            return
        if explicit:
            declared = sorted(set(explicit))
            status = "pass" if requested in declared else "fail"
            detail = (
                f"成果声明题量与要求一致（{requested}）"
                if status == "pass"
                else f"任务要求 {requested} 题，成果中声明为 {declared}"
            )
            add("question_count", "题量核对", status, detail)
            return
        add("question_count", "题量核对", "warn", f"任务要求 {requested} 题，但无法可靠计数题目")
        return

    # No explicit requirement: only compare an explicit *total* declaration
    # with a reliable count; section statements like "本大题共 5 题" are not
    # total declarations and are ignored above.
    if not explicit:
        return
    declared = sorted(set(explicit))
    if counted_total is not None:
        if counted_total not in declared:
            add(
                "question_count",
                "题量核对",
                "fail",
                f"实际可计数 {counted_total} 题，与成果声明 {declared} 不一致",
            )
        return
    add(
        "question_count",
        "题量核对",
        "warn",
        f"成果声明总题量为 {declared}，但无法可靠计数题目",
    )


def validate(
    document: ArtifactDocument,
    *,
    markdown: str,
    instruction: str,
    scope_inputs: list[dict[str, Any]],
    kind: str = "document",
) -> dict[str, Any]:
    checks: list[dict[str, str]] = []

    def add(check_id: str, label: str, status: str, detail: str) -> None:
        checks.append({"id": check_id, "label": label, "status": status, "detail": detail})

    # -- structure ---------------------------------------------------------
    if document.title.strip():
        add("title", "标题", "pass", document.title)
    else:
        add("title", "标题", "warn", "成果没有标题")

    content_sections = [
        section
        for section in document.iter_sections()
        if section.blocks or section.children
    ]
    if content_sections:
        add("structure", "章节结构", "pass", f"{len(content_sections)} 个章节")
    else:
        add("structure", "章节结构", "fail", "成果没有可用章节")

    empty_titles = [section.title for section in content_sections if not section.title.strip()]
    if empty_titles:
        add("empty_titles", "空标题", "warn", f"{len(empty_titles)} 个章节标题为空")
    else:
        add("empty_titles", "空标题", "pass", "所有章节均有标题")

    text = document.plain_text()
    found_placeholders = [word for word in _PLACEHOLDERS if word in text]
    if found_placeholders:
        add("placeholders", "占位内容", "warn", f"检测到占位词：{'、'.join(found_placeholders)}")
    else:
        add("placeholders", "占位内容", "pass", "未检测到常见占位词")

    # -- citations ---------------------------------------------------------
    cites = citations(markdown)
    if not cites:
        add("citations", "引用", "warn", "成果中没有可识别的来源引用（（《文档》第 N 页）格式）")
    else:
        scope_titles = [
            str(item.get("title") or "") for item in scope_inputs if item.get("title")
        ]
        unresolved = []
        for cite in cites:
            name = cite["document"]
            if not any(name in title or title in name for title in scope_titles):
                unresolved.append(name)
        if unresolved:
            add(
                "citations",
                "引用",
                "warn",
                f"{len(unresolved)} 个引用与任务范围文档标题不匹配：{'、'.join(sorted(set(unresolved))[:5])}",
            )
        else:
            add("citations", "引用", "pass", f"{len(cites)} 个引用均可在任务范围内找到对应文档")

    # -- explicit numeric requirements ------------------------------------
    requested = _TOTAL_REQUEST.search(instruction or "")
    if requested:
        expected = int(requested.group(1))
        found = find_total_score(markdown)
        if not found:
            add("total_score", "总分核对", "warn", f"任务要求总分 {expected}，成果中未找到明确总分")
        elif expected in found:
            add("total_score", "总分核对", "pass", f"成果总分与要求一致（{expected}）")
        else:
            add(
                "total_score",
                "总分核对",
                "fail",
                f"任务要求总分 {expected}，成果中出现的总分为 {found}",
            )

    _lesson_check(add, instruction=instruction, markdown=markdown, document=document)
    _question_check(
        add,
        instruction=instruction,
        markdown=markdown,
        document=document,
        kind=kind,
    )

    statuses = {check["status"] for check in checks}
    overall = "fail" if "fail" in statuses else ("warn" if "warn" in statuses else "pass")
    return {"overall": overall, "checks": checks}
