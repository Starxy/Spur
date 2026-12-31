import { toString } from "mdast-util-to-string"
import remarkGfm from "remark-gfm"
import remarkParse from "remark-parse"
import { unified } from "unified"

const markdown = unified().use(remarkParse).use(remarkGfm)
const sectionNumber = /^[一二三四五六七八九十\d]+[、.．]\s*/
const label = /^(?:(?:当前|核心|主要|研究|讨论|最终|阶段性|初步)?结论(?:与建议)?|简短回答|直接回答|conclusions?|bottom line)(?:[：:]\s*|$)/i
const limitation = /^(?:但|不过|仅适用于|前提是|仍需|限制[：:]|局限(?:性)?[：:]|however\b|only if\b|limitations?:)/i
const sentences = new Intl.Segmenter("zh", { granularity: "sentence" })
const retained = (part: { type: string }) => part.type !== "delete"

function plain(value: unknown) {
  return toString(value, { includeHtml: false, includeImageAlt: false })
    .replace(/\b[a-f0-9]{32}\b/gi, "〔编号略〕").replace(/\s+/g, " ").trim()
}

export type AnswerLead = { text: string; explicit: boolean; context?: string }

// An author may put the condition on its own line, even in a list.
function qualified(text: string, next: string | undefined) {
  return next && limitation.test(next) ? text + "\n" + next : text
}

// Use words the author actually wrote. A question title, quoted claim, data row
// or code example is not the answer, even when it contains a bold "结论".
export function answerLead(body: string, { includeQuestions = false } = {}): AnswerLead {
  const blocks = markdown.parse(body).children
  let opening: AnswerLead | undefined
  let question = ""
  let inConclusion = false
  for (const [index, block] of blocks.entries()) {
    if (block.type === "list") {
      const items = block.children.flatMap(item => item.children.filter(child => child.type === "paragraph")
        .map(p => plain(p.children.filter(retained)))).filter(Boolean)
      if (inConclusion && items.length) return { text: items.join("\n"), explicit: true }
      if (items.length && label.test(items[0])) {
        const answer = items[0].replace(label, "")
        if (answer) return { text: qualified(answer, items[1]), explicit: true }
      }
    }
    if (block.type !== "heading" && block.type !== "paragraph") {
      inConclusion = false
      continue
    }
    const parts = block.children.filter(retained)
    const text = plain(parts)
    if (!text) continue
    const heading = text.replace(sectionNumber, "")
    const labeled = label.test(heading)
    if (opening && !labeled && !inConclusion) continue
    const next = blocks[index + 1]
    const following = next?.type === "paragraph" ? plain(next.children.filter(retained)) : undefined
    if (labeled) {
      const answer = heading.replace(label, "")
      if (answer) return { text: qualified(answer, following), explicit: true }
      inConclusion = true
      continue
    }
    if (block.type === "heading") {
      inConclusion = false
      continue
    }
    if (inConclusion) return { text: qualified(text, following), explicit: true }
    if (opening) continue
    if (/[？?]$/.test(text)) {
      // In a conversation a question to a peer may be the whole contribution.
      if (includeQuestions && !question) question = text
      continue
    }
    opening = { text: qualified(text, following), explicit: false }
    // Older reports often emphasize a self-contained finding after the introduction.
    // Keep the entire paragraph when bold marks only a name, a number or a clause.
    const last = parts.at(-1)
    if (last?.type === "strong") {
      const lead = plain(last)
      const before = plain(parts.slice(0, -1))
      if ((!before || /[。！？.!?]$/.test(before)) && /[。！.!]$/.test(lead)) {
        // Keep the sentence that introduces the comparison or defines its terms.
        const context = [...sentences.segment(before)].at(-1)?.segment.trim()
        opening = { text: qualified(lead, following), explicit: true, context }
      }
    }
  }
  return opening ?? { text: question, explicit: false }
}
