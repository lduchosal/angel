"""Schema of the database, version 1 (R-DB-2).

The rules of §5.3 and §9 are also constraints of the database, so that a
forgotten check in the code cannot break them:

- only the transitions of §5.3 (R-STA-1);
- the payload never changes once set (R-REQ-2), nor the diffs of a merge,
  shown with it (P3);
- ``approved`` only with a recorded approval, one approval at most per
  request, given while the request is pending with the same payload (P1, P2);
- requests, approvals and events are never deleted (R-DB-3).
"""

SCHEMA_VERSION = 1

# Literal SQL: tests check that it matches the table of §5.3 exactly.
SCHEMA = """
CREATE TABLE requests (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('run', 'merge')),
    agent TEXT NOT NULL,
    task TEXT NOT NULL,
    reason TEXT NOT NULL,
    submission BLOB NOT NULL,
    submission_sha256 BLOB NOT NULL,
    payload BLOB,
    payload_sha256 BLOB,
    diffs BLOB,
    status TEXT NOT NULL CHECK (status IN (
        'preparing', 'pending', 'approved', 'running', 'done', 'failed',
        'unknown', 'refused', 'rejected', 'cancelled', 'expired', 'stale'
    )),
    error_code TEXT,
    error_details BLOB,
    result BLOB,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    pending_at TEXT,
    expires_at TEXT,
    decided_by TEXT,
    decision_comment TEXT CHECK (length(decision_comment) BETWEEN 1 AND 500),
    error_message TEXT CHECK (length(error_message) BETWEEN 1 AND 500),
    dispatched_at TEXT,
    task_id INTEGER CHECK (task_id > 0),
    CHECK (error_message IS NULL OR error_code IS NOT NULL),
    CHECK (dispatched_at IS NULL OR status IN ('running', 'done', 'failed', 'unknown')),
    CHECK (task_id IS NULL OR dispatched_at IS NOT NULL),
    CHECK (result IS NULL OR dispatched_at IS NOT NULL),
    CHECK (decided_by IS NULL OR status IN (
        'approved', 'running', 'done', 'failed', 'unknown', 'rejected', 'stale'
    )),
    CHECK (decision_comment IS NULL OR (decided_by IS NOT NULL AND status = 'rejected')),
    CHECK ((payload IS NULL) = (payload_sha256 IS NULL)),
    CHECK ((payload IS NULL) = (pending_at IS NULL)),
    CHECK ((payload IS NULL) = (expires_at IS NULL)),
    CHECK ((diffs IS NOT NULL) = (payload IS NOT NULL AND kind = 'merge')),
    CHECK (payload IS NOT NULL OR status IN ('preparing', 'refused', 'cancelled'))
) STRICT;

CREATE INDEX requests_agent ON requests (agent, status);
CREATE UNIQUE INDEX requests_preparing_once
    ON requests (agent, submission_sha256) WHERE status = 'preparing';
CREATE UNIQUE INDEX requests_pending_once
    ON requests (agent, payload_sha256) WHERE status = 'pending';

CREATE TRIGGER requests_transition BEFORE UPDATE OF status ON requests
WHEN (OLD.status, NEW.status) NOT IN (VALUES
    ('approved', 'failed'),
    ('approved', 'running'),
    ('approved', 'stale'),
    ('pending', 'approved'),
    ('pending', 'cancelled'),
    ('pending', 'expired'),
    ('pending', 'rejected'),
    ('pending', 'stale'),
    ('preparing', 'cancelled'),
    ('preparing', 'pending'),
    ('preparing', 'refused'),
    ('running', 'done'),
    ('running', 'failed'),
    ('running', 'unknown')
)
BEGIN SELECT RAISE(ABORT, 'transition interdite'); END;

CREATE TRIGGER requests_approved_needs_approval BEFORE UPDATE OF status ON requests
WHEN NEW.status = 'approved'
    AND NOT EXISTS (SELECT 1 FROM approvals WHERE request_id = NEW.id)
BEGIN SELECT RAISE(ABORT, 'approbation absente'); END;

CREATE TRIGGER requests_payload_frozen
BEFORE UPDATE OF payload, payload_sha256, diffs, pending_at, expires_at
    ON requests
WHEN OLD.payload IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'payload figé'); END;

CREATE TRIGGER requests_identity_frozen
BEFORE UPDATE OF id, kind, agent, task, reason, submission, submission_sha256,
    created_at ON requests
BEGIN SELECT RAISE(ABORT, 'champ non modifiable'); END;

CREATE TRIGGER requests_decision_frozen
BEFORE UPDATE OF decided_by, decision_comment ON requests
WHEN OLD.status <> 'pending' OR NEW.status NOT IN ('approved', 'rejected')
BEGIN SELECT RAISE(ABORT, 'décision écrite seulement en quittant pending'); END;

-- An execution is dispatched once, to one task, and its result is written
-- only while it runs (R-REC-4).
CREATE TRIGGER requests_dispatch_frozen
BEFORE UPDATE OF dispatched_at ON requests
WHEN NEW.dispatched_at IS NOT OLD.dispatched_at
    AND (OLD.dispatched_at IS NOT NULL OR NEW.status <> 'running')
BEGIN SELECT RAISE(ABORT, 'envoi déjà enregistré'); END;

CREATE TRIGGER requests_task_frozen BEFORE UPDATE OF task_id ON requests
WHEN OLD.task_id IS NOT NULL OR OLD.status <> 'running'
BEGIN SELECT RAISE(ABORT, 'tâche déjà enregistrée'); END;

CREATE TRIGGER requests_result_while_running BEFORE UPDATE OF result ON requests
WHEN OLD.status <> 'running'
BEGIN SELECT RAISE(ABORT, 'résultat écrit seulement pendant l''exécution'); END;

CREATE TRIGGER requests_kept BEFORE DELETE ON requests
BEGIN SELECT RAISE(ABORT, 'demande conservée'); END;

CREATE TABLE approvals (
    request_id TEXT PRIMARY KEY REFERENCES requests (id),
    user TEXT NOT NULL,
    credential_id TEXT NOT NULL,
    public_key BLOB NOT NULL,
    authenticator_data BLOB NOT NULL,
    client_data_json BLOB NOT NULL,
    signature BLOB NOT NULL,
    nonce BLOB NOT NULL,
    payload_sha256 BLOB NOT NULL,
    approved_at TEXT NOT NULL
) STRICT;

CREATE TRIGGER approvals_on_pending BEFORE INSERT ON approvals
WHEN NOT EXISTS (
    SELECT 1 FROM requests
    WHERE id = NEW.request_id AND status = 'pending'
        AND payload_sha256 = NEW.payload_sha256
)
BEGIN SELECT RAISE(ABORT, 'demande non signable'); END;

CREATE TRIGGER approvals_frozen BEFORE UPDATE ON approvals
BEGIN SELECT RAISE(ABORT, 'approbation non modifiable'); END;

CREATE TRIGGER approvals_kept BEFORE DELETE ON approvals
BEGIN SELECT RAISE(ABORT, 'approbation conservée'); END;

CREATE TABLE challenges (
    challenge BLOB PRIMARY KEY,
    purpose TEXT NOT NULL CHECK (purpose IN ('approval', 'login')),
    nonce BLOB NOT NULL,
    request_id TEXT REFERENCES requests (id),
    user TEXT,
    session_sha256 BLOB,
    client_address TEXT,
    expires_at TEXT NOT NULL,
    CHECK ((purpose = 'approval') = (request_id IS NOT NULL))
) STRICT;

CREATE TABLE sessions (
    token_sha256 BLOB PRIMARY KEY,
    user TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
) STRICT;

CREATE TABLE credential_counters (
    credential_id TEXT PRIMARY KEY,
    sign_count INTEGER NOT NULL CHECK (sign_count >= 0)
) STRICT;

CREATE TABLE events (
    id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    event TEXT NOT NULL,
    request_id TEXT REFERENCES requests (id),
    details BLOB NOT NULL
) STRICT;

CREATE TRIGGER events_frozen BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'événement non modifiable'); END;

CREATE TRIGGER events_kept BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'événement conservé'); END;
"""
