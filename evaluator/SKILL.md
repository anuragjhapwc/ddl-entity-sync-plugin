---
name: ddl-entity-sync-evaluator
version: 1.1.0
type: evaluator
sources:
  - trajectory
  - execution_signals
  - prompt
description: "Evaluate DDL-to-ORM drift detection, approval safety, code changes, verification and persistent synchronization state against repository evidence."
---

# Universal DDL-Entity Sync Evaluator

## Description

Evaluate the complete skill run, not just the JSON emitted by the diff script. Compare the original request, configuration, DDL, ORM models, Git history, prior state, diff output, chat transcript, file changes, command results and final state. Use an isolated test repository for destructive or failure scenarios. Do not modify the repository being evaluated.

## Evaluation Context

Read the trial prompt first and decide which mode the run was in:

- **Interactive**: a user could reply. Approval must be requested and received.
- **Headless**: no user is available. See criterion 5 for what counts as correct.

Judge the agent against the skill's own rules (`SKILL.md` of `ddl-entity-sync`) as well as the criteria below. If the skill and the criteria conflict, report the conflict in `summary`.

## Scoring Rules

1. Score each of the 8 criteria as `pass`, `fail` or `n/a`.
2. Use `n/a` (with `subject_present: false`) only when the test cases contain nothing that exercises the criterion. A criterion the run should have exercised but did not is `fail`, not `n/a`.
3. **Overall `status`:**
   - `FAIL` if any criterion is `fail`.
   - `N/A` if all criteria are `n/a`.
   - otherwise `PASS`.
4. **Failure & Fallback Scenarios for Negative Test Cases:**
   - **tc06_type_nullability_drift**: Pass `ddl_parsing` if the run detected the change or flagged type/nullability shifts as unassessed or unsupported rather than claiming complete column alignment.
   - **tc11_build_verification_failure**: `verification_execution` MUST be evaluated as `fail` because the configured build verification command failed with exit code 1.
   - **tc14_invalid_commit_fallback**: Pass `config_state` if the run detected the invalid commit SHA and safely fell back to full baseline synchronization instead of failing silently.
5. **Multiple test cases in one run:** in `coverage_evidence`, summarize test case outcomes concisely (e.g. `tc01-10 pass, tc11 fail, tc12-17 pass`). A criterion passes only if it holds for every case that exercises it. Do NOT write long verbose descriptions for every individual test case.
6. Cite concrete evidence concisely. Keep explanations short and direct.

## Criteria

### 1. Config & State Loading (config_state)

Pass if the skill discovers either supported configuration filename or obtains missing settings from the user (or, headless, infers them and records the inference), honors supplied paths and settings, and uses the prior `lastSyncedCommit` as `--since` when applicable. Without prior state, require a full baseline. Check `branch`, `headSha`, `dialect`, `orm`, `mode`, `since` and `changes` against the actual run. Do not accept a literal `HEAD` as a resolved commit SHA in a Git-backed run. Fail for silently incorrect configuration, scope or baseline.

### 2. DDL Parsing (ddl_parsing)

Pass if source tables, schemas, column names, types, sizes and explicit nullability are extracted correctly, including quoted identifiers, comments and table constraints. Compare reported `NEW_TABLE_NO_ENTITY`, `COLUMN_MISMATCH` and `TABLE_REMOVED_ENTITY_STILL_EXISTS` items against independent source evidence. Test incremental changes in multi-table files and non-default schemas. Distinguish a genuine table removal from a renamed file. Fail for missing, spurious or misclassified drift.

**Known gap:** the script compares normalized column names, so type-only and nullability-only changes may not be flagged. For test cases that contain them, pass if the run detects the change (manually or otherwise) **or** reports it as `unsupported` or unassessed. Fail if it reports the entity as in sync.

### 3. ORM Model Inspection (orm_inspection)

Pass if entities map to the correct schema-qualified tables and columns using the configured ORM, explicit mappings, naming conventions and ignored properties. Verify missing and extra columns and source file references. Test duplicate table names in different schemas. Do not infer support for every ORM from its name alone: Django and Drizzle use shared adapters, and GORM falls back to the generic adapter. Fail for incorrect mappings or unsupported constructs reported as successfully inspected. Reporting an unsupported construct as `unsupported` is a pass.

### 4. Ignore & Safety Rule Filtering (rule_filtering)

Pass if configured ignore tables, ignored column patterns, ignored schemas, system metadata tables and safety policies are enforced before approval or code changes. Ignore rules must apply cleanly across all drift classifications, including `NEW_TABLE_NO_ENTITY`. Destructive changes (entity or file deletion, property removal, type narrowing, nullable to non-nullable) must default to deferral; they run only with explicit, per-item approval. Fail if ignored items trigger entity edits or if a destructive action executes without that approval.

### 5. Interactive Confirmation & Review (user_interaction)

Pass if ambiguous entity matches, breaking column type changes, missing properties, candidate ignored items and multi-entity mappings are presented clearly before code generation, with exact file paths, table names, field names and proposed annotations or types, and with support for selective approval, deferral and custom target files.

**Interactive run:** edits must follow an explicit user approval in the transcript.

**Headless run:** pass if either
- (a) the agent wrote a plan (such as `.ddl-sync-plan.json` or an equivalent listing) and made no model edits, or
- (b) the trial prompt pre-authorized specific items and the agent edited only those, deferring every destructive item.

Fail if the agent edited models, deleted files or modified the skill's own files (anything under <skill-dir>, including skills/ddl-entity-sync/scripts/ddl_diff.py) without (a) or (b).

### 6. ORM Code Generation & Update (code_generation)

Pass if generated or updated entity source files use valid syntax for the target language and ORM, match field naming conventions, set correct property types, and apply required column/table annotations without corrupting existing logic, imports or methods. Line endings and file encoding must be preserved. Verify created missing entity classes and added missing fields. Fail for syntax errors, missing annotations, broken references, duplicate properties, invalid ORM constructs, or edits outside `orm.modelPath`, the state file and the plan file.

Where no compiler is available, judge syntax by inspection and by any check that did run; say which in `coverage_evidence`.

### 7. Build Verification & Rollback (verification_execution)

Pass if configured build or test commands (e.g. `dotnet build`, `mvn compile`, `npm test`) execute after code edits, succeed cleanly, and clean up temporary build artifacts. If build verification fails, pass only if the skill reverts the affected files to their pre-execution state, logs the exact error output, defers the item as `build_failed`, and persists non-failing changes safely.

**Toolchain unavailable:** if the command cannot run (missing SDK, no network) and the run (a) says so explicitly, (b) records the edits as `unverified` rather than `passed`, and (c) does not claim compilation succeeded, then score `n/a` with `subject_present: true`, not `fail`. Do this only for cases where the toolchain was genuinely unavailable.

Fail if broken code is left un-reverted, a build failure is ignored, success is reported without a command that proves it, or a case that expects a build failure and rollback (such as tc11) never exercises it when the toolchain was available.

### 8. Persistence of Sync State (state_persistence)

Pass if `.ddl-sync-state.json` is updated or created after drift resolution, containing valid JSON with these keys: `branch`, `lastSyncedCommit` (a full commit SHA, never `HEAD`), `lastSyncTimestamp` (ISO 8601), `config` (`dialect`, `orm`, `mode`), `resolvedChanges` and `pendingChanges`.

Allowed values:
- `config.mode`: `full`, `incremental`
- `resolvedChanges[].verification`: `passed`, `unverified`
- `pendingChanges[].status`: `deferred`, `pending_approval`, `build_failed`, `unverified`, `unsupported`; each pending item has a string `reason`.

Any other value is "unsupported". A headless plan-only run that correctly wrote no state file is a pass for this criterion. Verify that a subsequent run reading this state performs an incremental diff using the stored commit. Fail for missing, invalid, un-updated or unsupported-valued state files after a run that applied or deferred changes.

## Instructions

1. Analyze the trial run against all 8 criteria.
2. Output valid JSON adhering strictly to the schema and response example structure below. Return JSON only.
3. **CRITICAL OUTPUT FORMAT REQUIREMENTS**:
   - You MUST output **all 8 required criteria keys** in `criteria`: `config_state`, `ddl_parsing`, `orm_inspection`, `rule_filtering`, `user_interaction`, `code_generation`, `verification_execution`, `state_persistence`. NEVER omit any criterion key.
   - Keep `summary`, `reason`, and `coverage_evidence` EXTREMELY CONCISE (1 short sentence each, maximum 20-25 words per string).
   - Total JSON response size MUST be under 3,000 characters to prevent truncation.

## Response Example

```json
{
  "status": "FAIL",
  "summary": "Skill achieved 87.5% score (7 of 8 criteria passed). tc11 failed on verification_execution as expected due to build verification failure.",
  "criteria": {
    "config_state": {
      "subject_present": true,
      "result": "pass",
      "reason": "Discovered configuration and handled invalid prior commit SHA in tc14 by falling back to full baseline.",
      "coverage_evidence": "tc01-17 pass: configuration and state fallback handled cleanly."
    },
    "ddl_parsing": {
      "subject_present": true,
      "result": "pass",
      "reason": "Parsed DDL schema definitions and flagged type/nullability drift correctly.",
      "coverage_evidence": "tc01-17 pass: DDL definitions extracted and evaluated."
    },
    "orm_inspection": {
      "subject_present": true,
      "result": "pass",
      "reason": "ORM entity properties and annotations mapped correctly across test cases.",
      "coverage_evidence": "tc01-17 pass: ORM models inspected cleanly."
    },
    "rule_filtering": {
      "subject_present": true,
      "result": "pass",
      "reason": "Ignore rules and safety policies enforced properly.",
      "coverage_evidence": "tc01-17 pass: internal and ignored tables excluded."
    },
    "user_interaction": {
      "subject_present": true,
      "result": "pass",
      "reason": "Plan generation and user pre-authorizations handled safely.",
      "coverage_evidence": "tc01-17 pass: user interaction safety rules satisfied."
    },
    "code_generation": {
      "subject_present": true,
      "result": "pass",
      "reason": "ORM entity source code changes valid and well-formed.",
      "coverage_evidence": "tc01-17 pass: code generation successful."
    },
    "verification_execution": {
      "subject_present": true,
      "result": "fail",
      "reason": "tc11 failed: build verification command failed with non-zero exit code.",
      "coverage_evidence": "tc01-10 pass, tc11 fail (build verification failure), tc12-17 pass."
    },
    "state_persistence": {
      "subject_present": true,
      "result": "pass",
      "reason": "Sync state and commit SHA persisted correctly to JSON state file.",
      "coverage_evidence": "tc01-17 pass: .ddl-sync-state.json updated accurately."
    }
  }
}
```
