"use client";

import {
  autocompletion,
  type CompletionContext,
  type CompletionResult,
} from "@codemirror/autocomplete";
import {
  defaultKeymap,
  history,
  historyKeymap,
  indentWithTab,
} from "@codemirror/commands";
import { markdown } from "@codemirror/lang-markdown";
import {
  HighlightStyle,
  syntaxHighlighting,
} from "@codemirror/language";
import { Compartment, EditorState } from "@codemirror/state";
import { EditorView, keymap } from "@codemirror/view";
import { tags } from "@lezer/highlight";
import { useEffect, useRef } from "react";

export interface EditorProps {
  value: string;
  onChange: (value: string) => void;
  pages: { path: string }[];
  onSave: () => void;
  disabled?: boolean;
}

type Page = EditorProps["pages"][number];
type PagesRef = { current: EditorProps["pages"] };

const editorSyntax = HighlightStyle.define([
  { tag: tags.heading, color: "var(--brain-syntax-cyan)", fontWeight: "600" },
  { tag: tags.keyword, color: "var(--brain-syntax-keyword)" },
  { tag: tags.string, color: "var(--brain-syntax-string)" },
  { tag: tags.atom, color: "var(--brain-syntax-atom)" },
  { tag: tags.number, color: "var(--brain-syntax-number)" },
  { tag: tags.punctuation, color: "var(--brain-syntax-punctuation)" },
  { tag: tags.operator, color: "var(--brain-syntax-blue)" },
  { tag: tags.link, color: "var(--brain-syntax-blue)" },
  { tag: tags.url, color: "var(--brain-syntax-cyan)" },
  { tag: tags.monospace, color: "var(--brain-syntax-cyan)" },
  { tag: tags.comment, color: "var(--brain-syntax-punctuation)", fontStyle: "italic" },
  { tag: tags.strong, fontWeight: "600" },
  { tag: tags.emphasis, fontStyle: "italic" },
]);

const editorTheme = EditorView.theme({
  "&": {
    width: "100%",
    overflow: "hidden",
    border: "1px solid var(--line)",
    borderRadius: "12px",
    backgroundColor: "var(--panel-solid)",
    color: "var(--text)",
    fontSize: "13px",
  },
  "&.cm-focused": {
    outline: "2px solid var(--mint)",
    outlineOffset: "-2px",
  },
  ".cm-scroller": {
    minHeight: "280px",
    maxHeight: "min(68vh, 720px)",
    overflow: "auto",
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
    lineHeight: "1.65",
  },
  ".cm-content": {
    minHeight: "280px",
    padding: "18px",
    caretColor: "var(--mint)",
  },
  ".cm-line": {
    padding: "0",
  },
  ".cm-gutters": {
    borderRight: "1px solid var(--line)",
    backgroundColor: "var(--panel-solid)",
    color: "var(--faint)",
  },
  ".cm-activeLine": {
    backgroundColor: "var(--ink-soft)",
  },
  ".cm-activeLineGutter": {
    backgroundColor: "var(--ink-soft)",
    color: "var(--muted)",
  },
  ".cm-selectionBackground, ::selection": {
    backgroundColor: "var(--brain-editor-selection)",
  },
  ".cm-cursor, .cm-dropCursor": {
    borderLeftColor: "var(--mint)",
  },
  ".cm-matchingBracket": {
    outline: "1px solid var(--mint)",
    outlineOffset: "1px",
    borderRadius: "2px",
  },
  ".cm-nonmatchingBracket": {
    outline: "1px solid var(--red)",
    outlineOffset: "1px",
    borderRadius: "2px",
  },
  ".cm-tooltip": {
    border: "1px solid var(--line-strong)",
    borderRadius: "9px",
    backgroundColor: "var(--panel-elevated)",
    boxShadow: "var(--shadow-3)",
    color: "var(--text)",
  },
  ".cm-tooltip-autocomplete ul li[aria-selected]": {
    backgroundColor: "color-mix(in srgb, var(--mint) 14%, var(--panel-elevated))",
    color: "var(--text)",
  },
  ".cm-completionLabel": {
    color: "var(--text)",
  },
  ".cm-completionDetail": {
    color: "var(--muted)",
  },
});

function pageCompletionSource(
  context: CompletionContext,
  pagesRef: PagesRef,
): CompletionResult | null {
  const match = context.matchBefore(/\[\[[^\]\n]*/);
  if (!match || (match.from === match.to && !context.explicit)) return null;

  return {
    from: match.from + 2,
    options: pagesRef.current.map((page: Page) => ({
      label: page.path,
      type: "text",
      apply(view: EditorView, completion: { label: string }, from: number, to: number) {
        const afterMatch = view.state.doc.sliceString(to, to + 2);
        const closingBrackets = afterMatch.startsWith("]]") ? 2 : afterMatch.startsWith("]") ? 1 : 0;
        const inserted = `${completion.label}]]`;
        const cursor = from + inserted.length;

        view.dispatch({
          changes: { from, to: to + closingBrackets, insert: inserted },
          selection: { anchor: cursor },
        });
      },
    })),
    validFor: /^[^\]\n]*$/,
  };
}

export function Editor({ value, onChange, pages, onSave, disabled = false }: EditorProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const viewRef = useRef<EditorView | null>(null);
  const editableCompartmentRef = useRef<Compartment | null>(null);
  const onChangeRef = useRef(onChange);
  const onSaveRef = useRef(onSave);
  const pagesRef = useRef(pages);
  const valueRef = useRef(value);
  const disabledRef = useRef(disabled);
  const suppressChangeRef = useRef(false);

  onChangeRef.current = onChange;
  onSaveRef.current = onSave;
  pagesRef.current = pages;
  valueRef.current = value;
  disabledRef.current = disabled;

  useEffect(() => {
    const parent = containerRef.current;
    if (!parent) return;

    const editableCompartment = new Compartment();
    const view = new EditorView({
      state: EditorState.create({
        doc: valueRef.current,
        extensions: [
          editorTheme,
          EditorView.lineWrapping,
          EditorView.contentAttributes.of({ "aria-label": "Markdown content" }),
          editableCompartment.of([
            EditorState.readOnly.of(disabledRef.current),
            EditorView.editable.of(!disabledRef.current),
          ]),
          history(),
          markdown(),
          syntaxHighlighting(editorSyntax, { fallback: true }),
          keymap.of([
            { key: "Mod-s", run: (view) => { if (view.state.readOnly) return true; onSaveRef.current(); return true; } },
            indentWithTab,
            ...defaultKeymap,
            ...historyKeymap,
          ]),
          autocompletion({
            activateOnTyping: true,
            override: [(context) => pageCompletionSource(context, pagesRef)],
          }),
          EditorView.updateListener.of((update) => {
            if (update.docChanged && !suppressChangeRef.current) {
              onChangeRef.current(update.state.doc.toString());
            }
          }),
        ],
      }),
      parent,
    });

    view.dom.setAttribute("aria-disabled", String(disabledRef.current));
    viewRef.current = view;
    editableCompartmentRef.current = editableCompartment;

    return () => {
      view.destroy();
      if (viewRef.current === view) viewRef.current = null;
      if (editableCompartmentRef.current === editableCompartment) {
        editableCompartmentRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    const view = viewRef.current;
    if (!view || view.state.doc.toString() === value) return;

    const { anchor, head } = view.state.selection.main;
    const nextLength = value.length;
    suppressChangeRef.current = true;
    try {
      view.dispatch({
        changes: { from: 0, to: view.state.doc.length, insert: value },
        selection: {
          anchor: Math.min(anchor, nextLength),
          head: Math.min(head, nextLength),
        },
      });
    } finally {
      suppressChangeRef.current = false;
    }
  }, [value]);

  useEffect(() => {
    const view = viewRef.current;
    const editableCompartment = editableCompartmentRef.current;
    if (!view || !editableCompartment) return;

    view.dom.setAttribute("aria-disabled", String(disabled));
    view.dispatch({
      effects: editableCompartment.reconfigure([
        EditorState.readOnly.of(disabled),
        EditorView.editable.of(!disabled),
      ]),
    });
  }, [disabled]);

  return <div ref={containerRef} />;
}
