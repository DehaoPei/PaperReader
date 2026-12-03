#!/usr/bin/env python3
"""
Zotero 数据库查询辅助脚本
用于 paper-reader skill 的 Zotero 集成
"""

import sqlite3
import os
import shutil
import argparse
import sys
import json
import time
import uuid
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

_SHARED_DIR = Path(__file__).resolve().parents[2] / "_shared"
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))

from user_config import zotero_db_path, zotero_storage_dir, temp_file_path

# 默认配置
ZOTERO_DB = zotero_db_path()
STORAGE_DIR = zotero_storage_dir()
ZOTERO_DIR = ZOTERO_DB.parent
TEMP_DB = temp_file_path("zotero_readonly.sqlite")
ZOTERO_CONNECTOR_URL = "http://127.0.0.1:23119/connector/saveItems"
ZOTERO_CONNECTOR_ATTACHMENT_URL = "http://127.0.0.1:23119/connector/saveAttachment"
ATTACHMENT_ITEM_TYPE_ID = 3


def copy_db():
    """复制数据库以避免锁定"""
    shutil.copy(ZOTERO_DB, TEMP_DB)
    return sqlite3.connect(TEMP_DB)


def current_zotero_data_dir() -> Path | None:
    """Resolve Zotero's active dataDir from prefs.js when local config is stale."""
    profiles_dir = Path.home() / "Library/Application Support/Zotero/Profiles"
    marker = 'user_pref("extensions.zotero.dataDir", "'
    for candidate in profiles_dir.glob("*/prefs.js"):
        try:
            text = candidate.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line in text.splitlines():
            if marker not in line:
                continue
            start = line.find(marker) + len(marker)
            end = line.find('");', start)
            if end == -1:
                continue
            value = line[start:end]
            if value:
                return Path(value).expanduser()
    return None


def storage_dir_candidates() -> list[Path]:
    """Return candidate Zotero storage directories in priority order."""
    detected_data_dir = current_zotero_data_dir()
    candidates: list[Path] = []
    for candidate in [
        STORAGE_DIR,
        detected_data_dir / "storage" if detected_data_dir else None,
        ZOTERO_DIR / "storage",
        Path.home() / "Zotero" / "storage",
    ]:
        if not candidate:
            continue
        candidate = candidate.expanduser()
        if candidate not in candidates:
            candidates.append(candidate)
    return candidates


def snapshot_db_path() -> Path:
    """Copy the live DB to a unique temp path to avoid sqlite locks."""
    target = temp_file_path(f"zotero_snapshot_{uuid.uuid4().hex[:8]}.sqlite")
    shutil.copy(ZOTERO_DB, target)
    return target


def open_db_snapshot() -> tuple[sqlite3.Connection, Path]:
    snapshot = snapshot_db_path()
    return sqlite3.connect(snapshot), snapshot


def safe_find_item_by_arxiv_id(arxiv_id: str, title: str = "", retries: int = 10, delay: float = 1.5):
    last_error = None
    for _ in range(retries):
        conn = None
        snapshot = None
        try:
            conn, snapshot = open_db_snapshot()
            return find_item_by_arxiv_id(conn, arxiv_id, title)
        except sqlite3.OperationalError as e:
            last_error = e
            time.sleep(delay)
        finally:
            if conn:
                conn.close()
            if snapshot and snapshot.exists():
                snapshot.unlink(missing_ok=True)
    if last_error:
        raise last_error
    return None, None


def safe_pdf_path(item_id: int, retries: int = 10, delay: float = 1.5):
    last_error = None
    for _ in range(retries):
        conn = None
        snapshot = None
        try:
            conn, snapshot = open_db_snapshot()
            return get_pdf_path(conn, item_id)
        except sqlite3.OperationalError as e:
            last_error = e
            time.sleep(delay)
        finally:
            if conn:
                conn.close()
            if snapshot and snapshot.exists():
                snapshot.unlink(missing_ok=True)
    if last_error:
        raise last_error
    return None


def get_all_child_collections(conn, collection_id: int) -> list[int]:
    """递归获取所有子分类ID（包含自身）"""
    cursor = conn.cursor()
    cursor.execute("SELECT collectionID, parentCollectionID FROM collections")
    all_collections = cursor.fetchall()

    # 构建父子关系映射
    children_map = {}
    for cid, parent_id in all_collections:
        if parent_id not in children_map:
            children_map[parent_id] = []
        children_map[parent_id].append(cid)

    # 递归收集所有子分类
    result = [collection_id]
    def collect_children(cid):
        if cid in children_map:
            for child_id in children_map[cid]:
                result.append(child_id)
                collect_children(child_id)

    collect_children(collection_id)
    return result


def list_collections(conn):
    """列出所有分类"""
    cursor = conn.cursor()
    cursor.execute("""
        SELECT c.collectionID, c.collectionName, c.parentCollectionID,
               COUNT(ci.itemID) as item_count
        FROM collections c
        LEFT JOIN collectionItems ci ON c.collectionID = ci.collectionID
        GROUP BY c.collectionID
        ORDER BY c.parentCollectionID NULLS FIRST, c.collectionName
    """)

    print("ID\t| 分类名称\t\t\t| 父分类\t| 文献数")
    print("-" * 70)
    for row in cursor.fetchall():
        parent = str(row[2]) if row[2] else "根目录"
        name = row[1][:24] if row[1] else ""
        print(f"{row[0]}\t| {name:24}\t| {parent:8}\t| {row[3]}")


def list_papers_in_collection(conn, collection_id, recursive=False):
    """列出分类下的论文（支持递归子分类）"""
    cursor = conn.cursor()

    if recursive:
        collection_ids = get_all_child_collections(conn, collection_id)
        placeholders = ','.join('?' * len(collection_ids))
        query = f"""
            SELECT DISTINCT i.itemID, idv.value as title,
                   (SELECT value FROM itemData id2
                    JOIN itemDataValues idv2 ON id2.valueID = idv2.valueID
                    JOIN fields f2 ON id2.fieldID = f2.fieldID
                    WHERE id2.itemID = i.itemID AND f2.fieldName = 'date' LIMIT 1) as date
            FROM items i
            JOIN collectionItems ci ON i.itemID = ci.itemID
            JOIN itemData id ON i.itemID = id.itemID
            JOIN itemDataValues idv ON id.valueID = idv.valueID
            JOIN fields f ON id.fieldID = f.fieldID
            WHERE ci.collectionID IN ({placeholders})
              AND f.fieldName = 'title'
              AND i.itemTypeID NOT IN (14, 3)
            ORDER BY date DESC
        """
        cursor.execute(query, collection_ids)
        print(f"(递归查询，包含 {len(collection_ids)} 个分类)")
    else:
        cursor.execute("""
            SELECT i.itemID, idv.value as title,
                   (SELECT value FROM itemData id2
                    JOIN itemDataValues idv2 ON id2.valueID = idv2.valueID
                    JOIN fields f2 ON id2.fieldID = f2.fieldID
                    WHERE id2.itemID = i.itemID AND f2.fieldName = 'date' LIMIT 1) as date
            FROM items i
            JOIN collectionItems ci ON i.itemID = ci.itemID
            JOIN itemData id ON i.itemID = id.itemID
            JOIN itemDataValues idv ON id.valueID = idv.valueID
            JOIN fields f ON id.fieldID = f.fieldID
            WHERE ci.collectionID = ?
              AND f.fieldName = 'title'
              AND i.itemTypeID NOT IN (14, 3)
            ORDER BY date DESC
        """, (collection_id,))

    print("ItemID\t| 日期\t\t| 标题")
    print("-" * 80)
    for row in cursor.fetchall():
        title = row[1][:50] if row[1] else ""
        date = row[2][:10] if row[2] else "N/A"
        print(f"{row[0]}\t| {date}\t| {title}")


def search_paper(conn, keyword):
    """搜索论文标题"""
    cursor = conn.cursor()
    cursor.execute("""
        SELECT i.itemID, idv.value as title,
               (SELECT value FROM itemData id2
                JOIN itemDataValues idv2 ON id2.valueID = idv2.valueID
                JOIN fields f2 ON id2.fieldID = f2.fieldID
                WHERE id2.itemID = i.itemID AND f2.fieldName = 'date' LIMIT 1) as date
        FROM items i
        JOIN itemData id ON i.itemID = id.itemID
        JOIN itemDataValues idv ON id.valueID = idv.valueID
        JOIN fields f ON id.fieldID = f.fieldID
        WHERE f.fieldName = 'title'
          AND i.itemTypeID NOT IN (14, 3)
          AND idv.value LIKE ?
        ORDER BY date DESC
        LIMIT 20
    """, (f"%{keyword}%",))

    print(f"搜索: '{keyword}'")
    print("ItemID\t| 日期\t\t| 标题")
    print("-" * 80)
    for row in cursor.fetchall():
        title = row[1][:50] if row[1] else ""
        date = row[2][:10] if row[2] else "N/A"
        print(f"{row[0]}\t| {date}\t| {title}")


def get_pdf_path(conn, item_id, verbose=True):
    """获取论文 PDF 路径"""
    cursor = conn.cursor()
    cursor.execute("""
        SELECT ia.path, items.key,
               (SELECT value FROM itemData id
                JOIN itemDataValues idv ON id.valueID = idv.valueID
                JOIN fields f ON id.fieldID = f.fieldID
                WHERE id.itemID = ia.parentItemID AND f.fieldName = 'title') as title
        FROM itemAttachments ia
        JOIN items ON ia.itemID = items.itemID
        WHERE ia.parentItemID = ? AND ia.contentType = 'application/pdf'
    """, (item_id,))

    row = cursor.fetchone()
    if row:
        path, key, title = row
        if path and path.startswith('storage:'):
            filename = path.replace('storage:', '')
            if verbose:
                print(f"标题: {title}")
            for storage_dir in storage_dir_candidates():
                full_path = storage_dir / key / filename
                if verbose:
                    print(f"PDF路径: {full_path}")
                if full_path.exists():
                    if verbose:
                        print("文件存在: Yes")
                    return str(full_path)
                if verbose:
                    print("文件存在: No")
    elif verbose:
        print(f"未找到 itemID={item_id} 的 PDF 附件")
    return None


def fetch_arxiv_metadata(arxiv_id: str) -> dict | None:
    """Fetch basic metadata for an arXiv paper via arXiv Atom API."""
    url = (
        "https://export.arxiv.org/api/query?"
        + urllib.parse.urlencode({"search_query": f"id:{arxiv_id}", "start": 0, "max_results": 1})
    )
    with urllib.request.urlopen(url, timeout=20) as resp:
        data = resp.read()
    root = ET.fromstring(data)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    entry = root.find("atom:entry", ns)
    if entry is None:
        return None

    title = " ".join((entry.findtext("atom:title", default="", namespaces=ns) or "").split())
    summary = " ".join((entry.findtext("atom:summary", default="", namespaces=ns) or "").split())
    published = entry.findtext("atom:published", default="", namespaces=ns)
    authors = []
    for author in entry.findall("atom:author", ns):
        name = (author.findtext("atom:name", default="", namespaces=ns) or "").strip()
        if not name:
            continue
        parts = name.split()
        authors.append({
            "firstName": " ".join(parts[:-1]) if len(parts) > 1 else "",
            "lastName": parts[-1] if parts else name,
            "creatorType": "author",
        })

    return {
        "title": title,
        "summary": summary,
        "published": published[:10],
        "authors": authors,
        "abs_url": f"https://arxiv.org/abs/{arxiv_id}",
        "pdf_url": f"https://arxiv.org/pdf/{arxiv_id}.pdf",
    }


def find_item_candidates_by_arxiv_id(conn, arxiv_id: str, title: str = "") -> list[dict[str, Any]]:
    """Find top-level Zotero items by arXiv ID or exact title."""
    cursor = conn.cursor()
    cursor.execute("""
        SELECT DISTINCT i.itemID,
               MAX(CASE WHEN f.fieldName = 'title' THEN idv.value END) as title,
               MAX(CASE WHEN f.fieldName = 'url' THEN idv.value END) as url,
               MAX(CASE WHEN f.fieldName = 'extra' THEN idv.value END) as extra
        FROM items i
        LEFT JOIN itemData id ON i.itemID = id.itemID
        LEFT JOIN itemDataValues idv ON id.valueID = idv.valueID
        LEFT JOIN fields f ON id.fieldID = f.fieldID
        WHERE i.itemTypeID NOT IN (14, ?)
        GROUP BY i.itemID
    """, (ATTACHMENT_ITEM_TYPE_ID,))
    matches = []
    for item_id, found_title, url, extra in cursor.fetchall():
        found_title = found_title or ""
        url = url or ""
        extra = extra or ""
        if arxiv_id and (arxiv_id in url or arxiv_id in extra):
            matches.append({"item_id": item_id, "title": found_title, "url": url, "extra": extra})
            continue
        if title and found_title.strip().lower() == title.strip().lower():
            matches.append({"item_id": item_id, "title": found_title, "url": url, "extra": extra})
    return matches


def find_item_by_arxiv_id(conn, arxiv_id: str, title: str = "") -> tuple[int | None, str | None]:
    """Return the best matching item, preferring one with a real local PDF."""
    candidates = find_item_candidates_by_arxiv_id(conn, arxiv_id, title)
    if not candidates:
        return None, None

    for candidate in candidates:
        pdf_path = get_pdf_path(conn, candidate["item_id"], verbose=False)
        if pdf_path and Path(pdf_path).exists():
            return candidate["item_id"], candidate["title"]
    return candidates[0]["item_id"], candidates[0]["title"]


def save_items_via_connector(payload: dict) -> None:
    req = urllib.request.Request(
        ZOTERO_CONNECTOR_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()


def save_attachment_via_connector(session_id: str, parent_item_id: str, pdf_url: str, title: str = "Full Text PDF") -> None:
    """Push a PDF attachment into Zotero for an item created in the same connector session."""
    with urllib.request.urlopen(pdf_url, timeout=60) as resp:
        data = resp.read()
    metadata = {
        "id": f"att-{uuid.uuid4().hex[:8]}",
        "url": pdf_url,
        "contentType": "application/pdf",
        "parentItemID": parent_item_id,
        "title": title,
    }
    req = urllib.request.Request(
        f"{ZOTERO_CONNECTOR_ATTACHMENT_URL}?sessionID={urllib.parse.quote(session_id)}",
        data=data,
        headers={
            "Content-Type": "application/pdf",
            "X-Metadata": json.dumps(metadata, ensure_ascii=False),
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        resp.read()


def ensure_arxiv_item(arxiv_id: str, wait_seconds: int = 45) -> dict:
    """Ensure an arXiv paper exists in Zotero and prefer its local storage PDF."""
    metadata = fetch_arxiv_metadata(arxiv_id)
    if not metadata:
        return {"ok": False, "error": f"无法获取 arXiv 元数据: {arxiv_id}"}

    item_id, found_title = safe_find_item_by_arxiv_id(arxiv_id, metadata["title"])
    if item_id:
        pdf_path = safe_pdf_path(item_id)
        if pdf_path and Path(pdf_path).exists():
            return {
                "ok": True,
                "imported": False,
                "item_id": item_id,
                "title": found_title or metadata["title"],
                "pdf_path": pdf_path,
                "storage_dir": str(Path(pdf_path).parent.parent),
            }

    temp_item_id = f"item-{uuid.uuid4().hex[:8]}"
    session_id = f"codex-{uuid.uuid4()}"
    item = {
        "id": temp_item_id,
        "itemType": "journalArticle",
        "title": metadata["title"],
        "creators": metadata["authors"],
        "abstractNote": metadata["summary"],
        "date": metadata["published"],
        "url": metadata["abs_url"],
        "archive": "arXiv",
        "archiveLocation": arxiv_id,
        "libraryCatalog": "arXiv.org",
        "extra": f"arXiv: {arxiv_id}",
        "attachments": [],
        "tags": [],
    }
    payload = {
        "sessionID": session_id,
        "uri": metadata["abs_url"],
        "items": [item],
        "cookie": "",
    }
    save_items_via_connector(payload)
    try:
        save_attachment_via_connector(session_id, temp_item_id, metadata["pdf_url"])
    except Exception:
        # We'll still poll for the item; if attachment save failed, caller can fall back later.
        pass

    deadline = time.time() + wait_seconds
    latest_pdf_path = None
    while time.time() < deadline:
        time.sleep(2)
        item_id, found_title = safe_find_item_by_arxiv_id(arxiv_id, metadata["title"], retries=3, delay=1)
        pdf_path = safe_pdf_path(item_id, retries=3, delay=1) if item_id else None
        if item_id:
            latest_pdf_path = pdf_path
            if pdf_path and Path(pdf_path).exists():
                return {
                    "ok": True,
                    "imported": True,
                    "item_id": item_id,
                    "title": found_title or metadata["title"],
                    "pdf_path": pdf_path,
                    "storage_dir": str(Path(pdf_path).parent.parent),
                }

    item_id, found_title = safe_find_item_by_arxiv_id(arxiv_id, metadata["title"], retries=3, delay=1)
    if item_id:
        pdf_path = safe_pdf_path(item_id, retries=3, delay=1)
        return {
            "ok": True,
            "imported": True,
            "item_id": item_id,
            "title": found_title or metadata["title"],
            "pdf_path": pdf_path or latest_pdf_path,
            "storage_dir": str(Path(pdf_path).parent.parent) if pdf_path else None,
        }
    return {"ok": False, "error": f"导入 Zotero 失败: {arxiv_id}"}


def get_collection_path(conn, collection_id):
    """获取分类的完整路径"""
    cursor = conn.cursor()
    cursor.execute("SELECT collectionID, collectionName, parentCollectionID FROM collections")
    collections = {row[0]: {'name': row[1], 'parent': row[2]} for row in cursor.fetchall()}

    path_parts = []
    current = collection_id
    while current:
        if current in collections:
            path_parts.insert(0, collections[current]['name'])
            current = collections[current]['parent']
        else:
            break
    return '/'.join(path_parts)


def get_item_collections(conn, item_id):
    """获取论文所在的所有分类"""
    cursor = conn.cursor()
    cursor.execute("""
        SELECT c.collectionID, c.collectionName
        FROM collections c
        JOIN collectionItems ci ON c.collectionID = ci.collectionID
        WHERE ci.itemID = ?
    """, (item_id,))
    return cursor.fetchall()


def add_to_collection_db(item_id, collection_id):
    """将论文添加到分类（需要直接操作原数据库）"""
    # 注意：这会直接修改 Zotero 数据库，需谨慎
    conn = sqlite3.connect(ZOTERO_DB)
    cursor = conn.cursor()
    try:
        # 检查是否已存在
        cursor.execute("""
            SELECT 1 FROM collectionItems
            WHERE collectionID = ? AND itemID = ?
        """, (collection_id, item_id))
        if cursor.fetchone():
            print(f"论文 {item_id} 已在分类 {collection_id} 中")
            return False

        # 添加到分类
        cursor.execute("""
            INSERT INTO collectionItems (collectionID, itemID, orderIndex)
            VALUES (?, ?, 0)
        """, (collection_id, item_id))
        conn.commit()
        print(f"已将论文 {item_id} 添加到分类 {collection_id}")
        return True
    except Exception as e:
        print(f"添加失败: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()


def remove_from_collection_db(item_id, collection_id):
    """从分类中移除论文"""
    conn = sqlite3.connect(ZOTERO_DB)
    cursor = conn.cursor()
    try:
        cursor.execute("""
            DELETE FROM collectionItems
            WHERE collectionID = ? AND itemID = ?
        """, (collection_id, item_id))
        if cursor.rowcount > 0:
            conn.commit()
            print(f"已从分类 {collection_id} 移除论文 {item_id}")
            return True
        else:
            print(f"论文 {item_id} 不在分类 {collection_id} 中")
            return False
    except Exception as e:
        print(f"移除失败: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()


def move_to_collection(item_id, new_collection_id, old_collection_id=None):
    """移动论文到新分类（先添加到新分类，再从旧分类移除）"""
    # 先添加到新分类
    add_to_collection_db(item_id, new_collection_id)

    # 如果指定了旧分类，从旧分类移除
    if old_collection_id:
        remove_from_collection_db(item_id, old_collection_id)


def find_collection_by_name(conn, name):
    """根据名称查找分类"""
    cursor = conn.cursor()
    cursor.execute("""
        SELECT collectionID, collectionName, parentCollectionID
        FROM collections
        WHERE collectionName LIKE ?
    """, (f"%{name}%",))
    results = cursor.fetchall()
    for r in results:
        path = get_collection_path(conn, r[0])
        print(f"ID: {r[0]}, 路径: {path}")
    return results


def get_paper_info(conn, item_id):
    """获取论文详细信息"""
    cursor = conn.cursor()

    # 获取标题
    cursor.execute("""
        SELECT idv.value
        FROM itemData id
        JOIN itemDataValues idv ON id.valueID = idv.valueID
        JOIN fields f ON id.fieldID = f.fieldID
        WHERE id.itemID = ? AND f.fieldName = 'title'
    """, (item_id,))
    title_row = cursor.fetchone()
    title = title_row[0] if title_row else "Unknown"

    # 获取其他字段
    cursor.execute("""
        SELECT f.fieldName, idv.value
        FROM itemData id
        JOIN itemDataValues idv ON id.valueID = idv.valueID
        JOIN fields f ON id.fieldID = f.fieldID
        WHERE id.itemID = ?
    """, (item_id,))
    fields = {row[0]: row[1] for row in cursor.fetchall()}

    # 获取所在分类
    collections = get_item_collections(conn, item_id)
    collection_paths = [get_collection_path(conn, c[0]) for c in collections]

    print(f"ItemID: {item_id}")
    print(f"标题: {title}")
    print(f"日期: {fields.get('date', 'N/A')}")
    print(f"URL: {fields.get('url', 'N/A')}")
    print(f"所在分类: {', '.join(collection_paths) if collection_paths else '无'}")

    return {
        'item_id': item_id,
        'title': title,
        'fields': fields,
        'collections': collections,
        'collection_paths': collection_paths
    }


def main():
    parser = argparse.ArgumentParser(description='Zotero 数据库查询工具')
    subparsers = parser.add_subparsers(dest='command', help='子命令')

    # 列出分类
    subparsers.add_parser('collections', help='列出所有分类')

    # 列出分类下的论文
    papers_parser = subparsers.add_parser('papers', help='列出分类下的论文')
    papers_parser.add_argument('collection_id', type=int, help='分类ID')
    papers_parser.add_argument('--recursive', '-r', action='store_true', help='递归包含子分类')

    # 搜索论文
    search_parser = subparsers.add_parser('search', help='搜索论文')
    search_parser.add_argument('keyword', help='搜索关键词')

    # 获取 PDF 路径
    pdf_parser = subparsers.add_parser('pdf', help='获取 PDF 路径')
    pdf_parser.add_argument('item_id', type=int, help='论文 ItemID')

    # 确保 arXiv 论文已导入 Zotero
    ensure_parser = subparsers.add_parser('ensure-arxiv', help='确保 arXiv 论文已导入 Zotero，并优先返回本地 PDF 路径')
    ensure_parser.add_argument('arxiv_id', help='arXiv ID')
    ensure_parser.add_argument('--wait-seconds', type=int, default=45, help='等待 Zotero 下载本地 PDF 的秒数')

    # 获取论文信息
    info_parser = subparsers.add_parser('info', help='获取论文详细信息')
    info_parser.add_argument('item_id', type=int, help='论文 ItemID')

    # 查找分类
    find_parser = subparsers.add_parser('find-collection', help='根据名称查找分类')
    find_parser.add_argument('name', help='分类名称（支持模糊匹配）')

    # 添加到分类
    add_parser = subparsers.add_parser('add-to-collection', help='将论文添加到分类')
    add_parser.add_argument('item_id', type=int, help='论文 ItemID')
    add_parser.add_argument('collection_id', type=int, help='目标分类ID')

    # 从分类移除
    remove_parser = subparsers.add_parser('remove-from-collection', help='从分类移除论文')
    remove_parser.add_argument('item_id', type=int, help='论文 ItemID')
    remove_parser.add_argument('collection_id', type=int, help='分类ID')

    # 移动到新分类
    move_parser = subparsers.add_parser('move', help='移动论文到新分类')
    move_parser.add_argument('item_id', type=int, help='论文 ItemID')
    move_parser.add_argument('new_collection_id', type=int, help='新分类ID')
    move_parser.add_argument('--from', dest='old_collection_id', type=int, help='旧分类ID（可选）')

    args = parser.parse_args()

    if not ZOTERO_DB.exists():
        print(f"Zotero 数据库不存在: {ZOTERO_DB}")
        return

    if args.command == 'ensure-arxiv':
        result = ensure_arxiv_item(args.arxiv_id, wait_seconds=args.wait_seconds)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    conn = copy_db()
    try:
        if args.command == 'collections':
            list_collections(conn)
        elif args.command == 'papers':
            list_papers_in_collection(conn, args.collection_id, recursive=args.recursive)
        elif args.command == 'search':
            search_paper(conn, args.keyword)
        elif args.command == 'pdf':
            get_pdf_path(conn, args.item_id)
        elif args.command == 'info':
            get_paper_info(conn, args.item_id)
        elif args.command == 'find-collection':
            find_collection_by_name(conn, args.name)
        elif args.command == 'add-to-collection':
            add_to_collection_db(args.item_id, args.collection_id)
        elif args.command == 'remove-from-collection':
            remove_from_collection_db(args.item_id, args.collection_id)
        elif args.command == 'move':
            move_to_collection(args.item_id, args.new_collection_id, args.old_collection_id)
        else:
            parser.print_help()
    finally:
        conn.close()


if __name__ == '__main__':
    main()
