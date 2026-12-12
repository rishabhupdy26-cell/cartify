# StockSync MVP scope

**Phase 1 | Proposed release boundary**

The first release serves a small team that receives recurring supplier files. Its central workflow is to upload or receive a file, map and validate it, review the proposed changes, then apply and trace the result. The same staged process handles a create-only catalogue load. [Product requirements](PRD.md)

## Release scope

| Area | MVP capability | Boundary for the first release |
| --- | --- | --- |
| Accounts | Email-verified registration, login, logout, password reset, company creation, invitation and company switching. | One membership role per company. Owner-managed invites and role changes. |
| Operational home | Supplier and product totals, in-stock, low-stock and out-of-stock counts, availability chart, recent stock changes, price alerts, failed imports and recent activity. | Current operational counts and recent events. |
| Suppliers | Contact details, activation state, catalogue, configured file layouts, mapping revision history, update history and last successful sync. | Per-supplier mappings for CSV and XLSX. Each XLSX mapping identifies one named worksheet. |
| Products | One active supplier assignment per product, internal SKU, supplier SKU, name, simple category, current reported quantity and supplier unit cost, with filters and pagination. | Set opening quantity and cost on creation. Subsequent quantity and cost changes use stock sync. Archive preserves history. |
| Imports | CSV/XLSX stock feed and separate create-only bulk catalogue mode, limits, structure and row validation, SKU matching, duplicate detection, unmatched reporting, stage progress and preview. | One company and supplier per job. Job files have fixed caps. Catalogue files use a fixed StockSync template. |
| Review and history | Approve or reject previews, record differences, enforce cost approval, apply updates atomically, prevent repeated application and roll back eligible stock syncs. | Rollback reverses the entire eligible applied change set. Changes after a preview or apply can require refresh or manual correction. |
| Automation | One approved inbound mailbox and supplier in the pilot, one scheduled n8n polling workflow, one connector credential, per-supplier manual review or automatic stock-only mode, logs and email notifications. | Manual upload always enters review. Only eligible scheduled stock feeds can auto-apply. Automation failures have a bounded retry policy. |
| Reports | Availability, out-of-stock, supplier, cost change, unmatched SKU and synchronization views, with CSV and XLSX export. | Role-scoped, filtered snapshots. Larger off-screen reporting and BI integrations are later work. |
| API | Session-authenticated, paginated product, supplier and availability reads plus role-scoped import submission and status. A scoped inbound webhook submits feed files and a connector status route exposes its own jobs. | Initial API consumers are the UI, authorized session users and the pilot connector. SDKs, general-purpose API keys and outgoing webhook subscriptions are deferred. |
| Operations | HTTPS staging and pilot deployment, PostgreSQL, documented setup, structured logs, tested backups, reproducible evaluations and authorized user walkthrough. | Pilot capacity and release gates use the proposed targets in the evaluation plan. |

## Permissions

Every grant also requires active membership in the selected company, or an active matching service credential. Costs include current prices, proposed prices, deltas, source attachments, and fields or aggregates that reveal them. The Operator can see costs in operational screens and session reads. Only Owner and Manager can run cost reports and exports. Viewer routes and responses use an availability-only projection.

| Capability | Owner | Manager | Operator | Viewer | Connector |
| --- | --- | --- | --- | --- | --- |
| Read company dashboard, availability catalogue and stock reports | Yes | Yes | Yes | Yes | — |
| Read supplier contacts, mappings, import detail and operational costs | Yes | Yes | Yes | — | — |
| Run and export supplier, availability, out-of-stock and synchronization reports | Yes | Yes | Stock-only supplier, availability and out-of-stock reports | Availability and out-of-stock only | — |
| Export cost and unmatched SKU reports | Yes | Yes | — | — | — |
| Create, edit, archive or restore products and manage suppliers or mappings | Yes | Yes | — | — | — |
| Submit and review own or company stock jobs | Yes | Yes | Submit and inspect | — | Scoped submit and own status |
| Stage and approve bulk catalogue creation | Yes | Yes | — | — | — |
| Approve or reject stock jobs, refresh stale previews, retry eligible app jobs or roll back eligible stock jobs | Yes | Yes | — | — | — |
| Read audit and automation run history | Yes | Yes | — | — | — |
| Configure connector, automation mode and company notification recipients | Yes | — | — | — | — |
| Manage company profile, currency, invitations and roles | Yes | — | — | — | — |

Verified users can create another company and receive Owner membership there. Any active member can switch among their own companies. The automation service can apply stock only through the server's eligibility checks and has no human approval or rollback permission. [Business rules](BUSINESS_RULES.md) · [Security requirements](SECURITY_REQUIREMENTS.md)

## Deferred scope and rationale

| Deferred capability | Reason to defer |
| --- | --- |
| Shopify and WooCommerce integrations, full external API, outbound webhooks | Prove safe ingestion and the stock review lifecycle before adding external write paths. |
| Multiple supplier offers per product, multi-currency, multi-warehouse | Validate partner catalogue structure first. Physical warehouse inventory introduces separate stock movement logic. |
| Purchase order management, barcode scanning and mobile app | Each requires its own workflows, permissions and verification. |
| Supplier performance scorecards, advanced analytics, demand forecasting | Require sustained, quality historical data and validated business questions. |
| Additional mailbox providers, scheduled download protocols and widespread automatic apply | Prove one controlled delivery path and a repeatable incident workflow first. |
| AI document extraction and AI inventory assistant | Outside the current application. The MVP uses explicit column mappings and deterministic rules. |

## Scope acceptance

Owners and Managers can take a company from empty setup to a staged, approved and traceable feed update. Operators and Viewers can complete their permitted workflows. A scheduled feed can be reviewed or automatically apply eligible quantity changes, and a failed or retried job can be traced without a second stock update. Release readiness also requires the recorded security, evaluation, deployment and partner pilot gates. [Evaluation requirements](EVALUATION_REQUIREMENTS.md) · [Product roadmap](PRODUCT_ROADMAP.md)
