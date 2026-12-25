# Instructions for Codex — NEO JARVIS

You are working on NEO JARVIS, a real multi-business software project. Treat the four PDFs in `docs/` as the approved v1.0 design baseline.

## Working style
- Explain concepts and commands clearly; the owner is learning backend engineering.
- Work in small milestones. Before a large change, state the plan and files affected.
- Prefer simple, maintainable solutions over premature abstraction or microservices.
- Do not silently change requirements or architecture. If a document appears inconsistent or unsafe, explain the conflict and ask before changing the baseline.
- After each milestone, run relevant tests and report exact results and next steps.
- Give WSL Ubuntu commands when environment setup is required.

## Architecture and safety
- Use FastAPI, Pydantic, PostgreSQL, SQLAlchemy 2.x and Alembic for the backend foundation.
- Design for workspace isolation from the beginning. Every business-owned record must be scoped to a workspace.
- Enforce authentication, authorisation, workspace scope and policy checks in backend services. Never rely on frontend checks or AI instructions as security controls.
- Never put secrets in source control. Provide `.env.example`, not a real `.env`.
- Never expose provider credentials or Supabase service-role keys to the frontend or an LLM.
- AI must only invoke registered, typed tools. The backend independently validates permissions and approval state before actions.
- No autonomous outbound messages, payments, deletions or other consequential actions without explicit policy and approval controls.
- NeoCoaching remains the source of truth for its client records. Integrate through dedicated, authenticated, scoped server-side endpoints; do not give an agent unrestricted database access.
- Do not invent external API capabilities. Verify provider requirements before implementing integrations.

## First task
Start with Milestone 1 only: backend foundation. Inspect the documents and propose a minimal repository structure and implementation plan. Do not start building agents, CRM features, integrations, messaging or frontend screens until the owner approves the next milestone.
