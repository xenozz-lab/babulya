# Архитектура базы данных («ИИ-бабушка»)

База данных реализована на **SQLite 3** (`data/granny.db`). Схема определена в файле `granny/db/schema.sql`, загрузка данных из JSON-файлов `data/knowledge/` выполняется скриптом `scripts/seed_db.py`.

## ER-диаграмма

```mermaid
erDiagram
    SOURCES {
        TEXT id PK "SRC-01"
        TEXT title
        TEXT url_or_ref
        TEXT accessed_at
    }

    PRODUCTS {
        TEXT id PK "slug"
        TEXT name
        TEXT synonyms_json
        TEXT category
        TEXT allergens_json
        TEXT storage_place
        TEXT shelf_life
        TEXT storage_notes
        TEXT source_id FK
    }

    CLEANING_AGENTS {
        TEXT id PK "slug"
        TEXT name
        TEXT synonyms_json
        TEXT type
        TEXT hazard_notes
        TEXT source_id FK
    }

    SURFACES {
        TEXT id PK "slug"
        TEXT name
        TEXT synonyms_json
        TEXT sensitive_to_json
    }

    TIPS {
        TEXT id PK "CL-021"
        TEXT section
        TEXT title
        TEXT body
        TEXT steps_json
        TEXT warning
        TEXT phase
        INTEGER wait_min
        INTEGER is_trap
        TEXT source_id FK
    }

    TAGS {
        INTEGER id PK
        TEXT name UK
    }

    TIP_TAGS {
        TEXT tip_id PK, FK
        INTEGER tag_id PK, FK
    }

    TIP_AGENTS {
        TEXT tip_id PK, FK
        TEXT agent_id PK, FK
        INTEGER is_required
    }

    TIP_SURFACES {
        TEXT tip_id PK, FK
        TEXT surface_id PK, FK
    }

    TIP_PRODUCTS {
        TEXT tip_id PK, FK
        TEXT product_id PK, FK
    }

    RECIPES {
        TEXT id PK "RCP-001"
        TEXT title
        TEXT category
        INTEGER time_min
        TEXT cost_level
        INTEGER servings
        TEXT steps_json
        TEXT diet_tags_json
        TEXT warning
        INTEGER is_trap
        TEXT source_id FK
    }

    RECIPE_INGREDIENTS {
        TEXT recipe_id PK, FK
        TEXT product_id PK, FK
        REAL amount
        TEXT unit
        INTEGER is_optional
    }

    INCOMPATIBILITIES {
        TEXT id PK "INC-001"
        TEXT kind
        TEXT item_a
        TEXT item_b
        TEXT severity
        TEXT reason
        TEXT source_id FK
    }

    SUBSTITUTIONS {
        TEXT id PK "SUB-001"
        TEXT kind
        TEXT from_id
        TEXT to_id
        TEXT context
        TEXT ratio
        TEXT conditions
        TEXT source_id FK
    }

    INVENTORY {
        TEXT item_type PK "product|agent"
        TEXT item_id PK
        TEXT added_at
    }

    FAVORITES {
        TEXT item_type PK "tip|recipe"
        TEXT item_id PK
        TEXT note
        TEXT created_at
    }

    QUERY_HISTORY {
        INTEGER id PK
        TEXT session_id
        TEXT ts
        TEXT question
        TEXT domain
        TEXT intent
        REAL confidence
        TEXT entities_json
        TEXT card_ids_json
        TEXT source
        TEXT answer_text
        INTEGER response_ms
    }

    ACTION_LOG {
        INTEGER id PK
        TEXT ts
        TEXT session_id
        TEXT action
        TEXT payload_json
    }

    SOURCES ||--o{ PRODUCTS : "источник"
    SOURCES ||--o{ CLEANING_AGENTS : "источник"
    SOURCES ||--o{ TIPS : "источник"
    SOURCES ||--o{ RECIPES : "источник"
    SOURCES ||--o{ INCOMPATIBILITIES : "источник"
    SOURCES ||--o{ SUBSTITUTIONS : "источник"

    TIPS ||--o{ TIP_TAGS : "теги"
    TAGS ||--o{ TIP_TAGS : "теги"

    TIPS ||--o{ TIP_AGENTS : "средства"
    CLEANING_AGENTS ||--o{ TIP_AGENTS : "средства"

    TIPS ||--o{ TIP_SURFACES : "поверхности"
    SURFACES ||--o{ TIP_SURFACES : "поверхности"

    TIPS ||--o{ TIP_PRODUCTS : "продукты"
    PRODUCTS ||--o{ TIP_PRODUCTS : "продукты"

    RECIPES ||--o{ RECIPE_INGREDIENTS : "состав"
    PRODUCTS ||--o{ RECIPE_INGREDIENTS : "состав"
```

## Резервное копирование и сброс (BE-09)

Команды выполняются при остановленном приложении (`scripts/db_tools.py`, код — `granny/db/maintenance.py`):

| Команда | Действие |
|---|---|
| `python scripts/db_tools.py backup` | `backups/backup_YYYY-MM-DD_HH-MM-SS.sqlite` (SQLite Backup API + `PRAGMA integrity_check`) |
| `python scripts/db_tools.py list` | список копий, новые первыми |
| `python scripts/db_tools.py restore [ФАЙЛ] --yes` | восстановление (по умолчанию из самой новой); прежняя БД сохраняется как `*_before-restore` |
| `python scripts/db_tools.py clear-user-data --yes` | очистка `inventory`, `favorites`, `query_history`, `action_log`; карточки остаются |
| `python scripts/db_tools.py reset [--demo] --yes` | БД создаётся заново из `data/knowledge` (или `data/demo`); прежняя сохраняется как `*_before-reset` |
| `python scripts/db_tools.py check-lock` | сверка хеша базы знаний с `data/knowledge.lock` |

Без `--yes` в неинтерактивном режиме разрушающие команды ничего не делают. Папка `backups/` и файлы `*.sqlite` исключены из git.
