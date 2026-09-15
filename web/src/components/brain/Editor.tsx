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
  defaultHighlightStyle,
  syntaxHighlighting,
} from "@codemirror/language";
import { Compartment, EditorState } from "@codemirror/state";
import { EditorView, keymap } from "@codemirror/view";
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

const editorTheme = EditorView.theme(
  {
    "&": {
      width: "100%",
      overflow: "hidden",
      border: "1px solid rgba(131, 163, 184, 0.24)",
      borderRadius: "13px",
      backgroundColor: "#060b12",
      color: "#e7eef2",
      fontSize: "13px",
    },
    "&.cm-focused": {
      outline: "2px solid rgba(110, 199, 255, 0.58)",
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
      caretColor: "#6ec7ff",
    },
    ".cm-line": {
      padding: "0",
    },
    ".cm-gutters": {
      borderRight: "1px solid rgba(131, 163, 184, 0.16)",
      backgroundColor: "#0a1319",
      color: "#5b6f77",
    },
    ".cm-activeLine": {
      backgroundColor: "rgba(26, 58, 111, 0.22)",
    },
    ".cm-activeLineGutter": {
      backgroundColor: "rgba(26, 58, 111, 0.22)",
      color: "#3ba9f0",
    },
    ".cm-selectionBackground, ::selection": {
      backgroundColor: "rgba(59, 169, 240, 0.3)",
    },
    ".cm-cursor, .cm-dropCursor": {
      borderLeftColor: "#6ec7ff",
    },
    ".cm-tooltip": {
      border: "1px solid rgba(131, 163, 184, 0.34)",
      backgroundColor: "#0d171b",
      color: "#e7eef2",
    },
    ".cm-tooltip-autocomplete ul li[aria-selected]": {
      backgroundColor: "rgba(59, 169, 240, 0.2)",
      color: "#e7eef2",
    },
    ".cm-completionLabel": {
      color: "#e7eef2",
    },
    ".cm-completionDetail": {
      color: "#8a9ea7",
    },
  },
  { dark: true },
);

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
          syntaxHighlighting(defaultHighlightStyle, { fallback: true }),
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
