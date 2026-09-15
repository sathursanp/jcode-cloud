import type { ReactNode } from "react";

const CODE_MARKER_PREFIX = "\u0000brain-code:";
const TAG_MARKER_PREFIX = "\u0000brain-tag:";
const MARKER_SUFFIX = "\u0000";

export interface ReaderProps {
  content: string;
  path: string;
}

export function resolveWikilinkPath(target: string, currentPath: string): string {
  const rawTarget = target.trim().replace(/^\.?\//, "").replace(/^\/+/, "");
  const base = currentPath.split("/").slice(0, -1);
  const segments = [...base, ...rawTarget.split("/")];
  const normalized: string[] = [];

  segments.forEach((segment) => {
    if (!segment || segment === ".") return;
    if (segment === "..") {
      normalized.pop();
      return;
    }
    normalized.push(segment);
  });

  const path = normalized.join("/");
  return path.toLowerCase().endsWith(".md") ? path : `${path}.md`;
}

export function preprocessBrainMarkdown(content: string, currentPath: string): string {
  const codeBlocks: string[] = [];
  let markdown = content.replace(/```[^\n]*\n[\s\S]*?```/g, (block) => {
    const marker = `${CODE_MARKER_PREFIX}${codeBlocks.length}${MARKER_SUFFIX}`;
    codeBlocks.push(block);
    return marker;
  });

  markdown = markdown.replace(/\[\[([^\]|]+?)(?:\|([^\]]+))?\]\]/g, (_, target: string, alias?: string) => {
    const resolvedPath = resolveWikilinkPath(target, currentPath);
    const href = `/brain?path=${encodeURIComponent(resolvedPath)}`;
    return `[${alias?.trim() || target.trim()}](${href})`;
  });

  markdown = markdown.replace(/(^|[\s([{"'])#([a-zA-Z0-9][a-zA-Z0-9_/-]*)/g, (_, prefix: string, tag: string) => {
    return `${prefix}${TAG_MARKER_PREFIX}${tag}${MARKER_SUFFIX}`;
  });

  return markdown.replace(new RegExp(`${CODE_MARKER_PREFIX}(\\d+)${MARKER_SUFFIX}`, "g"), (_, index: string) => {
    return codeBlocks[Number(index)] ?? "";
  });
}

export function Reader({ content, path }: ReaderProps) {
  return <article className="brain-reader">{renderBlocks(preprocessBrainMarkdown(content, path))}</article>;
}

function renderBlocks(markdown: string): ReactNode[] {
  const lines = markdown.replace(/\r\n?/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) {
      index += 1;
      continue;
    }

    const fence = line.match(/^```([^\s]*)\s*$/);
    if (fence) {
      const code: string[] = [];
      index += 1;
      while (index < lines.length && !/^```\s*$/.test(lines[index])) {
        code.push(lines[index]);
        index += 1;
      }
      if (index < lines.length) index += 1;
      blocks.push(
        <pre className="brain-code-block" key={`code-${blocks.length}`}>
          <code className={fence[1] ? `language-${fence[1]}` : undefined}>{code.join("\n")}</code>
        </pre>,
      );
      continue;
    }

    const heading = line.match(/^(#{1,4})\s+(.+)$/);
    if (heading) {
      const Heading = `h${heading[1].length}` as "h1" | "h2" | "h3" | "h4";
      blocks.push(<Heading key={`heading-${blocks.length}`}>{renderInline(heading[2])}</Heading>);
      index += 1;
      continue;
    }

    const unordered = line.match(/^\s*[-*+]\s+(.+)$/);
    if (unordered) {
      const items: string[] = [];
      while (index < lines.length) {
        const item = lines[index].match(/^\s*[-*+]\s+(.+)$/);
        if (!item) break;
        items.push(item[1]);
        index += 1;
      }
      blocks.push(
        <ul key={`ul-${blocks.length}`}>
          {items.map((item, itemIndex) => <li key={`ul-${blocks.length}-${itemIndex}`}>{renderInline(item)}</li>)}
        </ul>,
      );
      continue;
    }

    const ordered = line.match(/^\s*\d+[.)]\s+(.+)$/);
    if (ordered) {
      const items: string[] = [];
      while (index < lines.length) {
        const item = lines[index].match(/^\s*\d+[.)]\s+(.+)$/);
        if (!item) break;
        items.push(item[1]);
        index += 1;
      }
      blocks.push(
        <ol key={`ol-${blocks.length}`}>
          {items.map((item, itemIndex) => <li key={`ol-${blocks.length}-${itemIndex}`}>{renderInline(item)}</li>)}
        </ol>,
      );
      continue;
    }

    const paragraph: string[] = [line];
    index += 1;
    while (index < lines.length && lines[index].trim()) {
      if (/^(#{1,4})\s+/.test(lines[index]) || /^```/.test(lines[index]) || /^\s*[-*+]\s+/.test(lines[index]) || /^\s*\d+[.)]\s+/.test(lines[index])) break;
      paragraph.push(lines[index]);
      index += 1;
    }
    blocks.push(
      <p key={`paragraph-${blocks.length}`}>
        {paragraph.flatMap((part, partIndex) => partIndex ? [<br key={`br-${partIndex}`} />, ...renderInline(part)] : renderInline(part))}
      </p>,
    );
  }

  return blocks;
}

function renderInline(text: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let index = 0;

  while (index < text.length) {
    if (text.startsWith(TAG_MARKER_PREFIX, index)) {
      const end = text.indexOf(MARKER_SUFFIX, index + TAG_MARKER_PREFIX.length);
      if (end !== -1) {
        const tag = text.slice(index + TAG_MARKER_PREFIX.length, end);
        nodes.push(<span className="brain-tag-chip" key={`tag-${index}`}>#{tag}</span>);
        index = end + MARKER_SUFFIX.length;
        continue;
      }
    }

    if (text[index] === "`") {
      const end = text.indexOf("`", index + 1);
      if (end !== -1) {
        nodes.push(<code className="brain-inline-code" key={`inline-code-${index}`}>{text.slice(index + 1, end)}</code>);
        index = end + 1;
        continue;
      }
    }

    if (text.startsWith("**", index) || text.startsWith("__", index)) {
      const marker = text.slice(index, index + 2);
      const end = text.indexOf(marker, index + 2);
      if (end !== -1) {
        nodes.push(<strong key={`strong-${index}`}>{renderInline(text.slice(index + 2, end))}</strong>);
        index = end + 2;
        continue;
      }
    }

    if (text[index] === "*" || text[index] === "_") {
      const marker = text[index];
      const end = text.indexOf(marker, index + 1);
      if (end > index + 1) {
        nodes.push(<em key={`em-${index}`}>{renderInline(text.slice(index + 1, end))}</em>);
        index = end + 1;
        continue;
      }
    }

    if (text[index] === "[") {
      const labelEnd = text.indexOf("](", index + 1);
      const hrefEnd = labelEnd === -1 ? -1 : text.indexOf(")", labelEnd + 2);
      if (labelEnd !== -1 && hrefEnd !== -1) {
        const label = text.slice(index + 1, labelEnd);
        const href = text.slice(labelEnd + 2, hrefEnd);
        nodes.push(
          <a href={safeHref(href)} key={`link-${index}`} rel={href.startsWith("http") ? "noreferrer" : undefined} target={href.startsWith("http") ? "_blank" : undefined}>
            {renderInline(label)}
          </a>,
        );
        index = hrefEnd + 1;
        continue;
      }
    }

    const next = nextInlineMarker(text, index + 1);
    nodes.push(text.slice(index, next));
    index = next;
  }

  return nodes;
}

function nextInlineMarker(text: string, start: number): number {
  const positions = [
    text.indexOf(TAG_MARKER_PREFIX, start),
    text.indexOf("`", start),
    text.indexOf("**", start),
    text.indexOf("__", start),
    text.indexOf("*", start),
    text.indexOf("_", start),
    text.indexOf("[", start),
  ].filter((position) => position !== -1);
  return positions.length ? Math.min(...positions) : text.length;
}

function safeHref(href: string): string {
  return /^(?:\/|https?:\/\/|mailto:|#)/i.test(href) ? href : "#";
}
