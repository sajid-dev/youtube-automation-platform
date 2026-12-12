"""T032-T037: YouTube adapter (mock), int-youtube, ops-auth-health, ui-channel-onboarding, adapter script.

The live YouTube and Drive paths need the Operator's Google credentials and are not exercised here
(see docs/runbooks/channel-onboarding.md, "Verifying live access").
"""

from __future__ import annotations

import base64
import contextlib
import json
import subprocess
import uuid

from tests.conftest import ROOT, read_env
from tests.e2e.conftest import assert_error, get, youtube_limit

TODAY_PT = "(now() AT TIME ZONE 'America/Los_Angeles')::date"


@contextlib.contextmanager
def quota_used(h, units: int, bucket: str = "youtube_default"):
    """Set today's usage of a quota bucket, restoring the previous value afterwards."""
    old = h.val(f"SELECT units_used FROM quota_usage WHERE provider = 'youtube' AND bucket = '{bucket}' "
                f"AND usage_date = {TODAY_PT}")
    h.exec(f"INSERT INTO quota_usage (provider, bucket, usage_date, units_used) "
           f"VALUES ('youtube', '{bucket}', {TODAY_PT}, {units}) "
           f"ON CONFLICT (provider, bucket, usage_date) DO UPDATE SET units_used = EXCLUDED.units_used;")
    try:
        yield
    finally:
        h.exec(f"UPDATE quota_usage SET units_used = {old or 0} WHERE provider = 'youtube' "
               f"AND bucket = '{bucket}' AND usage_date = {TODAY_PT};")


def mismatch(h, youtube_id: str):
    return h.setting("mock_youtube", {"authenticated_channel_ids": {youtube_id: "UCsomeoneelse0000000000"}})


def usage(h, bucket: str | None = None) -> int:
    """Today's YouTube units, in one bucket or all of them."""
    only = f"AND bucket = '{bucket}' " if bucket else ""
    return h.val(f"SELECT coalesce(sum(units_used), 0) FROM quota_usage WHERE provider = 'youtube' "
                 f"{only}AND usage_date = {TODAY_PT}")


# ---- int-youtube ------------------------------------------------------------------------------
def test_channel_check_charges_quota_and_echoes_channel(h):
    ch = h.active_channel()
    before = usage(h)
    out = h.one("youtube", {"channel_id": ch["id"], "operation": "channel_check", "method_name": "channels.list"})
    assert out == {"ok": True, "channel_id": ch["id"], "error": None}
    assert usage(h) == before + 1


def test_wrong_authenticated_channel_is_refused(h):
    ch = h.active_channel()
    with mismatch(h, ch["youtube_channel_id"]):
        out = h.one("youtube", {"channel_id": ch["id"], "operation": "upload_video", "method_name": "videos.insert",
                                "file_path": "/work/x.mp4", "metadata": {"status": {"privacyStatus": "private"}}})
    assert_error(out, "channel_mismatch", retryable=False)
    assert out["channel_id"] == ch["id"]


def test_quota_exhausted_is_retryable_and_not_charged(h):
    ch = h.active_channel()
    full = youtube_limit(h, "youtube_upload")  # no videos.insert calls left today
    with quota_used(h, full, "youtube_upload"):
        out = h.one("youtube", {"channel_id": ch["id"], "operation": "upload_video", "method_name": "videos.insert",
                                "file_path": "/work/x.mp4", "metadata": {}})
        assert_error(out, "quota_exhausted", retryable=True)
        assert out["retry_after"]
        assert usage(h, "youtube_upload") == full
        # calls in the other bucket still fit
        assert h.one("youtube", {"channel_id": ch["id"], "operation": "channel_check",
                                 "method_name": "channels.list"})["ok"] is True


def test_router_refusals(h):
    ch = h.active_channel()
    glob = h.val("SELECT id FROM channels WHERE slug = '_global'")
    assert_error(h.one("youtube", {"channel_id": ch["id"], "operation": "channel_check", "method_name": "nope.list"}),
                 "quota_unknown")
    assert_error(h.one("youtube", {"channel_id": ch["id"], "operation": "delete_everything",
                                   "method_name": "channels.list"}), "invalid_input")
    assert_error(h.one("youtube", {"channel_id": glob, "operation": "channel_check", "method_name": "channels.list"}),
                 "invalid_input")


def test_unknown_adapter_fails_closed(h):
    ch = h.active_channel()
    h.exec(f"UPDATE channels SET adapter_workflow_id = 'NoSuchWorkflow01' WHERE id = {ch['id']};")
    with h.setting("integration_modes", {"drive": "mock", "youtube": "live", "notify": "record_only"}):
        out = h.one("youtube", {"channel_id": ch["id"], "operation": "channel_check", "method_name": "channels.list"})
    assert_error(out, "adapter_failed", retryable=False)


# ---- ops-auth-health ---------------------------------------------------------------------------
def ready_channel(h, *, link: bool = True) -> dict:
    n = h.niche()
    ch = h.channel(niche_id=n)
    root = h.one("drive_folder", {"channel_id": ch["id"], "path": f"Channels/{ch['display_name'].replace(' ', '-')}"})
    h.exec(f"UPDATE channels SET drive_root_folder_id = '{root['folder_id']}' WHERE id = {ch['id']};")
    if link:
        h.approve_link(n, ch["id"])
    ch["niche_id"] = n
    return ch


def status(h, ch) -> dict:
    return h.q(f"SELECT status, last_auth_ok, last_auth_check_at IS NOT NULL AS checked FROM channels WHERE id = {ch['id']}")[0]


def test_auth_health_activates_linked_channel(h):
    ch = ready_channel(h)
    out = h.one("auth_health", {"channel_id": ch["id"]})
    assert out["ok"] is True and out["checked"] == 1, out
    assert status(h, ch) == {"status": "active", "last_auth_ok": True, "checked": True}
    assert h.q(f"SELECT 1 FROM events WHERE type = 'channel_activated' AND channel_id = {ch['id']}")


def test_auth_health_without_link_stays_onboarding(h):
    ch = ready_channel(h, link=False)
    h.one("auth_health", {"channel_id": ch["id"]})
    assert status(h, ch) == {"status": "onboarding", "last_auth_ok": True, "checked": True}


def test_auth_failure_marks_active_channel_and_notifies(h):
    ch = h.active_channel()
    with mismatch(h, ch["youtube_channel_id"]):
        out = h.one("auth_health", {"channel_id": ch["id"]})
    assert out["ok"] is False and out["failed"] == [ch["slug"]], out
    assert status(h, ch) == {"status": "auth_failed", "last_auth_ok": False, "checked": True}
    ev = h.q(f"SELECT id, data FROM events WHERE type = 'auth_failed' AND channel_id = {ch['id']}")
    assert ev and ev[0]["data"]["code"] == "channel_mismatch"
    note = h.q("SELECT message, data FROM events WHERE type = 'notification_sent' "
               "AND data->>'kind' = 'auth_failed' ORDER BY id DESC LIMIT 1")
    assert note and note[0]["message"] == "Authorization check failed"
    # Re-authorized: the next check passes and the channel returns to active.
    h.one("auth_health", {"channel_id": ch["id"]})
    assert status(h, ch)["status"] == "active"


def test_paused_channel_stays_paused(h):
    ch = h.active_channel()
    h.exec(f"UPDATE channels SET status = 'paused' WHERE id = {ch['id']};")
    with mismatch(h, ch["youtube_channel_id"]):
        h.one("auth_health", {"channel_id": ch["id"]})
    assert status(h, ch) == {"status": "paused", "last_auth_ok": False, "checked": True}


def test_drive_failure_blocks_activation(h):
    ch = ready_channel(h)
    with h.drive_mode("mock_unavailable"):
        out = h.one("auth_health", {"channel_id": ch["id"]})
    assert out["drive_ok"] is False and out["ok"] is False
    assert status(h, ch) == {"status": "onboarding", "last_auth_ok": False, "checked": True}


# ---- ui-channel-onboarding (JSON entry point) ------------------------------------------------
def onboard(h, niche_id: int, **extra) -> dict:
    tag = uuid.uuid4().hex[:8]
    req = {"display_name": f"Onboard {tag}", "slug": f"onb-{tag}", "youtube_channel_id": f"UConb{tag}{'0' * 13}",
           "language": "en", "voice": {"voice_id": "v1"}, "made_for_kids": False, "allowed_formats": ["short", "long"],
           "allocation_weight": 1, "adapter_workflow_id": "IntYtAdapterMock", "niche_id": niche_id}
    req.update(extra)
    return {"req": req, "out": h.one("onboarding", req)}


def test_onboard_link_verify_activates_with_folders(h):
    n = h.niche()
    r = onboard(h, n)
    out, req = r["out"], r["req"]
    assert out["ok"] is True and out["status"] == "onboarding", out
    root = "Channels/" + req["display_name"].replace(" ", "-")
    assert out["drive_folders"] == sorted([root, f"{root}/Brand", f"{root}/Content-Calendar", f"{root}/Daily-Production"])
    assert out["drive_root_folder_id"]
    ch = {"id": out["channel_id"]}
    assert h.q(f"SELECT 1 FROM events WHERE type = 'channel_link_requested' AND channel_id = {ch['id']}")
    # Verify before the link is approved: authorization ok, still onboarding.
    h.one("auth_health", {"channel_id": ch["id"]})
    assert status(h, ch)["status"] == "onboarding"
    h.approve_link(n, ch["id"])
    h.one("auth_health", {"channel_id": ch["id"]})
    assert status(h, ch) == {"status": "active", "last_auth_ok": True, "checked": True}
    row = h.q(f"SELECT credential_ref, voice, allowed_formats FROM channels WHERE id = {ch['id']}")[0]
    assert row["credential_ref"] == "youtube-" + req["slug"] and row["voice"] == {"voice_id": "v1"}


def test_onboard_wrong_youtube_id_is_not_activated(h):
    n = h.niche()
    r = onboard(h, n)
    ch = {"id": r["out"]["channel_id"]}
    h.approve_link(n, ch["id"])
    with mismatch(h, r["req"]["youtube_channel_id"]):
        h.one("auth_health", {"channel_id": ch["id"]})
    assert status(h, ch) == {"status": "onboarding", "last_auth_ok": False, "checked": True}


def test_onboard_uses_the_niche_channel_name(h):
    """FR-209: empty display name and slug come from the niche's chosen channel name."""
    n = h.niche()
    tag = uuid.uuid4().hex[:8]
    h.exec(f"UPDATE niches SET channel_name = 'Myth Tellers {tag}' WHERE id = {n};")
    r = onboard(h, n, display_name="", slug="")
    out = r["out"]
    assert out["ok"] is True and out["slug"] == f"myth-tellers-{tag}", out
    row = h.q(f"SELECT display_name, credential_ref FROM channels WHERE id = {out['channel_id']}")[0]
    assert row == {"display_name": f"Myth Tellers {tag}", "credential_ref": f"youtube-myth-tellers-{tag}"}
    assert f"Channels/Myth-Tellers-{tag}" in out["drive_folders"]


def test_onboard_typed_name_overrides_the_niche_channel_name(h):
    n = h.niche()
    tag = uuid.uuid4().hex[:8]
    h.exec(f"UPDATE niches SET channel_name = 'Chosen {tag}' WHERE id = {n};")
    out = onboard(h, n, display_name=f"Typed {tag}", slug="")["out"]
    assert out["ok"] is True and out["slug"] == f"typed-{tag}", out


def test_onboard_without_any_channel_name_is_refused(h):
    n = h.niche()
    r = onboard(h, n, display_name="", slug="")
    assert_error(r["out"], "invalid_input", retryable=False)
    assert h.val(f"SELECT count(*) FROM channels WHERE niche_id = {n}") == 0


def test_onboard_unapproved_niche_is_refused(h):
    n = h.niche(approved=False)
    r = onboard(h, n)
    assert_error(r["out"], "invalid_input", retryable=False)
    assert h.val(f"SELECT count(*) FROM channels WHERE slug = '{r['req']['slug']}'") == 0


def test_onboard_stores_brand_files(h):
    n = h.niche()
    tag = uuid.uuid4().hex[:8]
    logo = f"/work/onb-{tag}/brand/logo-logo.png"
    h.work_file(logo, b"\x89PNG brand")
    r = onboard(h, n, slug=f"onb-{tag}", logo_path=logo)
    assert r["out"]["ok"] is True, r["out"]
    branding = h.val(f"SELECT branding FROM channels WHERE id = {r['out']['channel_id']}")
    assert branding["logo"]["file_name"] == "logo-logo.png" and branding["logo"]["drive_file_id"]


def test_onboarding_forms_require_basic_auth(h):
    env = read_env(ROOT / ".env.test")
    good = "Basic " + base64.b64encode(f"operator:{env['REVIEW_TEST_PASSWORD']}".encode()).decode()
    bad = "Basic " + base64.b64encode(b"operator:wrong").decode()
    for path in ["/form/channel-onboarding", "/form/channel-verify"]:
        assert get(path)[0] == 401
        assert get(path, auth=bad)[0] in (401, 403)
        code, body = get(path, auth=good)
        assert code == 200 and "<form" in body.lower()


# ---- scripts/new-channel-adapter.sh -----------------------------------------------------------
def test_new_channel_adapter_script(h, tmp_path):
    slug = f"adp-{uuid.uuid4().hex[:6]}"
    proc = subprocess.run([str(ROOT / "scripts/new-channel-adapter.sh"), "--test", "--dest", str(tmp_path), slug],
                          capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    wf_id = proc.stdout.strip().splitlines()[-1].split("=", 1)[1]
    wf = json.loads((tmp_path / f"int-youtube-adapter--{slug}.json").read_text())
    assert wf["id"] == wf_id and wf["name"] == f"int-youtube-adapter--{slug}"
    creds = {json.dumps(n["credentials"]) for n in wf["nodes"] if n.get("credentials")}
    assert len(creds) == 1 and f"youtube-{slug}" in creds.pop()
    assert "__CREDENTIAL" not in json.dumps(wf)
    published = h.db.stack.n8n_sql(f"SELECT \"activeVersionId\" IS NOT NULL FROM workflow_entity WHERE id = '{wf_id}'")
    assert published == "t"
    # The placeholder credential asks only for the two YouTube scopes (research R3); its secrets are empty.
    cred = h.db.stack.compose("exec", "-T", "n8n", "sh", "-c",
                              "n8n export:credentials --all --decrypted --output=/tmp/c.json >/dev/null 2>&1; "
                              "cat /tmp/c.json; rm -f /tmp/c.json").stdout
    data = next(c["data"] for c in json.loads(cred) if c["name"] == f"youtube-{slug}")
    assert data["customScopes"] is True
    assert sorted(data["enabledScopes"].split()) == ["https://www.googleapis.com/auth/youtube.force-ssl",
                                                     "https://www.googleapis.com/auth/youtube.upload"]
    # Without the Operator's sign-in the adapter cannot reach YouTube: the router reports a normalized error.
    ch = h.active_channel()
    h.exec(f"UPDATE channels SET adapter_workflow_id = '{wf_id}' WHERE id = {ch['id']};")
    with h.setting("integration_modes", {"drive": "mock", "youtube": "live", "notify": "record_only"}):
        out = h.one("youtube", {"channel_id": ch["id"], "operation": "channel_check", "method_name": "channels.list"})
    assert out["ok"] is False and out["error"]["retryable"] is False, out
