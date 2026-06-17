import type { ConfidenceFlag } from "../types";

const CONFIG: Record<ConfidenceFlag, { label: string; color: string; bg: string }> = {
  ok: { label: "Grounded in retrieved documents", color: "var(--color-ok)", bg: "#eaf2ec" },
  low_support: {
    label: "Low support — verify against source before relying on this",
    color: "var(--color-warn)",
    bg: "var(--color-warn-bg)",
  },
  no_relevant_context: {
    label: "No relevant documents found",
    color: "var(--color-charcoal-soft)",
    bg: "var(--color-paper-line)",
  },
};

export default function ConfidenceBadge({ flag }: { flag: ConfidenceFlag }) {
  const config = CONFIG[flag];
  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: "0.4rem",
        fontSize: "0.75rem",
        color: config.color,
        background: config.bg,
        borderRadius: "var(--radius-sm)",
        padding: "0.25rem 0.6rem",
        fontWeight: 500,
      }}
    >
      <span
        style={{
          width: "6px",
          height: "6px",
          borderRadius: "50%",
          background: config.color,
          display: "inline-block",
        }}
      />
      {config.label}
    </div>
  );
}
