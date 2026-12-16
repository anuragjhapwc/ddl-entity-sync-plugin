---
description: Check DDL vs ORM entity drift and sync model files (approval-gated)
argument-hint: "[ddl-path] [model-path] [--non-interactive]"
---

Use the `ddl-entity-sync` skill on the current repository.

User-supplied arguments (paths or settings override the config file): $ARGUMENTS

Follow the skill's Hard Rules and Approval Modes exactly: present the numbered change list, wait for approval before editing any model file, and defer destructive changes unless I approve them individually.
