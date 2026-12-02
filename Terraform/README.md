# AWS deployment (serverless)

```
Browser ──HTTPS──► CloudFront ──┬── /*      ► S3 (static Next.js export, private)
                                └── /api/*  ► Lambda function URL (FastAPI + LangGraph, streamed answers)
                                                 │            │                    │
                       Aurora Serverless v2 ◄────┘            │ Gemini (main),     │ traces, only when on
                       PostgreSQL 17 + pgvector               │ Bedrock (backup)   ▼
                       (pauses when idle, TLS only)           ▼            CloudFront ► Langfuse on EC2
```

| File | What it creates |
|---|---|
| `backend.tf` | ECR repository, the backend Lambda (container image, 1 GB, at most 10 at once), its public URL with streaming, its role and logs |
| `database.tf` | Aurora PostgreSQL 17 Serverless v2, 0 to 2 ACUs, pauses after 10 idle minutes, TLS required |
| `frontend.tf` | S3 bucket and CloudFront: pages, `/api/*` to the Lambda, and the cross-origin isolation headers voice needs |
| `langfuse.tf` | Optional self-hosted Langfuse on one EC2 machine behind its own HTTPS CloudFront, with an on/off switch |
| `network.tf` | A small VPC for the database and Langfuse (no NAT gateway) |
| `github/` | One-time setup: S3 bucket for the shared Terraform state, and the role GitHub Actions uses (no stored keys) |

## Why this shape

- **Pay for use.** Lambda and Aurora Serverless cost nothing while nobody is chatting. The price is a slower
  first request after a quiet period: about 5 s to start the Lambda, about 15 s more if the database was paused.
- **Backup model on another provider.** The agent runs on Gemini; if Gemini fails, `gpt-oss-120b` on Bedrock
  answers (no key: the Lambda's role). It scored lower as the main model (20/29 vs 29/29), so it is only the backup.
- **No NAT gateway.** The Lambda is not in the VPC, so it reaches Gemini, Bedrock and SSM directly. The cost of
  that choice: the database must accept connections from outside the VPC. It requires TLS and a 32-character
  random password; to make it fully private, put the Lambda in the VPC and add a NAT gateway (~$32/month).
- **One origin.** CloudFront serves the pages and `/api/*`, so the session cookie is first-party. CloudFront adds
  a secret header; the backend answers nothing without it, so the Lambda URL can't be used around the CDN.
- **State in the database.** Several Lambda instances may run at once, so everything shared lives in PostgreSQL:
  sessions, rate limits, the one-reply-at-a-time lock, chaos switches, agent memory.
- **Demo data on first start.** An empty database is filled by the first backend instance (`SEED_IF_EMPTY`).
- **Langfuse only when needed.** `langfuse.ps1 on` starts the machine and flips an SSM parameter the backend
  checks; `off` does the reverse. With it off the app works normally and nothing waits on Langfuse.

## Deploy, update, Langfuse, destroy

```powershell
$env:AWS_PROFILE = "customer-support"        # the deploy user's CLI profile
$env:TF_VAR_llm_api_key = "your-gemini-key"  # for this terminal only
.\deploy.ps1               # first time: everything (shows the plan, waits for "yes")
.\deploy.ps1 -SkipInfra    # after code changes
.\langfuse.ps1 on | off | status
.\destroy.ps1              # delete everything
```

Step by step, with checks: [../GUIDE.md](../GUIDE.md), section 3.

## Cost (us-east-1, approximate)

| Piece | Idle (nobody using it) | While in use |
|---|---|---|
| Lambda | $0 | about $0.0002 per answer |
| Aurora Serverless v2 | ~$1-2 storage, $0 compute when paused | ~$0.12 per ACU-hour (0.5-2 ACUs) |
| Aurora public IPv4 address | ~$3.60 | |
| Langfuse EC2 `t3.large` | ~$2.40 disk + ~$3.60 address when stopped | ~$0.08 per hour when on |
| CloudFront, S3, ECR, logs | under $1 | |
| **Total** | **about $10-12 a month** | plus Gemini (~$0.003 per answer, capped at $5 a day) |

## Known limits (demo, not production)

- The database is reachable from the internet (TLS and a strong password only); see "No NAT gateway" above.
- The first request after a quiet period is slow (Lambda start, database resume).
- Generated secrets are in the Terraform state and the Lambda's environment; keep the state private.
- Langfuse's disk is the only copy of its traces: stopping keeps them, `destroy` deletes them.
