export interface LeafletSection {
  title: string
  text: string
}

/** PDF 标题与正文分行，TXT 常在同一行。保留标题之前的说明及未分章原文。 */
export function parseLeaflet(content: string): LeafletSection[] {
  const raw = content.replace(/\r\n?|\f/g, '\n').trim()
  if (!raw) return []
  const headings = [...raw.matchAll(/^[ \t]*【([^】\n]{1,60})】/gm)]
  if (!headings.length) return [{ title: '原文', text: raw }]
  const intro = raw.slice(0, headings[0].index).replace(/^[=]+$/gm, '').trim()
  const sections = intro ? [{ title: '说明书信息', text: intro }] : []
  headings.forEach((match, i) => {
    const start = match.index! + match[0].length
    sections.push({
      title: match[1].trim(),
      text: raw.slice(start, headings[i + 1]?.index ?? raw.length).trim(),
    })
  })
  return sections
}

export function findLeafletMatch(sections: LeafletSection[], title: string, excerpt: string) {
  const compact = (s: string) => s.replace(/\s/g, '')
  const needle = compact(excerpt)
  return sections.findIndex(s =>
    (!title || s.title === title) && !!needle && compact(s.text).includes(needle),
  )
}
