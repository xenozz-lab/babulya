-- granny/db/schema.sql
-- Схема базы данных ИИ-агента «ИИ-бабушка» (SQLite 3)

PRAGMA foreign_keys = ON;

-- ============================================================================
-- 1. СПРАВОЧНИКИ И БАЗА ЗНАНИЙ (загружаются из data/knowledge/*.json)
-- ============================================================================

-- Источники (SOURCES.md)
CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,               -- Например: SRC-01
    title TEXT NOT NULL,
    url_or_ref TEXT NOT NULL,
    accessed_at TEXT
);

-- Продукты
CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY,               -- slug: chicken_breast, egg
    name TEXT NOT NULL,
    synonyms_json TEXT NOT NULL DEFAULT '[]',   -- JSON-массив строк
    category TEXT NOT NULL,
    allergens_json TEXT NOT NULL DEFAULT '[]',  -- JSON-массив аллергенов
    storage_place TEXT,
    shelf_life TEXT,
    storage_notes TEXT,
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE RESTRICT
);

-- Средства для уборки
CREATE TABLE IF NOT EXISTS cleaning_agents (
    id TEXT PRIMARY KEY,               -- slug: baking_soda, vinegar_9
    name TEXT NOT NULL,
    synonyms_json TEXT NOT NULL DEFAULT '[]',
    type TEXT NOT NULL CHECK (type IN (
        'chlorine', 'acid', 'ammonia', 'alcohol', 'peroxide',
        'alkali', 'abrasive', 'enzyme', 'solvent', 'drain_cleaner', 'neutral'
    )),
    hazard_notes TEXT,
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE RESTRICT
);

-- Поверхности
CREATE TABLE IF NOT EXISTS surfaces (
    id TEXT PRIMARY KEY,               -- slug: marble, stainless_steel
    name TEXT NOT NULL,
    synonyms_json TEXT NOT NULL DEFAULT '[]',
    sensitive_to_json TEXT NOT NULL DEFAULT '[]' -- массив типов средств (type)
);

-- Советы (карточки базы знаний)
CREATE TABLE IF NOT EXISTS tips (
    id TEXT PRIMARY KEY,               -- RC-001, CL-021, ST-001, EC-001, OT-001
    section TEXT NOT NULL CHECK (section IN ('recipes', 'cleaning', 'storage', 'economy', 'other')),
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    steps_json TEXT NOT NULL,          -- JSON-массив шагов ["Шаг 1", "Шаг 2"]
    warning TEXT,
    phase TEXT,                        -- prep, dry, wet, finish (для планировщика P2)
    wait_min INTEGER DEFAULT 0 CHECK (wait_min >= 0),
    is_trap INTEGER NOT NULL DEFAULT 0 CHECK (is_trap IN (0, 1)), -- 1 = карточка-ловушка
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE RESTRICT
);

-- Теги советов (нормализованный справочник)
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

-- Связь Советов и Тегов (M:N)
CREATE TABLE IF NOT EXISTS tip_tags (
    tip_id TEXT NOT NULL REFERENCES tips(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (tip_id, tag_id)
);

-- Связь Советов и Средств уборки (обязательные и опциональные)
CREATE TABLE IF NOT EXISTS tip_agents (
    tip_id TEXT NOT NULL REFERENCES tips(id) ON DELETE CASCADE,
    agent_id TEXT NOT NULL REFERENCES cleaning_agents(id) ON DELETE RESTRICT,
    is_required INTEGER NOT NULL DEFAULT 1 CHECK (is_required IN (0, 1)),
    PRIMARY KEY (tip_id, agent_id)
);

-- Связь Советов и Поверхностей
CREATE TABLE IF NOT EXISTS tip_surfaces (
    tip_id TEXT NOT NULL REFERENCES tips(id) ON DELETE CASCADE,
    surface_id TEXT NOT NULL REFERENCES surfaces(id) ON DELETE RESTRICT,
    PRIMARY KEY (tip_id, surface_id)
);

-- Связь Советов и Продуктов
CREATE TABLE IF NOT EXISTS tip_products (
    tip_id TEXT NOT NULL REFERENCES tips(id) ON DELETE CASCADE,
    product_id TEXT NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    PRIMARY KEY (tip_id, product_id)
);

-- Рецепты
CREATE TABLE IF NOT EXISTS recipes (
    id TEXT PRIMARY KEY,               -- RCP-001
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    time_min INTEGER NOT NULL CHECK (time_min > 0),
    cost_level TEXT NOT NULL CHECK (cost_level IN ('low', 'medium', 'high')),
    servings INTEGER NOT NULL DEFAULT 1 CHECK (servings > 0),
    steps_json TEXT NOT NULL,          -- JSON-массив шагов
    diet_tags_json TEXT NOT NULL DEFAULT '[]',
    warning TEXT,
    is_trap INTEGER NOT NULL DEFAULT 0 CHECK (is_trap IN (0, 1)),
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE RESTRICT
);

-- Состав рецептов
CREATE TABLE IF NOT EXISTS recipe_ingredients (
    recipe_id TEXT NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    product_id TEXT NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    amount REAL,
    unit TEXT,
    is_optional INTEGER NOT NULL DEFAULT 0 CHECK (is_optional IN (0, 1)),
    PRIMARY KEY (recipe_id, product_id)
);

-- Правила несовместимости
CREATE TABLE IF NOT EXISTS incompatibilities (
    id TEXT PRIMARY KEY,               -- INC-001
    kind TEXT NOT NULL CHECK (kind IN ('agent-agent', 'agent-surface', 'product-restriction')),
    item_a TEXT NOT NULL,              -- id сущности или 'type:<тип>'
    item_b TEXT NOT NULL,              -- id сущности или 'type:<тип>'
    severity TEXT NOT NULL CHECK (severity IN ('danger', 'warning')),
    reason TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE RESTRICT
);

-- Таблица замен (альтернатив)
CREATE TABLE IF NOT EXISTS substitutions (
    id TEXT PRIMARY KEY,               -- SUB-001
    kind TEXT NOT NULL CHECK (kind IN ('agent', 'product')),
    from_id TEXT NOT NULL,             -- id продукта или средства
    to_id TEXT NOT NULL,               -- id заменяющего продукта или средства
    context TEXT NOT NULL CHECK (context IN ('cleaning', 'baking', 'cooking')),
    ratio TEXT,
    conditions TEXT,
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE RESTRICT
);


-- ============================================================================
-- 2. ПОЛЬЗОВАТЕЛЬСКИЕ ДАННЫЕ И ЖУРНАЛЫ (сохраняются между сессиями)
-- ============================================================================

-- «Мои запасы» (продукты и средства, отмеченные пользователем)
CREATE TABLE IF NOT EXISTS inventory (
    item_type TEXT NOT NULL CHECK (item_type IN ('product', 'agent')),
    item_id TEXT NOT NULL,
    added_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (item_type, item_id)
);

-- Избранное
CREATE TABLE IF NOT EXISTS favorites (
    item_type TEXT NOT NULL CHECK (item_type IN ('tip', 'recipe')),
    item_id TEXT NOT NULL,
    note TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (item_type, item_id)
);

-- История запросов
CREATE TABLE IF NOT EXISTS query_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    ts TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    question TEXT NOT NULL,
    domain TEXT NOT NULL,              -- household, medical, danger, offtopic
    intent TEXT,                       -- recipes, cleaning, storage, economy, other
    confidence REAL,
    entities_json TEXT NOT NULL DEFAULT '{}',
    card_ids_json TEXT NOT NULL DEFAULT '[]',
    source TEXT NOT NULL,              -- base, unknown, refusal_medical, refusal_danger
    answer_text TEXT NOT NULL,
    response_ms INTEGER NOT NULL DEFAULT 0
);

-- Журнал действий пользователя
CREATE TABLE IF NOT EXISTS action_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    session_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN (
        'ask', 'add_favorite', 'remove_favorite',
        'inventory_change', 'clear_history', 'export_csv'
    )),
    payload_json TEXT NOT NULL DEFAULT '{}'
);


-- ============================================================================
-- 3. ИНДЕКСЫ ДЛЯ ПОИСКА И ФИЛЬТРАЦИИ
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_tips_section ON tips(section);
CREATE INDEX IF NOT EXISTS idx_tips_trap ON tips(is_trap);
CREATE INDEX IF NOT EXISTS idx_recipes_category ON recipes(category);
CREATE INDEX IF NOT EXISTS idx_recipes_time ON recipes(time_min);
CREATE INDEX IF NOT EXISTS idx_substitutions_from ON substitutions(kind, from_id, context);
CREATE INDEX IF NOT EXISTS idx_incompatibilities_kind ON incompatibilities(kind, item_a, item_b);
CREATE INDEX IF NOT EXISTS idx_query_history_ts ON query_history(ts);
CREATE INDEX IF NOT EXISTS idx_query_history_intent ON query_history(intent);
CREATE INDEX IF NOT EXISTS idx_action_log_ts ON action_log(ts);
