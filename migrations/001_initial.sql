-- 001_initial: categories and tasks.
-- Migration files run inside a transaction managed by the runner (app/db.py).
-- Do not put BEGIN/COMMIT in them.

CREATE TABLE categories (
    id         INTEGER PRIMARY KEY,
    -- Names are unique ignoring ASCII case; the service layer also trims and
    -- collapses internal whitespace before storing.
    name       TEXT NOT NULL COLLATE NOCASE UNIQUE
               CHECK (length(name) BETWEEN 1 AND 100),
    type       TEXT NOT NULL DEFAULT 'other'
               CHECK (type IN ('class', 'club', 'work', 'personal', 'other')),
    color      TEXT
               CHECK (color IS NULL OR color GLOB
                      '#[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]'),
    created_at TEXT NOT NULL
);

CREATE TABLE tasks (
    id                INTEGER PRIMARY KEY,
    title             TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
    description       TEXT NOT NULL DEFAULT '',
    category_id       INTEGER REFERENCES categories(id) ON DELETE RESTRICT,
    priority          TEXT NOT NULL DEFAULT 'normal'
                      CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
    status            TEXT NOT NULL DEFAULT 'open'
                      CHECK (status IN ('open', 'completed', 'cancelled')),
    -- due_at: UTC instant, 'YYYY-MM-DDTHH:MM:SSZ'.
    -- due_date: local calendar date in the configured timezone, 'YYYY-MM-DD'.
    due_at            TEXT,
    due_date          TEXT
                      CHECK (due_date IS NULL OR due_date GLOB
                             '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    estimated_minutes INTEGER
                      CHECK (estimated_minutes IS NULL OR estimated_minutes > 0),
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    completed_at      TEXT,
    CHECK (due_at IS NULL OR due_date IS NULL),
    CHECK ((status = 'completed') = (completed_at IS NOT NULL))
);

CREATE INDEX idx_tasks_category ON tasks (category_id);
CREATE INDEX idx_tasks_status   ON tasks (status);
