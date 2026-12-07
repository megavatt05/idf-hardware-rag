#!/usr/bin/env python3
"""
RAG-запрос для idf-hardware-rag.

Вопрос → поиск в LanceDB → system prompt + найденный контекст → готовый промпт для модели.

Примеры:
  python scripts/query.py "посчитай импульсы на GPIO 18"
  python scripts/query.py "WS2812 на GPIO 8" --top-k 6
  python scripts/query.py "PWM 1kHz на GPIO 2" --print-prompt
  python scripts/query.py "энкодер" --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import lancedb

ROOT = Path(__file__).parent.parent
DB_PATH = ROOT / "lancedb"
TABLE_NAME = "esp_idf_hardware"
SYSTEM_PROMPT_PATH = ROOT / "prompts" / "system_prompt.md"
PERIPHERAL_MAP_PATH = ROOT / "knowledge" / "peripheral-map" / "task-to-peripheral.md"


def load_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="ignore")


def search(query: str, top_k: int = 6) -> list[dict]:
    if not DB_PATH.exists():
        print(
            f"[ERROR] База не найдена: {DB_PATH}\n"
            "Сначала выполните:\n"
            "  python scripts/index_lancedb.py --model bge-base",
            file=sys.stderr,
        )
        sys.exit(1)

    db = lancedb.connect(str(DB_PATH))
    if TABLE_NAME not in db.table_names():
        print(f"[ERROR] Таблица '{TABLE_NAME}' не найдена. Запустите индексацию.", file=sys.stderr)
        sys.exit(1)

    table = db.open_table(TABLE_NAME)
    results = table.search(query).limit(top_k).to_list()
    return results


def format_context(results: list[dict]) -> str:
    if not results:
        return "(контекст не найден)"

    parts = []
    for i, row in enumerate(results, 1):
        source = row.get("source", "?")
        language = row.get("language", "")
        text = (row.get("text") or "").strip()
        parts.append(f"### [{i}] {source} ({language})\n{text}")
    return "\n\n".join(parts)


def build_prompt(query: str, results: list[dict], include_map: bool = True) -> str:
    system = load_text(SYSTEM_PROMPT_PATH).strip()
    peripheral_map = load_text(PERIPHERAL_MAP_PATH).strip() if include_map else ""
    context = format_context(results)

    sections = []

    if system:
        sections.append(f"## SYSTEM PROMPT\n\n{system}")

    if peripheral_map:
        sections.append(f"## PERIPHERAL MAP (справочник)\n\n{peripheral_map}")

    sections.append(f"## RAG CONTEXT (найдено по запросу)\n\n{context}")

    sections.append(
        f"## USER REQUEST\n\n{query}\n\n"
        "Ответь строго по правилам SYSTEM PROMPT. "
        "Сначала выбери аппаратный блок, затем дай полный рабочий код ESP-IDF."
    )

    return "\n\n---\n\n".join(sections)


def main():
    parser = argparse.ArgumentParser(description="RAG query для ESP-IDF Hardware Assistant")
    parser.add_argument("query", type=str, help="Вопрос / задача на русском или английском")
    parser.add_argument("--top-k", type=int, default=6, help="Сколько чанков подмешивать (default: 6)")
    parser.add_argument("--print-prompt", action="store_true", help="Вывести полный промпт для модели")
    parser.add_argument("--json", action="store_true", help="Вывести результат в JSON")
    parser.add_argument("--no-map", action="store_true", help="Не добавлять peripheral map в промпт")
    parser.add_argument("-o", "--output", type=str, default=None, help="Сохранить промпт в файл")
    args = parser.parse_args()

    results = search(args.query, top_k=args.top_k)
    prompt = build_prompt(args.query, results, include_map=not args.no_map)

    if args.json:
        payload = {
            "query": args.query,
            "top_k": args.top_k,
            "hits": [
                {
                    "source": r.get("source"),
                    "language": r.get("language"),
                    "text": r.get("text"),
                }
                for r in results
            ],
            "prompt": prompt,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    print(f"=== Query: {args.query} ===\n")
    print(f"Найдено чанков: {len(results)}\n")

    for i, row in enumerate(results, 1):
        src = row.get("source", "?")
        lang = row.get("language", "")
        preview = (row.get("text") or "")[:200].replace("\n", " ")
        print(f"[{i}] {src} ({lang})")
        print(f"    {preview}...")
        print()

    if args.print_prompt or args.output:
        if args.output:
            Path(args.output).write_text(prompt, encoding="utf-8")
            print(f"Промпт сохранён: {args.output}")
        if args.print_prompt:
            print("\n" + "=" * 60)
            print("FULL PROMPT FOR MODEL")
            print("=" * 60 + "\n")
            print(prompt)
    else:
        print("Подсказка: добавьте --print-prompt чтобы увидеть полный промпт для модели")
        print("           или --output prompt.txt чтобы сохранить его в файл")


if __name__ == "__main__":
    main()
