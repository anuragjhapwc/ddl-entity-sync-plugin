---
name: ddl-entity-sync
version: 1.1.0
description: "Generic database schema sync tool to diff and synchronize database DDL schema definitions with application ORM models/entities across any database (SQL Server, PostgreSQL, MySQL, SQLite, Oracle), any ORM (EF Core, TypeORM, Prisma, SQLAlchemy, Hibernate, Django, Drizzle, GORM), and any repository. Use when DDL files change and entity classes must be brought back in line, or to check for drift."
---

# Universal DDL <-> ORM Entity Sync

Synchronizes database DDL definitions (tables, columns, types, nullability) with application ORM models. Works across database engines, ORM frameworks and repositories.

You are **using** this skill on the target repository. You are not developing or testing it.

---

## Hard Rules (apply to every run)

1. **Never modify anything under `<skill-dir>`** (including `scripts/ddl_diff.py`). If the script gives wrong output, report it in the final summary and work around it. Do not patch it.
2. **Never edit, create or delete a model file without approval** (see "Approval Modes").
3. **Destructive changes are deferred by default.** Destructive means: deleting an entity or file, removing a property or column, narrowing a type, or changing nullability from nullable to non-nullable. They run only on explicit, per-item approval.
4. **Never report success you did not observe.** A build that did not run is `unverified`, not passed.
5. **Preserve line endings and encoding** of every file you edit (CRLF stays CRLF, BOM stays BOM). Do not reformat code you are not changing.
6. **Resolve `HEAD` to a full commit SHA** (`git rev-parse HEAD`) before writing it anywhere. Never write the literal string `HEAD`.
7. Only touch files under `orm.modelPath`, the state file and the plan file. Any other edit needs explicit approval.

---

## Configuration

Look for `.ddl-sync.json` or `ddl-sync.config.json` in the repository root. See `ddl-sync.config.json.example` for the full schema (it is the canonical reference). The file is plain JSON: no comments.

Allowed values:

| Field | Values |
|---|---|
| `database.dialect` | `sqlserver`, `postgresql`, `mysql`, `sqlite`, `oracle`, `generic` |
| `orm.type` | `efcore`, `typeorm`, `prisma`, `sqlalchemy`, `hibernate`, `django`, `drizzle`, `gorm`, `custom` |
| `orm.language` | `csharp`, `typescript`, `python`, `java`, `go` |
| `verification.buildCommand` / `testCommand` | Any shell command; optional |

If no config exists, auto-detect the layout. Ask the user for the missing items only when a user is available. In a non-interactive run, infer them, record the inferred values in the plan file, and mark the run `unverified`.

If the user or prompt supplies paths or settings, they override the config file.

---

## Approval Modes

Decide the mode at the start of the run and state it in your first message.

**Interactive mode** (a user can reply): present changes as described in step 4 and wait.

**Non-interactive mode** (headless trial, CI, or the prompt says no user is available): 
- If the prompt **pre-authorizes** specific items (by table, column or "all non-destructive changes"), apply only those. Treat every destructive item as deferred.
- If the prompt authorizes nothing, **write `.ddl-sync-plan.json` and stop.** Do not edit models. Do not update the state file.

Pre-authorization never covers destructive changes unless the prompt names the specific item.

### Plan file (`.ddl-sync-plan.json`)

```json
{
  "generatedAt": "2026-01-01T00:00:00Z",
  "headSha": "<full 40-char sha>",
  "mode": "full",
  "items": [
    {
      "id": 1,
      "type": "COLUMN_MISMATCH",
      "table": "dbo.Customer",
      "column": "Email",
      "destructive": false,
      "targetFile": "src/Persistence/Customer.cs",
      "proposal": "Add property: public string? Email { get; set; }  [Column(\"email\")]",
      "status": "proposed"
    }
  ]
}
```

---

## State File (`.ddl-sync-state.json`)

```json
{
  "branch": "main",
  "lastSyncedCommit": "<full 40-char sha>",
  "lastSyncTimestamp": "2026-01-01T00:00:00Z",
  "config": {
    "dialect": "sqlserver",
    "orm": "efcore",
    "mode": "incremental"
  },
  "resolvedChanges": [
    { "type": "COLUMN_MISMATCH", "table": "dbo.Customer", "column": "Email", "file": "src/Persistence/Customer.cs", "verification": "passed" }
  ],
  "pendingChanges": [
    { "type": "TABLE_REMOVED_ENTITY_STILL_EXISTS", "table": "dbo.Token", "file": "src/Persistence/DeprecatedToken.cs", "status": "pending_approval", "reason": "Destructive; deferred by default" }
  ]
}
```

Allowed values (use only these):

| Field | Values |
|---|---|
| `config.mode` | `full`, `incremental` |
| `resolvedChanges[].verification` | `passed`, `unverified` |
| `pendingChanges[].status` | `deferred`, `pending_approval`, `build_failed`, `unverified`, `unsupported` |

Meaning of `pendingChanges[].status`: `deferred` = the user said "not now"; `pending_approval` = destructive or never approved; `build_failed` = edit rolled back after a build error; `unverified` = edit kept but no build ran; `unsupported` = the script or adapter cannot assess it.

`reason` is a required string on every pending item.

**When to update `lastSyncedCommit`:** only if every detected change is `resolved` or in `pendingChanges`, and at least one change was applied or explicitly reviewed. Do not advance it in a run that only wrote a plan.

---

## Workflow

### 1. Configuration & State Discovery
- Load config (see above). Load `.ddl-sync-state.json` if present.
- Prior state present: use its `lastSyncedCommit` as `--since` (incremental mode). Verify it exists in Git history; if not, fall back to full mode and say so.
- No prior state: full-baseline mode (no `--since`).

### 2. Run the Diff Script

```bash
python <skill-dir>/scripts/ddl_diff.py \
  --config <path-to-config-if-present> \
  --ddl-path "<path-to-ddl>" \
  --model-path "<path-to-orm-models>" \
  --dialect <dialect> \
  --orm <orm-framework> \
  --since "<lastSyncedCommit-if-present>"
```

Output JSON: `headSha`, `mode` (`full` or `incremental`), `changes` (`NEW_TABLE_NO_ENTITY`, `COLUMN_MISMATCH`, `TABLE_REMOVED_ENTITY_STILL_EXISTS`).

Check `headSha` is a full SHA. If it is `HEAD` or missing, resolve it with `git rev-parse HEAD`.

### 3. Process & Filter Changes
- Merge the fresh diff with `pendingChanges` from state.
- Apply rules **before** showing anything to the user, to **all** change types including `NEW_TABLE_NO_ENTITY`:
  - drop ignored schemas, ignored tables, system and migration-history tables;
  - drop columns matching `ignoreColumns.global` or `ignoreColumns.bySchema`.
- Mark each remaining item `destructive: true|false`.
- Match tables by **schema-qualified name**. Two entities for `a.Orders` and `b.Orders` are different tables.

### 4. Review & Approval
Show numbered items. Each item needs: table (schema-qualified), column or field, target file path, proposed type and annotation, and whether it is destructive.

Ambiguous entity matches, breaking type changes, multi-entity mappings and candidate ignores must be called out separately. Allow selective approval, deferral and a custom target file.

Interactive: wait for the reply. Non-interactive: follow "Approval Modes".

### 5. Apply Approved Changes
- Match the existing code style: naming convention, nullability syntax, imports.
- Add missing fields and entity classes with the correct ORM annotations.
- Do not duplicate existing properties. Do not touch unrelated methods or imports.

### 6. Verification & Rollback
1. **Snapshot first.** Before the first edit, copy every file you will touch to `.ddl-sync-backup/` (or use `git stash`).
2. Run `verification.buildCommand`, then `testCommand` if set. Capture exit code and output.
3. **Build passes:** record the changes as `resolvedChanges` with `verification: "passed"`.
4. **Build fails:** log the exact error output in your summary, restore the snapshot for the affected files, add the items to `pendingChanges` as `build_failed` with the error in `reason`, and keep the non-failing changes only if they build cleanly on their own.
5. **Command missing or toolchain not installed:** do not claim success. Keep approved edits, record them as `resolvedChanges` with `verification: "unverified"`, state in your summary exactly which commands could not run, and do not claim they compile.
6. **No build command configured:** try a syntax-level check for the language (for example `python -m py_compile`, `tsc --noEmit`, `go vet`, `javac`). If none is available, treat as step 5.
7. Delete `.ddl-sync-backup/` and build artifacts (`bin/`, `obj/`, `target/`, `dist/`) that you created.

### 7. State Persistence
Write `.ddl-sync-state.json` per the schema above, only if edits were applied or items were explicitly deferred in this run. Validate that it is well-formed JSON and uses only allowed values before finishing.

### 8. Final Summary
Report: mode, items applied, items deferred and why, verification result per item (passed, failed and rolled back, or unverified), and anything the script could not assess.

---

## Known Limitations (report these, do not hide them)

- The diff script compares normalized column **names**. Type-only and nullability-only changes may not be flagged. Review them manually for changed columns, and add any you find to the plan as `unsupported` if you cannot confirm them.
- Django and Drizzle use shared adapters; GORM uses the generic adapter. For these, report constructs you cannot parse as `unsupported`, not as in sync.
- A renamed or moved DDL file is not a table removal. Confirm the table is gone from all DDL before proposing deletion.
