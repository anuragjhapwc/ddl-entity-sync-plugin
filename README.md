# DDL-Entity Sync Plugin (`ddl-entity-sync`)

[![Version](https://img.shields.io/badge/version-1.1.0-blue.svg)](plugin.yaml)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Claude%20Code%20%7C%20Antigravity-purple.svg)](plugin.json)

An intelligent agent plugin for automatic DDL-to-ORM schema drift detection, interactive approval safety, multi-language entity code generation, build verification, and persistent synchronization tracking across any database dialect and ORM framework.

---

## 🌟 Overview

When database schemas evolve via SQL DDL migration files, application ORM entities frequently fall out of sync. **`ddl-entity-sync`** bridges this gap by automatically parsing DDL changes, comparing them against existing entity declarations, asking for human confirmation before making code edits, verifying compilation, and saving incremental sync state.

---

## 🚀 Key Features

- **Multi-Dialect DDL Parsing**: Built-in support for **PostgreSQL**, **Microsoft SQL Server**, **MySQL**, **SQLite**, and **Oracle**.
- **Multi-Language ORM Support**:
  - **C# / .NET**: Entity Framework Core (`EF Core`)
  - **TypeScript / JavaScript**: `TypeORM`, `Prisma`, `Drizzle ORM`
  - **Python**: `SQLAlchemy`, `Django ORM`
  - **Java**: `Hibernate` / `JPA`
  - **Go**: `GORM`
- **Approval-Gated Safety**: Non-destructive changes (adding tables/columns) are presented for approval; destructive actions (deleting fields/tables, narrowing types, non-nullable shifts) default to deferral unless explicitly pre-authorized.
- **Automated Build Verification & Rollback**: Runs target build tools (e.g. `dotnet build`, `mvn compile`, `npm test`) after code generation. If compilation fails, modified files are automatically reverted and logged as `build_failed`.
- **Persistent Incremental Synchronization**: Writes `.ddl-sync-state.json` containing `lastSyncedCommit` SHA and ISO timestamps so subsequent runs only diff new changes.
- **Built-in Benchmark Evaluator**: Includes a complete evaluation suite with 17 test cases (`tc01`–`tc17`) for benchmark testing.

---

## 📁 Repository Layout

```text
ddl-entity-sync-plugin/
├── .claude-plugin/
│   ├── plugin.json                 # Core Claude Code plugin manifest
│   ├── plugin.yaml                 # YAML plugin manifest
│   └── plugin.yml                  # Alternative YAML extension
├── skills/
│   └── ddl-entity-sync/            # The ddl-entity-sync skill bundle
│       ├── SKILL.md                # Skill instructions and frontmatter
│       ├── ddl-sync.config.json.example # Configuration template
│       └── scripts/
│           └── ddl_diff.py         # Standalone Python DDL drift engine
├── commands/
│   └── ddl-sync.md                 # Slash command specification (/ddl-sync)
├── evaluator/                      # Benchmark evaluator & 17 test cases
│   ├── evaluator.json              # Evaluator schema & criteria definitions
│   ├── SKILL.md                    # Evaluator rubric instructions
│   └── test_cases/                 # Test suites tc01 through tc17
├── plugin.yaml                     # Root plugin manifest (YAML)
├── plugin.yml                      # Root plugin manifest (YML)
├── README.md                       # Documentation
└── .gitignore                      # Git ignore rules
```

---

## ⚙️ Configuration (`ddl-sync.config.json`)

Place a `ddl-sync.config.json` file in your repository root to customize sync paths and behavior:

```json
{
  "dialect": "postgresql",
  "ddlPath": "db/schema.sql",
  "orm": {
    "framework": "efcore",
    "modelPath": "Entities/"
  },
  "safety": {
    "allowDestructive": false,
    "ignoreTables": ["__EFMigrationsHistory", "sysdiagrams"],
    "ignoreColumns": ["*_temp", "internal_*"]
  },
  "verification": {
    "command": "dotnet build",
    "required": true
  }
}
```

### Configuration Options

| Option | Type | Default | Description |
|---|---|---|---|
| `dialect` | `string` | `"postgresql"` | SQL dialect (`postgresql`, `mssql`, `mysql`, `sqlite`, `oracle`). |
| `ddlPath` | `string` | `"schema.sql"` | Relative path to DDL schema file or directory. |
| `orm.framework` | `string` | `"efcore"` | Target ORM (`efcore`, `typeorm`, `prisma`, `sqlalchemy`, `django`, `hibernate`, `drizzle`, `gorm`). |
| `orm.modelPath` | `string` | `"models"` | Target directory containing ORM model/entity files. |
| `safety.allowDestructive` | `boolean` | `false` | When `false`, destructive actions are automatically deferred. |
| `safety.ignoreTables` | `string[]` | `[]` | Table names to exclude from sync. |
| `safety.ignoreColumns` | `string[]` | `[]` | Glob patterns of column names to ignore. |
| `verification.command` | `string` | `""` | Command to run after code edits (e.g. `dotnet build`, `npm test`). |

---

## 💻 Usage

### 1. Natural Language Prompting
In your AI coding agent (Claude Code, Antigravity, etc.), invoke the skill directly:
- *"Check for drift between `schema.sql` and my entity classes."*
- *"Synchronize DDL changes into EF Core models in `Entities/`."*

### 2. Slash Command
Use the `/ddl-sync` slash command:
```bash
/ddl-sync [ddl-path] [model-path] [--non-interactive]
```

---

## 🧪 Evaluator & Test Bench

The `evaluator/` directory contains an integrated benchmark suite with **17 test cases**:

- `tc01_first_run_no_state`: Baseline synchronization without prior state.
- `tc02_missing_configuration`: Automatic inference when configuration is absent.
- `tc03_identical_ddl_orm`: Zero drift verification.
- `tc04_new_table_missing_entity`: Entity class creation for missing tables.
- `tc05_missing_extra_columns`: Column addition and ignored field safety.
- `tc06_type_nullability_drift`: Type width shift & nullability drift detection.
- `tc07_deleted_table_safety`: Destructive table removal deferral safety.
- `tc08_rule_ignore_filtering`: Exclusion of configured ignore patterns.
- `tc09_partial_selection_deferred`: Selective user approval workflow.
- `tc10_incremental_run_state`: Incremental sync based on Git commit SHA.
- `tc11_build_verification_failure`: Automatic rollback when build fails.
- `tc12_repeat_run_pending_items`: Re-evaluation of previously deferred items.
- `tc13_headless_plan_generation`: Plan generation in headless mode (`.ddl-sync-plan.json`).
- `tc14_invalid_commit_fallback`: Fallback to full sync when commit SHA is invalid.
- `tc15_schema_qualified_table_isolation`: Schema isolation (`dbo`, `sales`, etc.).
- `tc16_unsupported_orm_construct`: Handling unsupported ORM syntax.
- `tc17_toolchain_unavailable_unverified`: Recording `unverified` status when build tool SDK is absent.

---

## 📤 Publishing to GitHub

To push this plugin repository to GitHub:

```bash
# 1. Initialize git repository (if not already initialized)
git init

# 2. Stage all files
git add .

# 3. Create initial commit
git commit -m "feat: initial release of ddl-entity-sync plugin v1.1.0"

# 4. Link your remote GitHub repository
git remote add origin https://github.com/YOUR_USERNAME/ddl-entity-sync-plugin.git

# 5. Set main branch and push
git branch -M main
git push -u origin main
```

---

## 📄 License

This project is licensed under the [MIT License](LICENSE).
