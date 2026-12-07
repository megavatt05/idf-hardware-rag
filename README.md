# IDF-Hardware-RAG

**Hardware-aware coding assistant for ESP-IDF**

Система, которая заставляет LLM писать код под ESP-IDF с приоритетом аппаратных периферийных блоков (PCNT, RMT, MCPWM, LEDC, ADC Continuous и т.д.) вместо программных решений через GPIO + прерывания.

## Цель

Когда пользователь пишет:

> «Посчитай импульсы на входе»

Система должна предложить **PCNT**, а не `gpio_isr_handler`.

## Архитектура

```
User prompt
    ↓
Strong System Prompt (hardware-first rules)
    ↓
RAG (документация ESP-IDF + примеры + peripheral map)
    ↓
DeepSeek / Qwen model (через Harness / Continue / Cursor)
    ↓
Код с правильной периферией + объяснение выбора
```

## Структура репозитория

```
idf-hardware-rag/
├── prompts/
│   └── system_prompt.md          # Главный системный промпт
├── knowledge/
│   ├── peripheral-map/           # Таблица "задача → периферия"
│   ├── best-practices/
│   └── code-patterns/
├── docs/
│   ├── peripherals/              # Документация периферий
│   ├── examples/                 # Примеры из ESP-IDF
│   ├── api-reference/
│   └── guides/
├── config/
│   ├── deepseek-harness.yaml     # Настройки под DeepSeek Harness
│   └── continue-config.yaml      # Пример для Continue.dev
├── scripts/
│   ├── index_lancedb.py          # Умный индексатор LanceDB
│   └── index_docs.py
└── README.md
```

## Быстрый старт

1. Склонируйте репозиторий.
2. Положите документацию ESP-IDF в `docs/` (examples уже частично есть).
3. Используйте `prompts/system_prompt.md` как system prompt.
4. Настройте DeepSeek Harness по файлу `config/deepseek-harness.yaml`.
5. Проиндексируйте `docs/` + `knowledge/`:

```bash
pip install -r requirements.txt
python scripts/index_lancedb.py --model bge-base
```

## Рекомендуемые модели

- DeepSeek-Coder / DeepSeek-V3
- Qwen2.5-Coder / Qwen3-Coder / Qwen4
- Любая сильная coding-модель с длинным контекстом

## Индексация в LanceDB

```bash
cd idf-hardware-rag
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt

python scripts/index_lancedb.py
python scripts/index_lancedb.py --search "посчитать импульсы на входе"
python scripts/index_lancedb.py --model qwen3-0.6b --device cuda
python scripts/index_lancedb.py --list-models
```

## Embedding-модели (пресеты)

| Пресет | Модель | Когда использовать |
|--------|--------|--------------------|
| `mini` | all-MiniLM-L6-v2 | Очень быстро |
| `bge-small` | BAAI/bge-small-en-v1.5 | Быстро и качественно |
| `bge-base` | BAAI/bge-base-en-v1.5 | **По умолчанию** |
| `nomic` | nomic-embed-text-v1.5 | Хороший баланс |
| `bge-m3` | BAAI/bge-m3 | Сильная multilingual |
| `qwen3-0.6b` | Qwen3-Embedding-0.6B | Очень сильная |
| `qwen3-4b` / `qwen3-8b` | Qwen3-Embedding | Топ открытых |
| `jina-code` / `nomic-code` | code embeddings | Для кода |
