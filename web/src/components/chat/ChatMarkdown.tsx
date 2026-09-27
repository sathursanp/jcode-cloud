"use client";

import { useMemo, useState } from "react";

interface CodeBlockProps {
  language: string;
  code: string;
}

function CodeBlock({ language, code }: CodeBlockProps) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1400);
    } catch {
      setCopied(false);
    }
  };
  return (
    <div className="chat-code-block">
      <div className="chat-code-head">
        <span>{language || "code"}</span>
        <button type="button" onClick={() => void copy()} aria-label="Copy code block">{copied ? "Copied" : "Copy"}</button>
      </div>
      <pre><code>{code}</code></pre>
    </div>
  );
}

function PlanCard({ markdown }: { markdown: string }) {
  const [copied, setCopied] = useState(false);
  const heading = markdown.match(/^\s*#{1,3}\s+(.+?)\s*#*\s*$/m);
  const title = heading?.[1]?.trim() || "Plan";
  const body = heading ? markdown.replace(heading[0], "").trim() : markdown.trim();
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(markdown);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1400);
    } catch {
      setCopied(false);
    }
  };
  return <section className="chat-plan-card" aria-label="Plan">
    <header className="chat-plan-head">
      <span className="chat-plan-icon" aria-hidden="true">⛭</span>
      <strong>{title}</strong>
      <span className="chat-plan-badge">plan-only</span>
      <button type="button" onClick={() => void copy()} aria-label="Copy plan markdown">{copied ? "Copied" : "Copy"}</button>
    </header>
    {body ? <div className="chat-plan-body"><ChatMarkdown content={body} /></div> : null}
  </section>;
}

function InlineMarkdown({ text }: { text: string }) {
  const pattern = /(`[^`]+`|\*\*[^*]+\*\*|__[^_]+__|~~[^~]+~~|\*[^*\n]+\*|_[^_\n]+_|\[[^\]]+\]\([^\s)]+(?:\s+"[^"]*")?\))/g;
  const parts = text.split(pattern).filter(Boolean);
  return <>{parts.map((part, index) => {
    if (part.startsWith("`") && part.endsWith("`")) return <code className="chat-inline-code" key={index}>{part.slice(1, -1)}</code>;
    if ((part.startsWith("**") && part.endsWith("**")) || (part.startsWith("__") && part.endsWith("__"))) return <strong key={index}>{part.slice(2, -2)}</strong>;
    if ((part.startsWith("~~") && part.endsWith("~~"))) return <del key={index}>{part.slice(2, -2)}</del>;
    if ((part.startsWith("*") && part.endsWith("*")) || (part.startsWith("_") && part.endsWith("_"))) return <em key={index}>{part.slice(1, -1)}</em>;
    const link = part.match(/^\[([^\]]+)\]\(([^\s)]+)(?:\s+"([^"]*)")?\)$/);
    if (link) {
      const href = link[2];
      return /^https?:\/\/|^mailto:/i.test(href)
        ? <a href={href} title={link[3]} target="_blank" rel="noreferrer" key={index}>{link[1]}</a>
        : <span key={index}>{link[1]}</span>;
    }
    return <span key={index}>{part}</span>;
  })}</>;
}

function isBlockStart(lines: string[], index: number): boolean {
  const line = lines[index] ?? "";
  return /^\s*```/.test(line) || /^#{1,6}\s+/.test(line) || /^\s*>/.test(line) || /^\s*[-*+]\s+/.test(line) || /^\s*\d+[.)]\s+/.test(line) || /^\s*(?:---+|___+|\*\*\*+)\s*$/.test(line) || (line.includes("|") && /^\s*\|?\s*:?-{3,}/.test(lines[index + 1] ?? ""));
}

export function ChatMarkdown({ content }: { content: string }) {
  const blocks = useMemo(() => parseBlocks(content), [content]);
  return <div className="chat-markdown">{blocks.map((block, index) => <MarkdownBlock block={block} key={`${block.type}-${index}`} />)}</div>;
}

type MarkdownBlockData =
  | { type: "code"; language: string; text: string }
  | { type: "heading"; level: number; text: string }
  | { type: "paragraph"; text: string }
  | { type: "quote"; text: string }
  | { type: "list"; ordered: boolean; items: string[] }
  | { type: "table"; rows: string[][] }
  | { type: "rule" };

function parseBlocks(content: string): MarkdownBlockData[] {
  const lines = content.replace(/\r\n?/g, "\n").split("\n");
  const blocks: MarkdownBlockData[] = [];
  let index = 0;
  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) { index += 1; continue; }
    const fence = line.match(/^\s*```\s*([\w+#.-]*)/);
    if (fence) {
      index += 1;
      const code: string[] = [];
      while (index < lines.length && !/^\s*```/.test(lines[index])) code.push(lines[index++]);
      if (index < lines.length) index += 1;
      blocks.push({ type: "code", language: fence[1], text: code.join("\n") });
      continue;
    }
    const heading = line.match(/^\s*(#{1,6})\s+(.+?)\s*#*\s*$/);
    if (heading) { blocks.push({ type: "heading", level: heading[1].length, text: heading[2] }); index += 1; continue; }
    if (/^\s*(?:---+|___+|\*\*\*+)\s*$/.test(line)) { blocks.push({ type: "rule" }); index += 1; continue; }
    if (line.includes("|") && /^\s*\|?\s*:?-{3,}/.test(lines[index + 1] ?? "")) {
      const rows = [splitTableRow(line)];
      index += 2;
      while (index < lines.length && lines[index].includes("|")) rows.push(splitTableRow(lines[index++]));
      blocks.push({ type: "table", rows });
      continue;
    }
    if (/^\s*>/.test(line)) {
      const quote: string[] = [];
      while (index < lines.length && /^\s*>/.test(lines[index])) quote.push(lines[index++].replace(/^\s*>\s?/, ""));
      blocks.push({ type: "quote", text: quote.join("\n") });
      continue;
    }
    const ordered = /^\s*\d+[.)]\s+/.test(line);
    if (ordered || /^\s*[-*+]\s+/.test(line)) {
      const items: string[] = [];
      while (index < lines.length && (ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*+]\s+/).test(lines[index])) {
        items.push(lines[index++].replace(ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*+]\s+/, ""));
      }
      blocks.push({ type: "list", ordered, items });
      continue;
    }
    const paragraph: string[] = [];
    while (index < lines.length && lines[index].trim() && !isBlockStart(lines, index)) paragraph.push(lines[index++].trim());
    if (paragraph.length) blocks.push({ type: "paragraph", text: paragraph.join(" ") });
    else index += 1;
  }
  return blocks;
}

function splitTableRow(line: string): string[] {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
}

function MarkdownBlock({ block }: { block: MarkdownBlockData }) {
  if (block.type === "code") return block.language.toLowerCase() === "plan" ? <PlanCard markdown={block.text} /> : <CodeBlock language={block.language} code={block.text} />;
  if (block.type === "heading") {
    const text = <InlineMarkdown text={block.text} />;
    if (block.level <= 2) return <h2>{text}</h2>;
    if (block.level === 3) return <h3>{text}</h3>;
    return <h4>{text}</h4>;
  }
  if (block.type === "paragraph") return <p><InlineMarkdown text={block.text} /></p>;
  if (block.type === "quote") return <blockquote><InlineMarkdown text={block.text} /></blockquote>;
  if (block.type === "rule") return <hr />;
  if (block.type === "list") {
    const List = block.ordered ? "ol" : "ul";
    return <List>{block.items.map((item, index) => <li key={index}><InlineMarkdown text={item} /></li>)}</List>;
  }
  const [head, ...rows] = block.rows;
  return <div className="chat-table-wrap"><table><thead><tr>{head?.map((cell, index) => <th key={index}><InlineMarkdown text={cell} /></th>)}</tr></thead><tbody>{rows.map((row, rowIndex) => <tr key={rowIndex}>{head?.map((_, columnIndex) => <td key={columnIndex}><InlineMarkdown text={row[columnIndex] ?? ""} /></td>)}</tr>)}</tbody></table></div>;
}
