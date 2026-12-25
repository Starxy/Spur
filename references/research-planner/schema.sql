-- One synthetic commission per file. Approval is simulated, not a login service.
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS study(
 id INTEGER PRIMARY KEY CHECK(id=1), binding TEXT NOT NULL, spec TEXT NOT NULL,
 source_cards TEXT NOT NULL, step INTEGER NOT NULL, snapshot TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY, operation TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
 previous TEXT NOT NULL, body TEXT NOT NULL, after_state TEXT NOT NULL, digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS versions(
 h TEXT NOT NULL, v INTEGER NOT NULL, seq INTEGER NOT NULL REFERENCES events(seq),
 data TEXT NOT NULL, PRIMARY KEY(h,v)
);
CREATE TABLE IF NOT EXISTS evidence(
 ref TEXT PRIMARY KEY, seq INTEGER NOT NULL UNIQUE REFERENCES events(seq),
 task TEXT NOT NULL UNIQUE, scope TEXT NOT NULL, report TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS edges(
 h TEXT NOT NULL,v INTEGER NOT NULL, ref TEXT NOT NULL REFERENCES evidence(ref),
 PRIMARY KEY(h,v,ref), FOREIGN KEY(h,v) REFERENCES versions(h,v)
);
CREATE TABLE IF NOT EXISTS opinions(
 seq INTEGER PRIMARY KEY REFERENCES events(seq), objection TEXT NOT NULL,
 disposition TEXT NOT NULL, review TEXT NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pi_actions(
 request TEXT PRIMARY KEY, seq INTEGER NOT NULL UNIQUE REFERENCES events(seq),
 choice TEXT NOT NULL, note TEXT NOT NULL
);
CREATE VIEW IF NOT EXISTS lineage AS
 SELECT v.h,v.v,v.seq, e.task,e.ref,e.report FROM versions v
 LEFT JOIN edges l ON (v.h=l.h AND v.v=l.v) LEFT JOIN evidence e ON l.ref=e.ref;

