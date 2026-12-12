# StockSync product requirements

**Phase 1 | Proposed for approval | 5 December 2026**

StockSync is a standalone B2B application for retailers, wholesalers and ecommerce businesses that receive supplier availability and cost updates in spreadsheets. The first release turns those files into reviewable changes with a documented result, so teams can spend less time reconciling SKUs, avoid accidental price updates and explain how each value changed.

## Problem and objectives

Suppliers use different columns, identifiers and delivery schedules. Staff compare spreadsheets against their existing catalogue, resolve missing and duplicate SKUs, and copy quantities and costs into internal tools. The working hypotheses are that this creates rework, delays decisions and makes it hard to trace errors. Phase 1 has no measured baseline or partner evidence.

| Objective | Proposed evidence |
| --- | --- |
| Reduce effort on repeat stock feeds | In a guided pilot, cut median active handling time per representative feed by at least 50% against the current workflow, using equivalent inputs and logging setup time separately. |
| Protect stock and cost records | Meet the pre-pilot thresholds for matching, calculation, duplicate prevention and atomic writes. |
| Make updates explainable | An authorized user can trace a change to the supplier, feed timestamp, job, actor or service, and recorded before/after values. |
| Limit scope while proving automation | Demonstrate the same pipeline through manual upload and one approved scheduled email connector, with retries, review and a recovery drill. |
| Produce a usable portfolio release | Deploy a working HTTPS application, exercise an authorized partner workflow, and publish sanitized setup, architecture, test and operations evidence suitable for recruiters. |

The MVP catalogue records **supplier-reported availability** at the feed timestamp. Physical warehouse balances, reservations and sellable stock sit outside this model. A **supplier cost** is the reported amount the company pays per unit in its configured currency. Retail selling prices are managed elsewhere. The term **company** refers to one tenant boundary.

## Users and responsibilities

The personas are provisional and should be checked in partner interviews. A membership assigns one role per company. A person can belong to several companies and have a different role in each.

| Persona | Typical role | Job to be done |
| --- | --- | --- |
| Owner or ecommerce lead | Owner | Onboard the company, set access and notification policy, and check that daily operations are under control. |
| Stock, inventory or purchasing manager | Manager | Maintain the catalogue and feed mappings, review stock and cost changes, resolve exceptions and recover from an erroneous update. |
| Inventory coordinator or purchasing assistant | Operator | Upload supplier files, follow processing, diagnose row issues and hand changes to a reviewer. |
| Buyer or business stakeholder | Viewer | Find supplier availability and read stock summaries without cost or administration access. |
| Scheduled mailbox connector | Service credential | Submit data and read the status of its own submissions for one company and one configured supplier. |

Company owners manage memberships, company profile and currency, company notification recipients and connector credentials. Owners and Managers maintain suppliers, products and mapping revisions, approve stock and cost changes, roll back eligible jobs, run reports including costs and read the company audit log. Operators read operational records including costs and submit stock feeds, but have no catalogue editing, bulk catalogue submission, approval, rollback, company administration or cost export rights. Viewers read current availability, supplier names and availability summaries, and can export stock-only reports. The access matrix takes precedence for individual actions. [MVP scope and permissions](MVP_SCOPE.md#permissions)

## Functional requirements

| ID | Requirement | Story coverage |
| --- | --- | --- |
| FR-01 | Verify signup email, support login, logout and password reset, and let verified users create or join multiple companies. | [US-01](USER_STORIES.md#us-01--account-and-company) |
| FR-02 | Invite members, manage company-scoped roles and switch between company contexts. | [US-02](USER_STORIES.md#us-02--memberships-and-permissions) |
| FR-03 | Show company inventory counts, current stock levels, recent quantity and availability changes, cost alerts, failed imports and recent activity within role permissions. Include a current availability chart. | [US-03](USER_STORIES.md#us-03--dashboard) |
| FR-04 | Create, edit and deactivate suppliers. Store contact details, feed configuration, catalogue links, import history and last successful synchronization. | [US-04](USER_STORIES.md#us-04--suppliers-and-mappings) |
| FR-05 | Create, edit metadata on and archive products. Track internal and supplier SKU, supplier, name, category, quantity and cost. Provide search, filters and pagination. | [US-05](USER_STORIES.md#us-05--product-catalogue) |
| FR-06 | Stage stock feeds and create-only catalogue files in CSV and XLSX. Show validation errors, duplicates, unknown SKUs and an import status. Provide an unmatched SKU report. | [US-06](USER_STORIES.md#us-06--upload-and-validation), [US-07](USER_STORIES.md#us-07--exception-review) |
| FR-07 | Produce a reviewable comparison of current and incoming quantities and costs, compute differences, and require explicit approval for changed costs. Apply approved changes atomically, handle retries, preserve history and support guarded rollback. | [US-08](USER_STORIES.md#us-08--approval-and-apply), [US-09](USER_STORIES.md#us-09--cost-changes), [US-10](USER_STORIES.md#us-10--recovery-and-rollback) |
| FR-08 | Poll an approved mailbox feed on a schedule, submit permitted attachments, support manual review and guarded automatic stock-only apply, and show execution logs, failures and retry outcomes. | [US-11](USER_STORIES.md#us-11--scheduled-email-automation) |
| FR-09 | Show availability, out-of-stock, supplier, cost change, unmatched SKU and synchronization reports. Export authorized views in CSV and XLSX. | [US-12](USER_STORIES.md#us-12--reports-and-exports) |
| FR-10 | Expose limited company-scoped REST reads for products, suppliers and availability, plus job submission and status and an inbound connector webhook. | [US-13](USER_STORIES.md#us-13--api-and-webhook) |
| FR-11 | Provide settings for profile, memberships, allowed notifications, mappings and automation. Log sensitive state changes and make audit history available to authorized roles. | [US-14](USER_STORIES.md#us-14--settings-notifications-and-audit) |

## Non-functional requirements

| ID | Requirement | Verification |
| --- | --- | --- |
| NFR-01 | Support a proposed cap of 10 MiB and 10,000 data rows per file, with visible staged progress and a bounded processing time. | Parser limits and performance matrix. [Evaluation requirements](EVALUATION_REQUIREMENTS.md) |
| NFR-02 | Preserve atomicity and tenant scope during applies, rollbacks, failures and concurrent retries. Provide measured backup restoration and recovery. | PostgreSQL integration tests, staging restore drill and access matrix. [Evaluation requirements](EVALUATION_REQUIREMENTS.md) |
| NFR-03 | Use a responsive blue-and-white interface with keyboard-operable navigation, labeled controls, visible focus, accessible status feedback and a text equivalent for charts. Target WCAG 2.2 AA for release flows. | Keyboard and responsive walkthrough, contrast checks, automated accessibility scan and manual verification. [User flows](USER_FLOWS.md) |
| NFR-04 | Protect authentication, company separation, supplier data and audit history throughout delivery. | Security tests, deployment checklist and authorized security review. [Security requirements](SECURITY_REQUIREMENTS.md) |
| NFR-05 | Make each job, connector run and notification outcome traceable. Record structured IDs, states and timings and avoid logging file contents or credentials. | Reconcile a feed run from submission to final state and observe alert delivery or exhausted retries. [Evaluation requirements](EVALUATION_REQUIREMENTS.md) |
| NFR-06 | Keep development reproducible and operable with documented setup, configuration, deployment and restore steps. | Independent setup and staging run using the sanitized README and runbooks. [Product roadmap](PRODUCT_ROADMAP.md) |

## Assumptions and approval decisions

Each proposed default enables planning. The owner of each decision validates it with the listed evidence. Keep open decisions visible in the backlog and record explicit acceptance, revision or deferral before the affected work or pilot release.

| ID | Proposed default or unresolved question | Decision owner and evidence |
| --- | --- | --- |
| A-01 | One supplier per product record, with a unique company internal SKU. SKU keys and supplier assignment are fixed once created. Businesses that source the same item from several suppliers or frequently correct SKU assignments may need a different catalogue model. | Product owner and inventory lead compare three representative catalogue/feed pairs, including sourcing and identifier corrections, before schema design. Use authorized or synthetic samples with partner-confirmed scenarios. |
| A-02 | Match SKU text exactly after trimming surrounding whitespace. Quantity is a whole nonnegative unit, an omitted row leaves the current value alone, zero quantity means out of stock, and an optional blank cost leaves cost unchanged. Default low-stock threshold 5. | Inventory lead walks through sample feeds, missing rows, low stock and SKU formatting exceptions before parser requirements are fixed. |
| A-03 | One company currency with two decimal places, cost per unit, scope excludes conversions and tax calculations. Zero cost is permitted. Every proposed cost change needs human approval. | Owner or purchasing manager verifies units, currency/scale, zero cost and approval expectations against representative files before catalogue and import implementation. |
| A-04 | Owners and Managers may approve their own uploads and roll back with reasons. Viewers have no cost access. Operators can view operational cost data and cannot export it. Automatic apply is opt-in and limited to clean stock-only feeds. | Owner and security reviewer approve segregation, cost visibility and automation thresholds before enabling write permissions or a connector. |
| A-05 | Pilot one approved mailbox and supplier feed with an agreed extract timestamp and schedule. Hold automation disabled until sender identity, mailbox access, time zone and delivery rules are verified. | Owner and supplier contact approve samples, authorization, schedule, timestamp convention, attachment selection and mailbox operations before connector enablement. |
| A-06 | Proposed upload, processing, retry, retention, backup and accessibility targets require confirmation against actual volumes, host capacity and business obligations. | Product owner and technical lead review the benchmarks, limits and retention plan before release configuration is locked. |
| A-07 | A named partner and a bounded pilot workflow are needed to claim real-world validation. Which partner, users, suppliers and actions are authorized is open. | Product owner obtains written permission, agrees on data handling and collects timing and task feedback before pilot use. |
| A-08 | Delayed or equal-timestamp feeds will be blocked after a successful observation. A rollback retains the source freshness watermark and future corrections use a newer authoritative extract. | Inventory lead signs off after testing delayed delivery, corrections and rollback with supplier examples. |
| A-09 | The dashboard centers on counts by supplier-reported availability, and incident emails go to configured Owner and Manager recipients. | Product owner checks dashboard labels, permissions, alert usefulness and required recipients during onboarding validation. |

## Constraints, risks and completion gates

Phase 1 delivers product specifications. The application, deployment, evaluation run and partner pilot are subsequent work. Later success requires a functional release, recorded evaluation and security results, a working deployment, an authorized real-world validation, and sanitized technical documentation. Candidate plans stay outside published claims until evidence is recorded. The roadmap assigns owners and mitigations to the material risks. [Roadmap and risks](PRODUCT_ROADMAP.md) · [Phase 1 checklist](PHASE_1_CHECKLIST.md)
