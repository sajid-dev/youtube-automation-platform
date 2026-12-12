#!/bin/sh
# Create the n8n credentials that the workflows reference by fixed ID (constitution III: secrets live
# only in n8n credentials and .env; workflow JSON holds credential IDs and names, never secrets).
#
#   ytauto-db          Postgres, application role. Rewritten from .env on every run.
#   drive-main         Google Drive OAuth2 (scope drive.file). Placeholder: the Operator enters the
#                      Google client ID/secret and signs in (channel-onboarding runbook).
#   notify-smtp        SMTP for notifications. Placeholder: the Operator fills it in. In the test stack
#                      it points at smtp.invalid, a name that never resolves (used by failure tests).
#   web-api-auth       Header Auth (X-Ytauto-Key) for the ui- webhooks the web application calls.
#                      Rewritten from WEB_N8N_API_KEY in .env on every run.
#   n8n-api            Header Auth (X-N8N-API-KEY) for n8n's own API, used only by ui-channel-adapter
#                      (creates a channel's YouTube adapter workflow from a niche's page). The key belongs
#                      to the n8n owner, is scoped to credentials and workflows, and is made here and kept
#                      in n8n's database (user_api_keys, label ytauto-channel-adapter); rewritten on every
#                      run. Before the owner account exists it is an empty placeholder: run again after.
#   anthropic-api      Header Auth (x-api-key) for the Claude Messages API (cap-llm, cap-web-research).
#                      Placeholder: the Operator pastes the API key in the n8n editor.
#   youtube-api-key    Query Auth (key) for the YouTube Data API research calls (int-youtube-research).
#                      Placeholder: the Operator pastes a Google Cloud API key in the n8n editor.
#   fal-api            Header Auth (Authorization: "Key <key>") for fal.ai images and clips (cap-image,
#                      cap-video-clip). Placeholder: the Operator enters "Key " followed by the key.
#   elevenlabs-api     Header Auth (xi-api-key) for ElevenLabs text-to-speech (cap-tts) and, when chosen, images and clips (int-elevenlabs-flows).
#   voyage-api         Header Auth (Authorization: "Bearer <key>") for Voyage AI embeddings (cap-embed).
#                      Placeholder: the Operator enters "Bearer " followed by the key.
#   openai-api         Header Auth (Authorization: "Bearer <key>") for OpenAI embeddings (cap-embed).
#                      Placeholder: the Operator enters "Bearer " followed by the key.
#                      Placeholder: the Operator pastes the API key in the n8n editor.
#   review-basic-auth  Basic Auth for the review page and forms. Production: created with a random
#                      password nobody knows; the Operator sets their own in the n8n editor. Test stack:
#                      user "operator" and REVIEW_TEST_PASSWORD from .env.test.
# Placeholders are created once and never overwritten. n8n refuses to publish a workflow whose
# credential does not exist, so the placeholders are needed before scripts/import-workflows.sh.
# Nothing here prints a secret.
# Usage: scripts/setup-credentials.sh [--test]
set -eu
repo_root=$(cd "$(dirname "$0")/.." && pwd)
[ "${1:-}" = "--test" ] && { YTAUTO_STACK=test; export YTAUTO_STACK; }
. "$repo_root/scripts/compose.sh"
if [ "${YTAUTO_STACK:-prod}" = "test" ]; then env_file="$repo_root/.env.test"; else env_file="$repo_root/.env"; fi
[ -f "$env_file" ] || { echo "setup-credentials: $env_file missing; run scripts/init-env.sh first" >&2; exit 1; }

if [ "${YTAUTO_STACK:-prod}" = "test" ] && ! grep -q '^REVIEW_TEST_PASSWORD=' "$env_file"; then
  (umask 077; printf 'REVIEW_TEST_PASSWORD=%s\n' "$(openssl rand -hex 16)" >> "$env_file")
fi
set -a; . "$env_file"; set +a

. "$repo_root/scripts/lib-credentials.sh"

# Every credential is staged first and imported with one n8n command at the end; the messages are
# printed once the import succeeded. A batch left by a failed run is discarded, never imported.
discard_staged_credentials
trap discard_staged_credentials EXIT
done_msgs=""
staged() { done_msgs="$done_msgs
setup-credentials: $*"; }

printf '%s\n%s\n%s\n%s\n%s\n%s\n' postgres 5432 "$YTAUTO_DB_NAME" "$YTAUTO_DB_USER" "$YTAUTO_DB_PASSWORD" disable |
  stage_credential YtautoDbCred0001 ytauto-db postgres host port:int database user password ssl
staged "ytauto-db written"

: "${WEB_N8N_API_KEY:?WEB_N8N_API_KEY missing from $env_file; run scripts/init-env.sh to add it}"
printf '%s\n%s\n' X-Ytauto-Key "$WEB_N8N_API_KEY" |
  stage_credential WebApiAuthCred01 web-api-auth httpHeaderAuth name value
staged "web-api-auth written"

# n8n-api: a key of the n8n owner (made in the editor on first visit), scoped to what creating, publishing
# and retiring a channel workflow needs. The key goes from openssl to psql and to the credential on stdin.
n8n_sql() {
  $COMPOSE exec -T -e PGPASSWORD="$N8N_DB_PASSWORD" postgres psql -h 127.0.0.1 -U "$N8N_DB_USER" -d "$N8N_DB_NAME" \
    -v ON_ERROR_STOP=1 -tA "$@"
}
n8n_owner=$(n8n_sql -c "SELECT id FROM \"user\" WHERE \"roleSlug\" = 'global:owner' AND email IS NOT NULL ORDER BY \"createdAt\" LIMIT 1" </dev/null || true)
if [ -z "$n8n_owner" ]; then
  printf '%s\n%s\n' X-N8N-API-KEY "" | stage_credential N8nApiKeyCred01 n8n-api httpHeaderAuth name value
  staged "n8n-api placeholder written: n8n has no owner account yet; create it in the n8n editor, then run this again"
else
  n8n_key=$(n8n_sql -c "SELECT \"apiKey\" FROM user_api_keys WHERE label = 'ytauto-channel-adapter' AND \"userId\" = '$n8n_owner'" </dev/null)
  if [ -z "$n8n_key" ]; then
    n8n_key="n8n_api_$(openssl rand -hex 24)"
    printf "INSERT INTO user_api_keys (id, \"userId\", label, \"apiKey\", audience) VALUES (gen_random_uuid()::text, '%s', 'ytauto-channel-adapter', '%s', 'public-api');\n" \
      "$n8n_owner" "$n8n_key" | n8n_sql >/dev/null
  fi
  n8n_sql -c "UPDATE user_api_keys SET scopes = '[\"credential:create\",\"credential:delete\",\"workflow:create\",\"workflow:read\",\"workflow:delete\",\"workflow:publish\",\"workflow:unpublish\",\"workflow:activate\",\"workflow:deactivate\"]' WHERE label = 'ytauto-channel-adapter' AND \"userId\" = '$n8n_owner'" </dev/null >/dev/null
  printf '%s\n%s\n' X-N8N-API-KEY "$n8n_key" | stage_credential N8nApiKeyCred01 n8n-api httpHeaderAuth name value
  unset n8n_key
  staged "n8n-api written (key of the n8n owner, scoped to credentials and workflows)"
fi

if [ "${YTAUTO_STACK:-prod}" = "test" ]; then smtp_host=smtp.invalid; else smtp_host=""; fi

if n8n_has_credential DriveMainCred001; then echo "setup-credentials: drive-main exists; left unchanged"; else
  printf '%s\n%s\n%s\n' "" "" "https://www.googleapis.com/auth/drive.file" |
    stage_credential DriveMainCred001 drive-main googleDriveOAuth2Api clientId clientSecret scope
  staged "drive-main placeholder created; complete it in the n8n editor"
fi
if n8n_has_credential NotifySmtpCred01; then echo "setup-credentials: notify-smtp exists; left unchanged"; else
  printf '%s\n%s\n%s\n%s\n%s\n' "" "" "$smtp_host" 465 true |
    stage_credential NotifySmtpCred01 notify-smtp smtp user password host port:int secure:bool
  staged "notify-smtp placeholder created; complete it in the n8n editor"
fi
if n8n_has_credential AnthropicApiCrd1; then echo "setup-credentials: anthropic-api exists; left unchanged"; else
  printf '%s\n%s\n' x-api-key "" |
    stage_credential AnthropicApiCrd1 anthropic-api httpHeaderAuth name value
  staged "anthropic-api placeholder created; paste the API key in the n8n editor"
fi
if n8n_has_credential YoutubeApiKeyCr1; then echo "setup-credentials: youtube-api-key exists; left unchanged"; else
  printf '%s\n%s\n' key "" |
    stage_credential YoutubeApiKeyCr1 youtube-api-key httpQueryAuth name value
  staged "youtube-api-key placeholder created; paste the API key in the n8n editor"
fi
if n8n_has_credential FalApiCred000001; then echo "setup-credentials: fal-api exists; left unchanged"; else
  printf '%s\n%s\n' Authorization "" |
    stage_credential FalApiCred000001 fal-api httpHeaderAuth name value
  staged "fal-api placeholder created; enter \"Key <your fal.ai key>\" in the n8n editor"
fi
if n8n_has_credential ElevenLabsCred01; then echo "setup-credentials: elevenlabs-api exists; left unchanged"; else
  printf '%s\n%s\n' xi-api-key "" |
    stage_credential ElevenLabsCred01 elevenlabs-api httpHeaderAuth name value
  staged "elevenlabs-api placeholder created; paste the API key in the n8n editor"
fi
if n8n_has_credential VoyageApiCred001; then echo "setup-credentials: voyage-api exists; left unchanged"; else
  printf '%s\n%s\n' Authorization "" |
    stage_credential VoyageApiCred001 voyage-api httpHeaderAuth name value
  staged "voyage-api placeholder created; enter \"Bearer <your Voyage AI key>\" in the n8n editor"
fi
if n8n_has_credential OpenAiApiCred001; then echo "setup-credentials: openai-api exists; left unchanged"; else
  printf '%s\n%s\n' Authorization "" |
    stage_credential OpenAiApiCred001 openai-api httpHeaderAuth name value
  staged "openai-api placeholder created; enter \"Bearer <your OpenAI key>\" in the n8n editor"
fi
if [ "${YTAUTO_STACK:-prod}" = "test" ]; then
  printf '%s\n%s\n' operator "$REVIEW_TEST_PASSWORD" |
    stage_credential ReviewBasicAuth1 review-basic-auth httpBasicAuth user password
  staged "review-basic-auth written (test stack)"
elif n8n_has_credential ReviewBasicAuth1; then echo "setup-credentials: review-basic-auth exists; left unchanged"; else
  printf '%s\n%s\n' operator "$(openssl rand -hex 24)" |
    stage_credential ReviewBasicAuth1 review-basic-auth httpBasicAuth user password
  staged "review-basic-auth created with a random password; set your own in the n8n editor"
fi

import_staged_credentials
printf '%s\n' "$done_msgs" | sed '/^$/d'
