#!/usr/bin/env python3
"""Build an Obsidian master table from saved academic paper notes."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path, PurePosixPath
from typing import Any


START = "<!-- PAPER-READING-TABLE:START -->"
END = "<!-- PAPER-READING-TABLE:END -->"
TABLE_NAME = "论文阅读总表.md"
SKILL_DIR = Path(__file__).resolve().parents[1]
SHARED_DIR = SKILL_DIR.parent / "_shared"


def deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_config() -> dict[str, Any]:
    default_path = SHARED_DIR / "user-config.json"
    local_path = SHARED_DIR / "user-config.local.json"
    config = json.loads(default_path.read_text(encoding="utf-8"))
    if local_path.exists():
        config = deep_merge(config, json.loads(local_path.read_text(encoding="utf-8")))
    return config


def expand_path(value: str) -> Path:
    return Path(value).expanduser().resolve()


def parse_list(value: str) -> list[str]:
    value = value.strip()
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]
    items = []
    for item in value.split(","):
        cleaned = item.strip().strip('"\'')
        if cleaned:
            items.append(cleaned)
    return items


def parse_frontmatter(text: str) -> dict[str, Any]:
    match = re.match(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", text, re.S)
    if not match:
        return {}
    data: dict[str, Any] = {}
    for line in match.group(1).splitlines():
        item = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)$", line)
        if not item:
            continue
        key, raw = item.groups()
        raw = raw.strip()
        if raw.startswith("[") and raw.endswith("]"):
            data[key] = parse_list(raw)
        else:
            data[key] = raw.strip('"\'')
    return data


def section(text: str, heading: str) -> str:
    match = re.search(
        rf"(?ms)^##\s+{re.escape(heading)}(?:[ \t]+/[ \t]+[^\r\n]*)?[ \t]*$\n(.*?)(?=^##\s+|\Z)", text
    )
    return match.group(1).strip() if match else ""


def first_content(block: str) -> str:
    for raw in block.splitlines():
        line = raw.strip()
        if (
            not line
            or line.startswith("<!--")
            or line.startswith("![[")
            or line.startswith("#")
            or line.startswith("```")
        ):
            continue
        if line.startswith("|") or re.match(r"^[-:| ]+$", line):
            continue
        line = re.sub(r"^>\s*(?:\[![^]]+\]\s*)?", "", line)
        line = re.sub(r"^(?:[-*]|\d+\.)\s+", "", line)
        if line:
            return line
    return ""


def labeled_values(text: str, labels: list[str], limit: int = 2) -> list[str]:
    found = []
    label_pattern = "|".join(re.escape(label) for label in labels)
    pattern = re.compile(
        rf"(?m)^\s*(?:(?:[-*>]|\d+\.)\s*)*\*\*(?:{label_pattern})\*\*\s*[:：]\s*(.+)$"
    )
    for value in pattern.findall(text):
        if value.strip() and value.strip() not in found:
            found.append(value.strip())
        if len(found) >= limit:
            break
    return found


def plain_labeled_values(text: str, labels: list[str], limit: int = 2) -> list[str]:
    found = []
    label_pattern = "|".join(re.escape(label) for label in labels)
    pattern = re.compile(
        rf"(?mi)^\s*(?:(?:[-*>]|\d+\.)\s*)*(?:\*\*)?(?:{label_pattern})(?:\*\*)?\s*[:：]\s*(.+)$"
    )
    for value in pattern.findall(text):
        if value.strip() and value.strip() not in found:
            found.append(value.strip())
        if len(found) >= limit:
            break
    return found


def clean_cell(value: str, limit: int = 320) -> str:
    value = re.sub(r"!\[\[[^]]+\]\]", "", value)
    value = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", value)
    value = re.sub(r"\[\[([^\]]+)\]\]", lambda m: Path(m.group(1)).name, value)
    value = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", value)
    value = re.sub(r"<[^>]+>", "", value)
    value = value.replace("**", "").replace("__", "").replace("`", "")
    value = re.sub(r"\s+", " ", value).strip(" -:：#>\t\r\n")
    value = value.replace("|", "/")
    if len(value) > limit:
        value = value[: limit - 1].rstrip() + "…"
    return value


def table_value(text: str, labels: list[str]) -> str:
    for label in labels:
        match = re.search(rf"(?mi)^\|\s*{re.escape(label)}\s*\|\s*(.*?)\s*\|\s*$", text)
        if match:
            return clean_cell(match.group(1))
    return ""


def is_paper_note(path: Path, notes_path: Path, text: str, meta: dict[str, Any]) -> bool:
    relative = path.relative_to(notes_path)
    if any(part in {"_概念", "assets"} for part in relative.parts[:-1]):
        return False
    stem = path.stem
    if stem in {"assets", "CANVAS", "论文笔记", "_待整理", "论文阅读总表"}:
        return False
    if any(token in stem for token in ("时间线", "知识图谱", "索引", "MOC", "代表论文")):
        return False
    if meta.get("type") in {"moc", "index", "timeline", "knowledge-graph"}:
        return False
    has_identity = bool(meta.get("method_name") or (meta.get("title") and meta.get("year")))
    has_reader_sections = "## 一句话总结" in text and "## 论文信息" in text
    return has_identity or has_reader_sections


def infer_topic(path: Path, notes_path: Path, meta: dict[str, Any], keywords: list[str]) -> str:
    explicit = str(meta.get("topic_area") or meta.get("topic") or "").strip()
    if explicit:
        return clean_cell(explicit, 100)
    parent = path.relative_to(notes_path).parts[0] if len(path.relative_to(notes_path).parts) > 1 else ""
    topics = {
        "BiomedicalOmics": "Biomedical Multi-omics",
        "ComputationalPathology": "Computational Pathology",
        "DETR": "Object Detection / DETR",
        "MultiModel": "Multimodal Learning",
        "NucleiAnalysis": "Nuclei Analysis",
        "PathologyRegistration": "Pathology Image Registration",
        "StableDiffusion": "Diffusion Models / Medical Imaging",
        "TransplantPathology": "Liver / Transplant Pathology",
        "VirtualCell": "Virtual Cell Modeling",
        "VirtualStaining": "Virtual Staining",
        "_待整理": "To Organize",
    }
    if parent in topics:
        return topics[parent]
    joined = " ".join(keywords).lower()
    if "pathology-agent" in joined or "evidence-adjudication" in joined:
        return "Pathology Agents"
    if "medical-agent" in joined or "agent-memory" in joined:
        return "Medical Agents"
    if "pathology" in joined:
        return "Computational Pathology"
    return "Medical AI"


def extract_title(text: str, meta: dict[str, Any], fallback: str) -> str:
    full = re.search(r"(?mi)^\s*[-*]\s*\*\*(?:全名|Full Title)\*\*\s*[:：]\s*(.+)$", text)
    if not full:
        full = re.search(r"(?mi)^\s*[-*]\s*(?:全名|Full Title)\s*[:：]\s*(.+)$", text)
    if full:
        return clean_cell(full.group(1))
    title = str(meta.get("title") or "").strip()
    if title:
        return clean_cell(title)
    h1 = re.search(r"(?m)^#\s+(?:论文笔记[:：]\s*)?(.+)$", text)
    return clean_cell(h1.group(1) if h1 else fallback)


def extract_takeaway(text: str) -> str:
    value = first_content(section(text, "一句话总结"))
    if value:
        return clean_cell(value)
    labeled = labeled_values(text, ["关键变化", "核心", "主要贡献", "解决问题"], 1)
    if labeled:
        return clean_cell(labeled[0])
    for heading in ("核心贡献", "核心想法", "它解决的问题", "要解决什么问题"):
        value = first_content(section(text, heading))
        if value:
            return clean_cell(value)
    return "原笔记未记录明确摘要，需重新整理"


def extract_findings(text: str) -> str:
    quick = section(text, "速查卡片") or section(text, "快速卡片")
    values = labeled_values(quick, ["结果", "主结果", "最强证据", "关键发现"], 2)
    if not values:
        values = plain_labeled_values(
            quick,
            ["结果", "主结果", "主要结果", "最强证据", "关键发现", "性能", "加速", "价值", "Results", "Performance", "Main result"],
            2,
        )
    if not values:
        values = labeled_values(text, ["结果", "主结果", "最强证据", "关键发现", "影响"], 2)
    if not values:
        values = plain_labeled_values(
            text,
            ["结果", "主结果", "主要结果", "最强证据", "关键发现", "性能", "加速", "价值", "影响", "Results", "Performance", "Main result"],
            2,
        )
    if values:
        return clean_cell("；".join(values))
    for heading in ("主要结果", "主结果解读", "实验结果", "关键发现"):
        value = first_content(section(text, heading))
        if value:
            return clean_cell(value)
    return "原笔记未记录明确实验结果"


def make_record(path: Path, notes_path: Path, text: str, meta: dict[str, Any]) -> dict[str, Any]:
    name = clean_cell(str(meta.get("method_name") or path.stem), 100)
    title = extract_title(text, meta, path.stem)
    journal = clean_cell(
        str(meta.get("journal") or meta.get("venue") or meta.get("paper_type") or "")
        or table_value(text, ["期刊", "会议", "Venue"])
        or "未注明",
        120,
    )
    raw_keywords = meta.get("keywords") or meta.get("tags") or []
    if isinstance(raw_keywords, str):
        raw_keywords = parse_list(raw_keywords)
    keywords = [clean_cell(str(item), 60) for item in raw_keywords]
    keywords = [item for item in keywords if item.lower() not in {"paper", "paper-index"}]
    keywords = list(dict.fromkeys(item for item in keywords if item))[:8]
    relative = path.relative_to(notes_path).with_suffix("").as_posix()
    try:
        year = int(str(meta.get("year") or "0"))
    except ValueError:
        year = 0
    topic = infer_topic(path, notes_path, meta, keywords)
    return {
        "path": relative,
        "name": name,
        "title": title,
        "journal": journal,
        "topic": topic,
        "keywords": ", ".join(keywords) if keywords else topic,
        "takeaway": extract_takeaway(text),
        "findings": extract_findings(text),
        "year": year,
    }


def render_table(records: list[dict[str, Any]]) -> str:
    rows = [
        "| 序号 | Aa Name | Title | Journal | Topic Area | Keywords | Key Takeaway | Key Findings |",
        "|---:|---|---|---|---|---|---|---|",
    ]
    for index, record in enumerate(records, start=1):
        name_link = f"[[{record['path']}\\|{record['name']}]]"
        rows.append(
            "| " + " | ".join(
                [
                    str(index),
                    name_link,
                    record["title"],
                    record["journal"],
                    record["topic"],
                    record["keywords"],
                    record["takeaway"],
                    record["findings"],
                ]
            ) + " |"
        )
    return "\n".join(rows)


def paper_identity(record: dict[str, Any]) -> tuple[str, int]:
    title = re.sub(r"[^\w]+", " ", record["title"].casefold(), flags=re.UNICODE)
    return re.sub(r"\s+", " ", title).strip(), record["year"]


def canonical_rank(record: dict[str, Any]) -> tuple[int, int, str]:
    parts = PurePosixPath(record["path"]).parts[:-1]
    copy_directory_penalty = sum(bool(re.search(r"\s+\d+$", part)) for part in parts)
    return copy_directory_penalty, len(record["path"]), record["path"].casefold()


def update_document(target: Path, table: str) -> None:
    # Obsidian needs the table separated from adjacent HTML comment blocks.
    managed = f"{START}\n\n{table}\n\n{END}"
    if target.exists():
        current = target.read_text(encoding="utf-8-sig")
        if START in current and END in current:
            updated = re.sub(
                rf"{re.escape(START)}.*?{re.escape(END)}",
                lambda _: managed,
                current,
                flags=re.S,
            )
        else:
            updated = current.rstrip() + "\n\n" + managed + "\n"
    else:
        updated = (
            "---\n"
            "title: 论文阅读总表\n"
            "type: paper-reading-table\n"
            "---\n\n"
            "# 论文阅读总表\n\n"
            "> 自动汇总已阅读论文。Aa Name 可点击进入对应精读笔记。\n\n"
            f"{managed}\n"
        )
    target.write_text(updated, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--note", type=Path, help="A saved paper note; the full table is rebuilt")
    group.add_argument("--backfill", action="store_true", help="Rebuild from every paper note")
    args = parser.parse_args()

    config = load_config()
    vault_path = expand_path(config["paths"]["obsidian_vault"])
    notes_path = vault_path / config["paths"].get("paper_notes_folder", "论文笔记")
    if args.note:
        note = args.note.expanduser().resolve()
        if notes_path.resolve() not in note.parents or not note.exists():
            raise SystemExit(f"Note is missing or outside NOTES_PATH: {note}")

    records = []
    for path in sorted(notes_path.rglob("*.md")):
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        meta = parse_frontmatter(text)
        if is_paper_note(path, notes_path, text, meta):
            records.append(make_record(path, notes_path, text, meta))

    source_count = len(records)
    unique_paths = {record["path"]: record for record in records}
    duplicate_paths = source_count - len(unique_paths)

    unique_papers: dict[tuple[str, int], dict[str, Any]] = {}
    for record in unique_paths.values():
        identity = paper_identity(record)
        current = unique_papers.get(identity)
        if current is None or canonical_rank(record) < canonical_rank(current):
            unique_papers[identity] = record
    duplicate_papers = len(unique_paths) - len(unique_papers)
    records = sorted(unique_papers.values(), key=lambda item: (-item["year"], item["name"].casefold()))
    target = notes_path / TABLE_NAME
    update_document(target, render_table(records))
    print(
        json.dumps(
            {
                "table": str(target),
                "rows": len(records),
                "duplicate_paths": duplicate_paths,
                "duplicate_papers": duplicate_papers,
                "notes_path": str(notes_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
