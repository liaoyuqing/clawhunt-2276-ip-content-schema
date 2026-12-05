# Third-party dependency notes

Everything this work order ships is standard Python. No SDK sends data to any
third party, and no vendor account is needed to run or test it.

| Package | Version used | Why it is here |
| --- | --- | --- |
| SQLAlchemy | 2.0.36 | ORM and DDL for the three tables |
| Alembic | 1.14.0 | the single revision plus `alembic check` |
| psycopg | 3.2.3 | PostgreSQL 16 driver (binary wheel, no libpq needed) |
| jsonschema | 4.26.0 | draft 2020-12 validation of the four content payloads |
| pytest | 8.4.2 | test runner |

The work order offered a directory of external data tools (a company-
enrichment capability among them). Those are **not** used: this work order only
creates tables, a migration and payload schemas, and calling an external
enrichment service would both exceed the scope and send data outside the
deployment boundary the platform contract forbids.

## Integration points with other work orders

Three foreign concepts are referenced but deliberately left as plain UUID
columns, because the owning work orders are developed in parallel:

| Column | Owner | Integration note |
| --- | --- | --- |
| `ip_outputs.review_item_id` | review-queue work order | Fill it when an output moves to `in_review`; no local FK until that table exists. |
| `ip_sensitive_flags.segment_id` | transcription work order | The segment text is the source of the offsets; this table only stores `[span_start, span_end)`. |
| `ip_outputs.project_id`, everything `org_id`/`site_id` | membership / project work order | Scope columns only; no cross-work-order FK is declared in this revision. |

When the owning tables land, add the constraints in a follow-up revision -
`alembic check` will keep this migration and the models in agreement until then.

## Environment variables

| Variable | Used by | Meaning |
| --- | --- | --- |
| `IP_DATABASE_URL` | `migrations/env.py` | Target database for `alembic upgrade/downgrade/check`. |
| `IP_TEST_DATABASE_URL` | `tests/`, `scripts/run_evidence.py` | Disposable database the suite builds and drops schemas in. |

No credential is stored in the repository: both variables are read at runtime
and never written back.
