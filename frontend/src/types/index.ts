// Mirrors backend/app/core/models.py -- kept in sync manually for now.
// If this project grows, generating these from the FastAPI OpenAPI
// schema (openapi-typescript) would remove the manual-sync risk.

export type ConfidentialityLevel = "public" | "internal" | "confidential" | "privileged";

export type UserRole = "partner" | "associate" | "paralegal" | "admin";

export interface User {
  user_id: string;
  name: string;
  role: UserRole;
  authorized_matter_ids: string[];
  max_confidentiality: ConfidentialityLevel;
}

export interface Citation {
  document_id: string;
  document_title: string;
  chunk_id: string;
  section_path: string | null;
  excerpt: string;
  is_visual_exhibit: boolean;
}

export type ConfidenceFlag = "ok" | "low_support" | "no_relevant_context";

export interface QueryResponse {
  answer: string;
  citations: Citation[];
  confidence_flag: ConfidenceFlag;
  retrieved_chunk_count: number;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  citations?: Citation[];
  confidenceFlag?: ConfidenceFlag;
  pending?: boolean;
}
