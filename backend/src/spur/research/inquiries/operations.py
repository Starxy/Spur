"""Tool argument types, availability and observations for a single authorized turn."""

import sqlite3
from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from spur.research import Model, skills
from spur.research.inquiries import documents, graph, literature, provenance, records, sandbox, tables
from spur.research.toolbox import CATALOG, EXTENSIONS
from spur.validation import Identifier, Question, nonblank

SourceList = Annotated[list[Identifier], Field(min_length=1, max_length=6)]


class Read(Model):
    tool: Literal["read"]
    source: Identifier
    start: int = Field(ge=1, le=65536)
    count: int = Field(ge=1, le=80)


class Search(Model):
    tool: Literal["search"]
    sources: SourceList
    term: Annotated[Question, Field(max_length=120)]


class Retrieve(Model):
    tool: Literal["retrieve"]
    sources: SourceList
    terms: list[Annotated[Question, Field(max_length=80)]] = Field(min_length=1, max_length=10)


class Diff(Model):
    tool: Literal["diff"]
    left: Identifier
    right: Identifier


class Recall(Model):
    tool: Literal["recall"]
    evidence: Identifier


class ReadSkill(Model):
    tool: Literal["read_skill"]
    name: Identifier


class Literature(Model):
    tool: Literal["literature"]
    terms: Annotated[Question, Field(max_length=180, pattern=r"^[^\r\n\t]+$")]


class Paper(Model):
    tool: Literal["paper"]
    pmcid: str = Field(pattern=r"^PMC[0-9]{1,12}$")
    start: int = Field(ge=1, le=65536)
    term: str = Field(max_length=120)


class Inspect(Model):
    tool: Literal["inspect"]
    sources: SourceList


class Align(Model):
    tool: Literal["align"]
    left: Identifier
    right: Identifier
    key: Annotated[Question, Field(max_length=64)]
    column: str = Field(max_length=64)


class SQL(Model):
    tool: Literal["sql"]
    sources: SourceList
    sql: Annotated[str, Field(max_length=2400), AfterValidator(nonblank)]


class Python(Model):
    tool: Literal["python"]
    sources: SourceList
    code: Annotated[str, Field(max_length=4800), AfterValidator(nonblank)]


class AnalysisJob(Python):
    tool: Literal["analysis_job"]


class TestRule(Python):
    tool: Literal["test_rule"]
    key: Annotated[Question, Field(max_length=64)]


MODELS = {
    "read": Read, "search": Search, "inspect": Inspect, "align": Align, "sql": SQL, "python": Python,
    "analysis_job": AnalysisJob, "relations": graph.Relations, "paths": graph.Paths,
    "retrieve": Retrieve, "diff": Diff, "recall": Recall, "literature": Literature, "paper": Paper,
    "annotate": records.Annotate, "test_rule": TestRule, "read_skill": ReadSkill,
}
TABLES = {"inspect", "align", "sql"}
MARKS = {"relations": ("edges", graph.Edge), "annotate": ("items", records.Mark)}


def describe(name):
    if name in EXTENSIONS:
        return "(arguments) " + CATALOG[name].description
    fields = [field for field in MODELS[name].model_fields if field != "tool"]
    if name in MARKS:
        field, item = MARKS[name]
        fields = [field + ": [{" + ", ".join(item.model_fields) + "}]"]
    return "(" + ", ".join(fields) + ") " + CATALOG[name].description


def available(order, actor, docs, observations, shared):
    count = sum(bool(d.columns) for d in docs.values())
    names = [name for name in order["scopes"][actor] if name in MODELS or name in EXTENSIONS]
    if not docs:
        names = [n for n in names if n in {"literature", "paper", "recall", "paths", *MARKS} or n in EXTENSIONS]
    ready = dict.fromkeys(MARKS, bool(graph.passages(observations))) | {"diff": len(docs) >= 2,
             "paper": bool(literature.open_records(observations)),
             "read_skill": bool(skills.unread(observations)) and bool(order.get("skillVersions")),
             "recall": any(recallable(o) for o in shared.values()),
             "paths": any(graph.origin(o) == "relations" and o["rows"] for o in observations.values())}
    return [n for n in names if ready.get(n, True) and (n not in TABLES or count >= (2 if n == "align" else 1))]


def recallable(obs):
    return not obs.get("error") and obs["query"]["tool"] not in ("recall", "read_skill")


def query_schema(names, docs, shared, seen, read_in):
    variants = []
    for name in names:
        if name in EXTENSIONS:
            variants.append({"type": "object", "properties": {
                "tool": {"type": "string", "const": name}, "arguments": EXTENSIONS[name].schema,
            }, "required": ["tool", "arguments"], "additionalProperties": False})
            continue
        schema = MODELS[name].model_json_schema()
        ids = [k for k, doc in docs.items() if name not in TABLES or doc.columns]
        fields = schema["properties"]
        if name == "read":
            ids = [key for key in ids if key not in read_in]
        if name == "recall":
            fields["evidence"]["enum"] = list(shared)
        if name == "read_skill":
            fields["name"]["enum"] = list(skills.unread(seen))
        if name == "paper":
            fields["pmcid"]["enum"] = list(literature.open_records(seen))
        if name in MARKS:
            field, item = MARKS[name]
            fields[field]["items"] = schema.pop("$defs")[item.__name__]
            fields[field]["items"]["properties"]["source"]["enum"] = sorted({k for k, _ in graph.passages(seen)})
        for key in ("source", "left", "right"):
            if key in fields:
                fields[key]["enum"] = ids
        if "sources" in fields:
            fields["sources"]["items"]["enum"] = ids
            fields["sources"]["maxItems"] = len(ids)
            fields["sources"]["uniqueItems"] = True
        if name == "align":
            columns = sorted({c for k in ids for c in docs[k].columns})
            fields["key"]["enum"] = columns
            fields["column"]["enum"] = ["", *columns]
        variants.append(schema)
    return {"anyOf": variants}


def sources_of(query):
    if query["tool"] in MARKS:
        return list(dict.fromkeys(e["source"] for e in query[MARKS[query["tool"]][0]]))
    if "sources" in query:
        return query["sources"]
    return [query[key] for key in ("source", "left", "right") if key in query]


def validate(query, names, docs, seen):
    name = query.get("tool")
    if not isinstance(name, str) or name not in names:
        raise ValueError("tool forbidden")
    if name in EXTENSIONS:
        if set(query) != {"tool", "arguments"}:
            raise ValueError("invalid action")
        EXTENSIONS[name].validate(query["arguments"])
        return query
    clean = MODELS[name].model_validate(query).model_dump()
    if name == "read_skill" and clean["name"] not in skills.LIBRARY:
        raise ValueError("unknown material")
    if "sources" in clean:
        # Selecting one approved file twice must not duplicate the samples.
        clean["sources"] = list(dict.fromkeys(clean["sources"]))
    ids = sources_of(clean)
    valid = {k for k, _ in graph.passages(seen)} if name in MARKS else docs.keys()
    if len(set(ids)) != len(ids) or not set(ids) <= valid:
        raise ValueError("unknown material")
    if name in TABLES and not all(docs[s].columns for s in ids):
        raise ValueError("unknown material")
    return clean


def excerpts(docs, query):
    term = query.get("term", "").casefold()
    start = query.get("start", 1)
    stop = start + query["count"] if not term else None
    rows, size, hits = [], 0, 0
    for source in sources_of(query):
        lines = docs[source].lines
        for index, line in enumerate(lines, 1):
            if index < start or term not in line.casefold():
                continue
            if stop and index >= stop:
                break
            hits += 1
            if len(rows) >= 80 or size >= 4400:
                continue
            offset = max(0, line.casefold().find(term) - 90)
            value = line[offset:offset + min(1200, 4400 - size)]
            size += len(value)
            row = {"source": source, "line": index, "text": value}
            if value != line:
                row["truncated"] = True
            rows.append(row)
    return {"facts": {"matches": hits}, "rows": rows, "omitted": hits - len(rows)}


def execute(query, docs, observations, ref, question="", *, cancelled=None):
    name = query["tool"]
    selected = {key: docs[key] for key in sources_of(query) if name not in MARKS or key in docs}
    if name in EXTENSIONS:
        try:
            result = EXTENSIONS[name].run(query["arguments"])
        except ValueError as exc:
            result = error(str(exc))
    elif name in ("read", "search"):
        result = excerpts(selected, query)
    elif name == "retrieve":
        result = documents.retrieve(selected, query)
    elif name in ("literature", "paper"):
        try:
            result = literature.search(query["terms"]) if name == "literature" else literature.article(query, observations)
        except ValueError as exc:
            result = error(str(exc))
    elif name == "diff":
        try:
            result = documents.diff(selected, query)
        except ValueError as exc:
            result = error(str(exc))
    elif name == "read_skill":
        skill = skills.LIBRARY[query["name"]]
        result = {"facts": {**skill.card(), "instructions": skill.body}, "rows": [], "omitted": 0}
    elif name == "recall":
        previous = observations.get(query["evidence"])
        if not previous or not recallable(previous):
            result = error("请使用团队已有的成功查询编号。")
        else:
            result = {k: previous[k] for k in ("facts", "rows", "omitted", "sources")}
            result["originalQuery"] = previous["query"]
            if previous.get("outputs"):
                result["outputs"] = previous["outputs"]
            if previous.get("keyRefs"):
                result["keyRefs"] = previous["keyRefs"]
    elif name == "inspect":
        result = tables.inspect(selected)
        result["facts"]["scope"] = "各列分别统计。样例值不代表整行，无法据此确认多列共同满足条件的条数或逐行差异。"
        counts = [[v["count"] for v in r["frequencies"]] for r in result["rows"]]
        if checks := tables.comparisons(question, counts):
            result["facts"]["comparisons"] = checks
    elif name in MARKS:
        try:
            result = (graph.collect if name == "relations" else records.annotate)(query, observations)
        except ValueError as exc:
            result = error(str(exc))
    elif name == "paths":
        result = graph.paths(query, observations)
    elif name == "test_rule":
        try:
            result = records.test_rule(selected, query)
        except ValueError as exc:
            result = error(str(exc))
    elif name in ("python", "analysis_job"):
        try:
            limits = {"seconds": 120, "cancelled": cancelled} if name == "analysis_job" else {}
            result = sandbox.analyze(selected, query, observations, output_ref=ref, **limits)
        except ValueError as exc:
            result = error(str(exc))
    elif name == "sql":
        try:
            result = tables.sql_query(selected, query["sql"])
            result["facts"]["scope"] = "仅本次 SQL 的结果行。返回行数不表示两列的差异数。"
            values = result["rows"]
            if result["facts"].get("sets"):
                values = [row for result_set in values for row in result_set.get("values", [])]
            if checks := tables.comparisons(question, values):
                result["facts"]["comparisons"] = checks
        except (sqlite3.Error, ValueError, MemoryError, OverflowError) as exc:
            result = error("SQLite 未返回结果，请简化只读查询并核对所选表和列名。" + str(exc)[:240])
    elif name == "align":
        if any(not {query["key"], query["column"] or query["key"]} <= set(d.columns) for d in selected.values()):
            result = error("两表必须都有指定的键和比较列。请查阅表头，列名不同时可用 SQL。")
        else:
            result = tables.align(selected, query)
    else:
        raise ValueError("tool forbidden")
    if name in ("read", "inspect"):
        profile = result["rows"] if name == "inspect" else []
        if name == "read":
            doc = selected[query["source"]]
            if (doc.columns and len(result["rows"]) == len(doc.lines)
                    and all(not r.get("truncated") for r in result["rows"])):
                profile = tables.inspect(selected)["rows"]
        if distribution := tables.distribution(profile):
            result["facts"]["distribution"] = distribution
            if name == "read":
                counts = [[item["count"] for item in column["groups"]] for column in distribution]
                if checks := tables.comparisons(question, counts):
                    result["facts"]["comparisons"] = checks
    obs = {"id": ref, "query": query, "label": CATALOG[name].label, "sources": list(selected), **result}
    obs["provenance"] = provenance.classify(obs, observations, docs)
    return obs


def error(message):
    return {"error": message, "facts": {}, "rows": [], "omitted": 0}
