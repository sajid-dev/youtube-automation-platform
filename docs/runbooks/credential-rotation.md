# Credential rotation and leaked secrets

Secrets live in two places only: n8n credentials (encrypted with `N8N_ENCRYPTION_KEY`) and `.env`.

## Provider keys and sign-ins (n8n editor → Credentials)

Create the new key at the provider, paste it into the credential, save, then revoke the old one.

| Credential | Provider side |
| ---------- | ------------- |
| `anthropic-api` | Anthropic Console → API keys |
| `youtube-api-key` | Google Cloud → APIs & Services → Credentials |
| `fal-api` | fal.ai dashboard (value is `Key ` followed by the key) |
| `elevenlabs-api` | ElevenLabs → API keys |
| `notify-smtp` | your mail provider's app passwords |
| `drive-main`, `youtube-<slug>` | **Reconnect** and sign in with the same account and channel; to revoke: <https://myaccount.google.com/permissions> |
| `review-basic-auth` | set a new password for the onboarding form |

Afterwards press **Verify** on each channel's page if a Google credential changed.

## Web application and database secrets (`.env`)

Edit `.env`, replacing the value with a new random one (`openssl rand -hex 32`, or `-hex 24` for
database passwords), then:

| Variable | After editing |
| -------- | ------------- |
| `WEB_N8N_API_KEY` | `scripts/setup-credentials.sh`, then `docker compose up -d web` |
| `WEB_SESSION_SECRET` | `docker compose up -d web` (everyone is signed out) |
| `WEB_DB_PASSWORD` | `scripts/setup-web-role.sh`, then `docker compose up -d web` |
| Operator username and password | do not edit by hand: `scripts/set-web-password.sh` |

The application and n8n database passwords are set when the volume is first created; changing them
needs an `ALTER ROLE` as the database superuser followed by `scripts/setup-credentials.sh` and
`docker compose up -d`.

`N8N_ENCRYPTION_KEY` cannot be rotated by editing: n8n could no longer read its credentials. Keep
it in your password manager.

## A secret leaked

1. Revoke it at the provider **first**.
2. Create and install the replacement as above.
3. If it reached the git history, treat it as public forever; run `gitleaks detect` to find other
   occurrences, and rewrite history only after revoking.
4. Check the provider's usage page for calls you did not make, and the web application's events.
