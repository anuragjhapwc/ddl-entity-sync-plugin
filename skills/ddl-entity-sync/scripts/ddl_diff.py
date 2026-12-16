#!/usr/bin/env python
"""
ddl_diff.py - Generic Database DDL vs ORM Model Sync Diff Tool

Diffs database DDL table definitions against application ORM models
and prints a structured JSON list of schema changes / drift.

Supported Databases: SQL Server, PostgreSQL, MySQL, SQLite, Oracle, Generic SQL.
Supported ORMs: EF Core (C#), TypeORM (TS/JS), Prisma, SQLAlchemy (Python),
                Hibernate/JPA (Java/Kotlin), Django ORM (Python), Drizzle ORM (TS),
                GORM (Go), Custom Regex.
"""

import argparse
import glob
import json
import os
import re
import subprocess
import sys
from pathlib import Path


# ==============================================================================
# Helpers & Utilities
# ==============================================================================

def run_git(repo, args):
    """Executes a git command inside the given repository directory."""
    try:
        result = subprocess.run(["git", "-C", repo] + args, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
        return result.stdout.strip()
    except Exception as e:
        raise RuntimeError(f"Failed to run git in '{repo}': {e}")


def clean_identifier(name):
    """Removes SQL quotes/brackets: [table], "table", `table` -> table."""
    if not name:
        return ""
    return re.sub(r'^[\["`\']|[\]"`\']$', '', name.strip())


def snake_case(name):
    """Converts PascalCase or camelCase to snake_case."""
    s1 = re.sub(r'(.)([A-Z][a-z]+)', r'\1_\2', name)
    s2 = re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', s1)
    return s2.lower()


def pascal_case(name):
    """Converts snake_case or camelCase to PascalCase."""
    clean = re.sub(r'[^a-zA-Z0-9_]', '', name)
    parts = re.split(r'[_]+', clean)
    return ''.join(p.capitalize() for p in parts if p)


def strip_sql_comments(sql):
    """Removes single-line -- and multi-line /* */ SQL comments."""
    sql = re.sub(r'/\*.*?\*/', '', sql, flags=re.DOTALL)
    lines = [re.sub(r'--.*$', '', line) for line in sql.splitlines()]
    return '\n'.join(lines)


# ==============================================================================
# SQL / DDL Parser Engine
# ==============================================================================

def parse_create_table_blocks(sql_text, default_schema="public"):
    """
    Generic paren-matching extractor for CREATE TABLE statement blocks across SQL dialects.
    Handles:
      CREATE TABLE schema.table ( ... )
      CREATE TABLE [schema].[table] ( ... )
      CREATE TABLE "schema"."table" ( ... )
      CREATE TABLE `schema`.`table` ( ... )
      CREATE TABLE table ( ... )
    """
    tables = {}
    clean_sql = strip_sql_comments(sql_text)

    pattern = re.compile(
        r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?'
        r'(?:([`"\[]?\w+[`"\]]?)\s*\.\s*)?'  # Optional schema
        r'([`"\[]?\w+[`"\]]?)\s*\(',         # Table name
        re.IGNORECASE
    )

    for m in pattern.finditer(clean_sql):
        schema_raw = m.group(1)
        table_raw = m.group(2)

        schema = clean_identifier(schema_raw) if schema_raw else default_schema
        table = clean_identifier(table_raw)

        start = m.end()
        depth = 1
        i = start
        while depth > 0 and i < len(clean_sql):
            c = clean_sql[i]
            if c == '(':
                depth += 1
            elif c == ')':
                depth -= 1
            i += 1
        
        body = clean_sql[start:i - 1]

        items, depth, cur = [], 0, []
        for c in body:
            if c == '(':
                depth += 1
                cur.append(c)
            elif c == ')':
                depth -= 1
                cur.append(c)
            elif c == ',' and depth == 0:
                items.append(''.join(cur))
                cur = []
            else:
                cur.append(c)
        if cur:
            items.append(''.join(cur))

        cols = {}
        for item in items:
            s = item.strip()
            if not s:
                continue
            if re.match(r'^(CONSTRAINT|PRIMARY\s+KEY|UNIQUE|FOREIGN\s+KEY|CHECK|INDEX|KEY)\b', s, re.IGNORECASE):
                continue
            
            col_match = re.match(r'^([`"\[]?\w+[`"\]]?)\s+([`"\[]?[\w.]+\??[`"\]]?)(?:\s*\(([^)]*)\))?', s, re.IGNORECASE)
            if col_match:
                col_name = clean_identifier(col_match.group(1))
                col_type = clean_identifier(col_match.group(2))
                col_size = col_match.group(3).strip() if col_match.group(3) else ""

                nullable = 'NOT NULL' if re.search(r'\bNOT\s+NULL\b', s, re.IGNORECASE) else (
                    'NULL' if re.search(r'\bNULL\b', s, re.IGNORECASE) else ''
                )

                cols[col_name] = {
                    "type": col_type,
                    "size": col_size,
                    "nullable": nullable,
                    "raw": s
                }

        tables[f"{schema}.{table}"] = {
            "schema": schema,
            "table": table,
            "columns": cols
        }

    return tables


def parse_ddl_sources(ddl_path, dialect="generic", default_schema="dbo"):
    """
    Parses DDL files recursively from a directory or single file.
    """
    tables = {}
    if not os.path.exists(ddl_path):
        return tables

    if dialect in ("sqlserver", "tsql"):
        default_schema = "dbo"
    elif dialect in ("postgresql", "postgres"):
        default_schema = "public"
    elif dialect in ("mysql", "sqlite"):
        default_schema = "main"

    files_to_parse = []
    if os.path.isfile(ddl_path):
        files_to_parse.append(ddl_path)
    else:
        for root, _, files in os.walk(ddl_path):
            for file in files:
                if file.endswith(('.sql', '.ddl')):
                    files_to_parse.append(os.path.join(root, file))

    for filepath in files_to_parse:
        try:
            with open(filepath, 'r', encoding='utf-8-sig', errors='ignore') as f:
                content = f.read()
            found = parse_create_table_blocks(content, default_schema=default_schema)
            rel_path = os.path.relpath(filepath, ddl_path) if os.path.isdir(ddl_path) else filepath
            for table_key, table_data in found.items():
                table_data["file"] = rel_path
                tables[table_key] = table_data
        except Exception as e:
            sys.stderr.write(f"Warning: Failed to parse DDL file {filepath}: {e}\n")

    return tables


# ==============================================================================
# ORM Model Adapters Engine
# ==============================================================================

class ORMAdapter:
    def parse_models(self, model_path):
        raise NotImplementedError()


class EFCoreAdapter(ORMAdapter):
    def parse_models(self, model_path):
        config_info = {}
        entity_props = {}
        entity_files = {}

        if not os.path.exists(model_path):
            return config_info, entity_props, entity_files

        for root, _, files in os.walk(model_path):
            for file in files:
                if not file.endswith('.cs'):
                    continue
                filepath = os.path.join(root, file)
                try:
                    with open(filepath, 'r', encoding='utf-8-sig', errors='ignore') as f:
                        text = f.read()

                    cm = re.search(r'IEntityTypeConfiguration<(\w+)>', text)
                    tm = re.search(r'ToTable\("(\w+)"(?:,\s*schema:\s*"(\w+)")?', text)
                    
                    if cm and tm:
                        entity = cm.group(1)
                        table_name = tm.group(1)
                        schema_name = tm.group(2) if tm.group(2) else "dbo"
                        
                        ignores = set(re.findall(r'\.Ignore\(\w+\s*=>\s*\w+\.(\w+)\)', text))
                        overrides = dict(re.findall(
                            r'\.Property\(\w+\s*=>\s*\w+\.(\w+)\)\s*\.HasColumnName\("(\w+)"\)', text, re.DOTALL))
                        
                        config_info[entity] = {
                            "table": f"{schema_name}.{table_name}",
                            "ignores": ignores,
                            "overrides": overrides,
                            "file": filepath,
                        }

                    entity_match = re.search(r'class\s+(\w+)', text)
                    if entity_match:
                        entity = entity_match.group(1)
                        raw_props = re.findall(
                            r'public\s+(?:virtual\s+)?([\w.]+(?:<[^>]+>)?\??)\s+(\w+)\s*\{\s*get;', text)
                        entity_props[entity] = raw_props
                        entity_files[entity] = filepath

                        if entity not in config_info:
                            attr_table = re.search(r'\[Table\("(\w+)"(?:,\s*Schema\s*=\s*"(\w+)")?\)\]', text)
                            tbl = attr_table.group(1) if attr_table else entity
                            sch = attr_table.group(2) if (attr_table and attr_table.group(2)) else "dbo"
                            config_info[entity] = {
                                "table": f"{sch}.{tbl}",
                                "ignores": set(),
                                "overrides": {},
                                "file": filepath
                            }

                except Exception as e:
                    sys.stderr.write(f"Warning parsing EF Core file {filepath}: {e}\n")

        return config_info, entity_props, entity_files


class TypeORMAdapter(ORMAdapter):
    def parse_models(self, model_path):
        config_info = {}
        entity_props = {}
        entity_files = {}

        if not os.path.exists(model_path):
            return config_info, entity_props, entity_files

        for root, _, files in os.walk(model_path):
            for file in files:
                if not file.endswith(('.ts', '.js')):
                    continue
                filepath = os.path.join(root, file)
                try:
                    with open(filepath, 'r', encoding='utf-8-sig', errors='ignore') as f:
                        text = f.read()

                    entity_dec = re.search(r'@Entity\s*\(\s*(?:[\'"](\w+)[\'"])?(?:,\s*\{\s*schema:\s*[\'"](\w+)[\'"]\s*\})?', text)
                    class_match = re.search(r'export\s+class\s+(\w+)', text)

                    if class_match:
                        entity = class_match.group(1)
                        tbl = entity_dec.group(1) if (entity_dec and entity_dec.group(1)) else snake_case(entity)
                        sch = entity_dec.group(2) if (entity_dec and entity_dec.group(2)) else "public"

                        config_info[entity] = {
                            "table": f"{sch}.{tbl}",
                            "ignores": set(),
                            "overrides": {},
                            "file": filepath
                        }
                        entity_files[entity] = filepath

                        props = []
                        overrides = {}
                        col_matches = re.finditer(
                            r'@(?:Column|PrimaryGeneratedColumn|PrimaryColumn|CreateDateColumn|UpdateDateColumn)'
                            r'\s*\(([^)]*)\)\s*(?:readonly\s+)?(\w+)\??\s*:\s*([\w<>]+)',
                            text
                        )
                        for cm in col_matches:
                            args_str, prop_name, prop_type = cm.group(1), cm.group(2), cm.group(3)
                            name_match = re.search(r'name\s*:\s*[\'"](\w+)[\'"]', args_str)
                            if name_match:
                                overrides[prop_name] = name_match.group(1)
                            props.append((prop_type, prop_name))

                        config_info[entity]["overrides"] = overrides
                        entity_props[entity] = props

                except Exception as e:
                    sys.stderr.write(f"Warning parsing TypeORM file {filepath}: {e}\n")

        return config_info, entity_props, entity_files


class PrismaAdapter(ORMAdapter):
    def parse_models(self, model_path):
        config_info = {}
        entity_props = {}
        entity_files = {}

        schema_files = []
        if os.path.isfile(model_path):
            schema_files.append(model_path)
        else:
            for root, _, files in os.walk(model_path):
                for f in files:
                    if f.endswith('.prisma'):
                        schema_files.append(os.path.join(root, f))

        for filepath in schema_files:
            try:
                with open(filepath, 'r', encoding='utf-8-sig', errors='ignore') as f:
                    text = f.read()

                model_blocks = re.finditer(r'model\s+(\w+)\s*\{([^}]+)\}', text)
                for mb in model_blocks:
                    entity = mb.group(1)
                    body = mb.group(2)

                    map_match = re.search(r'@@map\s*\(\s*["\'](\w+)["\']\s*\)', body)
                    tbl = map_match.group(1) if map_match else snake_case(entity)
                    sch = "public"

                    config_info[entity] = {
                        "table": f"{sch}.{tbl}",
                        "ignores": set(),
                        "overrides": {},
                        "file": filepath
                    }
                    entity_files[entity] = filepath

                    props = []
                    overrides = {}
                    for line in body.splitlines():
                        line = line.strip()
                        if not line or line.startswith('//') or line.startswith('@@'):
                            continue
                        parts = line.split()
                        if len(parts) >= 2:
                            field_name, field_type = parts[0], parts[1]
                            col_map = re.search(r'@map\s*\(\s*["\'](\w+)["\']\s*\)', line)
                            if col_map:
                                overrides[field_name] = col_map.group(1)
                            props.append((field_type, field_name))

                    config_info[entity]["overrides"] = overrides
                    entity_props[entity] = props

            except Exception as e:
                sys.stderr.write(f"Warning parsing Prisma file {filepath}: {e}\n")

        return config_info, entity_props, entity_files


class SQLAlchemyAdapter(ORMAdapter):
    def parse_models(self, model_path):
        config_info = {}
        entity_props = {}
        entity_files = {}

        if not os.path.exists(model_path):
            return config_info, entity_props, entity_files

        for root, _, files in os.walk(model_path):
            for file in files:
                if not file.endswith('.py'):
                    continue
                filepath = os.path.join(root, file)
                try:
                    with open(filepath, 'r', encoding='utf-8-sig', errors='ignore') as f:
                        text = f.read()

                    class_matches = re.finditer(r'class\s+(\w+)\s*\(([^)]+)\):', text)
                    for cm in class_matches:
                        entity = cm.group(1)
                        tbl_match = re.search(r'__tablename__\s*=\s*[\'"](\w+)[\'"]', text)
                        sch_match = re.search(r'__table_args__\s*=\s*.*[\'"]schema[\'"]\s*:\s*[\'"](\w+)[\'"]', text)
                        
                        tbl = tbl_match.group(1) if tbl_match else snake_case(entity)
                        sch = sch_match.group(1) if sch_match else "public"

                        config_info[entity] = {
                            "table": f"{sch}.{tbl}",
                            "ignores": set(),
                            "overrides": {},
                            "file": filepath
                        }
                        entity_files[entity] = filepath

                        props = []
                        overrides = {}
                        col_matches = re.finditer(r'(\w+)\s*=\s*(?:mapped_column|Column)\s*\(([^)]*)\)', text)
                        for colm in col_matches:
                            prop_name, args = colm.group(1), colm.group(2)
                            name_match = re.search(r'[\'"](\w+)[\'"]', args)
                            if name_match:
                                overrides[prop_name] = name_match.group(1)
                            props.append(("Column", prop_name))

                        config_info[entity]["overrides"] = overrides
                        entity_props[entity] = props

                except Exception as e:
                    sys.stderr.write(f"Warning parsing SQLAlchemy file {filepath}: {e}\n")

        return config_info, entity_props, entity_files


class HibernateAdapter(ORMAdapter):
    def parse_models(self, model_path):
        config_info = {}
        entity_props = {}
        entity_files = {}

        if not os.path.exists(model_path):
            return config_info, entity_props, entity_files

        for root, _, files in os.walk(model_path):
            for file in files:
                if not file.endswith(('.java', '.kt')):
                    continue
                filepath = os.path.join(root, file)
                try:
                    with open(filepath, 'r', encoding='utf-8-sig', errors='ignore') as f:
                        text = f.read()

                    if '@Entity' in text:
                        class_match = re.search(r'public\s+class\s+(\w+)|class\s+(\w+)', text)
                        if class_match:
                            entity = class_match.group(1) or class_match.group(2)
                            tbl_match = re.search(r'@Table\s*\([^)]*name\s*=\s*["\'](\w+)["\']', text)
                            sch_match = re.search(r'@Table\s*\([^)]*schema\s*=\s*["\'](\w+)["\']', text)

                            tbl = tbl_match.group(1) if tbl_match else snake_case(entity)
                            sch = sch_match.group(1) if sch_match else "public"

                            config_info[entity] = {
                                "table": f"{sch}.{tbl}",
                                "ignores": set(),
                                "overrides": {},
                                "file": filepath
                            }
                            entity_files[entity] = filepath

                            props = []
                            overrides = {}
                            col_matches = re.finditer(r'@Column\s*\([^)]*name\s*=\s*["\'](\w+)["\'][^)]*\)\s*(?:private|protected|public)?\s*([\w<>]+)\s+(\w+);', text)
                            for cm in col_matches:
                                col_name, prop_type, prop_name = cm.group(1), cm.group(2), cm.group(3)
                                overrides[prop_name] = col_name
                                props.append((prop_type, prop_name))

                            config_info[entity]["overrides"] = overrides
                            entity_props[entity] = props

                except Exception as e:
                    sys.stderr.write(f"Warning parsing Hibernate file {filepath}: {e}\n")

        return config_info, entity_props, entity_files


class GenericUniversalAdapter(ORMAdapter):
    def __init__(self, table_regex=None, column_regex=None):
        self.table_regex = table_regex or r'class\s+(\w+)'
        self.column_regex = column_regex or r'(?:public|var|let|val)\s+(\w+)'

    def parse_models(self, model_path):
        config_info = {}
        entity_props = {}
        entity_files = {}

        if not os.path.exists(model_path):
            return config_info, entity_props, entity_files

        for root, _, files in os.walk(model_path):
            for file in files:
                filepath = os.path.join(root, file)
                try:
                    with open(filepath, 'r', encoding='utf-8-sig', errors='ignore') as f:
                        text = f.read()

                    cm = re.search(self.table_regex, text)
                    if cm:
                        entity = cm.group(1)
                        tbl = snake_case(entity)
                        sch = "public"

                        config_info[entity] = {
                            "table": f"{sch}.{tbl}",
                            "ignores": set(),
                            "overrides": {},
                            "file": filepath
                        }
                        entity_files[entity] = filepath

                        props = []
                        for colm in re.finditer(self.column_regex, text):
                            pname = colm.group(1)
                            props.append(("string", pname))
                        
                        entity_props[entity] = props

                except Exception as e:
                    pass

        return config_info, entity_props, entity_files


def get_orm_adapter(orm_type, config=None):
    orm_type = (orm_type or "").lower()
    if orm_type in ("efcore", "ef", "entityframework"):
        return EFCoreAdapter()
    elif orm_type in ("typeorm", "drizzle"):
        return TypeORMAdapter()
    elif orm_type == "prisma":
        return PrismaAdapter()
    elif orm_type in ("sqlalchemy", "django"):
        return SQLAlchemyAdapter()
    elif orm_type in ("hibernate", "jpa"):
        return HibernateAdapter()
    else:
        custom = (config or {}).get("orm", {}).get("customPatterns", {})
        return GenericUniversalAdapter(
            table_regex=custom.get("tableRegex"),
            column_regex=custom.get("columnRegex")
        )


# ==============================================================================
# Main Diff Calculation Logic
# ==============================================================================

def main():
    ap = argparse.ArgumentParser(description="Generic Database DDL vs ORM Model Sync Diff Tool")
    ap.add_argument("--config", help="Path to ddl-sync.config.json file")
    
    ap.add_argument("--ddl-path", "--ddl-repo", help="Path to DDL folder or file")
    ap.add_argument("--ddl-subfolder", help="Subfolder within DDL repo (optional)")
    ap.add_argument("--dialect", default="generic", help="SQL dialect (sqlserver, postgresql, mysql, sqlite, generic)")
    
    ap.add_argument("--model-path", "--ef-root", help="Path to ORM model directory or file")
    ap.add_argument("--orm", default="efcore", help="ORM framework (efcore, typeorm, prisma, sqlalchemy, hibernate, django, custom)")
    
    ap.add_argument("--branch", default="main", help="Git branch name")
    ap.add_argument("--since", default=None, help="Git commit SHA or ref for incremental diff")
    ap.add_argument("--out", default=None, help="Output JSON file path")
    
    ap.add_argument("--ignore-columns", nargs="*", default=[], help="Columns to ignore in diff")
    ap.add_argument("--ignore-tables", nargs="*", default=[], help="Tables to ignore in diff")
    ap.add_argument("--ignore-schemas", nargs="*", default=[], help="Schemas to ignore in diff")

    args = ap.parse_args()

    config = {}
    config_path = args.config or "ddl-sync.config.json"
    if not args.config and not os.path.exists(config_path):
        config_path = ".ddl-sync.json"

    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as cf:
                config = json.load(cf)
        except Exception as e:
            sys.stderr.write(f"Warning: Failed to load config file {config_path}: {e}\n")

    db_config = config.get("database", {})
    orm_config = config.get("orm", {})
    rules_config = config.get("rules", {})

    ddl_path = args.ddl_path or db_config.get("ddlPath") or args.ddl_subfolder or "."
    if args.ddl_subfolder and args.ddl_path and os.path.isdir(os.path.join(args.ddl_path, args.ddl_subfolder)):
        ddl_path = os.path.join(args.ddl_path, args.ddl_subfolder)

    model_path = args.model_path or orm_config.get("modelPath") or "."
    dialect = args.dialect if args.dialect != "generic" else db_config.get("dialect", "generic")
    orm_type = args.orm if args.orm != "efcore" else orm_config.get("type", "efcore")
    branch = args.branch if args.branch != "main" else db_config.get("git", {}).get("branch", "main")

    cli_ignore_cols = getattr(args, 'ignore_columns', []) or []
    ignored_cols = set(cli_ignore_cols) | set(rules_config.get("ignoreColumns", {}).get("global", []))
    ignored_tables = set(args.ignore_tables) | set(rules_config.get("ignoreTables", []))
    ignored_schemas = set(args.ignore_schemas) | set(rules_config.get("ignoreSchemas", []))

    head_sha = "HEAD"
    scope_tables = None
    removed_tables = []

    repo_path = args.ddl_path or db_config.get("git", {}).get("repoPath") or "."
    if os.path.exists(repo_path) and os.path.exists(os.path.join(repo_path, ".git")):
        try:
            head_sha = run_git(repo_path, ["rev-parse", "HEAD"])
            if args.since:
                status_lines = run_git(
                    repo_path,
                    ["diff", "--name-status", f"{args.since}..HEAD"]
                ).splitlines()
                scope_tables = set()
                for line in status_lines:
                    parts = line.split("\t")
                    if len(parts) < 2:
                        continue
                    status, path = parts[0], parts[-1]
                    if not path.endswith(('.sql', '.ddl')):
                        continue
                    file_name = os.path.basename(path)
                    table_name = os.path.splitext(file_name)[0]
                    default_schema = "dbo" if dialect in ("sqlserver", "tsql") else "public"
                    key = f"{default_schema}.{table_name}"
                    if status.startswith("D"):
                        removed_tables.append(key)
                    else:
                        scope_tables.add(key)
        except Exception as e:
            sys.stderr.write(f"Note: Git status check skipped ({e})\n")

    # Parse DDL
    ddl_tables = parse_ddl_sources(ddl_path, dialect=dialect)

    # Parse ORM Models
    adapter = get_orm_adapter(orm_type, config)
    config_info, entity_props, entity_files = adapter.parse_models(model_path)
    
    # Map entity to table name (both original and normalized)
    table_to_entity = {}
    for k, v in config_info.items():
        tbl = v["table"]
        table_to_entity[tbl] = k
        # Also map case-insensitive or default schema variations
        parts = tbl.split('.', 1)
        if len(parts) == 2:
            table_to_entity[f"{parts[0].lower()}.{parts[1].lower()}"] = k
            table_to_entity[parts[1]] = k

    candidate_tables = scope_tables if scope_tables is not None else set(ddl_tables.keys())

    changes = []
    for table_key in sorted(candidate_tables):
        parts = table_key.split(".", 1)
        schema = parts[0] if len(parts) > 1 else ("dbo" if dialect in ("sqlserver", "tsql") else "public")
        tbl_name = parts[-1]

        if schema in ignored_schemas or tbl_name in ignored_tables or table_key in ignored_tables:
            continue

        ddl_info = ddl_tables.get(table_key)

        if ddl_info is None:
            if table_key not in removed_tables:
                removed_tables.append(table_key)
            continue

        ddl_cols = ddl_info["columns"]
        entity = table_to_entity.get(table_key) or table_to_entity.get(table_key.lower()) or table_to_entity.get(tbl_name)

        if entity is None:
            changes.append({
                "id": table_key,
                "schema": schema,
                "table": tbl_name,
                "status": "NEW_TABLE_NO_ENTITY",
                "ddlFile": ddl_info.get("file", ""),
                "suggestedEntityName": pascal_case(tbl_name),
                "columns": {k: v["type"] + (f"({v['size']})" if v["size"] else "") + " " + v["nullable"]
                            for k, v in ddl_cols.items()},
                "summary": f"NEW TABLE {table_key} ({len(ddl_cols)} columns) - no {orm_type.upper()} model exists yet",
            })
            continue

        info = config_info[entity]
        props = entity_props.get(entity, [])
        
        # Build normalized column sets for comparison (snake_case normalized)
        ddl_norm_map = {}
        for c, cdata in ddl_cols.items():
            if c not in ignored_cols and snake_case(c) not in ignored_cols:
                ddl_norm_map[snake_case(c)] = (c, cdata)

        orm_norm_map = {}
        for ptype, p in props:
            if p in info.get("ignores", set()):
                continue
            if p in ignored_cols or snake_case(p) in ignored_cols:
                continue
            col_name = info.get("overrides", {}).get(p, p)
            orm_norm_map[snake_case(col_name)] = p

        ddl_norm_keys = set(ddl_norm_map.keys())
        orm_norm_keys = set(orm_norm_map.keys())

        missing_norm = sorted(ddl_norm_keys - orm_norm_keys)
        extra_norm = sorted(orm_norm_keys - ddl_norm_keys)

        if missing_norm or extra_norm:
            missing_in_orm = [
                {
                    "name": ddl_norm_map[k][0],
                    "type": ddl_norm_map[k][1]["type"] + (f"({ddl_norm_map[k][1]['size']})" if ddl_norm_map[k][1]["size"] else ""),
                    "nullable": ddl_norm_map[k][1]["nullable"]
                }
                for k in missing_norm
            ]
            extra_in_orm = [orm_norm_map[k] for k in extra_norm]
            missing_names = [m["name"] for m in missing_in_orm]

            changes.append({
                "id": table_key,
                "schema": schema,
                "table": tbl_name,
                "status": "COLUMN_MISMATCH",
                "entity": entity,
                "entityFile": entity_files.get(entity),
                "configFile": info.get("file"),
                "ddlFile": ddl_info.get("file"),
                "missing_in_orm": missing_in_orm,
                "extra_in_orm": extra_in_orm,
                "summary": (
                    f"{table_key}: DDL has {len(missing_in_orm)} column(s) ORM doesn't "
                    f"({', '.join(missing_names) or '-'}); ORM has {len(extra_in_orm)} column(s) "
                    f"DDL doesn't ({', '.join(extra_in_orm) or '-'})"
                ),
            })

    for table_key in sorted(set(removed_tables)):
        parts = table_key.split(".", 1)
        schema = parts[0] if len(parts) > 1 else "public"
        entity = table_to_entity.get(table_key) or table_to_entity.get(table_key.lower()) or table_to_entity.get(parts[-1])
        if entity is None:
            continue
        changes.append({
            "id": table_key,
            "schema": schema,
            "table": parts[-1],
            "status": "TABLE_REMOVED_ENTITY_STILL_EXISTS",
            "entity": entity,
            "entityFile": entity_files.get(entity),
            "configFile": config_info.get(entity, {}).get("file"),
            "summary": f"{table_key} no longer exists in DDL, but ORM model {entity} still maps to it "
                       f"- needs human decision, do not auto-delete",
        })

    result = {
        "branch": branch,
        "headSha": head_sha,
        "dialect": dialect,
        "orm": orm_type,
        "mode": "incremental" if args.since else "full",
        "since": args.since,
        "changes": changes,
    }

    out_text = json.dumps(result, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(out_text)
    print(out_text)


if __name__ == "__main__":
    main()
