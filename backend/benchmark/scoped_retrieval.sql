-- Run only on a fresh, isolated PostgreSQL instance with pgvector available.
-- This example uses a dedicated NOLOGIN role as the reader, separate from the
-- owner. All fixtures, schema and role changes are rolled back on completion.
BEGIN;
CREATE EXTENSION IF NOT EXISTS vector;
CREATE ROLE spur_probe_reader NOLOGIN NOBYPASSRLS;
CREATE SCHEMA spur_probe;
SET LOCAL search_path = spur_probe, public;

CREATE TABLE access_scope (
    principal name NOT NULL,
    team int NOT NULL,
    project int NOT NULL,
    epoch int NOT NULL,
    assigned_question int NOT NULL,
    PRIMARY KEY (principal, team, project)
);
CREATE TABLE current_note (
    id int PRIMARY KEY,
    team int NOT NULL,
    project int NOT NULL,
    question int,
    epoch int NOT NULL,
    version int NOT NULL,
    retired boolean NOT NULL DEFAULT false
);
-- The derived index may lag behind an edit or revocation. No copied text.
CREATE TABLE embedding (
    note int REFERENCES current_note,
    version int NOT NULL,
    value vector(3) NOT NULL,
    PRIMARY KEY (note, version)
);
INSERT INTO access_scope VALUES ('spur_probe_reader', 1, 7, 3, 41);
INSERT INTO current_note VALUES
    (1, 2, 7, NULL, 3, 1, false),  -- another team, same project number
    (2, 1, 8, NULL, 3, 1, false),  -- another project
    (3, 1, 7, 42,   3, 1, false),  -- another question
    (4, 1, 7, NULL, 2, 1, false),  -- previous authorization
    (5, 1, 7, NULL, 3, 1, true),   -- retired
    (6, 1, 7, NULL, 3, 2, false),  -- only an old vector is available
    (7, 1, 7, NULL, 3, 1, false),  -- current project
    (8, 1, 7, 41,   3, 1, false);  -- current question
INSERT INTO embedding
SELECT id, 1, ARRAY[1::real,id::real / 10,0::real]::vector FROM current_note;

-- Only the fixture owner sees this unfiltered control. None of the first
-- three nearest global candidates is suitable for project 7, question 41.
SELECT array_agg(note ORDER BY distance) AS global_control FROM (
    SELECT note, value <=> '[1,0,0]' AS distance FROM embedding ORDER BY distance LIMIT 3
) AS nearest;

ALTER TABLE access_scope ENABLE ROW LEVEL SECURITY;
ALTER TABLE current_note ENABLE ROW LEVEL SECURITY;
ALTER TABLE embedding ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_scope ON access_scope FOR SELECT USING (principal = current_user);
CREATE POLICY visible_note ON current_note FOR SELECT USING (
    NOT retired
    AND team::text = current_setting('spur.team', true)
    AND project::text = current_setting('spur.project', true)
    AND (question IS NULL OR question::text = current_setting('spur.question', true))
    AND EXISTS (
        SELECT 1 FROM access_scope a
        WHERE a.team = current_note.team AND a.project = current_note.project
            AND a.epoch = current_note.epoch
            AND (current_note.question IS NULL OR a.assigned_question = current_note.question)
    )
);
CREATE POLICY live_version ON embedding FOR SELECT USING (
    EXISTS (SELECT 1 FROM current_note n WHERE n.id = embedding.note AND n.version = embedding.version)
);
GRANT USAGE ON SCHEMA spur_probe TO spur_probe_reader;
GRANT SELECT ON access_scope, current_note, embedding TO spur_probe_reader;

-- SECURITY INVOKER makes PostgreSQL check the caller's policies even for an
-- index-only request. Project settings narrow the view. Membership comes
-- from the authenticated role, never from a freely chosen project number.
CREATE FUNCTION assert_hits(stage text, expected int[]) RETURNS text
LANGUAGE plpgsql SECURITY INVOKER AS $$
DECLARE found_ids int[];
BEGIN
    IF NOT row_security_active('embedding') OR NOT row_security_active('current_note') THEN
        RAISE EXCEPTION 'RLS is not active for %', current_user;
    END IF;
    SELECT ARRAY(
        SELECT note FROM embedding ORDER BY value <=> '[1,0,0]' LIMIT 3
    ) INTO found_ids;
    IF found_ids IS DISTINCT FROM expected THEN
        RAISE EXCEPTION '%: expected %, got %', stage, expected, found_ids;
    END IF;
    RETURN stage;
END $$;

SET LOCAL ROLE spur_probe_reader;
SELECT assert_hits('no context', '{}');
SET LOCAL spur.team = '1';
SET LOCAL spur.project = '7';
SELECT assert_hits('project only', '{7}');
SET LOCAL spur.question = '41';
SELECT assert_hits('current question', '{7,8}');
SET LOCAL spur.question = '42';
SELECT assert_hits('other question cannot widen membership', '{7}');
SET LOCAL spur.question = '41';
SET LOCAL spur.team = '2';
SELECT assert_hits('other team', '{}');
SET LOCAL spur.team = '1';
SET LOCAL spur.project = '8';
SELECT assert_hits('other project', '{}');
SET LOCAL spur.project = '7';
RESET ROLE;

UPDATE current_note SET version=2 WHERE id=7;
SET LOCAL ROLE spur_probe_reader;
SELECT assert_hits('index behind revision', '{8}');
RESET ROLE;
INSERT INTO embedding VALUES (7, 2, '[1,0.7,0]');
SET LOCAL ROLE spur_probe_reader;
SELECT assert_hits('index caught up', '{7,8}');
RESET ROLE;

DELETE FROM access_scope WHERE principal='spur_probe_reader';
SET LOCAL ROLE spur_probe_reader;
SELECT assert_hits('revoked with vectors retained', '{}');
RESET ROLE;
INSERT INTO access_scope VALUES ('spur_probe_reader', 1, 7, 4, 41);
SET LOCAL ROLE spur_probe_reader;
SELECT assert_hits('new grant does not revive old epoch', '{}');
RESET ROLE;
UPDATE current_note SET epoch=4,version=version+1 WHERE id=8;
INSERT INTO embedding VALUES (8, 2, '[1,0.8,0]');
SET LOCAL ROLE spur_probe_reader;
SELECT assert_hits('explicitly reconfirmed', '{8}');
RESET ROLE;
ROLLBACK;
