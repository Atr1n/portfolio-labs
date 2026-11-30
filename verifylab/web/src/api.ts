export const statuses = ["review", "verified", "flagged", "approved", "rejected"] as const;
export type Status = (typeof statuses)[number];
export type Decision = "approved" | "rejected";

export const statusLabel: Record<Status, string> = {
  review: "Needs review",
  verified: "Verified",
  flagged: "Flagged",
  approved: "Approved",
  rejected: "Rejected",
};

export const reasonLabel = {
  checks_passed: "Both checks passed",
  face_mismatch: "Faces do not match",
  presentation_risk: "Presentation risk",
  match_uncertain: "Inconclusive face match",
  liveness_uncertain: "Inconclusive liveness",
};

export type Case = {
  id: string;
  reference: string;
  created_at: string;
  status: Status;
  reason: keyof typeof reasonLabel;
  version: number;
  sample: boolean;
  signals: {
    similarity: number;
    liveness: number;
    latency_ms: number;
    model_version: string;
  };
};

export type CaseDetail = Case & {
  events: { occurred_at: string; status: Status; actor: string; note: string | null }[];
};

export type CasePage = {
  cases: Case[];
  counts: Record<Status, number>;
  total: number;
};

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch("/api" + path, {
    ...options,
    headers: options.body
      ? { "Content-Type": "application/json", "X-VerifyLab-Request": "1" }
      : undefined,
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new ApiError(
      typeof error?.detail === "string" ? error.detail : "The request failed. Try again.",
      response.status,
    );
  }
  return response.json();
}

export function message(error: unknown): string {
  return error instanceof Error ? error.message : "The request failed. Try again.";
}
