-- A chat is the researcher's persistent view. One chat can span multiple
-- isolated native sessions, but a session is never shared between chats.
CREATE TABLE IF NOT EXISTS members (
    id TEXT PRIMARY KEY,
    revision INTEGER NOT NULL,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL,
    instructions TEXT NOT NULL,
    runtime TEXT NOT NULL CHECK (runtime IN ('codex','agy')),
    model TEXT NOT NULL,
    terminal TEXT NOT NULL CHECK (terminal IN ('off','read','write')),
    color TEXT NOT NULL,
    disabled INTEGER NOT NULL CHECK (disabled IN (0,1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS materials (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    data BLOB NOT NULL,
    extracted TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (name, sha256)
) STRICT;

-- Material ids remain stable across VACUUM and database upgrades. The FTS
-- index is only a candidate filter. Never take a quotation from the index.
CREATE TABLE IF NOT EXISTS indexed_materials (
    seq INTEGER PRIMARY KEY,
    material_id TEXT NOT NULL UNIQUE REFERENCES materials(id) ON DELETE CASCADE,
    text_sha256 TEXT NOT NULL
) STRICT;
CREATE VIRTUAL TABLE IF NOT EXISTS material_search USING fts5(
    body, content='', tokenize='trigram case_sensitive 1', detail=none, columnsize=0
);

CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY,
    member_id TEXT NOT NULL REFERENCES members,
    title TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL DEFAULT 1,
    session_id TEXT NOT NULL REFERENCES sessions DEFERRABLE INITIALLY DEFERRED,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    native_tools INTEGER NOT NULL DEFAULT 1 CHECK (native_tools IN (0,1))
) STRICT;

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL REFERENCES chats,
    member_json TEXT NOT NULL,
    reason TEXT NOT NULL,
    native_id TEXT UNIQUE,
    identity TEXT,
    actual_model TEXT,
    created_at TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS chat_sessions ON sessions (chat_id);

CREATE TABLE IF NOT EXISTS grants (
    chat_id TEXT NOT NULL REFERENCES chats,
    material_id TEXT NOT NULL REFERENCES materials,
    PRIMARY KEY (chat_id, material_id)
) STRICT;

CREATE TABLE IF NOT EXISTS access_log (
    id INTEGER PRIMARY KEY,
    chat_id TEXT NOT NULL REFERENCES chats,
    revision INTEGER NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions,
    materials_json TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (chat_id, revision)
) STRICT;

CREATE TABLE IF NOT EXISTS turns (
    seq INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    chat_id TEXT NOT NULL REFERENCES chats,
    session_id TEXT NOT NULL REFERENCES sessions,
    revision INTEGER NOT NULL,
    body TEXT NOT NULL,
    quote_id TEXT REFERENCES turns (id),
    status TEXT NOT NULL CHECK (status IN (
        'queued','preparing','sending','running','stopping','done',
        'cancelled','blocked','failed','unknown','closed'
    )),
    native_turn TEXT,
    sent_at TEXT,
    ticket_hash TEXT UNIQUE,
    expires INTEGER,
    answer TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (chat_id, revision) REFERENCES access_log (chat_id, revision)
) STRICT;
CREATE INDEX IF NOT EXISTS queue ON turns (status, seq);
CREATE INDEX IF NOT EXISTS history ON turns (chat_id, seq);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    turn_id TEXT NOT NULL REFERENCES turns (id),
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT NOT NULL,
    material_id TEXT REFERENCES materials,
    created_at TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS turn_events ON events (turn_id, id);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    turn_id TEXT NOT NULL REFERENCES turns (id),
    name TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    data BLOB NOT NULL,
    UNIQUE (turn_id, name)
) STRICT;

-- Each project has a group conversation. A standalone group can become a project.
-- Revisions protect the editor. Epochs separate histories when authority changes.
CREATE TABLE IF NOT EXISTS rooms (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('project','group')),
    title TEXT NOT NULL,
    goal TEXT NOT NULL,
    lead_id TEXT REFERENCES members,
    stage TEXT NOT NULL CHECK (stage IN ('active','paused','archived')),
    revision INTEGER NOT NULL,
    epoch INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    native_tools INTEGER NOT NULL DEFAULT 1 CHECK (native_tools IN (0,1))
) STRICT;

CREATE TABLE IF NOT EXISTS room_members (
    room_id TEXT NOT NULL REFERENCES rooms,
    member_id TEXT NOT NULL REFERENCES members,
    duty TEXT NOT NULL,
    can_ask INTEGER NOT NULL CHECK (can_ask IN (0,1)),
    materials_json TEXT NOT NULL,
    PRIMARY KEY (room_id, member_id)
) STRICT;
CREATE INDEX IF NOT EXISTS memberships ON room_members (member_id);

-- Opt in per public conversation, never across a change of participants or grants.
CREATE TABLE IF NOT EXISTS auto_group_chats (
    room_id TEXT NOT NULL REFERENCES rooms,
    epoch INTEGER NOT NULL,
    topic_id TEXT REFERENCES task_topics(id)
) STRICT;
CREATE UNIQUE INDEX IF NOT EXISTS auto_group_scope
    ON auto_group_chats(room_id,epoch,coalesce(topic_id,''));

CREATE TABLE IF NOT EXISTS room_versions (
    room_id TEXT NOT NULL REFERENCES rooms,
    revision INTEGER NOT NULL,
    epoch INTEGER NOT NULL,
    settings_json TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (room_id, revision)
) STRICT;

-- Per-member conversations in a task topic, room, and commission are distinct.
-- Commissions and independent panels have a scope keyed by post, separate from group history.
CREATE TABLE IF NOT EXISTS room_channels (
    chat_id TEXT PRIMARY KEY REFERENCES chats,
    room_id TEXT NOT NULL REFERENCES rooms,
    epoch INTEGER NOT NULL,
    scope TEXT NOT NULL,
    member_id TEXT NOT NULL REFERENCES members,
    topic_id TEXT REFERENCES task_topics(id),
    CHECK (topic_id IS NULL OR scope='')
) STRICT;
CREATE UNIQUE INDEX IF NOT EXISTS room_channel_key
    ON room_channels(room_id,epoch,scope,member_id,coalesce(topic_id,''));

CREATE TABLE IF NOT EXISTS room_posts (
    seq INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    room_id TEXT NOT NULL REFERENCES rooms,
    revision INTEGER NOT NULL,
    epoch INTEGER NOT NULL,
    root_id TEXT NOT NULL REFERENCES room_posts (id),
    kind TEXT NOT NULL CHECK (kind IN (
        'message','note','brief','decision','follow_up','assign_task','send_message',
        'reply_message','submit_result','submit_report','request_decision'
    )),
    body TEXT NOT NULL,
    sender_id TEXT REFERENCES members,
    source_turn TEXT REFERENCES turns (id),
    reply_to TEXT REFERENCES room_posts (id),
    quote_turn TEXT REFERENCES turns (id),
    quote_post TEXT REFERENCES room_posts (id),
    request_id TEXT,
    recipients_json TEXT NOT NULL,
    context_json TEXT NOT NULL DEFAULT '[]',
    stopped_at TEXT,
    created_at TEXT NOT NULL,
    topic_id TEXT REFERENCES task_topics(id),
    task_title TEXT,
    CHECK (topic_id IS NULL OR (id=root_id AND kind IN ('message','note','decision'))),
    FOREIGN KEY (room_id,revision) REFERENCES room_versions (room_id,revision),
    UNIQUE (root_id,sender_id,request_id)
) STRICT;
CREATE INDEX IF NOT EXISTS room_feed ON room_posts (room_id, epoch, seq);
CREATE INDEX IF NOT EXISTS topic_feed ON room_posts(room_id,epoch,topic_id,seq);
CREATE INDEX IF NOT EXISTS commission ON room_posts (root_id, seq);
CREATE UNIQUE INDEX IF NOT EXISTS single_answer ON room_posts (reply_to)
    WHERE kind IN ('reply_message','submit_result','decision') AND reply_to IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS final_report ON room_posts (root_id) WHERE kind='submit_report';

CREATE TABLE IF NOT EXISTS room_deliveries (
    turn_id TEXT PRIMARY KEY REFERENCES turns (id),
    post_id TEXT NOT NULL REFERENCES room_posts (id),
    member_id TEXT NOT NULL REFERENCES members,
    previous_turn TEXT UNIQUE REFERENCES turns (id)
) STRICT;
-- Named replies and commissions still have one direct delivery per recipient.
-- A completed discussion turn can trigger at most one further turn.
CREATE UNIQUE INDEX IF NOT EXISTS direct_delivery
    ON room_deliveries(post_id,member_id) WHERE previous_turn IS NULL;
CREATE INDEX IF NOT EXISTS deliveries_by_post ON room_deliveries(post_id);

-- Freeze the whole audience at send time, including those who haven't spoken yet.
CREATE TABLE IF NOT EXISTS group_discussions (
    post_id TEXT PRIMARY KEY REFERENCES room_posts (id),
    routes_json TEXT NOT NULL
) STRICT;

-- A project can only narrow the corresponding member's approved capabilities.
CREATE TABLE IF NOT EXISTS member_work (
    member_id TEXT PRIMARY KEY REFERENCES members,
    settings_json TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS room_work (
    room_id TEXT NOT NULL,
    member_id TEXT NOT NULL,
    settings_json TEXT NOT NULL,
    PRIMARY KEY (room_id,member_id),
    FOREIGN KEY (room_id,member_id) REFERENCES room_members ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS skills (
    id TEXT PRIMARY KEY,
    family TEXT NOT NULL,
    version INTEGER NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    body TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (family,version)
) STRICT;

CREATE TABLE IF NOT EXISTS skill_sources (
    family TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE COLLATE NOCASE
) STRICT;

CREATE TABLE IF NOT EXISTS skill_package_files (
    skill_id TEXT NOT NULL REFERENCES skills(id),
    path TEXT NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (skill_id,path)
) STRICT;

CREATE TABLE IF NOT EXISTS mcp_servers (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL UNIQUE,
    config_json TEXT NOT NULL UNIQUE,
    tools_json TEXT NOT NULL,
    enabled INTEGER NOT NULL CHECK (enabled IN (0,1)),
    checked_at TEXT NOT NULL
) STRICT;

-- A formal handoff freezes the submitted bytes before the return is enqueued.
-- A review assignment links to the same immutable bytes, never a writable folder.
CREATE TABLE IF NOT EXISTS post_files (
    post_id TEXT NOT NULL REFERENCES room_posts(id),
    artifact_id TEXT NOT NULL REFERENCES artifacts,
    PRIMARY KEY (post_id,artifact_id)
) STRICT;

CREATE TABLE IF NOT EXISTS artifact_reads (
    id INTEGER PRIMARY KEY,
    turn_id TEXT NOT NULL REFERENCES turns(id),
    post_id TEXT NOT NULL,
    artifact_id TEXT NOT NULL,
    start INTEGER NOT NULL,
    end INTEGER NOT NULL,
    length INTEGER NOT NULL,
    FOREIGN KEY (post_id,artifact_id) REFERENCES post_files
) STRICT;

CREATE INDEX IF NOT EXISTS reads_by_assignment ON artifact_reads(post_id,artifact_id,start);

CREATE TABLE IF NOT EXISTS review_results (
    post_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    verdict TEXT NOT NULL CHECK (verdict IN ('verified','changes','uncertain')),
    fully_read INTEGER NOT NULL CHECK (fully_read IN (0,1))
) STRICT;

CREATE TABLE IF NOT EXISTS experiments (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions,
    turn_id TEXT NOT NULL REFERENCES turns(id),
    request_id TEXT NOT NULL,
    script TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    result_json TEXT,
    UNIQUE (session_id,request_id)
) STRICT;

CREATE INDEX IF NOT EXISTS experiments_by_turn ON experiments(turn_id);

CREATE TABLE IF NOT EXISTS experiment_replays (
    experiment_id TEXT PRIMARY KEY REFERENCES experiments(id),
    task_id TEXT NOT NULL,
    artifact_id TEXT NOT NULL,
    FOREIGN KEY (task_id,artifact_id) REFERENCES post_files
) STRICT;

-- A pause can interrupt preparation before delivery. A later explicit stop
-- removes the marker. Never infer replay permission from the error message.
CREATE TABLE IF NOT EXISTS deferred_turns (
    turn_id TEXT PRIMARY KEY REFERENCES turns(id)
) STRICT;

-- A failed peer request releases its reserved return. The system follow-up
-- uses that slot and has no member signature or invented submission.
CREATE TABLE IF NOT EXISTS task_failures (
    task_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    turn_id TEXT NOT NULL REFERENCES turns(id),
    notice_id TEXT UNIQUE REFERENCES room_posts(id)
) STRICT;

CREATE TABLE IF NOT EXISTS delivery_requirements (
    post_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    expected_files TEXT NOT NULL,
    require_review INTEGER NOT NULL CHECK (require_review IN (0,1))
) STRICT;

CREATE TABLE IF NOT EXISTS isolated_reviews (
    root_id TEXT PRIMARY KEY REFERENCES room_posts(id)
) STRICT;

-- A goal is opted into by the researcher. A new commission always gets a
-- separate root and native session, even when it continues the same question.
CREATE TABLE IF NOT EXISTS goals (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL REFERENCES rooms,
    revision INTEGER NOT NULL CHECK (revision > 0),
    created_at TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS room_goals ON goals(room_id);

CREATE TABLE IF NOT EXISTS goal_revisions (
    goal_id TEXT NOT NULL REFERENCES goals,
    revision INTEGER NOT NULL,
    post_id TEXT UNIQUE NOT NULL REFERENCES room_posts(id),
    owner_id TEXT NOT NULL REFERENCES members,
    question TEXT NOT NULL,
    criteria TEXT NOT NULL,
    scope TEXT NOT NULL,
    stop_when TEXT NOT NULL,
    reason TEXT NOT NULL,
    request_sha256 TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (goal_id,revision)
) STRICT;

CREATE TABLE IF NOT EXISTS goal_commissions (
    root_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    goal_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    source_report_id TEXT REFERENCES room_posts(id),
    selection_json TEXT NOT NULL,
    FOREIGN KEY (goal_id,revision) REFERENCES goal_revisions
) STRICT;
CREATE INDEX IF NOT EXISTS goal_history ON goal_commissions(goal_id,revision);

-- Each claim is a separate attempt. Keep only digests and versioned references,
-- never access tokens, account identities, raw prompts or copies of documents.
CREATE TABLE IF NOT EXISTS context_receipts (
    id INTEGER PRIMARY KEY,
    turn_id TEXT NOT NULL REFERENCES turns(id),
    claimed_at TEXT NOT NULL,
    scope_json TEXT NOT NULL,
    runtime_version TEXT,
    actual_model TEXT,
    effort TEXT,
    method TEXT,
    role_sha256 TEXT,
    prompt_sha256 TEXT,
    sent_at TEXT,
    outcome TEXT,
    ended_at TEXT,
    usage_json TEXT
) STRICT;
CREATE INDEX IF NOT EXISTS attempts_by_turn ON context_receipts(turn_id,id);
CREATE UNIQUE INDEX IF NOT EXISTS active_attempt ON context_receipts(turn_id) WHERE ended_at IS NULL;

-- Only new, explicitly opted-in commissions may spend extra deliveries.
-- A notice is a regular durable delivery, never a new attempt at the old RPC.
CREATE TABLE IF NOT EXISTS supervised_commissions (
    root_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    enabled INTEGER NOT NULL CHECK (enabled IN (0,1)),
    version INTEGER NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS supervision_events (
    post_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    root_id TEXT NOT NULL REFERENCES supervised_commissions,
    subject_id TEXT NOT NULL REFERENCES room_posts(id),
    reason TEXT NOT NULL CHECK (reason IN ('missing_return','no_report','remind')),
    progress TEXT NOT NULL,
    UNIQUE (root_id,subject_id,reason,progress)
) STRICT;

-- A formal post remains readable verbatim. Its numeric references and
-- amendments are evidence about that version, not a certification of prose.
CREATE TABLE IF NOT EXISTS report_evidence (
    post_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    request_sha256 TEXT NOT NULL,
    details_json TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS evidence_conflicts (
    id INTEGER PRIMARY KEY,
    turn_id TEXT NOT NULL REFERENCES turns(id),
    task_id TEXT NOT NULL REFERENCES room_posts(id),
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(turn_id,task_id,details_json)
) STRICT;
CREATE INDEX IF NOT EXISTS task_conflicts ON evidence_conflicts(task_id);

-- Local research tools return bounded results. A saved result is an observation
-- from this turn, never a licence to fetch an edition on a later turn.
CREATE TABLE IF NOT EXISTS research_runs (
    id TEXT PRIMARY KEY,
    turn_id TEXT NOT NULL REFERENCES turns(id),
    tool TEXT NOT NULL,
    summary TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(turn_id,tool,sha256)
) STRICT;

CREATE TABLE IF NOT EXISTS findings (
    id TEXT PRIMARY KEY,
    turn_id TEXT NOT NULL REFERENCES turns(id),
    session_id TEXT NOT NULL REFERENCES sessions,
    request_id TEXT NOT NULL,
    request_sha256 TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('finding','counterexample','negative','gap')),
    body TEXT NOT NULL,
    limits TEXT NOT NULL,
    next_step TEXT NOT NULL,
    source_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(session_id,request_id)
) STRICT;
CREATE INDEX IF NOT EXISTS findings_by_turn ON findings(turn_id);

CREATE TABLE IF NOT EXISTS discussion_questions (
    question_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    discussion_id TEXT NOT NULL REFERENCES room_posts(id)
) STRICT;
CREATE INDEX IF NOT EXISTS questions_in_discussion ON discussion_questions(discussion_id);

-- Additional, individually authored replies included in an unclaimed delivery.
-- Only the first post owns the actual turn, budget charge and receipt.
CREATE TABLE IF NOT EXISTS discussion_batches (
    reply_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    first_reply_id TEXT NOT NULL REFERENCES room_posts(id),
    CHECK (reply_id<>first_reply_id)
) STRICT;
CREATE INDEX IF NOT EXISTS batch_by_first_reply ON discussion_batches(first_reply_id);

-- An answer is linked only if the researcher explicitly selected a proposal.
CREATE TABLE IF NOT EXISTS decision_options (
    question_id TEXT NOT NULL REFERENCES room_posts(id),
    position INTEGER NOT NULL CHECK (position BETWEEN 0 AND 3),
    label TEXT NOT NULL,
    impact TEXT NOT NULL,
    recommended INTEGER NOT NULL CHECK (recommended IN (0,1)),
    answer_id TEXT UNIQUE REFERENCES room_posts(id),
    PRIMARY KEY (question_id,position),
    UNIQUE(question_id,label)
) STRICT;

CREATE TABLE IF NOT EXISTS desktop_folders (
    id TEXT PRIMARY KEY,
    mode TEXT NOT NULL CHECK(mode IN ('source','delivery')),
    label TEXT NOT NULL,
    path TEXT NOT NULL,
    identity TEXT NOT NULL,
    created_at TEXT NOT NULL,
    revoked_at TEXT
) STRICT;

CREATE UNIQUE INDEX IF NOT EXISTS active_folder_name ON desktop_folders(label COLLATE NOCASE)
WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS desktop_sources (
    folder_id TEXT NOT NULL REFERENCES desktop_folders(id),
    name TEXT NOT NULL,
    material_id TEXT NOT NULL REFERENCES materials(id),
    imported_at TEXT NOT NULL,
    PRIMARY KEY (folder_id,name)
) STRICT;

CREATE TABLE IF NOT EXISTS desktop_exports (
    folder_id TEXT NOT NULL REFERENCES desktop_folders(id),
    artifact_id TEXT NOT NULL REFERENCES artifacts(id),
    relative_path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (folder_id,artifact_id)
) STRICT;

-- Agenda items are long-lived tasks. Only the researcher records completion.
CREATE TABLE IF NOT EXISTS project_questions (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL REFERENCES rooms(id),
    version INTEGER NOT NULL,
    title TEXT NOT NULL,
    owner_id TEXT REFERENCES members(id),
    prompt TEXT NOT NULL,
    resolution TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    blocker TEXT NOT NULL DEFAULT '',
    CHECK (resolution='' OR blocker='')
) STRICT;
CREATE INDEX IF NOT EXISTS questions_by_room ON project_questions(room_id);

CREATE TABLE IF NOT EXISTS task_topics (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES project_questions(id),
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    native_tools INTEGER NOT NULL DEFAULT 1 CHECK (native_tools IN (0,1)),
    UNIQUE (task_id,title)
) STRICT;

CREATE TABLE IF NOT EXISTS question_revisions (
    question_id TEXT NOT NULL REFERENCES project_questions(id),
    version INTEGER NOT NULL,
    snapshot_json TEXT NOT NULL,
    PRIMARY KEY (question_id,version)
);

CREATE TABLE IF NOT EXISTS question_work (
    root_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    question_id TEXT NOT NULL REFERENCES project_questions(id),
    question_version INTEGER NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS question_roots ON question_work(question_id);

-- Researcher-authored notes are private until selected for an assignment.
-- Immutable editions keep the exact wording of earlier handoffs auditable.
CREATE TABLE IF NOT EXISTS memories (
    id TEXT NOT NULL,
    version INTEGER NOT NULL,
    room_id TEXT REFERENCES rooms(id),
    epoch INTEGER,
    question_id TEXT REFERENCES project_questions(id),
    root_id TEXT REFERENCES room_posts(id),
    source_post TEXT REFERENCES room_posts(id),
    body TEXT NOT NULL,
    retired INTEGER NOT NULL CHECK(retired IN (0,1)),
    created_at TEXT NOT NULL,
    CHECK((room_id IS NULL) = (epoch IS NULL)),
    CHECK(room_id IS NOT NULL OR (question_id IS NULL AND root_id IS NULL AND source_post IS NULL)),
    CHECK(question_id IS NULL OR root_id IS NULL),
    PRIMARY KEY(id,version)
) STRICT;
CREATE INDEX IF NOT EXISTS memory_room ON memories(room_id,created_at);
CREATE VIRTUAL TABLE IF NOT EXISTS memory_search USING fts5(id UNINDEXED, body, tokenize='trigram');

CREATE TABLE IF NOT EXISTS selected_memories (
    root_id TEXT NOT NULL REFERENCES room_posts(id),
    id TEXT NOT NULL,
    version INTEGER NOT NULL,
    PRIMARY KEY(root_id,id),
    FOREIGN KEY(id,version) REFERENCES memories(id,version)
) STRICT;

-- Local proposals are immutable, separate from searchable and sendable notes.
-- A decision can create at most one first edition, in the same transaction.
CREATE TABLE IF NOT EXISTS memory_drafts (
    post_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    post_sha256 TEXT NOT NULL,
    body TEXT NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('excerpt','takeaway')),
    sources_json TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','dismissed','accepted')),
    reviewed_at TEXT,
    review_sha256 TEXT,
    note_id TEXT UNIQUE,
    edition INTEGER CHECK(edition=1),
    CHECK((state='accepted')=(note_id IS NOT NULL)),
    CHECK((note_id IS NULL)=(edition IS NULL)),
    FOREIGN KEY(note_id,edition) REFERENCES memories(id,version)
) STRICT;

-- A research question has its own channels and explicit follow-up authority.
-- Plan reviews group ordinary, independently delivered consultations. They
-- never qualify as a file review or a decision taken by the researcher.
CREATE TABLE IF NOT EXISTS autonomous_commissions (
    root_id TEXT PRIMARY KEY REFERENCES supervised_commissions(root_id)
) STRICT;

CREATE TABLE IF NOT EXISTS plan_reviews (
    discussion_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    revision INTEGER NOT NULL,
    request_sha256 TEXT NOT NULL,
    reason TEXT NOT NULL,
    basis_json TEXT NOT NULL,
    signals_json TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS plan_opinions (
    reply_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    stance TEXT NOT NULL CHECK(stance IN ('support','revise','uncertain'))
) STRICT;

CREATE TABLE IF NOT EXISTS plan_reports (
    report_id TEXT PRIMARY KEY REFERENCES room_posts(id),
    actions_json TEXT NOT NULL,
    signals_json TEXT NOT NULL,
    limits_json TEXT NOT NULL
) STRICT;

-- A room has one live directory. Retired bindings keep file history attached
-- to the original location; neither a path nor a permission is supplied by MCP.
CREATE TABLE IF NOT EXISTS room_folders (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL REFERENCES rooms,
    path TEXT NOT NULL,
    identity TEXT NOT NULL,
    managed INTEGER NOT NULL CHECK(managed IN (0,1)),
    access TEXT NOT NULL CHECK(access IN ('read','write')),
    created_at TEXT NOT NULL,
    retired_at TEXT
) STRICT;
CREATE UNIQUE INDEX IF NOT EXISTS current_room_folder ON room_folders(room_id) WHERE retired_at IS NULL;

CREATE TABLE IF NOT EXISTS room_edits (
    id TEXT PRIMARY KEY,
    folder_id TEXT NOT NULL REFERENCES room_folders,
    turn_id TEXT NOT NULL REFERENCES turns(id),
    path TEXT NOT NULL,
    previous BLOB,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    reverted_at TEXT
) STRICT;
CREATE INDEX IF NOT EXISTS edits_by_folder ON room_edits(folder_id,created_at);
CREATE INDEX IF NOT EXISTS edits_by_turn ON room_edits(turn_id);

-- The session freezes the member and grants. Each queued message separately
-- freezes the requested engine, even while another turn is still running.
CREATE TABLE IF NOT EXISTS turn_engines (
    turn_id TEXT PRIMARY KEY REFERENCES turns(id) ON DELETE CASCADE,
    engine_json TEXT NOT NULL,
    native_tools INTEGER NOT NULL CHECK (native_tools IN (0,1)),
    pinned INTEGER NOT NULL CHECK (pinned IN (0,1)),
    explicit INTEGER NOT NULL CHECK (explicit IN (0,1))
) STRICT;

-- Keep private role instructions out of the shared room roster. A commission
-- resolves its members at its original revision, even for a later delegation.
CREATE TABLE IF NOT EXISTS member_profiles (
    member_id TEXT NOT NULL REFERENCES members,
    revision INTEGER NOT NULL,
    identity_json TEXT NOT NULL,
    direct_json TEXT NOT NULL,
    PRIMARY KEY (member_id,revision)
) STRICT;

-- Reused direct/group sessions can have a newer profile on subsequent turns.
-- Scoped sessions already have their own frozen, potentially narrower policy.
CREATE TABLE IF NOT EXISTS turn_profiles (
    turn_id TEXT PRIMARY KEY REFERENCES turns(id) ON DELETE CASCADE,
    member_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    direct INTEGER NOT NULL CHECK (direct IN (0,1)),
    FOREIGN KEY (member_id,revision) REFERENCES member_profiles
) STRICT;

CREATE VIEW IF NOT EXISTS turn_sessions AS
    SELECT t.id AS turn_id,s.id,s.chat_id,s.reason,s.native_id,s.identity,s.actual_model,s.created_at,
        CASE WHEN v.member_id IS NULL THEN s.member_json
             WHEN p.direct THEN json_patch(json_patch(s.member_json,v.identity_json),v.direct_json)
             ELSE json_patch(s.member_json,v.identity_json) END AS member_json
    FROM turns t JOIN sessions s ON s.id=t.session_id
    LEFT JOIN turn_profiles p ON p.turn_id=t.id
    LEFT JOIN member_profiles v ON v.member_id=p.member_id AND v.revision=p.revision;

PRAGMA user_version = 27;
