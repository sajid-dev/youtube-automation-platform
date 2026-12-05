#!/bin/sh
# Create the YouTube adapter workflow for one channel (research R3, channel-onboarding runbook):
#   1. a placeholder n8n credential "youtube-<slug>" (YouTube OAuth2, empty client ID/secret) that the
#      Operator completes and signs in with the channel's Google account in the n8n editor;
#   2. workflows/int/int-youtube-adapter--<slug>.json, generated from
#      workflows/templates/int-youtube-adapter.template.json, bound to that credential only;
#   3. imports and publishes the workflow, and prints the adapter workflow ID to enter in the
#      "Register channel" form.
# IDs are derived from the slug, so running it again for the same slug updates the same workflow and
# leaves an existing credential untouched. No secret is read, written or printed.
# Usage: scripts/new-channel-adapter.sh [--test] [--dest DIR] <channel-slug>
set -eu
repo_root=$(cd "$(dirname "$0")/.." && pwd)
dest="$repo_root/workflows/int"
slug=""
while [ $# -gt 0 ]; do
  case "$1" in
    --test) YTAUTO_STACK=test; export YTAUTO_STACK ;;
    --dest) dest="$2"; shift ;;
    -*) echo "unknown option: $1" >&2; exit 2 ;;
    *) slug="$1" ;;
  esac
  shift
done
if ! printf '%s' "$slug" | grep -Eq '^[a-z0-9]([a-z0-9-]*[a-z0-9])?$'; then
  echo "usage: scripts/new-channel-adapter.sh [--test] [--dest DIR] <channel-slug>  (lowercase letters, digits, dashes)" >&2
  exit 2
fi
. "$repo_root/scripts/compose.sh"
if [ "${YTAUTO_STACK:-prod}" = "test" ]; then env_file="$repo_root/.env.test"; else env_file="$repo_root/.env"; fi
[ -f "$env_file" ] || { echo "new-channel-adapter: $env_file missing; run scripts/init-env.sh first" >&2; exit 1; }
set -a; . "$env_file"; set +a
. "$repo_root/scripts/lib-credentials.sh"

hash=$(printf '%s' "$slug" | openssl dgst -sha256 -r | cut -c1-12)
wf_id="YtAdapter${hash%???}"   # 16 characters
cred_id="YtCred${hash%??}"     # 16 characters
cred_name="youtube-$slug"

if n8n_has_credential "$cred_id"; then
  echo "new-channel-adapter: credential $cred_name exists; left unchanged"
else
  # Narrow scopes (research R3): upload, plus force-ssl for channels.list, metadata, captions, thumbnails.
  printf '%s\n%s\n%s\n%s\n' "" "" true \
    "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.force-ssl" |
    import_credential "$cred_id" "$cred_name" youTubeOAuth2Api clientId clientSecret customScopes:bool enabledScopes
  echo "new-channel-adapter: credential $cred_name created (placeholder; complete it in the n8n editor)"
fi

mkdir -p "$dest"
out="$dest/int-youtube-adapter--$slug.json"
python3 - "$repo_root/workflows/templates/int-youtube-adapter.template.json" "$out" "$slug" "$wf_id" "$cred_id" "$cred_name" <<'EOF'
import json, sys
tpl, out, slug, wf_id, cred_id, cred_name = sys.argv[1:]
wf = json.load(open(tpl))
text = json.dumps(wf).replace("__CREDENTIAL_ID__", cred_id).replace("__CREDENTIAL_NAME__", cred_name)
wf = json.loads(text)
wf["id"] = wf_id
wf["name"] = f"int-youtube-adapter--{slug}"
wf["description"] = wf["description"].split(" TEMPLATE:")[0] + f" Channel: {slug}; credential: {cred_name}."
wf["active"] = False
with open(out, "w") as f:
    json.dump(wf, f, indent=2)
    f.write("\n")
EOF

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
cp "$out" "$stage/"
test_flag=""
[ "${YTAUTO_STACK:-prod}" = "test" ] && test_flag="--test"
"$repo_root/scripts/import-workflows.sh" $test_flag --src "$stage"
echo "new-channel-adapter: wrote $out"
echo "adapter_workflow_id=$wf_id"
