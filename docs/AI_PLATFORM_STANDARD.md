# RTEQ OS — mandatory AI dependency and gateway standard

Version 1.0 · 2026-10-11 (workspace UTC) · **Mandatory for every existing and future AI-connected module.**

## 1. Architectural principle

RTEQ AI is an integrated platform service, branded **RTEQ AI Assistant**, not an embedded ChatGPT account/window and not a model with direct database access. Structured, authorized, current and explicitly verified operational data is the foundation. Filled fields, free-text claims, registration, a model's confidence, or a readiness percentage do not constitute verification or permission.

Every module must provide:

1. Structured entities, versioning, typed validation and explicit customer/organization relationships.
2. Controlled internal APIs (authenticated application interfaces, **not publicly accessible database APIs**).
3. Action permissions, field projections, customer/dealer/technician scope and explicit deny handling.
4. Domain events and durable per-consumer processing state.
5. Auditable reads where sensitive and audited writes/approvals, with correlation identifiers.
6. A registered AI connector contract with reads, writes, permissions and events.
7. Explicit capability status: implemented, partial or reserved. Reserved operations fail closed; they do not return fabricated success.
8. Expansion hooks that do not require changing customer IDs, redesigning entity relationships or replacing the gateway API.

This standard is part of the platform acceptance checklist. A module cannot be described as AI-ready merely because a collection or navigation link exists.

## 2. Approved scope of this internal iteration

User selected the **AI foundation + Knowledge/Support Assistant**: approved-knowledge RAG, scoped verified account/tool/license checks, current ticket/file/wallet read projections, completeness/readiness, and **customer-confirmed** support escalation. No initial fine-tuning.

Technician auto-assignment, notifications, tasks, remote permission automation, sales/marketing/business AI and financial analytics remain subsequent controlled phases. TeamViewer actual connection/consent gates and all original release safeguards remain unchanged. No financial mutation, campaign sending or tuning-file modification is available to the model.

### User's provider override (authoritative)

The earlier universal-key choice was explicitly superseded:

- RTEQ owns the provider-neutral AI Gateway.
- **OpenAI is the default provider** using the owner's native API key, entered later through Settings.
- Native OpenAI Responses, Anthropic Messages, Gemini REST and OpenAI-compatible Chat Completions have separate HTTP adapters behind one gateway.
- The optional Emergent profile uses a **configured OpenAI-compatible endpoint** and its own explicitly supplied key. There is no implicit Emergent service/SDK dependency, default endpoint, universal-key reuse or fallback. A vendor-specific non-compatible Emergent endpoint is not represented as working without an adapter.
- Supported provider/model/endpoint/capability selection is data-driven through Settings. Models using supported protocols do not require application code changes. A genuinely new request/authentication protocol still requires an adapter; no claim is made that arbitrary unknown APIs magically work.
- Generation starts and remains **OFF** until a provider key/model is saved, successfully validated and explicitly enabled. No AI credentials have been requested in chat or synthesized.

The `emergentintegrations` package was removed from runtime requirements. Existing managed **object storage** credentials remain untouched because file storage is a separate integration; the AI modules never read its universal key. An earlier harmless connectivity probe using the then-authorized managed service preceded this override and is **not** evidence of a working native provider connection.

## 3. Components and boundaries

```text
Anonymous public website client
  → constrained AI public Q&A route (/api/v1/ai/public/ask)
      → shared customer-facing approved knowledge that is also published on the website
      → no customer/tool/account context, support escalation or stored chat transcript
      → bounded, origin-checked, rate-limited generation and validated citations

Authenticated customer/dealer/staff web client (future Android client)
  → RTEQ AI Gateway (/api/v1/ai)
      → current principal + selected customer/tool context
      → connector capabilities and typed, scoped repositories
      → completeness / current verification / support eligibility
      → permission-prefiltered approved knowledge + approved catalogue
      → minimized prompt with explicit evidence identifiers
      → selected validated native HTTP provider adapter
      → buffered schema/citation/link/scope/freshness validation
      → RTEQ answer, citations and human-confirmation controls
```

The model receives no database client, raw repository, session cookie, password hash, OTP/seed, provider secret, payment token/card data, private object path, arbitrary URL-fetch tool, SQL/Mongo filter or administrative tool. It cannot invoke business APIs. The public Q&A route is a constrained application endpoint, not a public database API. Anonymous visitors can retrieve only currently approved shared customer knowledge; account-specific context, internal/customer-specific knowledge and support escalation require sign-in. Public chat text is held in the browser transcript only; AI run records contain usage/status and evidence identifiers without the visitor's question or answer. Visitors are told not to enter personal, vehicle or account details.

## 4. Structured data contract

### Customer

Stable customer ID; customer type; business/legal name; VAT/tax office; country/city/address/postcode; website/industry; structured primary first/last name, email/phone/mobile; optional structured secondary contact; status and explicit support-enabled state; preferred language/channel. Relationship ownership and effective marketing rights are controlled by the existing relationship and consent model, **not editable AI flags**.

Legacy full-name text is not split automatically into verified first/last names. Structured name consistency is checked. Normal CRM intake may save incomplete records, but incomplete/changed/unverified data is exposed as such and cannot silently become trusted model context.

### Registered tools

Customer-bound stable tool ID, brand/model/serial, purchase/warranty dates, support status and technician group. IDs and relationships are server-validated. Existing `name` fields remain compatible with older screens; model identity uses explicit brand/model/serial verification, not string guesses from customer questions.

### Licenses/entitlements

Customer, optional registered tool, type/tier, dates, state and issuer. A null tool scope means customer-wide; otherwise the tool must belong to the same customer. Changing a license's tool association invalidates its verification.

**RTEQ support entitlement and manufacturer activation are different facts.** Staff-reviewed RTEQ dates/status can support an RTEQ coverage answer. Manufacturer activation remains unknown without its trusted provider evidence. A manufacturer record does not grant RTEQ paid support.

### Devices

Device ID, customer association, platform, TeamViewer ID, Host-installed and Android-linked states. Live connection status/last provider connection remain **unknown** until an authorized provider integration supplies evidence. A stored ID, Host installation, a reviewed device row or readiness percentage never authorizes remote control.

### Vehicles

Make/model/year, engine/fuel and optional VIN/plate. Vehicle information is optional when not applicable; absence is not invented as a known vehicle. The current model projection omits full VIN/plate and full tool serials; the tool serial suffix is enough for contextual identification.

## 5. Completeness, verification and readiness

- **Completeness:** syntactically valid applicable fields populated, including profile dependencies on tool/support/device registration.
- **Verification:** an authorized staff attestation bound to the current field value hash, reviewer/time/reference and expiry (default90days, configurable within1–365 at review), or trusted provider evidence where required.
- **Stale:** field value or relationship changed, attestation expired/revoked, or structured contact identity no longer matches the current contact record.
- **Provider required:** an external claim cannot be made true by ticking a staff checkbox. VAT validity uses current matching production VIES evidence; manufacturer activation and device-online claims have no enabled provider in this phase.

Staff review of an email/contact is operational verification, **not email ownership proof**. The earlier email-ownership-verification limitation remains.

Readiness policy `rteq-readiness-v1` reports Customer, Tools, Licenses, Communications, Vehicles and a separate Device inspection. The overall score is an equal-weight mean across the five applicable main dimensions (20% each; vehicles excluded if not applicable), matching the user's example concept. Tool-data completeness includes device registration fields; live provider status is not fabricated as online/offline. Required business-only fields are not required for an individual. Optional VIN/plate and secondary contact do not create artificial missing-data penalties.

**Scores do not authorize actions.** Per-operation gates independently check critical verified identity, current membership, relevant registered tool, verified active RTEQ coverage, support-enabled state and action permission. An expired license can be complete/verified data while providing no active entitlement. Partial profiles may still receive general approved knowledge, but account-specific claims use only verified projections.

## 6. Knowledge and RAG

`knowledge_articles` contains id, title, category, content, tags, language, visibility/customer scope, status, timestamps, revision and a separate content-hash-bound AI approval. Existing body fields are retained for compatibility. Existing populated or published articles are **not automatically AI-approved**.

Human flow: draft/edit → review technical accuracy/access/redaction → explicit authorized **Approve for AI** → index that exact version. Edit or withdrawal removes approval and invalidates chunks. Existing public service articles may be copied to a draft, not auto-approved. No activation instructions, license prices or manufacturer procedures are invented to populate the library.

Staff can use **Suggest a correction** on a current assistant answer to create a Knowledge Base draft linked to the originating run, answer and evidence IDs. The draft defaults to the conversation's customer-only scope when an account is selected; staff may deliberately choose shared customer or authorized internal scope. The ordinary review, redaction and **Approve for AI** process is still required before retrieval can use it. This is retrieval learning from approved content, not automatic publication, online self-training or model fine-tuning.

Anonymous website visitors may ask follow-up questions in a browser-session transcript. Retrieval is restricted in the database query to shared customer-facing articles approved for AI and published on the website, with approval/hash rechecks before the answer is released. Public questions are rate limited and origin checked; history is bounded, untrusted context and is not persisted as RTEQ chat history. Public chat cannot access customer records, internal or customer-specific articles, or create a support request. When no model provider is enabled, the knowledge-only mode returns only relevant source sentences from approved articles and directs unsupported questions to human help; it does not generate or translate content. Generative answers still require the same owner-configured, validated and explicitly enabled provider.

Retrieval v1 uses MongoDB scope/term predicates plus local BM25 ranking with Greek/English term normalization. It is real retrieval-augmented generation, **not vector embeddings or fine-tuning**. No unsupported external embedding endpoint is claimed. A vector adapter may be added later without changing the authorization contract.

Scope is applied **inside the database query before ranking/limits**. Shared customer, authorized internal and one-customer-specific knowledge have distinct scopes. Each candidate is rechecked against the current article approval/hash. Model context is minimized, bounded, credential-redacted and rebuilt for every request; previous assistant prose is not promoted into trusted facts. Prior user questions remain untrusted context within the same immutable customer/tool conversation.

Output is buffered until JSON schema, evidence IDs, link allowlist, live principal, source approval, data hash and provider revision checks pass. Only then does the gateway emit answer text/citations. Unknown citations or stale sources fail closed. Revoked/stale historical answers are suppressed on retrieval. These controls reduce risk; they are **not a claim that semantic hallucination is mathematically impossible**. Live-model evaluation against genuine approved procedures remains required before release.

## 7. Connector standard and future bridge

Every connector descriptor includes `id`, `version`, `state`, `read`, `write`, `permissions`, `events`; reserved/prohibited operations are separately declared. Common reads use `/api/v1/ai/connectors/{connector}/read/{operation}` with an authenticated explicit customer context when applicable and a typed result envelope: connector, operation, version, customer_id, availability, minimized data, missing fields, timestamp.

| Connector | Current supported boundary | Reserved / prohibited |
|---|---|---|
| Knowledge | Approved search and scoped citation reading | No self-training or automatic publication |
| CRM | Verified customer/tool/license/vehicle projections and readiness | Create notes/tasks reserved |
| Support | Scoped ticket status; explicit customer-confirmed creation through existing support service | Assignment/status change/closure automation reserved |
| Accounting | Scoped token-wallet read only after ledger/cache reconciliation | Invoice/payment/financial analytics reserved; financial mutation prohibited |
| File Services | Scoped order status | AI order creation reserved; tuning-file modification, capture/delivery prohibited |
| Website | Reviewed published catalogue retrieval | No model-driven publishing or checkout |
| Marketing | Effective consent/relationship permissions | Results reserved; campaign launch/consent grant prohibited |
| Communication | Contract reserved | Message reading/drafting/notifications require separate implementation/policy |
| TeamViewer | Contract reserved; no AI connection access | Permission requests/technician notification later; no automatic remote start |
| Inventory, HR, Future | Versioned contract reserved | No fabricated data or success responses |

Future module delivery adds its typed adapter, scope tests and event producers/consumers to this registry. The gateway route/envelope, customer identity model, approval checks and action confirmation protocol remain stable. New business capabilities still require implementation and validation—reserving an interface is not implementing its module.

## 8. Events, not background data scanning

Customer creation/updates, registry/license changes, verification changes, support events and consent changes produce durable outbox events. AI's bounded consumer updates the customer-context version. Knowledge approval/update/withdrawal triggers exact-version index rebuilding/removal. Per-consumer status does not claim email/push has been delivered.

There is no database-polling loop, background model scan, unattended inference or automatic token spend. Readiness is computed with targeted current-customer queries when requested. Time-based expiry is evaluated at read/action time; future scheduled expiry-event producers must use the platform's approved scheduler and are not claimed operational here. Heavy workflows/retries/notifications remain later-phase implementations.

## 9. Human-confirmed escalation

1. Assistant request has an immutable authorized customer/tool conversation.
2. Current verified identity, selected-tool checks, verified active RTEQ support entitlement and support-enabled flag pass independently of model prose.
3. Customer reviews the subject/description and explicitly confirms.
4. Gateway invokes the existing typed ticket service with an idempotency key bound to actor/customer/run.
5. Ticket is created once, audited and its event recorded. It is **unassigned**; no technician or email/push delivery is falsely reported.

Expiry, revoked relationships, unverified fields or disabled support block a new technical escalation. A sales/renewal enquiry must not be silently used to bypass paid technical support. Remote consent and actual TeamViewer session creation remain separate existing safeguards, not a model decision.

## 10. Provider settings and credential security

`/workspace/ai/settings` is restricted to gateway administration + settings permission and a current staff MFA session. Saving/changing keys or switching/enabling providers requires current password and a fresh authenticator code. Keys are accepted over authenticated HTTPS, encrypted with the existing server-held Fernet root and stored separately from knowledge/customer data. They are never returned, placed in URLs, frontend configuration, browser storage, audit or model prompts.

Save key/model/endpoint → validation reset and active generation disabled → test exact saved credentials/model → explicit enable. Provider changes never silently fail over to another key/model. Native URLs come from server configuration; compatible endpoints must be public HTTPS, no userinfo/query/fragments/private addresses, no redirects, with DNS checks. A changed compatible endpoint requires a newly supplied key rather than forwarding an existing secret. Production egress controls are still required against network-layer/DNS-rebinding threats.

Provider adapters use `httpx` directly: OpenAI Responses, Anthropic Messages, Gemini `x-goog-api-key` headers (never key query strings), compatible Chat Completions. Protocol errors and missing usage are reported safely; missing usage is not reported as zero spend. Responses/usage are bounded and no partial invalid answer is streamed to customers. Per-user quotas, per-conversation leases, request idempotency, token/time limits and cancellation bounds apply. These are request/token limits, not a guaranteed monetary spend cap; provider billing controls remain the owner's responsibility.

See [staff and AI controls](STAFF_WORKSHOPS_AI.md) for answer modes and validation.

Current OpenAI default identifier was checked against the official [model catalogue](https://developers.openai.com/api/docs/models): **`gpt-6-astra`**. It remains editable; actual availability must be validated with the owner's key. Claude/Gemini identifiers are also editable. No native provider is declared connected simply because its adapter exists.

## 11. Mandatory acceptance gates

- Cross-customer/dealer/technician queries, citations, history and stale permissions cannot leak data.
- Completeness never automatically verifies fields; changes/revocations/expiry invalidate trust.
- Sensitive fields cannot enter provider prompts through broad record serialization.
- Only approved current knowledge is indexed/retrieved; draft/private/wrong-customer documents are excluded before retrieval.
- Unsupported connector operations and all prohibited writes fail closed.
- Ticket confirmation, current entitlement, duplicate prevention and customer/tool ownership enforced on server.
- Native provider keys remain encrypted/redacted; unconfigured/unvalidated/disabled provider never generates and never falls back to the storage/universal key.
- Native streaming protocols, errors, timeouts, output schema/citations and credential headers tested independently; no genuine provider credentials or customer records modified for QA.
- Both languages, all actor types, responsive UI and audit/event provenance validated.
- Actual provider/model quality, account retention/data region/DPA, recovery/monitoring and original financial/remote/AI-leakage launch gates signed before public release.

This is the foundational Knowledge/Support phase, not autonomous Level4 business AI or a declaration that the full RTEQ OS release is complete.
