export type Customer = {
  id: string;
  name: string;
  email: string;
  membership_tier: "standard" | "plus";
  permissions: string[];
};

export type Staff = { id: string; name: string; email: string; role: string };

export type Chat = { id: string; title: string; status: string; created_at: string; updated_at: string };

export type Citation = { source: string; text: string };

export type Message = {
  id: string;
  turn_no: number;
  role: "user" | "assistant" | "staff";
  modality: "chat" | "voice";
  content: string;
  citations: Citation[];
  trace_id: string | null;
  created_at: string;
};

export type PendingAction = { id: string; kind: string; summary: string; amount_cents: number; expires_at: string };

export type Verdict = { grounded: boolean | null; unsupported: string[] };

export type TraceSummary = {
  id: string;
  turn_no: number;
  status: string;
  total_ms: number | null;
  first_token_ms: number | null;
  tokens_in: number;
  tokens_out: number;
  cost_micros: number;
  verdicts: { grounding?: Verdict; chaos?: FiredFailure[] };
};

export type SentMessage = {
  role: string;
  content: string;
  tool?: string;
  tool_calls?: { name: string; args: Record<string, unknown> }[];
};

export type ModelCall = {
  role: "agent" | "judge";
  model: string;
  start_ms: number;
  ms: number;
  first_token_ms: number | null;
  tokens_in: number;
  tokens_out: number;
  cost_micros: number;
  tools_offered: string[];
  messages_sent: SentMessage[];
  response?: SentMessage;
  error?: string;
};

export type ToolCall = { tool: string; args: unknown; result?: unknown; error?: string; start_ms: number; ms: number };

export type Span = { name: string; kind: "model" | "tool"; start_ms: number; dur_ms: number; ok: boolean };

export type Trace = TraceSummary & {
  prompt_version: string;
  started_at: string;
  spans: Span[];
  llm_calls: ModelCall[];
  tool_calls: ToolCall[];
  langfuse_url: string | null;
};

export type TurnEvent =
  | { type: "turn.started"; turn_no: number; trace_id: string }
  | { type: "token"; text: string }
  | { type: "step.started"; tool: string; label: string }
  | { type: "step.completed"; tool: string; label: string; ok: boolean }
  | { type: "confirm.required"; action_id: string; summary: string }
  | { type: "ticket.created"; ticket_id: string; status: string; reply_within: string }
  | { type: "chaos"; failures: FiredFailure[] }
  | ({ type: "verification" } & Verdict)
  | { type: "answer"; text: string }
  | { type: "error"; message: string; trace_id: string }
  | { type: "turn.completed"; turn_no: number; trace_id: string; status: string; total_ms: number;
      first_token_ms: number | null; tokens_in: number; tokens_out: number; cost_micros: number };

export type Failure = { name: string; description: string; on: boolean };

/** A demo failure that fired during a turn, and how the system recovered. */
export type FiredFailure = { name: string; simulated: boolean; what: string; recovery: string };

/** Today's assistant usage for one customer. */
export type Usage = {
  since: string;
  tokens_used: number;
  token_limit: number;
  messages_used: number;
  message_limit: number;
  max_message_words: number;
  blocked: boolean;
};

export type Metrics = {
  hours: number;
  turns: number;
  escalated: number;
  failed: number;
  latency_ms: { p50: number | null; p95: number | null };
  first_token_ms: { p50: number | null; p95: number | null };
  tokens: { in: number; out: number };
  cost_usd: number;
  spend_today_usd: number;
  grounding: { checked: number; not_grounded: number };
  tool_calls: number;
  tool_failures: number;
  model_failures: number;
};

export type TicketSummary = {
  id: string;
  category: string;
  priority: string;
  status: "open" | "in_progress" | "closed";
  channel: string;
  summary: string;
  created_at: string;
  updated_at: string;
  customer_name: string;
  assignee_name: string | null;
};

export type TicketActivity = {
  kind: string;
  author_type: string;
  author_id: string | null;
  public: number;
  body: string;
  created_at: string;
};

export type TicketDetail = TicketSummary & {
  customer_email: string;
  membership_tier: string;
  order_number: string | null;
  activity: TicketActivity[];
  conversation: Message[];
};

// ---------- Desk console ----------

export type ConversationSummary = {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  customer_id: string;
  customer_name: string;
  customer_email: string;
  customer_messages: number;
  voice_messages: number;
  tokens: number;
  cost_micros: number;
  failed_turns: number;
  open_ticket: string | null;
};

export type ConversationDetail = {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  customer_id: string;
  customer_name: string;
  customer_email: string;
  membership_tier: string;
  messages: Message[];
  turns: TraceSummary[];
};

export type CustomerRow = {
  id: string;
  name: string;
  email: string;
  membership_tier: string;
  locked_until: string | null;
  chats: number;
  usage: Usage;
};

export type AuditEntry = { action: string; target: string; detail: string; created_at: string; staff_name: string };

