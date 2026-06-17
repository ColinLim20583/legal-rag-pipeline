import { useState } from "react";
import type { Citation } from "../types";

interface Props {
  citation: Citation;
  index: number;
}

/**
 * Renders a citation as a small "exhibit tab" -- a nod to the physical
 * sticky tabs lawyers use to flag clauses in paper contracts. Clicking
 * expands the excerpt inline rather than navigating away, since the
 * whole point is fast verification without losing the conversation.
 */
export default function CitationTab({ citation, index }: Props) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div
      style={{
        border: "1px solid var(--color-paper-line)",
        borderLeft: "3px solid var(--color-brass)",
        borderRadius: "var(--radius-sm)",
        background: "var(--color-paper-raised)",
        overflow: "hidden",
      }}
    >
      <button
        onClick={() => setExpanded((v) => !v)}
        style={{
          width: "100%",
          display: "flex",
          alignItems: "center",
          gap: "0.6rem",
          background: "transparent",
          border: "none",
          padding: "0.5rem 0.75rem",
          cursor: "pointer",
          textAlign: "left",
        }}
        aria-expanded={expanded}
      >
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: "0.7rem",
            color: "var(--color-brass)",
            background: "var(--color-brass-light)",
            borderRadius: "var(--radius-sm)",
            padding: "0.1rem 0.4rem",
            flexShrink: 0,
          }}
        >
          [{index}]
        </span>
        <span style={{ fontSize: "0.85rem", fontWeight: 600, color: "var(--color-ink)" }}>
          {citation.document_title}
        </span>
        {citation.is_visual_exhibit && (
          <span
            title="This citation is a model-generated description of a photo or visual exhibit, not extracted document text"
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: "0.65rem",
              color: "var(--color-ink-light)",
              border: "1px solid var(--color-paper-line)",
              borderRadius: "var(--radius-sm)",
              padding: "0.05rem 0.35rem",
              flexShrink: 0,
            }}
          >
            EXHIBIT
          </span>
        )}
        {citation.section_path && (
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: "0.72rem",
              color: "var(--color-charcoal-soft)",
              marginLeft: "auto",
              whiteSpace: "nowrap",
              overflow: "hidden",
              textOverflow: "ellipsis",
            }}
          >
            {citation.section_path}
          </span>
        )}
      </button>

      {expanded && (
        <div
          style={{
            borderTop: "1px solid var(--color-paper-line)",
            padding: "0.7rem 0.9rem",
            fontFamily: "var(--font-display)",
            fontSize: "0.88rem",
            lineHeight: 1.55,
            color: "var(--color-charcoal)",
            background: "var(--color-paper)",
          }}
        >
          {citation.is_visual_exhibit
            ? citation.excerpt
            : `"${citation.excerpt}${citation.excerpt.length >= 300 ? "…" : ""}"`}
        </div>
      )}
    </div>
  );
}
