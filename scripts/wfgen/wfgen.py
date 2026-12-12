"""Small builder for n8n workflow JSON used by the generators in this folder.

Node IDs are uuid5 of the workflow ID and node name, so a rerun produces the same file. Run a generator
from the repository root, then lint: `.venv/bin/python scripts/check_workflows.py workflows`.
The JSON files under workflows/ stay the source of truth that is imported into n8n.
"""
import json
import re
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DB = {"postgres": {"id": "YtautoDbCred0001", "name": "ytauto-db"}}

# Postgres error text -> normalized error (constitution II). Codes raised by the database functions.
ERR_TEXT_JS = r"""const errText = (j) => {
  const e = j.error;
  if (typeof e === 'string') return e;
  if (e && typeof e === 'object') return e.message || (typeof j.message === 'string' ? j.message : '') || e.description || JSON.stringify(e);
  return String(j.message || 'error');
};"""

DB_ERROR_JS = ERR_TEXT_JS + r"""
const KNOWN = ['budget_exceeded_video', 'budget_exceeded_day', 'budget_exceeded_channel', 'budget_exceeded_run',
  'pricing_missing', 'invalid_input', 'settings_missing', 'timezone_missing', 'cost_entry_not_open',
  'invalid_video_transition', 'channel_mismatch', 'system_channel_cannot_produce'];
return $input.all().map(i => {
  const text = String(errText(i.json));
  const code = KNOWN.find(k => text === k || text.startsWith(k + ' ') || text.startsWith(k + ':')) || 'db_error';
  return { json: { ok: false, error: { retryable: code === 'db_error', code, message: text.slice(0, 500), provider: null, http_status: null } } };
});"""

# Who did it (FR-1720): the web application sends the signed-in account in this header (base64 of JSON, taken
# from its server-side session). A ui- workflow's database statement starts with web_actor_set(<header>), which
# keeps the account for that transaction: the database then stamps it on new events and approvals.
ACTOR_HEADER = "x-ytauto-actor"
ACTOR_SQL = "SELECT * FROM web_actor_set(${n});"


def actor_from(webhook_node):
    """n8n expression: the actor header of the request received by `webhook_node` ('' when absent)."""
    return f"($('{webhook_node}').first().json.headers['{ACTOR_HEADER}'] ?? '')"


def with_actor(query, replacement, actor_expr):
    """Prefix `query` with web_actor_set($n) and append `actor_expr` to the queryReplacement array expression.
    Both statements run in one transaction (n8n's Postgres node sends them as one multi-statement query); the
    first returns no rows, so the node's output is unchanged. Applying it twice changes nothing."""
    if "web_actor_set(" in query:
        return query, replacement
    n = max([int(m) for m in re.findall(r"\$(\d+)", query)] or [0]) + 1
    rep = replacement.rstrip()
    assert rep.startswith("={{ [") and rep.endswith("] }}"), replacement
    rep = rep[:-len("] }}")].rstrip() + f", {actor_expr} ] }}}}"
    head = "-- The signed-in web account, for this transaction's events and approvals (web_actor_set, FR-1720).\n"
    return head + ACTOR_SQL.format(n=n) + "\n" + query.strip("\n"), rep


class Wf:
    def __init__(self, wf_id, name, description, error_workflow=True, settings=None):
        self.id, self.name, self.description = wf_id, name, description
        self.ns = uuid.uuid5(uuid.NAMESPACE_URL, "ytauto/workflows/" + wf_id)
        self.nodes, self.conns = [], {}
        self.settings = {"callerPolicy": "workflowsFromSameOwner", "executionOrder": "v1"}
        if error_workflow:
            self.settings["errorWorkflow"] = "OpsErrorHandler1"
        if settings:
            self.settings.update(settings)

    def nid(self, s):
        return str(uuid.uuid5(self.ns, s))

    def add(self, name, type_, version, params, **extra):
        i = len(self.nodes)
        n = {"id": self.nid(name), "name": name, "parameters": params,
             "position": [240 * (i % 12), 200 * (i // 12)], "type": type_, "typeVersion": version}
        n.update(extra)
        self.nodes.append(n)
        return name

    # ---- node kinds -------------------------------------------------------------------------
    def start(self, name="Start"):
        return self.add(name, "n8n-nodes-base.executeWorkflowTrigger", 1.1, {"inputSource": "passthrough"})

    def code(self, name, js, mode=None, **extra):
        p = {"jsCode": js.strip("\n")}
        if mode:
            p["mode"] = mode
        lines = p["jsCode"].count("\n") + 1
        assert lines <= 100, (name, lines)
        return self.add(name, "n8n-nodes-base.code", 2, p, **extra)

    def if_(self, name, expr):
        return self.add(name, "n8n-nodes-base.if", 2.2, {
            "conditions": {"combinator": "and", "conditions": [{
                "id": self.nid(name + "/c"), "leftValue": expr,
                "operator": {"operation": "true", "singleValue": True, "type": "boolean"}, "rightValue": ""}],
                "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2}},
            "looseTypeValidation": True, "options": {}})

    def pg(self, name, query, replacement="={{ [ JSON.stringify($json) ] }}", errors=True, actor=None, **extra):
        """actor: an n8n expression giving the X-Ytauto-Actor header (see with_actor)."""
        if actor:
            query, replacement = with_actor(query, replacement, actor)
        if errors:
            extra.setdefault("onError", "continueErrorOutput")
        return self.add(name, "n8n-nodes-base.postgres", 2.6,
                        {"operation": "executeQuery", "options": {"queryReplacement": replacement},
                         "query": query.strip("\n")}, credentials=DB, **extra)

    def call(self, name, workflow_id, mode="once", wait=True, **extra):
        return self.add(name, "n8n-nodes-base.executeWorkflow", 1.2, {
            "mode": mode, "options": {"waitForSubWorkflow": wait}, "source": "database",
            "workflowId": {"__rl": True, "mode": "id", "value": workflow_id}}, **extra)

    def read_file(self, name, expr, **extra):
        return self.add(name, "n8n-nodes-base.readWriteFile", 1.1,
                        {"fileSelector": expr, "operation": "read", "options": {}}, **extra)

    def write_file(self, name, expr, **extra):
        return self.add(name, "n8n-nodes-base.readWriteFile", 1.1,
                        {"dataPropertyName": "data", "fileName": expr, "operation": "write", "options": {}}, **extra)

    def from_json(self, name, **extra):
        return self.add(name, "n8n-nodes-base.extractFromFile", 1.1,
                        {"operation": "fromJson", "options": {}}, **extra)

    def from_text(self, name, key="text", **extra):
        return self.add(name, "n8n-nodes-base.extractFromFile", 1.1,
                        {"operation": "text", "destinationKey": key, "options": {}}, **extra)

    def http(self, name, method, url, cred, body=None, **extra):
        """HTTP Request with a header-auth credential; body: an expression giving the JSON text."""
        p = {"authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
             "method": method, "options": {"timeout": 30000}, "url": url}
        if body is not None:
            p.update({"contentType": "json", "sendBody": True, "specifyBody": "json", "jsonBody": body})
        return self.add(name, "n8n-nodes-base.httpRequest", 4.2, p, credentials={"httpHeaderAuth": cred}, **extra)

    def switch(self, name, n, expr):
        return self.add(name, "n8n-nodes-base.switch", 3.2,
                        {"mode": "expression", "numberOutputs": n, "output": expr})

    def db_error(self, name="Normalize db error"):
        return self.code(name, DB_ERROR_JS)

    # ---- wiring -----------------------------------------------------------------------------
    def link(self, src, *outputs):
        """link("A", "B") or link("A", ["B", "C"], ["D"]): one list per output index."""
        main = []
        for out in outputs:
            targets = [out] if isinstance(out, str) else (out or [])
            main.append([{"index": 0, "node": t, "type": "main"} for t in targets])
        self.conns[src] = {"main": main}

    def write(self, rel_path):
        names = {n["name"] for n in self.nodes}
        for src, c in self.conns.items():
            assert src in names, src
            for out in c["main"]:
                for t in out:
                    assert t["node"] in names, (src, t["node"])
        assert len(self.nodes) <= 40, (self.name, len(self.nodes))
        wf = {"connections": self.conns, "description": self.description, "id": self.id, "name": self.name,
              "nodeGroups": [], "nodes": self.nodes, "settings": self.settings, "sourceWorkflowId": None}
        p = REPO / rel_path
        text = json.dumps(wf, indent=2, sort_keys=True) + "\n"
        if "--check" in sys.argv:  # compare only: exit 1 when the file is not what the generator writes
            if not p.exists() or p.read_text() != text:
                print("out of date:", rel_path)
                sys.exit(1)
            print("up to date:", rel_path)
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        print("wrote", rel_path, len(self.nodes), "nodes")
