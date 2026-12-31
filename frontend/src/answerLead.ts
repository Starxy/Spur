import { toString } from "mdast-util-to-string"
import remarkGfm from "remark-gfm"
import remarkParse from "remark-parse"
import { unified } from "unified"

const markdown = unified().use(remarkParse).use(remarkGfm)
const label = /^(?:(?:当前|核心|主要|研究|讨论|最终|阶段性|初步)?结论|简短回答|直接回答|conclusions?|bottom line)(?:[：:]\s*|$)/i
const sentences = new Intl.Segmenter("zh", { granularity: "sentence" })

function plain(value: unknown) {
  return toString(value, { includeHtml: false, includeImageAlt: false })
    .replace(/\b[a-f0-9]{32}\b/gi, "〔编号略〕").replace(/\s+/g, " ").trim()
}

export type AnswerLead = { text: string; explicit: boolean; context?: string }

// Use words the author actually wrote. A question title, quoted claim, data row
// or code example is not the answer, even when it contains a bold "结论".
export function answerLead(body: string): AnswerLead {
  const blocks = markdown.parse(body).children
  let opening: AnswerLead | undefined
  let inConclusion = false
  for (const block of blocks) {
    if (block.type === "list" && inConclusion) {
      const items = block.children.flatMap(item => item.children.filter(child => child.type === "paragraph").map(plain))
      if (items.length) return { text: items.join("\n"), explicit: true }
    }
    if (block.type !== "heading" && block.type !== "paragraph") continue
    const parts = block.children.filter(part => part.type !== "delete")
    const text = plain(parts)
    if (!text) continue
    if (label.test(text)) {
      const answer = text.replace(label, "")
      if (answer) return { text: answer, explicit: true }
      inConclusion = true
      continue
    }
    if (block.type === "heading") {
      inConclusion = false
      continue
    }
    if (inConclusion) return { text, explicit: true }
    if (opening || /[？?]$/.test(text)) continue
    opening = { text, explicit: false }
    // Older reports often emphasize a self-contained finding after the introduction.
    // Keep the entire paragraph when bold marks only a name, a number or a clause.
    const last = parts.at(-1)
    if (last?.type === "strong") {
      const lead = plain(last)
      const before = plain(parts.slice(0, -1))
      if ((!before || /[。！？.!?]$/.test(before)) && /[。！.!]$/.test(lead)) {
        // Keep the sentence that introduces the comparison or defines its terms.
        const context = [...sentences.segment(before)].at(-1)?.segment.trim()
        opening = { text: lead, explicit: true, context }
      }
    }
  }
  return opening ?? { text: "", explicit: false }
}
