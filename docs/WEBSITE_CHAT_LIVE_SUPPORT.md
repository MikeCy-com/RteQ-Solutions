# RTEQ website chat and notification center

## What was built

The AI Assistant and Knowledge Base are removed from the public *navigation menu* and presented through a floating website chat in the current language (English and Greek). Those existing knowledge and AI modules remain accessible by direct URL or administration.

The widget welcomes visitors, offers four starter questions (working hours, store location, product lookup, and automotive key quotation), and collects a name plus email or phone after explicit conversation-recording consent. Approved published knowledge and the existing validated AI gateway provide evidence-based replies where supported. Unanswerable questions generate a recorded human handoff and staff notifications. Public answers never access customer-specific data or perform transactions.

For product inquiries the chatbot uses only published website products, returns the actual product URL, and records interest. Automotive key quotes collect make, model, year and a key photograph, privately stored after JPEG normalization and metadata stripping. Quotation prices are created by staff, never invented by the bot.

In **Messages → Website live chat**, authorized staff can see visitor contact details, the entire transcript, captured product details and key quote, and reply in the same thread. Super admin/admin can edit bilingual greeting text, four suggested prompts, verified hours and location. A persistent notification bell appears in staff RTEQ OS, with role-directed in-app event notifications and read status.

## Permission model

The visitor chat token is random and hashed on the server, scoped to the chat, and access is origin-verified and rate-limited. Sales reps/managers see sales and quote website chats without receiving blanket access to private customer portal messages. Support/technician users see suitable chats; assigned technical orders target their assigned technician, with managers/super admins included as appropriate. Key photographs require a staff-authenticated, role-authorized image endpoint. Visitor records and phone/email content are never included in public response metadata or notifications.

## Before launch

1. Verify private storage integration and configuration, including STORAGE_APP_NAME.
2. Set accurate hours and street address in the chat's admin settings; do not guess or auto-populate missing store details. Confirm English and Greek versions.
3. Confirm approved public knowledge articles are genuinely customer-facing and published shop products have correct slugs.
4. Approve privacy wording, consent and a GDPR-aligned data retention/deletion/export policy.
5. Test EN/EL desktop and mobile intake, unknown-answer handoff, product links, staff reply, key-photo access authorization, and role-based event notifications.
6. Run frontend and backend CI and review the pull request. The code is not automatically deployed.

## Limitations and follow-on work

This PR implements **persistent in-app** staff notifications for website chats and existing domain events. It does not yet deliver OS/browser push, mobile push, SMS or email alerts, nor does it instrument every single state transition in every module. Complete an event-by-event inventory, business-hours and on-call routing, notification preference and escalation SLAs, and retention automation before claiming universal event coverage or 24-hour staffed live chat.

Authenticated customer support requests, remote sessions and file-service orders continue to follow their existing customer-initiated permission workflows.
