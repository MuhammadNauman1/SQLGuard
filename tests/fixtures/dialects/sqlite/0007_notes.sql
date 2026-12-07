-- SQLite migration: table rebuild pattern
PRAGMA foreign_keys = OFF;
BEGIN TRANSACTION;
CREATE TABLE notes_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT INTO notes_new (id, body, created_at) SELECT id, body, created_at FROM notes;
DROP TABLE notes; -- expect: HIGH destructive-ddl
ALTER TABLE notes_new RENAME TO notes; -- expect: MEDIUM rename
CREATE INDEX idx_notes_created ON notes (created_at);
COMMIT;
PRAGMA foreign_keys = ON;
DELETE FROM sessions; -- expect: HIGH unbounded-delete
