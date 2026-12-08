"""Who did it (FR-1720) and profiles (FR-1721): migration 20261207000029_web_actor_profiles.

web_actor_set(<base64 JSON>) keeps the signed-in web account for one transaction; events and approvals inserted
in it carry the account. web_profile_update() changes one account's own profile and logs only field names.
"""

from __future__ import annotations

import base64
import json

from tests.db.conftest import DbError

HASH = "scrypt:17:8:1:AAAAAAAAAAAAAAAAAAAAAA:" + "A" * 43


def b64(obj) -> str:
    return base64.b64encode(json.dumps(obj).encode()).decode()


ANA = {"kind": "user", "username": "ana", "display_name": "Ana Núñez", "user_id": 5}


def test_actor_is_stamped_on_events_and_approvals_of_its_transaction_only(db):
    rows = db.tx_json(f"""
SELECT * FROM web_actor_set('{b64(ANA)}');
SELECT log_event('info', 'settings_changed', NULL, NULL, NULL, 'x', '{{"k": 1}}') AS e1 \\gset
INSERT INTO events (level, type, channel_id, message, data) VALUES ('info', 'operator_action', :glob, 'direct', '{{"source": "form"}}')
RETURNING id AS e2 \\gset
INSERT INTO approvals (subject_type, niche_id, channel_id, decision, reviewer, decided_at)
VALUES ('niche', :niche, :glob, 'approve', 'Settings Name', now()) RETURNING id AS a1 \\gset
""", "SELECT (SELECT data FROM events WHERE id = :e1) AS e1, (SELECT data FROM events WHERE id = :e2) AS e2, "
         "(SELECT to_jsonb(a) FROM (SELECT reviewer, decided_by, decided_by_name FROM approvals WHERE id = :a1) a) AS a1")
    r = rows[0]
    actor = {"kind": "user", "username": "ana", "display_name": "Ana Núñez", "user_id": 5}
    assert r["e1"] == {"k": 1, "actor": actor}
    assert r["e2"] == {"source": "form", "actor": actor}
    assert r["a1"] == {"reviewer": "Settings Name", "decided_by": "ana", "decided_by_name": "Ana Núñez"}

    # A later transaction (n8n's own work) has no actor.
    out = db.run(f"""
BEGIN; SELECT * FROM web_actor_set('{b64(ANA)}'); COMMIT;
BEGIN;
SELECT log_event('info', 'test_no_actor', NULL, NULL, NULL, 'x', '{{}}') AS e \\gset
SELECT data::text FROM events WHERE id = :e;
ROLLBACK;""")
    assert out.splitlines()[-1] == "{}"


def test_operator_actor_and_empty_header(db):
    op = {"kind": "operator", "username": "admin", "display_name": "  ", "user_id": 99}
    rows = db.tx_json(f"""
SELECT * FROM web_actor_set('');
SELECT log_event('info', 't_none', NULL, NULL, NULL, 'x', NULL) AS e0 \\gset
SELECT * FROM web_actor_set('{b64(op)}');
SELECT log_event('info', 't_op', NULL, NULL, NULL, 'x', NULL) AS e1 \\gset
""", "SELECT (SELECT data FROM events WHERE id = :e0) AS e0, (SELECT data -> 'actor' FROM events WHERE id = :e1) AS e1")
    assert rows[0]["e0"] == {}
    # The display name falls back to the username; an Operator has no user_id.
    assert rows[0]["e1"] == {"kind": "operator", "username": "admin", "display_name": "admin", "user_id": None}


def test_invalid_actor_refuses_the_change(db):
    for bad in ["not base64!", b64([1]), b64({"kind": "root", "username": "x"}), b64({"kind": "user", "username": "x"}),
                b64({"kind": "operator", "username": ""}), b64({"kind": "operator", "username": "a\u0007b"})]:
        db.expect_error(f"SELECT * FROM web_actor_set('{bad}');", "invalid_actor")


def test_sign_up_names_the_new_account(db):
    payload = json.dumps({"username": "newbie", "display_name": "New Person", "password_hash": HASH})
    rows = db.tx_json(f"SELECT web_user_sign_up('{payload}'::jsonb) AS r \\gset\n",
                      "SELECT data -> 'actor' AS actor, data ->> 'user_id' AS uid FROM events "
                      "WHERE type = 'web_user_signed_up' ORDER BY id DESC LIMIT 1")
    assert rows[0]["actor"] == {"kind": "user", "username": "newbie", "display_name": "New Person",
                                "user_id": int(rows[0]["uid"])}


def _user(name: str = "pat", status: str = "active") -> str:
    return (f"INSERT INTO web_users (username, display_name, password_hash, status) VALUES ('{name}', 'Pat', '{HASH}', '{status}') "
            f"RETURNING id AS uid \\gset\n")


def _profile(account_sql: str, fields: dict) -> str:
    payload = json.dumps(fields).replace("'", "''")
    return f"SELECT web_profile_update(jsonb_build_object('account', {account_sql}) || '{payload}'::jsonb) AS r \\gset\n"


def test_profile_update_for_an_account(db):
    fields = {"display_name": " Pat Smith ", "first_name": "Pat", "last_name": "O'Smith", "date_of_birth": "1985-06-01",
              "phone": "+1 555-0100", "address_line1": "1 Main St", "city": "Springfield", "region": "IL",
              "postal_code": "62701", "country": "us"}
    rows = db.tx_json(_user() + f"SELECT * FROM web_actor_set('{b64({'kind': 'user', 'username': 'pat', 'display_name': 'Pat', 'user_id': 1})}');\n"
                      + _profile("'user:' || :uid", fields)
                      + _profile("'user:' || :uid", {**fields, "phone": "", "city": "Chicago"}),
                      "SELECT :'r'::jsonb AS last, (SELECT display_name FROM web_users WHERE id = :uid) AS shown, "
                      "(SELECT to_jsonb(p) - 'created_at' - 'updated_at' FROM web_profiles p WHERE user_id = :uid) AS row, "
                      "(SELECT jsonb_agg(data ORDER BY id) FROM events WHERE type = 'web_profile_changed' AND data ->> 'user_id' = :uid::text) AS ev")
    r = rows[0]
    assert r["last"]["http_status"] == 200 and r["last"]["body"]["changed"] == ["city", "phone"]
    assert r["shown"] == "Pat Smith"
    assert r["row"]["country"] == "US" and r["row"]["phone"] is None and r["row"]["city"] == "Chicago"
    assert r["row"]["date_of_birth"] == "1985-06-01" and r["row"]["display_name"] is None
    first, second = r["ev"]
    assert "display_name" in first["fields"] and "date_of_birth" in first["fields"]
    assert second["fields"] == ["city", "phone"] and second["actor"]["username"] == "pat"
    # Personal data stays out of the log: only field names.
    assert "Springfield" not in json.dumps(r["ev"]) and "1985" not in json.dumps(r["ev"])


def test_profile_refusals(db):
    cases = [
        ({"display_name": "Pat", "date_of_birth": "2999-01-01"}, 400),
        ({"display_name": "Pat", "date_of_birth": "1990-02-30"}, 400),
        ({"display_name": "Pat", "postal_code": "!!"}, 400),
        ({"display_name": "Pat", "country": "USA"}, 400),
        ({"display_name": "Pat", "first_name": "x" * 65}, 400),
        ({"display_name": ""}, 400),
        ({"display_name": "Pat", "city": 5}, 400),
    ]
    for fields, status in cases:
        out = db.tx(_user() + _profile("'user:' || :uid", fields) + "SELECT :'r';")
        assert json.loads(out.splitlines()[-1])["http_status"] == status, fields
    out = db.tx(_user(status="disabled") + _profile("'user:' || :uid", {"display_name": "Pat"}) + "SELECT :'r';")
    assert json.loads(out.splitlines()[-1])["http_status"] == 404
    out = db.tx(_profile("'admin'", {}) + "SELECT :'r';")
    assert json.loads(out.splitlines()[-1])["http_status"] == 400
    try:
        db.tx("INSERT INTO web_profiles (account, user_id) VALUES ('operator', NULL), ('user:1', 2);")
    except DbError as err:
        assert "web_profiles_account_user" in str(err) or "foreign key" in str(err)
    else:
        raise AssertionError("a mismatched account and user_id must be refused")


def test_operator_profile_keeps_its_display_name(db):
    rows = db.tx_json(_profile("'operator'", {"display_name": "Sam Ops", "first_name": "Sam"})
                      + _profile("'operator'", {"display_name": "", "first_name": "Sam"}),
                      "SELECT (SELECT to_jsonb(p) FROM web_profiles p WHERE account = 'operator') AS row, :'r'::jsonb AS r")
    assert rows[0]["row"]["display_name"] is None and rows[0]["row"]["user_id"] is None
    assert rows[0]["r"]["body"]["changed"] == ["display_name"]
