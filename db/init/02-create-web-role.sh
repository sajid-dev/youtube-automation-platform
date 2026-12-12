#!/bin/sh
# Read-only role for the web application (data-model.md "Database roles and access", constitution XII).
# Runs as the postgres superuser: on first start (after 01-create-databases.sh, before migrations)
# and from scripts/setup-web-role.sh on an existing volume or after a restore (roles are global and
# not part of pg_dump). Idempotent: safe to re-run; it also resets the password from WEB_DB_PASSWORD.
#
#   WEB_DB_USER -> CONNECT on YTAUTO_DB_NAME only, USAGE on schema public, SELECT on every table now
#                  and on every table YTAUTO_DB_USER creates later. No INSERT/UPDATE/DELETE/TRUNCATE,
#                  no DDL, no temporary tables, no CONNECT on N8N_DB_NAME.
set -eu

: "${YTAUTO_DB_NAME:?}" "${YTAUTO_DB_USER:?}" "${N8N_DB_NAME:?}"
: "${WEB_DB_USER:?set WEB_DB_USER in .env}" "${WEB_DB_PASSWORD:?set WEB_DB_PASSWORD in .env}"

psql -v ON_ERROR_STOP=1 -q --username "${POSTGRES_USER:-postgres}" --dbname "$YTAUTO_DB_NAME" \
  -v role="$WEB_DB_USER" -v password="$WEB_DB_PASSWORD" \
  -v db="$YTAUTO_DB_NAME" -v owner="$YTAUTO_DB_USER" -v n8ndb="$N8N_DB_NAME" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'role', :'password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'role') \gexec
SELECT format('ALTER ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD %L',
              :'role', :'password') \gexec
-- Defence in depth; the grants below are what actually forbid writes.
SELECT format('ALTER ROLE %I SET default_transaction_read_only = on', :'role') \gexec
SELECT format('REVOKE ALL ON DATABASE %I FROM %I', :'n8ndb', :'role') \gexec
SELECT format('REVOKE ALL ON DATABASE %I FROM %I', :'db', :'role') \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', :'db', :'role') \gexec
SELECT format('GRANT USAGE ON SCHEMA public TO %I', :'role') \gexec
SELECT format('GRANT SELECT ON ALL TABLES IN SCHEMA public TO %I', :'role') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT SELECT ON TABLES TO %I',
              :'owner', :'role') \gexec
SQL

echo "init: read-only role '$WEB_DB_USER' ready on '$YTAUTO_DB_NAME'"
