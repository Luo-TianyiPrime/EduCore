from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.core.artifacts.model import (
    citations,
    extract_section,
    extract_section_by_id,
    find_total_score,
    parse_artifact,
    replace_section,
    replace_section_by_id,
    section_locations,
    strip_citations,
)
from backend.core.artifacts.validator import validate

MARKDOWN = """# 教学大纲：中国古代史

## 第一单元 先秦时期

- 了解中华文明起源
- 理解分封制与宗法制

| 课时 | 内容 | 重点 |
| --- | --- | --- |
| 2 | 秦统一 | 郡县制 |

### 第 1 课 早期国家

秦始皇统一六国后推行郡县制（《中国历史》第 12 页）。

总分：100 分
"""


def _configure_fake_llm(runtime) -> None:
    from backend.core.config import AppConfig, EndpointConfig

    runtime.save_config(
        AppConfig(
            endpoints=[
                EndpointConfig(
                    id="llm",
                    kind="llm",
                    provider="openai_compat",
                    base_url="https://models.test/v1",
                    model="fake-chat",
                    timeout_s=10,
                )
            ],
            default_llm="llm",
        )
    )


def _fake_chat_response(content: str):
    import httpx

    return httpx.Response(
        200,
        json={
            "model": "fake-chat",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 40, "completion_tokens": 20},
        },
    )


def _strip_section_ids(sections: list[dict]) -> None:
    for section in sections:
        section.pop("id", None)
        _strip_section_ids(section.get("children") or [])


def test_artifact_structure_and_helpers() -> None:
    document = parse_artifact(MARKDOWN)
    assert document.title == "教学大纲：中国古代史"
    assert document.sections[0].title == "第一单元 先秦时期"
    assert document.sections[0].children[0].title == "第 1 课 早期国家"

    kinds = {block.kind for section in document.iter_sections() for block in section.blocks}
    assert {"list", "table", "paragraph"} <= kinds

    cites = citations(MARKDOWN)
    assert cites == [{"document": "中国历史", "page": 12}]
    assert "《中国历史》" not in strip_citations(MARKDOWN)
    assert find_total_score(MARKDOWN) == [100]

    level, lines = extract_section(MARKDOWN, "第 1 课 早期国家")
    assert level == 3
    assert any("郡县制" in line for line in lines)


def test_section_ids_disambiguate_duplicate_titles() -> None:
    markdown = "# 成果\n\n## 小结\n\n第一处内容。\n\n## 小结\n\n第二处内容。\n"
    document = parse_artifact(markdown)
    assert [section.id for section in document.sections] == ["s0", "s1"]

    locations = section_locations(markdown)
    assert [entry["id"] for entry in locations] == ["s0", "s1"]
    assert [entry["title"] for entry in locations] == ["小结", "小结"]

    updated = replace_section_by_id(markdown, "s1", "## 小结\n\n第二处已改写。")
    assert "第一处内容" in updated
    assert "第二处内容" not in updated
    assert "第二处已改写" in updated

    level, lines = extract_section_by_id(updated, "s0")
    assert level == 2
    assert any("第一处内容" in line for line in lines)


def test_title_and_intro_section_ids() -> None:
    markdown = "# 标题\n\n导语段落\n\n## 第一章\n\n正文"
    document = parse_artifact(markdown)
    flat = list(document.iter_sections())
    assert [section.id for section in flat] == ["s0", "s1"]
    assert [section.title for section in flat] == ["正文", "第一章"]
    assert [section.level for section in flat] == [1, 2]

    locations = section_locations(markdown)
    assert [
        (
            entry["id"],
            entry["title"],
            entry["level"],
            entry["implicit"],
            entry["start"],
            entry["end"],
        )
        for entry in locations
    ] == [
        ("s0", "正文", 1, True, 2, 4),
        ("s1", "第一章", 2, False, 4, 7),
    ]

    updated_chapter = replace_section_by_id(markdown, "s1", "## 第一章\n\n改写后的第一章。")
    assert updated_chapter.startswith("# 标题\n\n导语段落")
    assert "改写后的第一章" in updated_chapter
    assert "第一章正文" not in updated_chapter
    reparsed_chapter = parse_artifact(updated_chapter)
    assert reparsed_chapter.title == "标题"
    assert reparsed_chapter.sections[0].title == "正文"
    assert reparsed_chapter.sections[0].blocks[0].text == "导语段落"
    assert reparsed_chapter.sections[0].children[0].title == "第一章"

    updated_intro = replace_section_by_id(markdown, "s0", "新的导语。")
    assert updated_intro.startswith("# 标题\n")
    assert "新的导语。" in updated_intro
    assert "## 第一章" in updated_intro
    assert "正文" in updated_intro
    assert "导语段落" not in updated_intro
    reparsed_intro = parse_artifact(updated_intro)
    assert reparsed_intro.title == "标题"
    assert reparsed_intro.sections[0].title == "正文"
    assert reparsed_intro.sections[0].blocks[0].text == "新的导语。"
    assert reparsed_intro.sections[0].children[0].title == "第一章"
    assert reparsed_intro.sections[0].children[0].blocks[0].text == "正文"


def test_section_locations_skip_fenced_code_and_setext() -> None:
    markdown = (
        "# 文档\n\n"
        "## 第一章\n\n"
        "```python\n## 这是代码里的注释，不是章节\n```\n\n"
        "## 第二章\n\n第二章正文。"
    )
    document = parse_artifact(markdown)
    assert [(section.id, section.title) for section in document.iter_sections()] == [
        ("s0", "第一章"),
        ("s1", "第二章"),
    ]

    locations = section_locations(markdown)
    assert [(entry["id"], entry["title"]) for entry in locations] == [
        ("s0", "第一章"),
        ("s1", "第二章"),
    ]

    updated = replace_section_by_id(markdown, "s1", "## 第二章\n\n改写后的第二章。")
    assert "这是代码里的注释" in updated
    assert "改写后的第二章" in updated
    assert "第二章正文" not in updated

    setext = "# 文档\n\n第一章\n===\n\n正文一。\n\n第二章\n---\n\n正文二。"
    setext_doc = parse_artifact(setext)
    assert [section.title for section in setext_doc.iter_sections()] == ["第一章", "第二章"]
    setext_locations = section_locations(setext)
    assert [entry["id"] for entry in setext_locations] == ["s0", "s1"]
    assert [entry["title"] for entry in setext_locations] == ["第一章", "第二章"]


def test_empty_heading_and_title_only_document_ids() -> None:
    empty_heading = "# 文档\n\n##\n\n正文。"
    document = parse_artifact(empty_heading)
    assert document.sections[0].id == "s0"
    assert document.sections[0].title == "未命名章节"
    assert section_locations(empty_heading)[0]["title"] == "未命名章节"

    title_only = "# 只有标题"
    parsed = parse_artifact(title_only)
    assert parsed.sections[0].id == "s0"
    assert parsed.sections[0].title == "正文"
    locations = section_locations(title_only)
    assert [(entry["id"], entry["title"]) for entry in locations] == [("s0", "正文")]


def test_replace_section_keeps_deeper_first_heading() -> None:
    markdown = "# 文档\n\n## 目标\n\n原文。"
    updated = replace_section_by_id(markdown, "s0", "### 子标题\n\n新的子内容。")
    assert "## 目标" in updated
    assert "### 子标题" in updated
    assert "新的子内容" in updated


@pytest.mark.asyncio
async def test_regenerate_rejects_stale_expected_version(runtime) -> None:
    service = runtime.artifacts
    assert service is not None
    artifact = service.create(title="版本测试", markdown=MARKDOWN)
    with pytest.raises(ValueError, match="成果已更新"):
        await service.regenerate_section(
            artifact["id"],
            section_id="s0",
            instruction="修改",
            expected_version=999,
        )


def test_preamble_section_uses_stable_id() -> None:
    markdown = "前言文字。\n\n# 标题\n\n## 章节\n\n正文。"
    document = parse_artifact(markdown)
    assert document.sections[0].id == "s0"
    assert document.sections[0].title == "正文"
    assert [entry["id"] for entry in section_locations(markdown)] == ["s0", "s1", "s2"]

    updated = replace_section_by_id(markdown, "s0", "新的前言。")
    assert updated.startswith("新的前言")
    assert "# 标题" in updated
    assert "正文。" in updated


def test_validator_sums_lesson_table_and_counts_questions() -> None:
    markdown = """# 试卷与课时安排

## 课时安排

| 环节 | 课时 |
| --- | --- |
| 导入 | 2 |
| 讲授 | 4 |

## 一、选择题

1. 题干一（《中国历史》第 1 页）
2. 题干二

## 二、材料题

1. 材料题

## 参考答案

1. 答案一
"""
    document = parse_artifact(markdown)
    report = validate(
        document,
        markdown=markdown,
        instruction="生成试卷：安排 6 课时，题量 3 道题",
        scope_inputs=[{"title": "中国历史"}],
        kind="exam",
    )
    checks = {check["id"]: check for check in report["checks"]}
    assert checks["lessons"]["status"] == "pass"
    assert "6" in checks["lessons"]["detail"]
    assert checks["question_count"]["status"] == "pass"
    assert "3" in checks["question_count"]["detail"]

    mismatch = validate(
        document,
        markdown=markdown,
        instruction="安排 8 课时，题量 5 道题",
        scope_inputs=[{"title": "中国历史"}],
        kind="exam",
    )
    checks = {check["id"]: check for check in mismatch["checks"]}
    assert checks["lessons"]["status"] == "fail"
    assert checks["question_count"]["status"] == "fail"


def test_replace_section_keeps_other_chapters() -> None:
    new_markdown = replace_section(
        MARKDOWN,
        "第一单元 先秦时期",
        "## 第一单元 先秦时期\n\n改写后的单元导语。",
    )
    assert "改写后的单元导语" in new_markdown
    assert "第 1 课 早期国家" in new_markdown
    assert "总分：100 分" in new_markdown
    assert "了解中华文明起源" not in new_markdown


def test_validator_reports_citation_and_total_mismatch() -> None:
    document = parse_artifact(MARKDOWN)
    report = validate(
        document,
        markdown=MARKDOWN,
        instruction="生成一份试卷，总分 120 分",
        scope_inputs=[{"title": "中国历史"}],
    )
    checks = {check["id"]: check for check in report["checks"]}
    assert checks["citations"]["status"] == "pass"
    assert checks["total_score"]["status"] == "fail"
    assert report["overall"] == "fail"

    report = validate(
        document,
        markdown=MARKDOWN.replace("《中国历史》", "《不存在》"),
        instruction="总结",
        scope_inputs=[{"title": "中国历史"}],
    )
    checks = {check["id"]: check for check in report["checks"]}
    assert checks["citations"]["status"] == "warn"


def test_validator_checks_lessons_and_question_count() -> None:
    markdown = MARKDOWN + "\n课时合计：6 课时\n\n题量：20 道题\n"
    document = parse_artifact(markdown)
    report = validate(
        document,
        markdown=markdown,
        instruction="生成 6 课时的大纲与 20 道题的试卷，总分 100 分",
        scope_inputs=[{"title": "中国历史"}],
    )
    checks = {check["id"]: check for check in report["checks"]}
    assert checks["total_score"]["status"] == "pass"
    assert checks["lessons"]["status"] == "pass"
    assert checks["question_count"]["status"] == "pass"

    mismatch = validate(
        document,
        markdown=markdown,
        instruction="安排 8 课时，题量 25 道题",
        scope_inputs=[{"title": "中国历史"}],
    )
    checks = {check["id"]: check for check in mismatch["checks"]}
    assert checks["lessons"]["status"] == "fail"
    assert checks["question_count"]["status"] == "fail"

    missing = validate(
        document,
        markdown=MARKDOWN,
        instruction="安排 6 课时的大纲",
        scope_inputs=[{"title": "中国历史"}],
    )
    assert {c["id"]: c for c in missing["checks"]}["lessons"]["status"] == "warn"


def test_validator_reads_bold_lesson_total() -> None:
    markdown = MARKDOWN + "\n**总课时：** 6课时\n"
    document = parse_artifact(markdown)
    report = validate(
        document,
        markdown=markdown,
        instruction="安排 6 课时的大纲",
        scope_inputs=[{"title": "中国历史"}],
    )
    lessons = {check["id"]: check for check in report["checks"]}["lessons"]
    assert lessons["status"] == "pass", lessons


def test_answer_analysis_heading_is_not_double_counted() -> None:
    markdown = """# 地理试卷

题量：3道题
总分：50分

## 一、选择题

### 第1题（选择题，3分）
题干一
### 第2题（选择题，3分）
题干二
### 第3题（综合题，44分）
题干三

## 二、答案解析

### 第1题
答案一
### 第2题
答案二
### 第3题
答案三
"""
    document = parse_artifact(markdown)
    report = validate(
        document,
        markdown=markdown,
        instruction="生成试卷：题量 3 道题，总分 50 分",
        scope_inputs=[{"title": "地理"}],
        kind="exam",
    )
    checks = {check["id"]: check for check in report["checks"]}
    assert checks["question_count"]["status"] == "pass", checks["question_count"]
    assert checks["total_score"]["status"] == "pass"


def test_bare_citations_are_recognized_and_stripped() -> None:
    text = "根据《地理必修第一册》第 8 页，地球位于天体系统中。"
    assert citations(text) == [{"document": "地理必修第一册", "page": 8}]
    assert "《地理必修第一册》" not in strip_citations(text)


def test_artifact_title_falls_back_when_markdown_has_no_h1(runtime) -> None:
    service = runtime.artifacts
    assert service is not None
    artifact = service.create_from_task(
        {"id": "task-title", "instruction": "生成一份 10 道题的试卷，总分 50 分"},
        "题量：10道题\n总分：50分\n\n### 第1题（选择题，5分）\n题干\n",
    )
    assert artifact["kind"] == "exam"
    assert artifact["title"] == "试卷与答案解析"


@pytest.mark.asyncio
async def test_exports_markdown_docx_json_pdf(runtime) -> None:
    service = runtime.artifacts
    assert service is not None
    artifact = service.create(title="教学大纲测试", markdown=MARKDOWN)
    artifact_id = artifact["id"]

    md = await service.export(artifact_id, format="md")
    assert Path(md["path"]).read_text(encoding="utf-8") == MARKDOWN

    json_export = await service.export(artifact_id, format="json")
    payload = json.loads(Path(json_export["path"]).read_text(encoding="utf-8"))
    assert payload["structure"]["title"] == "教学大纲：中国古代史"
    assert payload["markdown"] == MARKDOWN

    docx_export = await service.export(artifact_id, format="docx")
    from docx import Document

    document = Document(docx_export["path"])
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    for table in document.tables:
        for row in table.rows:
            text += "\n" + " | ".join(cell.text for cell in row.cells)
    assert "教学大纲：中国古代史" in text
    assert "郡县制" in text
    assert "第 1 课 早期国家" in text

    pdf_export = await service.export(artifact_id, format="pdf")
    pdf_path = Path(pdf_export["path"])
    assert pdf_path.is_file() and pdf_path.stat().st_size > 2000
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        text = "\n".join(pdf[index].get_textpage().get_text_range() for index in range(len(pdf)))
    finally:
        pdf.close()
    assert "教学大纲" in text
    assert "郡县制" in text

    # Citations can be removed from the print copy while the stored version keeps them.
    clean = await service.export(artifact_id, format="pdf", include_citations=False)
    assert clean["filename"].endswith(".pdf")


@pytest.mark.asyncio
async def test_regenerate_only_target_section(runtime) -> None:
    service = runtime.artifacts
    assert service is not None
    from backend.core.config import AppConfig, EndpointConfig

    runtime.save_config(
        AppConfig(
            endpoints=[
                EndpointConfig(
                    id="llm",
                    kind="llm",
                    provider="openai_compat",
                    base_url="https://models.test/v1",
                    model="fake-chat",
                    timeout_s=10,
                )
            ],
            default_llm="llm",
        )
    )
    artifact = service.create(title="教学大纲测试", markdown=MARKDOWN)

    import httpx
    import respx

    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://models.test/v1/chat/completions").mock(
            return_value=httpx.Response(
                200,
                json={
                    "model": "fake-chat",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": "## 第一单元 先秦时期\n\n重写后的单元内容（《中国历史》第 3 页）。",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 50, "completion_tokens": 20},
                },
            )
        )
        updated = await service.regenerate_section(
            artifact["id"],
            heading="第一单元 先秦时期",
            instruction="压缩为一段导语",
        )

    markdown = updated["version"]["markdown"]
    assert "重写后的单元内容" in markdown
    assert "第 1 课 早期国家" in markdown
    assert "总分：100 分" in markdown
    assert updated["version"]["version"] == 2


@pytest.mark.asyncio
async def test_regenerate_by_section_id_with_duplicate_titles(runtime) -> None:
    from backend.core.config import AppConfig, EndpointConfig

    runtime.save_config(
        AppConfig(
            endpoints=[
                EndpointConfig(
                    id="llm",
                    kind="llm",
                    provider="openai_compat",
                    base_url="https://models.test/v1",
                    model="fake-chat",
                    timeout_s=10,
                )
            ],
            default_llm="llm",
        )
    )
    markdown = (
        "# 成果\n\n## 小结\n\n第一处内容。\n\n## 小结\n\n第二处内容。\n\n## 其他\n\n其他内容。\n"
    )
    service = runtime.artifacts
    assert service is not None
    artifact = service.create(title="重复标题成果", markdown=markdown)
    structure = service.get(artifact["id"])["structure"]
    assert [section["id"] for section in structure["sections"]] == ["s0", "s1", "s2"]

    import httpx
    import respx

    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://models.test/v1/chat/completions").mock(
            return_value=httpx.Response(
                200,
                json={
                    "model": "fake-chat",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": "## 小结\n\n第二处已按 ID 改写。",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 10},
                },
            )
        )
        updated = await service.regenerate_section(
            artifact["id"], section_id="s1", instruction="只改第二处"
        )

    updated_markdown = updated["version"]["markdown"]
    assert "第一处内容" in updated_markdown
    assert "第二处内容" not in updated_markdown
    assert "第二处已按 ID 改写" in updated_markdown
    assert "其他内容" in updated_markdown
    assert "validation" in updated, "重生成响应必须带校验结果"


@pytest.mark.asyncio
async def test_legacy_structure_without_ids_is_reparsed_and_regenerable(runtime) -> None:
    _configure_fake_llm(runtime)
    markdown = (
        "# 成果标题\n\n"
        "## 第一章\n\n第一章正文。\n\n"
        "### 子标题\n\n子内容。\n\n"
        "## 第二章\n\n第二章正文。"
    )
    service = runtime.artifacts
    assert service is not None
    artifact = service.create(title="旧成果", markdown=markdown)

    legacy_structure = service.get(artifact["id"])["structure"]
    _strip_section_ids(legacy_structure["sections"])
    assert all("id" not in section for section in legacy_structure["sections"])
    with runtime.db.transaction() as conn:
        conn.execute(
            "UPDATE artifact_versions SET structure_json = ? WHERE artifact_id = ?",
            (json.dumps(legacy_structure, ensure_ascii=False), artifact["id"]),
        )

    detail = service.get(artifact["id"])
    flattened: list[dict] = []

    def collect(sections: list[dict]) -> None:
        for section in sections:
            flattened.append(section)
            collect(section.get("children") or [])

    collect(detail["structure"]["sections"])
    assert [section["id"] for section in flattened] == ["s0", "s1", "s2"]
    assert all(section["id"] for section in flattened)
    assert flattened[1]["id"] == flattened[0]["children"][0]["id"], "子章节也必须带 id"

    import respx

    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://models.test/v1/chat/completions").mock(
            return_value=_fake_chat_response("## 第二章\n\n第二章已更新。")
        )
        updated = await service.regenerate_section(
            artifact["id"], section_id="s2", instruction="更新第二章"
        )

    assert updated["version"]["version"] == 2
    updated_markdown = updated["version"]["markdown"]
    assert "第二章已更新" in updated_markdown
    assert "第一章正文" in updated_markdown
    assert "子内容" in updated_markdown


@pytest.mark.asyncio
async def test_regenerate_rejects_extra_same_level_section(runtime) -> None:
    _configure_fake_llm(runtime)
    markdown = "# 成果\n\n## 第一章\n\n原正文。\n\n## 第二章\n\n第二章内容。"
    service = runtime.artifacts
    assert service is not None
    artifact = service.create(title="安全重生成", markdown=markdown)

    import respx

    content = "## 第一章\n\n新正文。\n\n## 另一个章节\n\n多余内容。"
    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://models.test/v1/chat/completions").mock(
            return_value=_fake_chat_response(content)
        )
        with pytest.raises(ValueError, match="额外的同级或更高级章节"):
            await service.regenerate_section(
                artifact["id"], section_id="s0", instruction="重写第一章"
            )

    detail = service.get(artifact["id"])
    assert detail["version"]["version"] == 1, "被拒绝的重生成不得写入新版本"
    assert detail["version"]["markdown"] == markdown
    assert len(detail["versions"]) == 1


@pytest.mark.asyncio
async def test_regenerate_allows_subsection_heading(runtime) -> None:
    _configure_fake_llm(runtime)
    markdown = "# 成果\n\n## 第一章\n\n原正文。\n\n## 第二章\n\n第二章内容。"
    service = runtime.artifacts
    assert service is not None
    artifact = service.create(title="子标题重生成", markdown=markdown)

    import respx

    content = "## 第一章\n\n新正文。\n\n### 子标题\n\n子内容。"
    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://models.test/v1/chat/completions").mock(
            return_value=_fake_chat_response(content)
        )
        updated = await service.regenerate_section(
            artifact["id"], section_id="s0", instruction="重写第一章并保留子标题"
        )

    assert updated["version"]["version"] == 2
    updated_markdown = updated["version"]["markdown"]
    assert "### 子标题" in updated_markdown
    assert "子内容" in updated_markdown
    assert "第二章内容" in updated_markdown


@pytest.mark.asyncio
async def test_docx_custom_template(runtime, tmp_path: Path) -> None:
    from docx import Document

    template_path = tmp_path / "template.docx"
    template = Document()
    template.add_paragraph("封面：{{ title }}")
    template.add_paragraph("{{ body }}")
    template.save(str(template_path))

    service = runtime.artifacts
    assert service is not None
    artifact = service.create(title="模板成果", markdown=MARKDOWN)
    exported = await service.export(
        artifact["id"], format="docx", template_path=str(template_path)
    )
    output = Document(exported["path"])
    text = "\n".join(paragraph.text for paragraph in output.paragraphs)
    assert "封面：教学大纲：中国古代史" in text
    assert "第一单元 先秦时期" in text
    assert "郡县制" in text

    with pytest.raises(ValueError, match="模板必须包含"):
        bad_template = tmp_path / "bad.docx"
        Document().save(str(bad_template))
        await service.export(
            artifact["id"], format="docx", template_path=str(bad_template)
        )

    with pytest.raises(ValueError, match="仅适用于 DOCX"):
        await service.export(
            artifact["id"], format="pdf", template_path=str(template_path)
        )


def test_artifact_api_flow(client) -> None:
    runtime = client.app.state.runtime  # type: ignore[attr-defined]
    artifact = runtime.artifacts.create(title="接口成果", markdown=MARKDOWN)

    listing = client.get("/api/artifacts").json()["items"]
    assert any(item["id"] == artifact["id"] for item in listing)

    detail = client.get(f"/api/artifacts/{artifact['id']}").json()
    assert detail["validation"]["overall"] in {"pass", "warn", "fail"}
    assert detail["structure"]["title"] == "教学大纲：中国古代史"

    edited = client.put(
        f"/api/artifacts/{artifact['id']}", json={"markdown": MARKDOWN + "\n补充说明。\n"}
    )
    assert edited.status_code == 200
    edited_body = edited.json()
    assert edited_body["version"]["version"] == 2
    assert "validation" in edited_body, "编辑响应必须带校验结果"
    assert edited_body["validation"]["overall"] in {"pass", "warn", "fail"}
    assert isinstance(edited_body["validation"]["checks"], list)

    exported = client.post(
        f"/api/artifacts/{artifact['id']}/export", json={"format": "md"}
    )
    assert exported.status_code == 200, exported.text
    path = Path(exported.json()["path"])
    assert path.is_file()

    download = client.get(f"/api/artifacts/{artifact['id']}/download/md")
    assert download.status_code == 200
    assert "补充说明" in download.text


def test_regenerate_api_returns_validation(client) -> None:
    runtime = client.app.state.runtime  # type: ignore[attr-defined]
    _configure_fake_llm(runtime)
    artifact = runtime.artifacts.create(
        title="接口重生成", markdown="# 成果\n\n## 第一章\n\n原正文。"
    )

    import respx

    with respx.mock(assert_all_called=False) as mock:
        mock.post("https://models.test/v1/chat/completions").mock(
            return_value=_fake_chat_response("## 第一章\n\n接口重写后的正文。")
        )
        response = client.post(
            f"/api/artifacts/{artifact['id']}/regenerate",
            json={"section_id": "s0", "instruction": "重写第一章"},
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert "validation" in body, "重生成响应必须带校验结果"
    assert body["validation"]["overall"] in {"pass", "warn", "fail"}
    assert body["version"]["version"] == 2
    assert "接口重写后的正文" in body["version"]["markdown"]


def test_pdf_cli_fallback_renders(tmp_path: Path) -> None:
    from backend.core.artifacts.exporter import _HTML_TEMPLATE, _render_pdf_browser_cli

    html = _HTML_TEMPLATE.format(
        body="<h1>边缘渲染测试</h1><p>这是可搜索的中文文本层。</p>"
    )
    target = tmp_path / "edge.pdf"
    ok = _render_pdf_browser_cli(html, target)
    if not ok:
        pytest.skip("当前环境没有可用的 Edge/Chrome，无法验证命令行 PDF 回退")

    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(target))
    try:
        text = pdf[0].get_textpage().get_text_range()
    finally:
        pdf.close()
    assert "边缘渲染测试" in text
