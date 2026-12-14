# Work log — 2026-12-12

Branch `ak_dev`. All changes below are uncommitted.

## Database migrations (Alembic)
- Added Alembic under `backend/migrations` with `backend/alembic.ini`; `backend/app/db/migrate.py` runs migrations at startup.
- Baseline `0001`; `ensure_columns` removed.
- `0002` promotes the first reviewer of each existing org to admin.
- `0003` adds org branding columns (logo, accent colour).
- Fixed the Postgres driver URL: `sqlalchemy_url()` in `config.py` builds the SQLAlchemy URL; `DATABASE_URL` stays plain for LangGraph.
- Not yet run against a real Postgres instance (tests only).

## Roles and members
- New `admin` role: reviewer rights plus `manage_members`. The first account of a new org becomes admin.
- Members API: list, add, deactivate (not self, not the last admin), change password.
- Optional `ORG_INVITE_CODE` for creating an org.
- Open point: issued tokens stay valid until expiry (8 h) after deactivation.

## Org branding
- Admin-only accent colour (hex, must reach WCAG 4.5:1 against white) and logo upload.
- Logo: PNG or JPEG only, up to 200 KB, magic-byte check, stored in the DB, served authenticated, fetched by the frontend as a blob.

## Frontend
- `MembersPanel.tsx`: organization branding and members list/add/deactivate (admin-only sidebar item "Members"); invite-code field on the create-org form.
- `OrgLogo.tsx` and header/sidebar/login updates to show the org logo and accent colour.
- Overview second row: statements per document, not-covered rate, override rate.
- Accessibility and theme pass:
  - `--link` and `--bad` colour variables for light and dark (dark-mode link and error text now meet 4.5:1).
  - Global keyboard focus ring, including the hidden file input's label.
  - Table column headers have `scope`; the actions column has a screen-reader label.

## Tests added or changed
- `test_db_url.py`, `test_members_password.py`, `test_migrations.py`, `test_org_branding.py`, plus updates to `test_auth_isolation.py` and `test_policy_versions_reviews.py`.
- `tsc --noEmit` passes for the frontend.

## Still to do
1. Rebuild the backend container, run migrations on real Postgres, browser walkthrough (demo login, create org, reviewer queue, empty policy library, Members and branding screens).
2. Remove demo-login lines from `backend/.env` and `frontend/.env.local`; install `qrcode` in `backend/venv` (clears the 2 known failing tests).
3. Confirm Ollama is running with the configured model (`OLLAMA_MODEL`) and reachable from the backend container.
4. Re-ingest policies (old Qdrant points have no `org_id`).
5. Evaluation set (100+ cases, per-category metrics, p95 latency, CI gate), then README/security/design doc updates.
