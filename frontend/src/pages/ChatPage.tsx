import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { askQuery, clearToken, getCurrentUser } from "../api/client";
import type { ChatMessage, User } from "../types";
import CitationTab from "../components/CitationTab";
import ConfidenceBadge from "../components/ConfidenceBadge";

function renderAnswerWithMarkers(text: string): string {
  // Citation markers [1], [2] are already part of the LLM's plain-text
  // answer; we just lightly style them here rather than re-parsing into
  // JSX, since exact placement inside sentences matters for legal text.
  return text;
}

export default function ChatPage() {
  const [user, setUser] = useState<User | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();

  useEffect(() => {
    getCurrentUser()
      .then(setUser)
      .catch(() => {
        clearToken();
        navigate("/login");
      });
  }, [navigate]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages]);

  async function handleSend() {
    const query = input.trim();
    if (!query || sending) return;

    const userMessage: ChatMessage = { id: crypto.randomUUID(), role: "user", text: query };
    const pendingId = crypto.randomUUID();
    setMessages((prev) => [
      ...prev,
      userMessage,
      { id: pendingId, role: "assistant", text: "Searching matter documents…", pending: true },
    ]);
    setInput("");
    setSending(true);

    try {
      const response = await askQuery(query);
      setMessages((prev) =>
        prev.map((m) =>
          m.id === pendingId
            ? {
                id: pendingId,
                role: "assistant",
                text: response.answer,
                citations: response.citations,
                confidenceFlag: response.confidence_flag,
              }
            : m
        )
      );
    } catch (e) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === pendingId
            ? {
                id: pendingId,
                role: "assistant",
                text: e instanceof Error ? `Error: ${e.message}` : "Something went wrong.",
              }
            : m
        )
      );
    } finally {
      setSending(false);
    }
  }

  function handleLogout() {
    clearToken();
    navigate("/login");
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", background: "var(--color-paper)" }}>
      <header
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "0.9rem 1.5rem",
          borderBottom: "1px solid var(--color-paper-line)",
          background: "var(--color-paper-raised)",
        }}
      >
        <div style={{ display: "flex", alignItems: "baseline", gap: "0.6rem" }}>
          <span style={{ fontFamily: "var(--font-display)", fontSize: "1.15rem", color: "var(--color-ink)" }}>
            Matter Research
          </span>
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: "0.68rem",
              color: "var(--color-brass)",
              letterSpacing: "0.06em",
            }}
          >
            INTERNAL — PHASE 1 DEMO
          </span>
        </div>
        {user && (
          <div style={{ display: "flex", alignItems: "center", gap: "0.9rem" }}>
            <div style={{ textAlign: "right" }}>
              <div style={{ fontSize: "0.85rem", fontWeight: 600 }}>{user.name}</div>
              <div style={{ fontSize: "0.72rem", color: "var(--color-charcoal-soft)" }}>
                {user.role} · {user.authorized_matter_ids.length} matter
                {user.authorized_matter_ids.length === 1 ? "" : "s"} accessible
              </div>
            </div>
            <button
              onClick={handleLogout}
              style={{
                background: "transparent",
                border: "1px solid var(--color-paper-line)",
                borderRadius: "var(--radius-sm)",
                padding: "0.4rem 0.7rem",
                fontSize: "0.8rem",
                cursor: "pointer",
                color: "var(--color-charcoal-soft)",
              }}
            >
              Sign out
            </button>
          </div>
        )}
      </header>

      <div ref={scrollRef} style={{ flex: 1, overflowY: "auto", padding: "1.5rem" }}>
        <div style={{ maxWidth: "720px", margin: "0 auto", display: "flex", flexDirection: "column", gap: "1.1rem" }}>
          {messages.length === 0 && (
            <div
              style={{
                textAlign: "center",
                color: "var(--color-charcoal-soft)",
                marginTop: "3rem",
                fontSize: "0.92rem",
              }}
            >
              <p style={{ fontFamily: "var(--font-display)", fontSize: "1.15rem", color: "var(--color-ink)" }}>
                Ask a question about your accessible matters.
              </p>
              <p>
                Try: "What is the cap on liability for a data breach under the Acme NDA?"
              </p>
            </div>
          )}

          {messages.map((m) => (
            <div key={m.id} style={{ display: "flex", justifyContent: m.role === "user" ? "flex-end" : "flex-start" }}>
              <div style={{ maxWidth: "85%", display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                <div
                  style={{
                    background: m.role === "user" ? "var(--color-ink)" : "var(--color-paper-raised)",
                    color: m.role === "user" ? "var(--color-paper)" : "var(--color-charcoal)",
                    border: m.role === "assistant" ? "1px solid var(--color-paper-line)" : "none",
                    borderRadius: "var(--radius-md)",
                    padding: "0.8rem 1rem",
                    fontSize: "0.92rem",
                    lineHeight: 1.55,
                    fontStyle: m.pending ? "italic" : "normal",
                    opacity: m.pending ? 0.7 : 1,
                  }}
                >
                  {renderAnswerWithMarkers(m.text)}
                </div>

                {m.confidenceFlag && <ConfidenceBadge flag={m.confidenceFlag} />}

                {m.citations && m.citations.length > 0 && (
                  <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
                    {m.citations.map((c, i) => (
                      <CitationTab key={c.chunk_id} citation={c} index={i + 1} />
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div style={{ borderTop: "1px solid var(--color-paper-line)", padding: "1rem 1.5rem", background: "var(--color-paper-raised)" }}>
        <div style={{ maxWidth: "720px", margin: "0 auto", display: "flex", gap: "0.6rem" }}>
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") handleSend();
            }}
            placeholder="Ask about a contract, clause, or matter…"
            style={{
              flex: 1,
              border: "1px solid var(--color-paper-line)",
              borderRadius: "var(--radius-sm)",
              padding: "0.7rem 0.9rem",
              fontSize: "0.92rem",
              fontFamily: "var(--font-body)",
            }}
          />
          <button
            onClick={handleSend}
            disabled={sending || !input.trim()}
            style={{
              background: "var(--color-ink)",
              color: "var(--color-paper)",
              border: "none",
              borderRadius: "var(--radius-sm)",
              padding: "0.7rem 1.3rem",
              fontSize: "0.9rem",
              fontWeight: 600,
              cursor: sending ? "wait" : "pointer",
              opacity: sending || !input.trim() ? 0.6 : 1,
            }}
          >
            Ask
          </button>
        </div>
      </div>
    </div>
  );
}
