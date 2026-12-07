#!/usr/bin/env python3
"""
Качественная индексация документации ESP-IDF + knowledge base в LanceDB.

Особенности:
- Умное разбиение Markdown (по заголовкам + размер)
- Умное разбиение кода C/H (по функциям / логическим блокам)
- Фильтрация по типу файла и папке
- Метаданные для фильтрации при поиске
- Поддержка сильных embedding-моделей (BGE, Qwen3, Nomic...)
"""

from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path
from typing import Iterable

import lancedb
from lancedb.embeddings import get_registry
from lancedb.pydantic import LanceModel, Vector

ROOT = Path(__file__).parent.parent
DOCS_DIR = ROOT / "docs"
KNOWLEDGE_DIR = ROOT / "knowledge"
DB_PATH = ROOT / "lancedb"
TABLE_NAME = "esp_idf_hardware"

ALLOWED_EXTENSIONS = {
    ".md", ".markdown", ".rst", ".txt",
    ".c", ".h", ".cpp", ".hpp", ".py",
}

SKIP_DIRS = {
    ".git", "__pycache__", "build", "managed_components",
    "node_modules", ".venv", "venv", "chroma_db", "lancedb",
}

MARKDOWN_TARGET_CHARS = 1100
MARKDOWN_MAX_CHARS = 1600
CODE_TARGET_CHARS = 900
CODE_MAX_CHARS = 1400
OVERLAP_CHARS = 180

MODEL_PRESETS = {
    "mini": "sentence-transformers/all-MiniLM-L6-v2",
    "bge-small": "BAAI/bge-small-en-v1.5",
    "bge-base": "BAAI/bge-base-en-v1.5",
    "nomic": "nomic-ai/nomic-embed-text-v1.5",
    "bge-m3": "BAAI/bge-m3",
    "qwen3-0.6b": "Qwen/Qwen3-Embedding-0.6B",
    "qwen3-4b": "Qwen/Qwen3-Embedding-4B",
    "qwen3-8b": "Qwen/Qwen3-Embedding-8B",
    "jina-code": "jinaai/jina-embeddings-v2-base-code",
    "nomic-code": "nomic-ai/nomic-embed-code",
}

DEFAULT_MODEL = "bge-base"


def resolve_model_name(name: str) -> str:
    key = name.lower().strip()
    return MODEL_PRESETS.get(key, name)


def get_embedding_function(model_name: str = DEFAULT_MODEL, device: str = "auto"):
    resolved = resolve_model_name(model_name)
    print(f"Embedding model : {resolved}")
    kwargs = {"name": resolved}
    if device and device != "auto":
        kwargs["device"] = device
    if any(x in resolved.lower() for x in ["qwen", "nomic", "jina", "gte"]):
        kwargs["trust_remote_code"] = True
    try:
        return get_registry().get("sentence-transformers").create(**kwargs)
    except Exception as e:
        print(f"[ERROR] Не удалось загрузить модель '{resolved}': {e}")
        print("Попробуйте: --model bge-small  или  --model bge-base")
        raise


def make_schema(embed_func):
    class Document(LanceModel):
        text: str = embed_func.SourceField()
        vector: Vector(embed_func.ndims()) = embed_func.VectorField()
        source: str
        folder: str
        file_type: str
        language: str
        chunk_id: str
    return Document


def should_skip(path: Path) -> bool:
    return any(part in SKIP_DIRS for part in path.parts)


def detect_language(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in {".c", ".h"}:
        return "c"
    if ext in {".cpp", ".hpp"}:
        return "cpp"
    if ext in {".md", ".markdown"}:
        return "markdown"
    if ext == ".rst":
        return "rst"
    if ext == ".py":
        return "python"
    return "text"


def stable_id(*parts: str) -> str:
    return hashlib.md5("||".join(parts).encode("utf-8")).hexdigest()[:16]


def split_markdown(text: str) -> list[str]:
    sections = re.split(r"(?=^#{1,4}\s+)", text, flags=re.MULTILINE)
    chunks: list[str] = []
    for section in sections:
        section = section.strip()
        if not section:
            continue
        if len(section) <= MARKDOWN_MAX_CHARS:
            chunks.append(section)
            continue
        paragraphs = re.split(r"\n\s*\n", section)
        current = ""
        for para in paragraphs:
            para = para.strip()
            if not para:
                continue
            if len(current) + len(para) + 2 <= MARKDOWN_TARGET_CHARS:
                current = f"{current}\n\n{para}".strip()
            else:
                if current:
                    chunks.append(current)
                if len(para) > MARKDOWN_MAX_CHARS:
                    step = MARKDOWN_TARGET_CHARS - OVERLAP_CHARS
                    for i in range(0, len(para), step):
                        chunks.append(para[i:i + MARKDOWN_TARGET_CHARS])
                    current = ""
                else:
                    current = para
        if current:
            chunks.append(current)
    return [c for c in chunks if len(c.strip()) > 60]


def split_by_size(text: str, target: int, max_size: int) -> list[str]:
    text = text.strip()
    if len(text) <= max_size:
        return [text]
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + target, len(text))
        if end < len(text):
            newline = text.rfind("\n", start, end)
            if newline > start + target // 2:
                end = newline
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(end - OVERLAP_CHARS, start + 1)
    return chunks


def split_c_code(text: str) -> list[str]:
    text = re.sub(r"\n{3,}", "\n\n", text)
    function_starts = [
        m.start()
        for m in re.finditer(r"^[a-zA-Z_][\w\s\*\(\),]*\)\s*\{", text, flags=re.MULTILINE)
    ]
    if not function_starts:
        return split_by_size(text, CODE_TARGET_CHARS, CODE_MAX_CHARS)
    chunks: list[str] = []
    boundaries = function_starts + [len(text)]
    for i in range(len(boundaries) - 1):
        block = text[boundaries[i]:boundaries[i + 1]].strip()
        if not block:
            continue
        if len(block) <= CODE_MAX_CHARS:
            chunks.append(block)
        else:
            chunks.extend(split_by_size(block, CODE_TARGET_CHARS, CODE_MAX_CHARS))
    preamble = text[:function_starts[0]].strip()
    if len(preamble) > 80:
        chunks.insert(0, preamble)
    return [c for c in chunks if len(c.strip()) > 50]


def iter_source_files() -> Iterable[Path]:
    for base in [DOCS_DIR, KNOWLEDGE_DIR]:
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or should_skip(path):
                continue
            if path.suffix.lower() not in ALLOWED_EXTENSIONS:
                continue
            yield path


def chunk_file(path: Path) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except Exception as e:
        print(f"[WARN] Не удалось прочитать {path}: {e}")
        return []
    language = detect_language(path)
    rel = str(path.relative_to(ROOT))
    if language in {"markdown", "rst"}:
        parts = split_markdown(text)
    elif language in {"c", "cpp"}:
        parts = split_c_code(text)
    else:
        parts = split_by_size(text, MARKDOWN_TARGET_CHARS, MARKDOWN_MAX_CHARS)
    records = []
    for idx, part in enumerate(parts):
        records.append({
            "text": part,
            "source": rel,
            "folder": path.parent.name,
            "file_type": path.suffix.lower(),
            "language": language,
            "chunk_id": stable_id(rel, str(idx), part[:80]),
        })
    return records


def build_index(model_name: str = DEFAULT_MODEL, device: str = "auto", recreate: bool = True):
    print("=== IDF-Hardware-RAG :: LanceDB Indexer ===")
    print(f"Корень проекта : {ROOT}")
    print(f"Пресет/модель  : {model_name}")
    embed_func = get_embedding_function(model_name, device=device)
    schema = make_schema(embed_func)
    db = lancedb.connect(str(DB_PATH))
    if recreate and TABLE_NAME in db.table_names():
        print(f"Удаляю старую таблицу '{TABLE_NAME}'...")
        db.drop_table(TABLE_NAME)
    table = db.create_table(TABLE_NAME, schema=schema, mode="overwrite")
    all_records = []
    files = list(iter_source_files())
    print(f"Найдено файлов : {len(files)}")
    for path in files:
        records = chunk_file(path)
        all_records.extend(records)
        print(f"  + {path.relative_to(ROOT)} → {len(records)} чанков")
    if not all_records:
        print("Нет данных. Положите файлы в docs/ и knowledge/")
        return
    print(f"\nВсего чанков: {len(all_records)}")
    print("Добавляю в LanceDB...")
    batch_size = 64
    for i in range(0, len(all_records), batch_size):
        batch = all_records[i:i + batch_size]
        table.add(batch)
        print(f"  записано {min(i + batch_size, len(all_records))}/{len(all_records)}")
    print(f"\nГотово. База: {DB_PATH}, таблица: {TABLE_NAME}, чанков: {len(all_records)}")


def search_example(query: str, limit: int = 6):
    db = lancedb.connect(str(DB_PATH))
    table = db.open_table(TABLE_NAME)
    results = table.search(query).limit(limit).to_list()
    print(f"\nРезультаты по запросу: «{query}»\n")
    for i, row in enumerate(results, 1):
        print(f"[{i}] {row['source']}  ({row['language']})")
        print(row["text"][:350].replace("\n", " "))
        print("---")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Индексация ESP-IDF docs в LanceDB",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Пресет или HF ID модели")
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda", "mps"])
    parser.add_argument("--no-recreate", action="store_true")
    parser.add_argument("--search", type=str, default=None)
    parser.add_argument("--list-models", action="store_true")
    args = parser.parse_args()

    if args.list_models:
        print("Доступные пресеты:\n")
        for preset, full_name in MODEL_PRESETS.items():
            mark = "← по умолчанию" if preset == DEFAULT_MODEL else ""
            print(f"  {preset:<12} → {full_name}  {mark}")
        raise SystemExit(0)

    build_index(model_name=args.model, device=args.device, recreate=not args.no_recreate)
    if args.search:
        search_example(args.search)
