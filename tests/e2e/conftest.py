"""End-to-end helpers: run workflows in the test stack's n8n and check the database.

Workflows run through the test-only `test-harness` workflow (POST /webhook/test-harness
{workflow_id, input | items}), which calls the workflow with Execute Workflow and returns its output
items. The test stack runs in mock mode (db/seeds/test/01-mock-mode.sql): mock Drive, mock YouTube
adapter, notifications recorded but not sent, zero-cost mock AI providers.

Rows created here are committed (n8n must see them) and use unique names; the test stack is
recreated on every scripts/run-tests.sh run.
"""

from __future__ import annotations

import contextlib
import json
import time
import urllib.error
import urllib.request
import uuid

import pytest

from tests.db.conftest import Db

N8N = "http://127.0.0.1:5679"

WF = {
    "event_log": "IntEventLog00001",
    "notify": "IntNotify0000001",
    "prompt": "IntPrompt0000001",
    "drive_folder": "IntDriveFolder01",
    "drive_file": "IntDriveFile0001",
    "youtube": "IntYoutube000001",
    "youtube_mock_adapter": "IntYtAdapterMock",
    "auth_health": "OpsAuthHealth001",
    "onboarding": "UiChannelOnboard",
    "stage_template_copy": "TestStageTplCopy",
}


def post(path: str, body: dict, timeout: int = 120, auth: str | None = None) -> tuple[int, str]:
    req = urllib.request.Request(N8N + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    if auth:
        req.add_header("Authorization", auth)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode()


def get(path: str, auth: str | None = None, timeout: int = 30) -> tuple[int, str]:
    req = urllib.request.Request(N8N + path)
    if auth:
        req.add_header("Authorization", auth)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode()


class Harness:
    def __init__(self, db: Db) -> None:
        self.db = db

    def run(self, workflow: str, payload: dict | None = None, items: list[dict] | None = None) -> list[dict]:
        body = {"workflow_id": WF.get(workflow, workflow)}
        if items is not None:
            body["items"] = items
        else:
            body["input"] = payload or {}
        status, text = post("/webhook/test-harness", body)
        assert status == 200, f"harness HTTP {status}: {text[:500]}"
        return json.loads(text)["items"]

    def one(self, workflow: str, payload: dict | None = None) -> dict:
        out = self.run(workflow, payload)
        assert len(out) == 1, out
        return out[0]

    # ---- database helpers (committed) ------------------------------------------------------
    def q(self, sql: str):
        """Run a query and return its rows as a list of dicts."""
        out = self.db.run(f"WITH q AS ({sql}) SELECT coalesce(json_agg(row_to_json(q)), '[]') FROM q;")
        return json.loads(out.splitlines()[-1])

    def val(self, sql: str):
        rows = self.q(sql)
        return next(iter(rows[0].values())) if rows else None

    def exec(self, sql: str) -> str:
        return self.db.run(sql)

    @contextlib.contextmanager
    def setting(self, key: str, value):
        old = self.val(f"SELECT value FROM settings WHERE key = '{key}'")
        self.exec(f"INSERT INTO settings (key, value) VALUES ('{key}', '{json.dumps(value)}') "
                  f"ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;")
        try:
            yield
        finally:
            if old is None:
                self.exec(f"DELETE FROM settings WHERE key = '{key}';")
            else:
                self.exec(f"UPDATE settings SET value = '{json.dumps(old)}' WHERE key = '{key}';")

    @contextlib.contextmanager
    def stages(self, *, until: str | None = None, without: tuple[str, ...] = ()):
        """Limit settings.stage_workflows: stages after `until` and those in `without` get no workflow, so
        the stage runner stops there (stage_not_available)."""
        order = [r["s"] for r in self.q("SELECT unnest(enum_range(NULL::stage_name))::text AS s")]
        cur = self.val("SELECT value FROM settings WHERE key = 'stage_workflows'")
        keep = {k: v for k, v in cur.items()
                if k not in without and (until is None or order.index(k) <= order.index(until))}
        with self.setting("stage_workflows", keep):
            yield

    def drive_mode(self, mode: str):
        return self.setting("integration_modes", {"drive": mode, "youtube": "mock", "notify": "record_only"})

    # ---- fixture rows ------------------------------------------------------------------------
    def niche(self, approved: bool = True) -> int:
        name = f"Niche {uuid.uuid4().hex[:10]}"
        return int(self.val(f"""
            INSERT INTO niches (name, status, approved_at, scores, overall_score, content_pillars,
                                example_topics, discovery_run_key)
            VALUES ('{name}', '{'approved' if approved else 'recommended'}', {'now()' if approved else 'NULL'},
              '{{"demand":{{"score":7,"rationale":"r"}},"competition":{{"score":5,"rationale":"r"}},
                "opportunity":{{"score":6,"rationale":"r"}},"feasibility":{{"score":8,"rationale":"r"}},
                "monetization":{{"score":6,"rationale":"r"}}}}',
              6.4, '[{{"key":"a","name":"A"}},{{"key":"b","name":"B"}},{{"key":"c","name":"C"}}]',
              '{{one,two,three}}', 'e2e') RETURNING id"""))

    def channel(self, *, niche_id: int | None = None, youtube_id: str | None = None, status: str = "onboarding",
                adapter: str | None = "IntYtAdapterMock") -> dict:
        tag = uuid.uuid4().hex[:8]
        yt = youtube_id or f"UCe2e{tag}{'0' * 13}"
        row = self.q(f"""
            INSERT INTO channels (slug, display_name, niche_id, youtube_channel_id, adapter_workflow_id)
            VALUES ('e2e-{tag}', 'E2E {tag}', {niche_id or 'NULL'}, '{yt}', {f"'{adapter}'" if adapter else 'NULL'})
            RETURNING id, slug, display_name, youtube_channel_id""")[0]
        if status != "onboarding":
            self.exec(f"UPDATE channels SET status = '{status}' WHERE id = {row['id']};")
        return row

    def approve_link(self, niche_id: int, channel_id: int) -> None:
        self.exec(f"""INSERT INTO approvals (subject_type, niche_id, channel_id, decision, reviewer, decided_at)
                      VALUES ('channel_link', {niche_id}, {channel_id}, 'approve', 'Test Operator', now());""")

    def active_channel(self) -> dict:
        n = self.niche()
        ch = self.channel(niche_id=n)
        self.approve_link(n, ch["id"])
        self.exec(f"UPDATE channels SET status = 'active', drive_root_folder_id = 'e2e-root-{ch['slug']}' "
                  f"WHERE id = {ch['id']};")
        ch["niche_id"] = n
        return ch

    def video(self, channel_id: int, title: str = "Why Bread Browns: The Maillard Reaction") -> int:
        day = self.val("SELECT coalesce(max(plan_date), '2099-12-31'::date) FROM daily_plans "
                       "WHERE plan_date >= '2099-01-01'")
        self.exec(f"INSERT INTO daily_plans (plan_date, status, total_slots) VALUES ('{day}', 'planned', 20) "
                  f"ON CONFLICT (plan_date) DO NOTHING;")
        slot = int(self.val(f"SELECT coalesce(max(slot_number), 0) + 1 FROM videos "
                            f"WHERE channel_id = {channel_id} AND production_date = '{day}'"))
        topic = int(self.val(f"""
            INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status)
            VALUES ({channel_id}, 'a', '{title}', 's', lower('{title}'), 'selected') RETURNING id"""))
        return int(self.val(f"""
            INSERT INTO videos (channel_id, production_date, slot_number, sequence_no, format, topic_id)
            VALUES ({channel_id}, '{day}', {slot}, {slot}, 'short', {topic}) RETURNING id"""))

    def work_file(self, path: str, content: bytes) -> None:
        """Write a file into the shared /work volume (as the n8n container user)."""
        import subprocess
        subprocess.run(["docker", "exec", "-i", "ytauto-test-n8n-1", "sh", "-c",
                        f'mkdir -p "$(dirname "{path}")" && cat > "{path}"'],
                       input=content, check=True, timeout=60)

    def read_work_file(self, path: str) -> bytes | None:
        import subprocess
        proc = subprocess.run(["docker", "exec", "ytauto-test-n8n-1", "cat", path], capture_output=True, timeout=60)
        return proc.stdout if proc.returncode == 0 else None

    def remove_work_file(self, path: str) -> None:
        import subprocess
        subprocess.run(["docker", "exec", "ytauto-test-n8n-1", "rm", "-f", path], check=True, timeout=60)

    def wait_for(self, sql: str, timeout: float = 30.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            rows = self.q(sql)
            if rows:
                return rows
            time.sleep(0.5)
        raise AssertionError(f"timed out waiting for: {sql}")


@pytest.fixture(scope="session")
def h(stack) -> Harness:
    from tests.db.conftest import Db as _Db
    d = _Db(stack)
    if d.run("SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tablename = 'videos'") != "1":
        pytest.skip("application schema not migrated")
    # The harness webhook registers a few seconds after the workflow is published.
    deadline = time.monotonic() + 60
    while True:
        status, _ = post("/webhook/test-harness", {"workflow_id": WF["event_log"],
                                                   "input": {"level": "info", "type": "e2e_probe"}})
        if status == 200:
            break
        if time.monotonic() > deadline:
            pytest.skip("test-harness webhook not registered (import workflows with --with-tests)")
        time.sleep(2)
    return Harness(d)


def youtube_limit(h: Harness, bucket: str = "youtube_default") -> int:
    """A YouTube quota bucket's daily limit (the test seed raises it; tests stay relative to it). Buckets:
    youtube_default (most methods), youtube_upload (videos.insert), youtube_search (search.list)."""
    return int(h.val(f"SELECT max(daily_limit) FROM provider_quotas WHERE provider = 'youtube' AND bucket = '{bucket}'"))


def assert_error(out: dict, code: str, retryable: bool | None = None) -> None:
    assert out.get("ok") is False, out
    err = out["error"]
    assert set(err) >= {"retryable", "code", "message", "provider", "http_status"}, err
    assert err["code"] == code, err
    if retryable is not None:
        assert err["retryable"] is retryable, err
