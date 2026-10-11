# RTEQ OS — Customer 360° Profile: Complete Implementation Requirements

Source: user-provided complete brief, recovered after the Shop/Customer 360 handoff. The requirements below are preserved verbatim. Earlier confirmed financial-posting and provider-verification gates still apply; this brief is not approval to bypass them. The separate Complete Shop Module Implementation Brief is still awaited.

## 1. Objective

Redesign and complete the Customer CRM functionality in RTEQ OS.

The customer profile must be a comprehensive management workspace where the Super Admin can manage every aspect of a customer from one dedicated page, including company information, contacts, purchased tools, update licenses, support licenses, TeamViewer access, subscriptions, file services, wallet, invoices, payments, support tickets, communications, documents, private notes, marketing permissions and activity history.

This must be a fully functional implementation connected to the real database and backend. Do not create a visual-only prototype, duplicate data structures, mock records or buttons that do not perform their advertised actions.

Before changing anything, inspect the existing frontend, backend, database schema, navigation, authentication, permissions and implemented modules. Reuse existing components and data wherever possible. Identify duplication and migration requirements before making destructive changes.

---

## 2. Correct the Customer Data Model

The most important requirement is to distinguish the following concepts.

### A. Purchased Tools

A tool is a physical or registered product purchased by a customer.

Examples:

* TOPDON Phoenix diagnostic tools.
* AutoTuner programming tools.
* Other automotive diagnostic, programming and workshop equipment.

Each purchased tool must have its own record, linked to the customer.

A customer can own multiple tools, including multiple tools of the same brand and model.

### B. Update Licenses

An update license gives the customer access to applicable software updates for a purchased tool or product.

It must be tracked independently from the physical tool.

Fields include:

* License name and type.
* Linked purchased tool.
* License or activation reference.
* Start date.
* Expiration date.
* Renewal date.
* Status: Active, Expired, Suspended, Cancelled.
* Renewal price and currency.
* Subscription or purchase reference.
* Internal notes.

### C. Support Licenses

A support license or support entitlement determines whether the customer qualifies for the relevant technical support services.

It is separate from the update license.

Fields include:

* Support plan name.
* Customer or tool association.
* Start and expiration dates.
* Support status.
* Covered support categories.
* Remote support eligibility.
* Applicable service limits or conditions.
* Renewal price.
* Renewal history.

A customer may have an active update license but an expired support license, or vice versa. The system must represent these states independently.

### D. Remote Access Information

Do not create a duplicate standalone Devices section merely to store TeamViewer IDs.

For this version, remote access information belongs inside the relevant purchased tool record.

Each tool must contain its own TeamViewer ID and remote access settings, with a clear indication of the associated Windows or Android device.

If a tool has multiple supported remote-access endpoints, allow multiple endpoint records inside that tool's Remote Access subsection. Do not create a second independent tool or duplicate the TeamViewer ID in unrelated customer records.

---

## 3. Customer Profile Layout

Create one dedicated Customer 360° workspace.

### Persistent customer header

Display:

* Customer or business name.
* Customer ID.
* Customer type: Individual or Business.
* Customer status: Active, Inactive, Suspended or Blocked.
* Relationship source: Direct RTEQ customer or dealer/reseller.
* Account manager.
* Assigned technician or default technician group.
* Primary contact.
* Country and location.
* Customer profile completeness.
* Active update-license count.
* Active support-license status.
* Registered tool count.
* File-service wallet balance.
* Outstanding invoice balance.
* Last activity timestamp.

Provide a clear status indicator and a controlled Edit Customer action.

### Quick actions

Provide actions appropriate to the signed-in user's permissions:

* Edit customer.
* Add contact.
* Add purchased tool.
* Create support ticket.
* Request remote session.
* Send email or portal message.
* Create invoice.
* Record payment.
* Add wallet tokens.
* Create file-service order.
* Upload document.
* Add private note.
* Deactivate customer.

Every action must open a functional form or workflow, validate its input, save through the backend and refresh the affected customer information.

Do not display actions the current user is not authorized to perform.

---

## 4. Customer Navigation — Remove All Duplication

There must be exactly one primary navigation entry for each customer domain.

Use the following structure:

1. Overview
2. Business & Contacts
3. Tools & Products
4. Licenses & Subscriptions
5. File Services
6. Accounting & Invoicing
7. Support
8. Remote Sessions
9. Communications
10. Vehicles
11. Documents
12. Marketing & Consent
13. Private Notes
14. Activity & Audit History
15. Customer Settings

Remove duplicate entries such as:

* Tools & Licenses.
* Devices.
* Tools & Licenses again.

The TeamViewer ID is managed within Tools & Products, not through a duplicate Devices menu.

Update licenses and support licenses are managed under Licenses & Subscriptions, with separate categories and independent status tracking.

The customer header and overview may display summaries of these records, but they must not create duplicate management screens or independent copies of the underlying data.

---

## 5. Overview

The Overview tab must provide a concise summary of the entire customer relationship.

### Summary cards

Display:

* Registered tools.
* Active update licenses.
* Active support licenses.
* Licenses expiring soon.
* Open support tickets.
* Active or queued remote sessions.
* Pending file-service orders.
* Available wallet tokens.
* Outstanding invoices.
* Total invoiced amount.
* Recent communications.

### Recent activity

Show the latest meaningful events, such as:

* Tool registered or edited.
* License renewed.
* Support ticket created.
* Remote session completed.
* File-service order delivered.
* Tokens credited or debited.
* Invoice issued or paid.
* Customer profile updated.

Every summary must be derived from the corresponding underlying records. Do not maintain independent editable counters that can become inconsistent.

---

## 6. Business & Contacts

Allow the Super Admin to manage the customer's complete business profile.

### Business fields

* Customer type.
* Trading name.
* Registered legal name.
* VAT number.
* Tax identification details where applicable.
* Country.
* State, region or district.
* City.
* Postal code.
* Street address.
* Billing address.
* Shipping address.
* Business email.
* Business telephone.
* Website.
* Internal customer reference.
* Customer source.
* Assigned account manager.
* Default technician group.
* Customer status.
* Internal description.

Support separate billing and shipping addresses.

### Contacts

One customer can have multiple contacts.

Each contact has:

* First and last name.
* Position or department.
* Email.
* Phone and mobile.
* Preferred communication language.
* Primary contact indicator.
* Billing contact indicator.
* Technical contact indicator.
* Portal access status.
* Contact-specific permissions.
* Communication preferences.

Do not require every contact to have a separate customer record.

### Customer activation

Authorized administrators can activate or deactivate customers without deleting their history.

When deactivated, apply configurable restrictions to new support requests, portal access, file-service orders and other operations. Do not automatically erase existing invoices, wallet entries, tool records or audit history.

---

## 7. Tools & Products — Complete Tool Management

This is the authoritative place to manage every purchased tool belonging to the customer.

### Tool list

Display a searchable table with:

* Brand.
* Model.
* Serial number.
* Internal tool ID.
* Purchase date.
* Warranty status.
* Update-license status.
* Support-license status.
* TeamViewer ID.
* Device platform.
* Last remote session.
* Tool status.

Support multiple tools per customer.

### Add or edit a tool

The Super Admin must be able to create and edit a tool record.

Fields:

* Customer.
* Product brand.
* Product model.
* Product SKU, where applicable.
* Serial number.
* Internal tool ID.
* Purchase date.
* Purchase reference.
* Selling company or dealer.
* Warranty start and expiration dates.
* Tool status.
* Assigned technician group.
* Internal notes.
* Related update licenses.
* Related support licenses.

Provide a product selector backed by the central product catalog. Allow authorized administrators to register a product manually when needed, with appropriate duplicate checks.

### Tool detail page or panel

Opening a tool must display:

**Product information**

* Brand, model, SKU and serial number.
* Purchase and warranty details.
* Ownership and registration history.

**Update licenses**

* Linked update licenses and their current statuses.
* Expiration dates.
* Renewal history.

**Support coverage**

* Linked support entitlement.
* Eligibility status.
* Coverage dates.
* Applicable restrictions.

**Remote access**

* TeamViewer ID.
* Platform: Windows or Android.
* Associated device name or identifier.
* Remote access configuration status.
* Last known connection information, when actually available.
* Last remote session.
* Access preparation instructions.

**History**

* Tool creation and modifications.
* License changes.
* Support sessions.
* Relevant support tickets.
* Ownership transfers.

Provide functional Edit Tool, Change Status, Assign License, View History and Remote Access actions according to permissions.

Do not claim that a TeamViewer device is online or that a connection succeeded unless the provider integration confirms it. Otherwise, show Unknown or Not Verified.

---

## 8. Licenses & Subscriptions

Create one navigation section with distinct subsections.

### A. Update Licenses

Manage licenses that permit software updates.

Actions:

* Create or register license.
* Link license to a purchased tool.
* Change permitted license details.
* Renew.
* Suspend or reactivate.
* Record cancellation.
* View history.

Prevent accidental duplicate active licenses for the same product entitlement where business rules prohibit them.

### B. Support Licenses

Manage support entitlements independently.

Actions:

* Create support entitlement.
* Assign to a customer or eligible tool.
* Set coverage period.
* Define eligible support categories.
* Configure remote-support eligibility.
* Renew.
* Suspend or reactivate.
* Cancel.
* View support usage and history.

### C. Other Subscriptions

Support recurring services that are not update licenses or support licenses.

Examples include:

* Cloud services.
* Software subscriptions.
* Other recurring technical services.

Fields:

* Subscription name.
* Provider or service.
* Customer.
* Start date.
* Renewal date.
* Billing frequency.
* Price and currency.
* Status.
* Linked invoice or order.
* Cancellation details.

Do not assume every subscription grants support access.

### Expiration alerts

Allow configurable notifications before expiration, for example 30, 14 and 7 days.

Notifications must be generated through the notification system and respect the relevant customer communication settings.

---

## 9. File Services — Customer-Specific Management

The File Services tab must contain all file-service orders belonging to the customer.

### Orders

Display:

* Order number.
* Creation date.
* Vehicle.
* ECU or TCU details.
* Requested service.
* Assigned technician.
* Token cost.
* Current status.
* Last action.
* Completion date.

Allow the administrator to open an order, inspect its history, review files, communicate with the customer, assign work and upload the completed result.

The delivered file must remain associated with the same order.

### File logs

Every meaningful action must be recorded:

* Order created.
* Original file uploaded.
* File downloaded by an authorized technician.
* Technician assigned.
* Status changed.
* Customer contacted.
* Result uploaded.
* Order completed.
* Tokens reserved, charged or refunded.

Each event should record the timestamp, actor, action, related record and relevant metadata.

Logs must not expose secrets or become editable by ordinary administrators.

---

## 10. Customer Wallet — Full Administrative Control

The wallet must be accessible from the customer profile, with financial controls governed by permissions.

The default commercial conversion is 1 EUR = 1 token, unless a separately authorized configuration defines otherwise.

### Wallet overview

Display:

* Available tokens.
* Reserved tokens.
* Total tokens credited.
* Total tokens spent.
* Total tokens refunded.
* Current balance.
* Wallet transaction history.

The balance must be derived from the wallet ledger, not edited directly.

### Add tokens

Provide an Add Tokens dialog with:

* Token amount.
* Currency amount, where applicable.
* Conversion rate applied.
* Payment source.
* Payment method.
* Payment reference.
* Transaction date.
* Reason.
* Internal notes.
* Administrator performing the operation.

Payment source and payment method must be separate fields.

Example payment sources:

* Direct customer payment.
* Dealer or reseller.
* Internal adjustment.
* Promotional credit.
* Refund reversal.

Example payment methods:

* Bank transfer.
* Cash.
* Card.
* Online payment provider.
* Other.

### Invoice decision

When crediting tokens, let the authorized administrator choose:

* Create an invoice.
* Link an existing invoice.
* Record against an existing payment.
* Skip invoice creation.

Skipping invoice creation must not silently mark a payment as received or bypass applicable accounting and tax requirements.

If an invoice is created, use the configured accounting workflow and invoice numbering rules.

If the transaction represents money received, record the actual payment method and payment status accurately.

If the transaction is a manual adjustment or promotional credit, record it as such rather than inventing a cash payment.

### Other wallet actions

Support:

* Add tokens.
* Correct an incorrect credit through a reversal or adjustment.
* Refund tokens according to the configured refund policy.
* Place and release holds.
* Review wallet history.
* Export wallet transactions.

Every manual adjustment requires a reason and an audit entry. Refunds and high-value adjustments must support approval rules.

Never allow an administrator to silently overwrite a posted wallet balance or edit a posted ledger transaction.

---

## 11. Accounting & Invoicing

Accounting must be accessible from the dedicated customer profile without creating a second accounting record for the same transaction.

### Customer accounting overview

Display:

* Total invoiced.
* Total paid.
* Outstanding balance.
* Overdue balance.
* Credit notes.
* Recent payments.
* Wallet-related transactions.
* Active subscriptions and recurring charges.

### Invoices

Allow authorized users to:

* Create a draft invoice.
* Review and issue an invoice.
* Download a PDF.
* Send an invoice to the customer.
* Record a payment.
* Allocate payments.
* View payment history.
* Create a credit note.
* Export a customer statement.

Invoice lines must retain their description, quantity, unit price, tax treatment, discount and total.

Issued invoices must follow the configured accounting rules. Corrections must use appropriate credit, reversal or void procedures rather than silently rewriting issued financial documents.

### Payment records

Record:

* Amount and currency.
* Payment date.
* Method.
* Payment reference.
* Related invoice.
* Payment status.
* Recording administrator or provider.
* Notes.

Prevent duplicate payment posting and duplicate wallet credits.

---

## 12. Support

Display the customer's complete support history.

### Support dashboard

Include:

* Open tickets.
* In-progress tickets.
* Waiting for customer.
* Resolved and closed tickets.
* Average response time where reliably calculated.
* Assigned technicians.
* Recent support activity.

### Ticket actions

Authorized administrators can:

* Create a ticket.
* Assign or reassign a technician.
* Change priority.
* Change status.
* Add an internal note.
* Send a customer message.
* Attach relevant tools and vehicles.
* Request a remote session.
* Review resolution history.

Before a new customer support request enters the normal technician queue, the backend must verify the customer's status and applicable support entitlement.

The AI may assist with this workflow but must not override the entitlement rules.

---

## 13. Remote Sessions & TeamViewer

Display remote sessions linked to the customer's support tickets and tools.

Each session must identify:

* Customer.
* Related tool.
* TeamViewer ID used.
* Platform.
* Related support ticket.
* Assigned technician.
* Session state.
* Request, approval, start and end timestamps where available.
* Outcome and technician notes.

Provide a controlled Open TeamViewer or Connect action only when the integration supports it and the user is authorized.

The system must not falsely report that TeamViewer connected merely because a launch action was requested.

Record customer authorization and the relevant session state changes.

---

## 14. Communications

Provide a unified, customer-linked communication history.

Include:

* Email.
* Portal messages.
* Mobile app messages.
* SMS, if configured.
* Support-related notifications.
* Internal communication references.

The administrator must be able to open a conversation, reply, create a new message and link the conversation to a ticket.

Distinguish clearly between internal notes and customer-visible messages.

Respect the customer's marketing permissions when sending promotional messages. Required transactional and support communications must be handled separately from marketing campaigns.

---

## 15. Vehicles

Allow customers to have multiple vehicles.

Fields:

* Make.
* Model.
* Year.
* Engine.
* Fuel type.
* Additional technical details.
* VIN, if voluntarily provided and needed.
* Internal notes.

VIN scanning must not be implemented or advertised unless explicitly supported by the actual application.

Link vehicles to relevant support tickets and file-service orders.

---

## 16. Documents

Provide a secure customer document area.

Include:

* Invoices.
* Credit notes.
* Purchase records.
* Warranty documents.
* Agreements.
* Support documents.
* Other authorized attachments.

Files must remain in private storage. Downloads require authorization, and access must be checked on the backend.

Use temporary download links where appropriate.

---

## 17. Private Notes

Create a dedicated Private Notes tab and a quick action to add a note from anywhere inside the customer workspace.

Each note must contain:

* Note text.
* Author.
* Creation timestamp.
* Optional category.
* Optional priority.
* Optional pinned status.
* Optional attachment.
* Optional reminder.
* Optional staff mention.

Private notes must never be returned through customer portal or mobile APIs.

Editing and deleting notes must follow a defined permission policy and preserve an audit trail when modified.

---

## 18. Marketing & Consent

Display the customer's relationship source and communication permissions.

Track consent independently by:

* Sender organization.
* Communication channel.
* Purpose.
* Consent status.
* Source.
* Timestamp.
* Withdrawal timestamp, where applicable.

For dealer-originated customers, distinguish dealer marketing permissions from RTEQ marketing permissions.

Do not infer marketing consent from an existing customer relationship or support interaction.

Enforce consent and suppression rules on the backend before any campaign is sent.

---

## 19. Activity & Audit History

Create a chronological timeline of customer-related events.

Include:

* Customer changes.
* Tool registration and editing.
* License creation and renewal.
* Subscription changes.
* Support events.
* Remote sessions.
* File-service actions.
* Wallet credits, debits and refunds.
* Invoice and payment events.
* Communications.
* Permission and status changes.

Each event must include actor, timestamp, action and relevant record reference.

Operational history and security/financial audit records must be protected against unauthorized alteration or deletion.

Do not store passwords, OTP values, raw API keys or payment secrets in the timeline.

---

## 20. Customer Settings

Provide customer-level controls for:

* Account activation.
* Portal access.
* Mobile app access.
* Support access.
* File-service access.
* Wallet availability.
* Default technician group.
* Account manager.
* Notification preferences.
* Permitted customer contacts.
* Relationship ownership.

Do not allow a customer-level setting to bypass global security policies, payment controls or legal obligations.

Changes to access or account status must be audited.

---

## 21. Super Admin Permissions

The Super Admin must be able to manage every customer-related function, including:

* Customer and business information.
* Contacts and access.
* Purchased tools.
* TeamViewer IDs inside tool records.
* Update licenses.
* Support licenses.
* Other subscriptions.
* File-service orders and logs.
* Wallet transactions.
* Token credits and refunds.
* Invoice creation and payment recording.
* Support tickets and technician assignments.
* Remote sessions.
* Communications.
* Documents.
* Private notes.
* Marketing permissions.
* Customer settings.

Other roles must have only the permissions they need.

Technicians must not automatically receive accounting or wallet-management permissions. Finance users must not automatically receive unrestricted technical access. Dealer users must only access authorized customers and functions.

All authorization must be enforced on the backend, not just by hiding buttons.

---

## 22. Data Integrity and Implementation Rules

1. There must be one authoritative customer record.
2. Purchased tools, update licenses and support licenses must be separate entities with explicit relationships.
3. TeamViewer information must be managed inside the purchased tool record for the current implementation.
4. Do not create duplicate Devices or Tools & Licenses navigation entries.
5. Customer overview cards must summarize underlying records rather than create duplicate records.
6. All forms must use backend validation.
7. All financial operations must use transactional, auditable workflows.
8. All customer-specific APIs and file downloads must enforce object-level authorization.
9. All relevant changes must refresh the customer interface without requiring a full page reload.
10. Existing customer records must be migrated safely if the current database structure needs correction.
11. Preserve existing valid data and existing working functionality.
12. Do not invent successful payment, TeamViewer connection or notification states.
13. Use the existing RTEQ OS design system: clean, readable, professional, automotive-focused and consistent with the black-and-white interface and restrained brand accents.
14. Ensure the customer workspace works at desktop and tablet widths and remains usable on smaller screens.

---

## 23. Required Acceptance Tests

Before considering the implementation complete, verify:

1. A customer can own several tools with different serial numbers.
2. Each tool can have its own TeamViewer ID and platform details.
3. Editing one tool does not modify another tool.
4. Update-license status and support-license status can differ.
5. An expired update license does not automatically expire a separate support license.
6. The customer overview correctly reflects underlying tools, licenses, tickets and balances.
7. A wallet credit can be recorded against bank transfer, cash or another configured payment method.
8. The administrator can create an invoice, link an existing invoice or skip invoice creation when permitted.
9. Skipping invoice creation does not falsely record payment or bypass applicable accounting rules.
10. Refunds and manual adjustments create immutable financial history.
11. File-service logs show the correct order, actor and action.
12. Private notes never appear to customers.
13. Dealer users cannot access another dealer's customers.
14. Customer portal users cannot access another customer's invoices, files, wallet or support records by changing a URL or record ID.
15. Technicians cannot access financial controls without permission.
16. Customer activation changes enforce the configured restrictions without deleting history.
17. Search and customer navigation contain no duplicate tool or license management areas.
18. Every visible action works end-to-end and reports success or failure accurately.

---

## 24. Implementation Deliverables

First, inspect and report the existing Customer CRM implementation and all duplicate navigation/data structures found.

Second, provide a short implementation plan identifying:

* Components to reuse.
* Components to consolidate.
* Database changes.
* Required migrations.
* Backend/API changes.
* Permission changes.
* Testing requirements.

Third, implement the functionality in controlled steps, preserving existing records and avoiding unrelated redesigns.

Finally, provide a completion report listing:

* Implemented features.
* Database migrations performed.
* Duplicate sections removed.
* Security and permission tests passed.
* Remaining integrations or limitations.
* Features not yet implemented.

**Definition of done:** The Super Admin can open a single customer profile and manage the complete customer relationship from that workspace, with correct distinctions between purchased tools, update licenses, support licenses, remote access, file services, wallet and accounting. All data is persisted, permission-checked, auditable and connected to the actual RTEQ OS backend.