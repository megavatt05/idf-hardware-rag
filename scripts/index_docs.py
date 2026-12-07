#!/usr/bin/env python3
"""
Простая заготовка скрипта индексации документации для RAG.

Можно доработать под:
- LlamaIndex
- LangChain
- Chroma / Qdrant / LanceDB
- Continue.dev custom RAG
- AnythingLLM
"""

from pathlib import Path

ROOT = Path(__file__).parent.parent
DOCS_DIR = ROOT / "docs"
KNOWLEDGE_DIR = ROOT / "knowledge"


def collect_files():
    files = []
    for folder in [DOCS_DIR, KNOWLEDGE_DIR]:
        if not folder.exists():
            continue
        for path in folder.rglob("*"):
            if path.suffix.lower() in {".md", ".txt", ".rst", ".c", ".h"}:
                files.append(path)
    return files


def main():
    files = collect_files()
    print(f"Найдено файлов для индексации: {len(files)}")
    for f in files:
        print(f"  - {f.relative_to(ROOT)}")

    print("\nДальше:")
    print("1. Передайте эти файлы в ваш векторный индекс (Chroma, Qdrant, LanceDB и т.д.)")
    print("2. Или используйте встроенный RAG Continue.dev / Cursor / AnythingLLM")
    print("3. Добавьте docs/examples из реального ESP-IDF для максимального качества")


if __name__ == "__main__":
    main()
