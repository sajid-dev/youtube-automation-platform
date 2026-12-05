# Shared helpers for scripts that create n8n credentials (sourced; needs $COMPOSE and the stack's env).
# Secrets are passed on stdin into the n8n container, never on command lines or in host files.

n8n_has_credential() { # id
  out=$($COMPOSE exec -T -e PGPASSWORD="$N8N_DB_PASSWORD" postgres psql -h 127.0.0.1 -U "$N8N_DB_USER" \
        -d "$N8N_DB_NAME" -tAc "SELECT count(*) FROM credentials_entity WHERE id = '$1'" </dev/null)
  [ "$out" = "1" ]
}

# Builds one credential's JSON inside the n8n container from values on stdin (one per line, in field
# order) and adds it to the batch file /tmp/cred-batch.json. Fields: name or name:int or name:bool.
# import_staged_credentials then imports the whole batch with one n8n process (every n8n command starts
# the whole application, about 7 s) and deletes the temporary files.
stage_credential() { # id name type field1 field2 ...
  $COMPOSE exec -T n8n sh -c 'umask 077; cat > /tmp/cred-values'
  $COMPOSE exec -T n8n node -e '
    const fs = require("fs"), batch = "/tmp/cred-batch.json";
    const [id, name, type, ...fields] = process.argv.slice(1);
    const lines = fs.readFileSync("/tmp/cred-values", "utf8").split("\n");
    const data = {};
    fields.forEach((f, i) => {
      const [key, kind] = f.split(":");
      const v = lines[i] ?? "";
      data[key] = kind === "int" ? Number(v) : kind === "bool" ? v === "true" : v;
    });
    const list = fs.existsSync(batch) ? JSON.parse(fs.readFileSync(batch, "utf8")) : [];
    list.push({ id, name, type, data });
    fs.writeFileSync(batch, JSON.stringify(list), { mode: 0o600 });
    fs.unlinkSync("/tmp/cred-values");
  ' "$@"
}

import_staged_credentials() {
  $COMPOSE exec -T n8n sh -c 'n8n import:credentials --input=/tmp/cred-batch.json >/dev/null; rc=$?; rm -f /tmp/cred-batch.json /tmp/cred-values; exit $rc'
}

# Removes a batch left over by an interrupted run, so it is never imported later. Reads nothing from
# stdin: import_credential's caller pipes the credential values in, and they are for stage_credential.
discard_staged_credentials() {
  $COMPOSE exec -T n8n rm -f /tmp/cred-batch.json /tmp/cred-values </dev/null >/dev/null 2>&1 || true
}

# One credential on its own (scripts/new-channel-adapter.sh, tests).
import_credential() { # id name type field1 field2 ...
  discard_staged_credentials
  stage_credential "$@"
  import_staged_credentials
}
