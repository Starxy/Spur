"""Small, deterministic Open XML package writer. Relationship targets are generated here."""

import io
import zipfile
from xml.etree.ElementTree import Element, SubElement, tostring

OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006"
MIME = "application/vnd.openxmlformats-officedocument."
WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
SHEET = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def relations(items):
    root = Element("Relationships", xmlns=PACKAGE + "/relationships")
    for i, (kind, target) in enumerate(items, 1):
        SubElement(root, "Relationship", Id=f"rId{i}", Type=f"{OFFICE}/{kind}", Target=target)
    return root


def pack(documents, links):
    main = next(iter(documents))
    folder, name = main.split("/")
    types = Element("Types", xmlns=PACKAGE + "/content-types")
    SubElement(
        types,
        "Default",
        Extension="rels",
        ContentType="application/vnd.openxmlformats-package.relationships+xml",
    )
    SubElement(types, "Default", Extension="xml", ContentType="application/xml")
    entries = {
        "[Content_Types].xml": types,
        "_rels/.rels": relations([("officeDocument", main)]),
        f"{folder}/_rels/{name}.rels": relations(links),
    }
    for path, (entity, root) in documents.items():
        SubElement(types, "Override", PartName="/" + path, ContentType=MIME + entity + "+xml")
        entries[path] = root
    buf = io.BytesIO()
    total = 0
    with zipfile.ZipFile(buf, "w") as archive:
        for path, root in entries.items():
            xml = tostring(root, encoding="utf-8", xml_declaration=True)
            total += len(xml)
            if total > 10 * 1024 * 1024:
                raise ValueError("请把长文档拆成多份。")
            archive.writestr(zipfile.ZipInfo(path), xml, compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()
