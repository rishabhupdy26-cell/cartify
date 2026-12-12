# StockSync development backlog

**Phase 1 | Planned work | Implementation awaits approval**

The order reflects operational value and dependencies. P0 covers prerequisites and the safety-critical manual path. P1 completes the pilot release. P2 is optional or deferred. Sizes are relative planning estimates, with S for a focused slice, M for work across layers and L for a slice that should be split during planning. US and EV identifiers map to the story and evaluation documents. [User stories](USER_STORIES.md) · [Evaluation requirements](EVALUATION_REQUIREMENTS.md) · [Roadmap](PRODUCT_ROADMAP.md)

| Order | ID | Priority / size | Implementable slice | Depends on | Exit evidence |
| --- | --- | --- | --- | --- | --- |
| 1 | BL-01 | P0 / S | Validate partner catalogue and feed assumptions, approve tenant role model and select project/deployment approach. Collect authorized or synthetic samples. | Phase 1 approval | A-01 to A-04 signed off for affected work, with decisions and example fixtures recorded. |
| 2 | BL-02 | P0 / M | Establish Django, PostgreSQL, private configuration and Pytest with two-company fixtures. Define strict company-scoped query and write conventions. | BL-01 | Repeatable local setup and isolation baseline. EV-09 and EV-10. |
| 3 | BL-03 | P0 / M | Deliver verified accounts, password reset, company creation, invitations, role changes and selector, with signup and membership audits. | BL-02 | US-01 and US-02, with tests for expired or consumed tokens, last Owner safeguards and role revocation. EV-09 and EV-10. |
| 4 | BL-04 | P0 / M | Build supplier contacts, activation, mappings by revision and company settings for currency and time zone. | BL-03 | US-04 and the settings slice of US-14, with revision and company checks. |
| 5 | BL-05 | P0 / M | Build product catalogue, fixed identifiers, create/edit/archive/restore and server-paginated search and filters. | BL-04 | US-05 catalogue slice with PostgreSQL uniqueness and role checks. EV-02 and EV-10 fixtures available. |
| 6 | BL-06 | P0 / L | Create durable import job and worker. Deliver private intake, structural parsing, limits and row validation in CSV and XLSX. Persist source time, job idempotency and actionable diagnostics. | BL-04, BL-05 | US-06 with tests confirming product data is preserved during intake, same-key retries and invalid inputs. EV-05 and EV-06. |
| 7 | BL-07 | P0 / M | Implement exact matching, unmatched handling, freshness, preview revisions, quantity and cost differences. | BL-06 | US-07 and the preview slice of US-09, checked against independently expected outcomes. EV-01 to EV-03. |
| 8 | BL-08 | P0 / L | Implement approval and rejection, explicit cost and unmatched acknowledgments, atomic stock apply, stale refresh and safe retry. Persist observations and history. | BL-07, approval A-08 | US-08 and US-09, including one applied result under retries and verified transactional failure behavior. EV-02, EV-03, EV-05 and EV-07. |
| 9 | BL-09 | P0 / M | Add guarded stock rollback, compensating history and documented recovery from a conflict. | BL-08 | US-10 with tests for all-or-nothing reversal and the retained watermark. EV-07. |
| 10 | BL-10 | P1 / M | Add create-only catalogue template, file preview and atomic approval. Reuse staged pipeline and catalogue constraints. | BL-05, BL-06, BL-08 | US-05 bulk slice with tests showing duplicate and newly conflicting keys block all inserts. EV-05 to EV-07. |
| 11 | BL-11 | P1 / M | Build dashboard summaries, accessible availability chart, activity, cost alerts and failure links. Refine responsive layout and empty/loading/error states. | BL-08 | US-03, field restrictions, keyboard/contrast checks and count reconciliation. EV-02, EV-09 and EV-12. |
| 12 | BL-12 | P1 / M | Build scoped reports, exports in both formats and filtered audit history. Ensure safe spreadsheet output and permission checks. | BL-07, BL-08, BL-09 | US-12 and the audit slice of US-14, with tests for report parity, field safety and archived records. EV-09 and EV-10. |
| 13 | BL-13 | P1 / M | Publish versioned limited session API and scoped inbound webhook, including throttling, pagination and job status. Document request and response examples. | BL-03, BL-06, BL-08 | US-13, with endpoint scope, role enforcement, idempotency and connector job access tested. EV-05, EV-09 and EV-10. |
| 14 | BL-14 | P1 / L | Connect one approved mailbox via scheduled n8n. Implement mode and eligibility gates, retries, durable notification events and run log. | BL-08, BL-13, approval A-05 | US-11 and the notification slice of US-14, demonstrated through simulated scheduling, retries and cost review. EV-08. |
| 15 | BL-15 | P1 / M | Deploy HTTPS staging, configure private storage, environment variables, logging, provider email, backups and operator runbooks. Verify dependency and configuration security. | BL-03 through BL-14 for final smoke, approval A-06 | Successful deployment smoke, documented security review and measured isolated restore. EV-11 and EV-12. |
| 16 | BL-16 | P1 / M | Run full evaluation, publish measured results and remediate blockers. Benchmark file performance and finish accessible interaction checks. | BL-15 | Evidence for EV-01 through EV-12 except partner-only measurements, with unresolved items explicitly tracked. |
| 17 | BL-17 | P1 / M | Conduct authorized pilot, measure baseline and workflow outcomes, deploy agreed pilot release and finish sanitized recruiter documentation. | BL-16, approval A-07 and affected open decisions | EV-12 business results, partner and release sign-off, live smoke record and portfolio artifacts. |
| 18 | BL-18 | P2 / S | Evaluate Docker and CI once setup, test runtime and shared deployment needs are understood. | BL-15 | Explicit value and cost decision with an owner for follow-up. |

## Definition of Done

### For each implementation item

- Trace the change to its story, business rule and applicable security and evaluation IDs. Resolve or explicitly defer any decision that affects the work before implementation.
- Verify the normal flow, valid boundary cases and authorization at the UI/API/worker entry points the change touches. Include regression coverage for applicable invalid input, stale state, retries and company isolation.
- Review UI content, keyboard accessibility, errors and permissions for applicable paths. Verify persistent state against PostgreSQL and record run evidence, limitations and reproducible steps.
- Update required setup, operational and API documentation where behavior changed. Keep secrets and unauthorized business data out of tests, logs and portfolio artifacts.

### For the MVP release

1. Scoped functionality runs end-to-end for the relevant roles, including both upload formats and the approved scheduled flow, on the working HTTPS deployment.
2. Evaluation evidence is recorded against approved targets, with any blocker resolved. Security tests and restore drill are reviewed and traceable.
3. An authorized partner completed the agreed real-world tasks and the baseline comparison is documented. Authorization and data use boundaries are recorded.
4. Release and recovery procedures were exercised. Setup, architecture, API, workflow, security, evaluation results and deployment notes are usable and sanitized for the intended audience.
5. Product owner and technical lead record the release decision and link evidence. [Release blockers](EVALUATION_REQUIREMENTS.md#release-blockers) · [Roadmap gates](PRODUCT_ROADMAP.md)
