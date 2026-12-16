"""协同研判沿用 /api/ask 和个人历史。只读查询不生成新研判。"""
from pydantic import BaseModel, Field


class WatchIn(BaseModel):
    note: str = Field("", max_length=200)
    revision: str = Field("", max_length=64)


class InvestigationIn(BaseModel):
    revision: int = Field(strict=True, ge=1)
    area: str = Field("", max_length=16)
    outcome: str = Field(max_length=20)
    evidence: str = Field(min_length=4, max_length=180)
    measure: str = Field("", max_length=32)


class PlanIn(BaseModel):
    plan: str = Field(max_length=10)


class OfferIn(BaseModel, extra="forbid"):
    case_id: int | None = Field(None, strict=True, ge=1, le=2**63-1)
    revision: int | None = Field(None, strict=True, ge=1)
    history_id: int = Field(strict=True, ge=1, le=2**63-1)
    ordinal: int = Field(strict=True, ge=1, le=3)
    trade: str = Field(min_length=2, max_length=100)
    machine: str = Field(min_length=2, max_length=100)
    source: str = Field(min_length=2, max_length=100)
    evidence: str = Field(min_length=2, max_length=100)


class TrackIn(BaseModel, extra="forbid"):
    revision: int = Field(strict=True, ge=1)
    action: str = Field(max_length=12)
    item_id: int | None = Field(None, strict=True, ge=1, le=2**63-1)
    people: int | None = Field(None, strict=True, ge=0, le=10000)
    machines: int | None = Field(None, strict=True, ge=0, le=10000)
    incoming: float | None = Field(None, strict=True, ge=0, le=1e10)
    outgoing: float | None = Field(None, strict=True, ge=0, le=1e10)
    amount: float | None = Field(None, strict=True, ge=0, le=1e12)
    day: str = Field("", max_length=10)
    evidence: str = Field(min_length=4, max_length=180)


class ExperienceIn(BaseModel):
    revision: int = Field(ge=1)
    kind: str = Field(max_length=16)
    day: str = Field(max_length=10)
    code: str = Field("", max_length=120)
    reason: str = Field("", max_length=32)
    resource: str = Field("", max_length=24)
    evidence: str = Field(min_length=4, max_length=180)


SCHEMA = """
CREATE TABLE IF NOT EXISTS joint_reviews (
    history_id INTEGER PRIMARY KEY REFERENCES ask_history(id) ON DELETE CASCADE,
    subject_key TEXT NOT NULL,
    snapshot_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS joint_followups (
    history_id INTEGER PRIMARY KEY REFERENCES ask_history(id) ON DELETE CASCADE,
    review_id INTEGER NOT NULL REFERENCES joint_reviews(history_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS joint_watch (
    history_id INTEGER PRIMARY KEY REFERENCES joint_reviews(history_id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    revision TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recovery_cases (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    batch INTEGER NOT NULL,
    source_hid INTEGER NOT NULL,
    plan TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    measures_json TEXT NOT NULL,
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    archived_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_active_recovery_case
    ON recovery_cases(project_id,batch,fingerprint) WHERE archived_at IS NULL;
CREATE TABLE IF NOT EXISTS recovery_trials (
    case_id INTEGER PRIMARY KEY REFERENCES recovery_cases(id) ON DELETE CASCADE,
    basis TEXT NOT NULL, feedback TEXT NOT NULL, summary_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recovery_offer_versions (
    case_id INTEGER NOT NULL REFERENCES recovery_cases(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    reference TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    PRIMARY KEY(case_id,version)
);
CREATE TABLE IF NOT EXISTS recovery_events (
    case_id INTEGER NOT NULL REFERENCES recovery_cases(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    action TEXT NOT NULL,
    actor INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    data_json TEXT NOT NULL,
    PRIMARY KEY(case_id,revision)
);
CREATE TABLE IF NOT EXISTS recovery_links (
    case_id INTEGER PRIMARY KEY REFERENCES recovery_cases(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL UNIQUE REFERENCES meeting_items(id),
    owner_id INTEGER NOT NULL, owner TEXT NOT NULL, due TEXT NOT NULL,
    linked_at TEXT NOT NULL, actor INTEGER NOT NULL, decision TEXT NOT NULL,
    ack_at TEXT, ack TEXT, executed_at TEXT, execution TEXT
);
CREATE TABLE IF NOT EXISTS recovery_experience (
    id INTEGER PRIMARY KEY,
    case_id INTEGER NOT NULL REFERENCES recovery_cases(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    day TEXT NOT NULL,
    code TEXT NOT NULL,
    reason TEXT NOT NULL,
    resource TEXT NOT NULL,
    evidence TEXT NOT NULL,
    actor INTEGER NOT NULL REFERENCES users(id),
    actor_role TEXT NOT NULL,
    created_at TEXT NOT NULL,
    revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_recovery_experience_case ON recovery_experience(case_id,id);
CREATE TABLE IF NOT EXISTS agent_inquiries (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    batch INTEGER NOT NULL,
    started TEXT NOT NULL,
    signature TEXT NOT NULL,
    status TEXT NOT NULL,
    result_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ix_agent_inquiry_project ON agent_inquiries(project_id,id);
CREATE TABLE IF NOT EXISTS inquiry_tasks (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    batch INTEGER NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    inquiry_id INTEGER NOT NULL REFERENCES agent_inquiries(id) ON DELETE CASCADE,
    plan_json TEXT NOT NULL,
    basis TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    closed_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_inquiry_task_open ON inquiry_tasks(project_id,batch,code,name)
    WHERE closed_at IS NULL;
CREATE TABLE IF NOT EXISTS inquiry_evidence (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES inquiry_tasks(id) ON DELETE CASCADE,
    actor INTEGER NOT NULL REFERENCES users(id),
    role TEXT NOT NULL,
    area TEXT NOT NULL,
    outcome TEXT NOT NULL,
    measure TEXT NOT NULL,
    evidence TEXT NOT NULL,
    basis TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_inquiry_evidence ON inquiry_evidence(task_id,id);
CREATE TABLE IF NOT EXISTS inquiry_reassessments (
    task_id INTEGER NOT NULL REFERENCES inquiry_tasks(id) ON DELETE CASCADE,
    signature TEXT NOT NULL,
    status TEXT NOT NULL,
    result_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    PRIMARY KEY(task_id,signature)
);
CREATE TABLE IF NOT EXISTS agent_observations (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    batch INTEGER NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    inquiry_id INTEGER NOT NULL REFERENCES agent_inquiries(id) ON DELETE CASCADE,
    last_checked TEXT NOT NULL,
    history_json TEXT NOT NULL,
    PRIMARY KEY(project_id,batch,code)
);
CREATE TABLE IF NOT EXISTS agent_patrols (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    scanned_at TEXT NOT NULL,
    marks_json TEXT NOT NULL,
    plans_json TEXT NOT NULL,
    PRIMARY KEY (project_id, role)
);
"""


def migrate(conn):
    # 结构 16 最初只在试算表保存原案。只补有原引用且没有分版的首版，
    # 不把后续质疑、补证的复盘版本当作报价版本，也不从现价反推旧价。
    conn.execute("""INSERT INTO recovery_offer_versions(case_id,version,revision,reference,created_at,summary_json)
        SELECT c.id,1,1,json_extract(t.summary_json,'$.transfer.reference'),c.created_at,t.summary_json
        FROM recovery_cases c JOIN recovery_trials t ON t.case_id=c.id
        WHERE c.plan='transfer'
          AND NOT EXISTS (SELECT 1 FROM recovery_offer_versions v WHERE v.case_id=c.id)
          AND COALESCE(json_extract(t.summary_json,'$.transfer.version'),1)=1
          AND json_extract(t.summary_json,'$.transfer.reference') IS NOT NULL
        ON CONFLICT(reference) DO NOTHING""")
    inquiry_cols = {r["name"] for r in conn.execute("PRAGMA table_info(agent_inquiries)")}
    if "facts_hash" not in inquiry_cols:
        conn.execute("ALTER TABLE agent_inquiries ADD COLUMN facts_hash TEXT")
    if "checked_at" not in inquiry_cols:
        conn.execute("ALTER TABLE agent_inquiries ADD COLUMN checked_at TEXT")
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(agent_patrols)")}
    if "auto_at" not in cols:
        conn.execute("ALTER TABLE agent_patrols ADD COLUMN auto_at TEXT")
        conn.execute("UPDATE agent_patrols SET auto_at=scanned_at")
    if "manual" not in cols:
        conn.execute("ALTER TABLE agent_patrols ADD COLUMN manual INTEGER NOT NULL DEFAULT 0")


def register(app):
    from fastapi import Depends
    from .. import main as M
    from ..services import joint_review as service
    from ..services import agent_patrol, review_memory, recovery_memory, inquiry_tasks
    from ..ai import request_budget

    @app.get("/api/agent-patrol/budget")
    def patrol_budget(user=Depends(M.admin), conn=Depends(M.db)):
        return request_budget.status(conn, user["project_id"])

    @app.get("/api/investigation-tasks")
    def investigation_tasks(user=Depends(M.viewer), conn=Depends(M.db)):
        return M._guard(inquiry_tasks.list_tasks, conn, user)

    @app.post("/api/investigation-tasks/{tid}")
    def investigation_feedback(tid: int, body: InvestigationIn, user=Depends(M.viewer), conn=Depends(M.db)):
        return M._guard(inquiry_tasks.feedback, conn, user, tid, body)

    @app.post("/api/agent-reviews/{hid}/share-plan")
    def share_plan(hid: int, body: PlanIn, user=Depends(M.viewer), conn=Depends(M.db)):
        M.trial_source.require_warning(conn, user["project_id"])
        return M._guard(recovery_memory.share, conn, user, hid, body.plan)

    @app.get("/api/recovery-offers/{hid}/{ordinal}")
    def revisions(hid: int, ordinal: int, user=Depends(M.viewer), conn=Depends(M.db)):
        from ..services import recovery_offer
        return M._guard(recovery_offer.revisable, conn, user, hid, ordinal)

    @app.post("/api/recovery-offers")
    def share_offer(body: OfferIn, user=Depends(M.viewer), conn=Depends(M.db)):
        from ..services import recovery_offer
        M.trial_source.require_warning(conn, user["project_id"])
        return M._guard(recovery_offer.submit, conn, user, body)

    @app.get("/api/recovery-experience")
    def list_cases(before: int = 0, user=Depends(M.viewer), conn=Depends(M.db)):
        return M._guard(recovery_memory.list_cases, conn, user, before)

    @app.post("/api/recovery-experience/{cid}/track")
    def track(cid: int, body: TrackIn, user=Depends(M.viewer), conn=Depends(M.db)):
        from ..services import recovery_tracking
        M.trial_source.require_warning(conn, user["project_id"])
        return M._guard(recovery_tracking.track, conn, user, cid, body)

    @app.post("/api/recovery-experience/{cid}")
    def add_experience(cid: int, body: ExperienceIn, user=Depends(M.viewer), conn=Depends(M.db)):
        M.trial_source.require_warning(conn, user["project_id"])
        return M._guard(recovery_memory.record, conn, user, cid, body)

    @app.delete("/api/recovery-experience/{cid}/entries/{eid}")
    def revoke_experience(cid: int, eid: int, revision: int, user=Depends(M.viewer), conn=Depends(M.db)):
        M.trial_source.require_warning(conn, user["project_id"])
        return M._guard(recovery_memory.revoke, conn, user, cid, eid, revision)

    @app.delete("/api/recovery-experience/{cid}")
    def archive_plan(cid: int, revision: int, user=Depends(M.viewer), conn=Depends(M.db)):
        M.trial_source.require_warning(conn, user["project_id"])
        return M._guard(recovery_memory.archive, conn, user, cid, revision)

    @app.post("/api/agent-patrol/run")
    def patrol_now(user=Depends(M.viewer), conn=Depends(M.db)):
        return M._guard(agent_patrol.run_now, conn, user)

    @app.get("/api/agent-patrol/settings")
    def patrol_settings(user=Depends(M.admin), conn=Depends(M.db)):
        settings = agent_patrol.settings(conn, user["project_id"])
        if agent_patrol.patrol_inquiry.enabled(conn, user["project_id"]):
            settings["ai"] = True
        return settings

    @app.get("/api/agent-reviews")
    def radar(user=Depends(M.viewer), conn=Depends(M.db)):
        return M._guard(service.radar, conn, user)

    @app.get("/api/agent-reviews/{hid}")
    def current(hid: int, user=Depends(M.viewer), conn=Depends(M.db)):
        return M._guard(service.current, conn, user, hid)

    @app.put("/api/agent-reviews/{hid}/watch")
    def remember(hid: int, body: WatchIn, user=Depends(M.viewer), conn=Depends(M.db)):
        return M._guard(review_memory.update, conn, user, hid, body.note, body.revision)

    @app.delete("/api/agent-reviews/{hid}/watch")
    def forget(hid: int, revision: str, user=Depends(M.viewer), conn=Depends(M.db)):
        return M._guard(review_memory.update, conn, user, hid, None, revision)
