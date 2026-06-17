import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { login } from "../api/client";

const DEMO_USERS = [
  { id: "partner_jane", label: "Jane Tan", sub: "Partner — full matter access" },
  { id: "associate_raj", label: "Raj Kumar", sub: "Associate — Matter 001 only" },
  { id: "paralegal_amy", label: "Amy Lim", sub: "Paralegal — Matter 001, internal only" },
];

export default function LoginPage() {
  const [error, setError] = useState<string | null>(null);
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const navigate = useNavigate();

  async function handleLogin(userId: string) {
    setError(null);
    setLoadingId(userId);
    try {
      await login(userId);
      navigate("/");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Login failed");
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <div
      style={{
        minHeight: "100%",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "var(--color-ink)",
        padding: "2rem",
      }}
    >
      <div
        style={{
          background: "var(--color-paper-raised)",
          borderRadius: "var(--radius-md)",
          padding: "2.5rem",
          width: "100%",
          maxWidth: "420px",
          boxShadow: "0 24px 60px rgba(0,0,0,0.35)",
        }}
      >
        <div style={{ marginBottom: "1.75rem" }}>
          <div
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: "0.7rem",
              letterSpacing: "0.12em",
              color: "var(--color-brass)",
              textTransform: "uppercase",
              marginBottom: "0.4rem",
            }}
          >
            Matter Research
          </div>
          <h1
            style={{
              fontFamily: "var(--font-display)",
              fontSize: "1.6rem",
              margin: 0,
              color: "var(--color-ink)",
            }}
          >
            Sign in to continue
          </h1>
          <p style={{ color: "var(--color-charcoal-soft)", fontSize: "0.9rem", marginTop: "0.5rem" }}>
            Phase 1 demo directory — select a role to see how access scoping changes what's
            retrievable.
          </p>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
          {DEMO_USERS.map((u) => (
            <button
              key={u.id}
              onClick={() => handleLogin(u.id)}
              disabled={loadingId !== null}
              style={{
                textAlign: "left",
                border: "1px solid var(--color-paper-line)",
                borderRadius: "var(--radius-sm)",
                background: loadingId === u.id ? "var(--color-brass-light)" : "transparent",
                padding: "0.85rem 1rem",
                cursor: loadingId ? "wait" : "pointer",
                transition: "background 120ms ease",
              }}
              onMouseEnter={(e) => {
                if (!loadingId) e.currentTarget.style.background = "var(--color-paper)";
              }}
              onMouseLeave={(e) => {
                if (loadingId !== u.id) e.currentTarget.style.background = "transparent";
              }}
            >
              <div style={{ fontWeight: 600, fontSize: "0.95rem" }}>{u.label}</div>
              <div style={{ fontSize: "0.8rem", color: "var(--color-charcoal-soft)" }}>{u.sub}</div>
            </button>
          ))}
        </div>

        {error && (
          <div
            style={{
              marginTop: "1rem",
              color: "var(--color-warn)",
              background: "var(--color-warn-bg)",
              borderRadius: "var(--radius-sm)",
              padding: "0.6rem 0.8rem",
              fontSize: "0.85rem",
            }}
          >
            {error}
          </div>
        )}
      </div>
    </div>
  );
}
