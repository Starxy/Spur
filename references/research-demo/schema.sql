-- Local, single-machine model for discussion. IDs are opaque and globally unique per table.
-- Budget numbers are integer compute units. Values in JSON columns are synthetic.
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS orders(
  id TEXT PRIMARY KEY, project TEXT NOT NULL, owner TEXT NOT NULL, pi TEXT NOT NULL,
  rev INTEGER NOT NULL DEFAULT 0, ceiling INTEGER NOT NULL CHECK(ceiling>=0),
  held INTEGER NOT NULL DEFAULT 0 CHECK(held>=0), spent INTEGER NOT NULL DEFAULT 0 CHECK(spent>=0)
);
CREATE TABLE IF NOT EXISTS revisions(
  oid TEXT NOT NULL REFERENCES orders(id), rev INTEGER NOT NULL, question TEXT NOT NULL,
  snapshot TEXT NOT NULL, rule TEXT NOT NULL, PRIMARY KEY(oid,rev)
);
CREATE TABLE IF NOT EXISTS tasks(
  id TEXT PRIMARY KEY, oid TEXT NOT NULL, rev INTEGER NOT NULL, kind TEXT NOT NULL,
  slot TEXT NOT NULL, need TEXT NOT NULL, ceiling INTEGER NOT NULL CHECK(ceiling>=0),
  state TEXT NOT NULL DEFAULT 'ready', generation INTEGER NOT NULL DEFAULT 0,
  FOREIGN KEY(oid,rev) REFERENCES revisions(oid,rev)
);
CREATE TABLE IF NOT EXISTS deps(
  child TEXT NOT NULL REFERENCES tasks(id), parent TEXT NOT NULL REFERENCES tasks(id),
  PRIMARY KEY(child,parent), CHECK(child<>parent)
);
CREATE TABLE IF NOT EXISTS attempts(
  id TEXT PRIMARY KEY, tid TEXT NOT NULL REFERENCES tasks(id), generation INTEGER NOT NULL,
  assignee TEXT NOT NULL, backend TEXT NOT NULL, packet TEXT NOT NULL,
  delivery TEXT NOT NULL DEFAULT 'prepared', until_tick INTEGER NOT NULL, UNIQUE(tid,generation)
);
CREATE TABLE IF NOT EXISTS approvals(
  id TEXT PRIMARY KEY, attempt TEXT NOT NULL REFERENCES attempts(id), operation TEXT NOT NULL,
  by_pi TEXT NOT NULL, until_tick INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS jobs(
  op TEXT PRIMARY KEY, tid TEXT NOT NULL UNIQUE REFERENCES tasks(id),
  origin TEXT NOT NULL REFERENCES attempts(id), body TEXT NOT NULL, backend TEXT NOT NULL,
  amount INTEGER NOT NULL CHECK(amount>0), phase TEXT NOT NULL DEFAULT 'prepared',
  remote TEXT, stop_requested INTEGER NOT NULL DEFAULT 0, charged INTEGER, outputs TEXT,
  UNIQUE(backend,remote)
);
CREATE TABLE IF NOT EXISTS artifacts(
  ref TEXT PRIMARY KEY, attempt TEXT NOT NULL REFERENCES attempts(id),
  slot TEXT NOT NULL, manifest TEXT NOT NULL, current_on_arrival INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS once_current ON artifacts(attempt) WHERE current_on_arrival=1;
CREATE TABLE IF NOT EXISTS checks(
  tid TEXT PRIMARY KEY REFERENCES tasks(id), ref TEXT NOT NULL REFERENCES artifacts(ref),
  checked_by TEXT NOT NULL, note TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions(
  oid TEXT NOT NULL, rev INTEGER NOT NULL, evidence TEXT NOT NULL REFERENCES artifacts(ref),
  by_pi TEXT NOT NULL, action TEXT NOT NULL, reason TEXT NOT NULL,
  PRIMARY KEY(oid,rev), FOREIGN KEY(oid,rev) REFERENCES revisions(oid,rev)
);
CREATE TABLE IF NOT EXISTS outbox(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, oid TEXT NOT NULL, rev INTEGER NOT NULL,
  kind TEXT NOT NULL, entity TEXT NOT NULL, data TEXT NOT NULL,
  FOREIGN KEY(oid,rev) REFERENCES revisions(oid,rev)
);
CREATE TABLE IF NOT EXISTS received(
  consumer TEXT NOT NULL, seq INTEGER NOT NULL REFERENCES outbox(seq), PRIMARY KEY(consumer,seq)
);

