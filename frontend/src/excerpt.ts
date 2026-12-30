// Keep raw tables, code and long record identifiers in the source document.
export function excerpt(text: string) {
  const prose = text.split(/^\s*(?:\||```|~~~)/m, 1)[0]
  return prose.replace(/^\s*(?:#{1,6}|>|[-*]) +/gm, "").replace(/\*\*|__|`/g, "")
    .replace(/\[([^\]]+)\]\([^)]*(?:\)|$)/g, "$1")
    .replace(/\b[a-f0-9]{32}\b(?:\s*[、,，]\s*[a-f0-9]{32}\b)*/gi, "〔编号略〕")
    .replace(/见\s*〔编号略〕/g, "见原文").replace(/\s+/g, " ").trim() || "查看原文"
}
