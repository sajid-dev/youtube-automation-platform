"""Web application tests against the test stack (web on http://127.0.0.1:3001, contracts/web-app.md).

The client below speaks plain HTTP with urllib: it never follows redirects, keeps the session cookie
itself, and sends the app's own Origin on state-changing requests unless a test overrides it.
Fixture rows are committed with unique names (the test stack is recreated by scripts/run-tests.sh).
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field

import pytest

from tests.db.conftest import Db

BASE = "http://127.0.0.1:3001"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: D401 - urllib hook
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


@dataclass
class Resp:
    status: int
    headers: dict
    body: bytes

    def json(self):
        return json.loads(self.body.decode())

    @property
    def text(self) -> str:
        return self.body.decode(errors="replace")


@dataclass
class WebClient:
    cookie: str | None = None
    set_cookies: list[str] = field(default_factory=list)

    def request(self, method: str, path: str, body=None, *, headers: dict | None = None,
                origin: str | None = BASE, raw: bytes | None = None, timeout: int = 30) -> Resp:
        hdrs = dict(headers or {})
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
            hdrs.setdefault("Content-Type", "application/json")
        if method not in ("GET", "HEAD") and origin is not None:
            hdrs.setdefault("Origin", origin)
        if self.cookie:
            hdrs.setdefault("Cookie", self.cookie)
        req = urllib.request.Request(BASE + path, data=data, method=method, headers=hdrs)
        try:
            with _OPENER.open(req, timeout=timeout) as r:
                resp = Resp(r.status, {k.lower(): v for k, v in r.headers.items()}, r.read())
                cookies = r.headers.get_all("Set-Cookie") or []
        except urllib.error.HTTPError as err:
            resp = Resp(err.code, {k.lower(): v for k, v in err.headers.items()}, err.read())
            cookies = err.headers.get_all("Set-Cookie") or []
        self.set_cookies = cookies
        for c in cookies:
            pair = c.split(";", 1)[0]
            if pair.startswith("ytauto_session="):
                self.cookie = None if pair == "ytauto_session=" else pair
        return resp

    def get(self, path: str, **kw) -> Resp:
        return self.request("GET", path, **kw)

    def post(self, path: str, body=None, **kw) -> Resp:
        return self.request("POST", path, body, **kw)

    def login(self, password: str, username: str = "operator") -> Resp:
        return self.post("/api/login", {"username": username, "password": password})


def wait_web_healthy(timeout: int = 120) -> None:
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        try:
            with urllib.request.urlopen(BASE + "/api/health", timeout=3) as r:
                if r.status == 200:
                    return
        except Exception:  # noqa: BLE001 - still starting
            pass
        time.sleep(2)
    raise AssertionError("web did not become healthy")


@pytest.fixture(scope="session")
def web_password(stack) -> str:
    pw = stack.env.get("WEB_TEST_PASSWORD")
    if not pw:
        pytest.fail("WEB_TEST_PASSWORD missing from .env.test; run scripts/set-web-password.sh --test")
    wait_web_healthy()
    return pw


@pytest.fixture
def anon(web_password) -> WebClient:
    return WebClient()


@pytest.fixture
def client(web_password) -> WebClient:
    c = WebClient()
    r = c.login(web_password)
    assert r.status == 204, r.text
    return c


@pytest.fixture(scope="session")
def db(stack) -> Db:
    return Db(stack)


def sql_json(db: Db, sql: str):
    out = db.run(f"WITH q AS ({sql}) SELECT coalesce(json_agg(row_to_json(q)), '[]') FROM q;")
    return json.loads(out.splitlines()[-1])


FIXTURE_SQL = r"""
INSERT INTO budget_days (budget_date, daily_cap_usd) VALUES (budget_today(), 30) ON CONFLICT DO NOTHING;
INSERT INTO daily_plans (plan_date, status, total_slots) VALUES (budget_today(), 'planned', 3) ON CONFLICT DO NOTHING;
INSERT INTO niches (name, status, approved_at, scores, overall_score, content_pillars, example_topics, discovery_run_key)
VALUES ('Web niche {tag}', 'approved', now(),
  '{{"demand":{{"score":7,"rationale":"r"}},"competition":{{"score":5,"rationale":"r"}},"opportunity":{{"score":6,"rationale":"r"}},"feasibility":{{"score":8,"rationale":"r"}},"monetization":{{"score":6,"rationale":"r"}}}}',
  6.4, '[{{"key":"a","name":"A"}},{{"key":"b","name":"B"}},{{"key":"c","name":"C"}}]', '{{one,two,three}}', 'web')
RETURNING id AS n \gset
INSERT INTO channels (slug, display_name, niche_id, youtube_channel_id, adapter_workflow_id)
VALUES ('web-{tag}', 'Web {tag}', :n, 'UCweb{tag}0000000000000', 'IntYtAdapterMock') RETURNING id AS ch \gset
INSERT INTO approvals (subject_type, niche_id, channel_id, decision, reviewer, decided_at)
VALUES ('channel_link', :n, :ch, 'approve', 'Test Operator', now());
UPDATE channels SET status = 'active', drive_root_folder_id = 'root-web-{tag}' WHERE id = :ch;
INSERT INTO channels (slug, display_name) VALUES ('other-{tag}', 'Other {tag}') RETURNING id AS other \gset
SELECT coalesce(max(slot_number), 0) AS s FROM videos WHERE production_date = budget_today() \gset
INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status)
VALUES (:ch, 'a', 'Why <b>Bread</b> {tag} Browns', 'Maillard <script>alert(1)</script>', 'why bread {tag} browns', 'selected')
RETURNING id AS topic \gset
INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status, rejection_reason)
VALUES (:ch, 'b', 'Rejected {tag}', 's', 'rejected {tag}', 'rejected', 'Too similar to an earlier video') RETURNING id AS topic2 \gset
INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status)
VALUES (:other, 'a', 'Other channel topic {tag}', 's', 'other channel topic {tag}', 'candidate') RETURNING id AS topic3 \gset
-- videos.topic_id is unique: each fixture video has its own topic.
INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status)
VALUES (:ch, 'c', 'Second video {tag}', 's', 'second video {tag}', 'selected') RETURNING id AS topic4 \gset
INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status)
VALUES (:ch, 'a', 'Third video {tag}', 's', 'third video {tag}', 'selected') RETURNING id AS topic5 \gset
INSERT INTO videos (channel_id, production_date, slot_number, sequence_no, format, topic_id)
VALUES (:ch, budget_today(), :s + 1, :s + 1, 'short', :topic) RETURNING id AS vid \gset
UPDATE videos SET status = 'producing', current_stage = 'script_write' WHERE id = :vid;
INSERT INTO stage_runs (video_id, stage, attempt, status, n8n_execution_id, started_at, finished_at)
VALUES (:vid, 'research', 1, 'succeeded', '9101', now() - interval '10 min', now() - interval '9 min') RETURNING id AS r1 \gset
INSERT INTO stage_runs (video_id, stage, attempt, status, n8n_execution_id, started_at, finished_at, error_code, error_message, retryable)
VALUES (:vid, 'script_write', 1, 'failed', '9102', now() - interval '8 min', now() - interval '7 min', 'llm_timeout', 'Provider timed out', true)
RETURNING id AS r2 \gset
INSERT INTO stage_runs (video_id, stage, attempt, status, n8n_execution_id, started_at)
VALUES (:vid, 'script_write', 2, 'running', '9103', now()) RETURNING id AS r3 \gset
INSERT INTO cost_entries (budget_date, channel_id, video_id, stage_run_id, capability, provider, model, attempt, estimated_usd, actual_usd, status, settled_at)
VALUES (budget_today(), :ch, :vid, :r1, 'llm', 'mock', 'mock-1', 1, 0.10, 0.08, 'settled', now()) RETURNING id AS c1 \gset
INSERT INTO events (level, type, channel_id, video_id, stage, n8n_execution_id, message)
VALUES ('warning', 'stage_failed', :ch, :vid, 'script_write', '9102', 'Provider timed out {tag}') RETURNING id AS e1 \gset
INSERT INTO publications (video_id, channel_id) VALUES (:vid, :ch);
UPDATE videos SET lease_owner = 'exec-{tag}', lease_expires_at = now() + interval '10 min' WHERE id = :vid;
INSERT INTO videos (channel_id, production_date, slot_number, sequence_no, format, topic_id)
VALUES (:ch, budget_today(), :s + 2, :s + 2, 'long', :topic4) RETURNING id AS v2 \gset
UPDATE videos SET status = 'producing' WHERE id = :v2;
UPDATE videos SET status = 'ready_for_review' WHERE id = :v2;
INSERT INTO approvals (subject_type, video_id, channel_id, decision, contains_synthetic_media, video_sha256, metadata_sha256, reviewer, decided_at)
VALUES ('video', :v2, :ch, 'approve_publish_now', true, repeat('a', 64), repeat('b', 64), 'Test Operator', now() - interval '1 hour');
UPDATE approvals SET is_void = true WHERE video_id = :v2;
INSERT INTO approvals (subject_type, video_id, channel_id, decision, contains_synthetic_media, video_sha256, metadata_sha256, reviewer, decided_at)
VALUES ('video', :v2, :ch, 'approve_keep_private', true, repeat('a', 64), repeat('b', 64), 'Test Operator', now());
INSERT INTO videos (channel_id, production_date, slot_number, sequence_no, format, topic_id)
VALUES (:ch, budget_today(), :s + 3, :s + 3, 'short', :topic5) RETURNING id AS v3 \gset
UPDATE videos SET status = 'producing' WHERE id = :v3;
UPDATE videos SET status = 'failed', failure_reason = 'render failed {tag}' WHERE id = :v3;
SELECT json_build_object('tag', '{tag}', 'niche', :n, 'channel', :ch, 'other', :other, 'video', :vid, 'video2', :v2,
  'video3', :v3, 'topic', :topic, 'topic2', :topic2, 'topic3', :topic3, 'runs', json_build_array(:r1, :r2, :r3),
  'cost', :c1, 'event', :e1, 'work_dir', video_work_dir(:vid));
"""


@pytest.fixture(scope="session")
def fixture(db) -> dict:
    """One active channel with three videos today: one producing (history, lease, costs, events,
    publication), one ready for review (void and valid approvals), one failed; plus topics and a
    second channel used to check isolation."""
    tag = uuid.uuid4().hex[:8]
    out = db.run(FIXTURE_SQL.replace("{{", "\x00").replace("}}", "\x01").replace("{tag}", tag)
                 .replace("\x00", "{").replace("\x01", "}"))
    return json.loads(out.splitlines()[-1])


def write_work_file(path: str, content: bytes) -> None:
    """Write a file into the test stack's /work volume (through n8n, which mounts it read-write)."""
    import subprocess

    from tests.conftest import TEST_COMPOSE
    subprocess.run([*TEST_COMPOSE, "exec", "-T", "n8n", "sh", "-c", 'mkdir -p "$(dirname "$1")" && cat > "$1"', "sh", path],
                   input=content, check=True, capture_output=True, timeout=60)


def work_exec(*args: str) -> None:
    import subprocess

    from tests.conftest import TEST_COMPOSE
    subprocess.run([*TEST_COMPOSE, "exec", "-T", "n8n", *args], check=True, capture_output=True, timeout=60)


VIDEO_BYTES = bytes(range(100))
SCRIPT_TEXT = "# Why bread browns\n\n<script>alert('x')</script> <img src=x onerror=alert(1)> **bold**\n"


def drive_file_id(fixture: dict) -> str:
    """Unique per run: assets.drive_file_id is UNIQUE and a kept test stack keeps old rows."""
    return f"1DriveFileIdForTests_{fixture['tag']}"


@pytest.fixture(scope="session")
def assets(db, fixture) -> dict:
    """Local files and asset rows for the producing fixture video."""
    d = fixture["work_dir"]
    write_work_file(f"{d}/final_video.mp4", VIDEO_BYTES)
    write_work_file(f"{d}/script.md", SCRIPT_TEXT.encode())
    write_work_file(f"{d}/research_sources.json",
                    json.dumps([{"title": "Maillard reaction <i>review</i>", "url": "https://example.org/maillard"},
                                {"title": "Bad link", "url": "javascript:alert(1)"}]).encode())
    write_work_file(f"{d}/page.html", b"<h1>not allowed</h1>")
    work_exec("sh", "-c", f'ln -sf /etc/passwd "{d}/escape.json"')
    rows = [("final_video", "final_video.mp4", "video/mp4", None), ("script", "script.md", "text/markdown", None),
            ("research_sources", "research_sources.json", "application/json", None),
            ("intermediate", "page.html", "text/html", None), ("intermediate", "escape.json", "application/json", None),
            ("thumbnail", "thumbnail.png", "image/png", drive_file_id(fixture))]
    ids = {}
    for asset_type, rel, mime, drive in rows:
        drive_sql = f"'{drive}'" if drive else "NULL"
        ids[rel] = int(db.run(
            "INSERT INTO assets (video_id, channel_id, asset_type, relative_path, mime_type, drive_file_id) "
            f"VALUES ({fixture['video']}, {fixture['channel']}, '{asset_type}', '{rel}', '{mime}', {drive_sql}) RETURNING id"
        ).splitlines()[-1])
    return ids
