# StockSync product roadmap

**Phase 1 | Proposed sequence and release gates**

Future phases require explicit approval. Sequence reflects dependencies and leaves calendar dates open until the partner, hosting and available development time are confirmed. [MVP scope](MVP_SCOPE.md) · [Development backlog](DEVELOPMENT_BACKLOG.md)

| Phase | Outcome and work | Exit gate |
| --- | --- | --- |
| 1. Product discovery and definition | Document scope, users, rules, experience, security, evaluation, risks and backlog. Assign unresolved business decisions and schedule future validation. | All ten documents reviewed as a package and product owner explicitly approves starting Phase 2. Decisions needed for schema or auth are resolved before those items start. |
| 2. Foundations and catalogue | Confirm representative file and catalogue assumptions, then establish the project, PostgreSQL, account lifecycle, role checks, company isolation, suppliers and catalogue. Deliver early dashboard and forms using synthetic data. | Account and tenancy paths work with automated authorization tests. Core catalogue rules and database constraints are proven in PostgreSQL. |
| 3. Manual synchronization and reporting | Stage both formats, support approved mappings and catalogue loads, validate and match stock, review differences, apply atomically, record histories and guard rollback. Build core dashboard and report views and exports. | Manual workflow runs end-to-end with synthetic CSV and XLSX. Critical matching, accuracy, duplicate, transaction and file tests have results. |
| 4. Pilot automation and operational readiness | Add the limited API and inbound connector, n8n polling and notifications. Add deployment configuration, observed logs, backups and recovery procedures. | Controlled mailbox and retry scenarios work in staging. Role and company checks cover job/API/connector paths. HTTPS staging is usable with synthetic data. |
| 5. Evaluation, authorized pilot and release | Run the evaluation matrix, complete restore and security verification, deploy to the agreed pilot environment, and time authorized workflows. Prepare recruiter-facing artifacts based on evidence. | Release blockers resolved. Sign-off records verification, partner feedback and traceable evidence for each success criterion. |
| Later releases | Evaluate multi-supplier sourcing, external ecommerce integrations, purchase orders, warehouse inventory and additional automation based on pilot demand. | A separate scope decision follows measured usage and feedback. |

## Implementation boundaries

- Use a Django application with Django REST Framework for the limited API, PostgreSQL for persistence and a server-rendered Bootstrap interface with focused JavaScript for job status and responsive interaction. Python's CSV support and OpenPyXL provide a small parser surface. Keep Pandas optional if actual file work warrants it.
- Persist jobs and notifications in PostgreSQL and start with a supervised Django worker for bounded processing and retries. n8n schedules approved mailbox intake and does not write the database. Evaluate future infrastructure after there is evidence of a capacity need.
- Use Pytest and Git/GitHub when implementation starts. Docker and GitHub Actions may follow after onboarding and tests stabilize. Define staging and pilot configuration, private storage, email and credentials in phase planning.
- Keep engineering evidence ready for a recruiter review through a sanitized README, architecture and tenant boundary diagram, workflow and API examples, threat model summary, evaluation results, demo walkthrough and deployment and recovery notes. Provide usable setup steps and document observed limitations.

## Risks, dependencies and limitations

| Risk or dependency | Consequence | Mitigation and owner |
| --- | --- | --- |
| Supplier formatting or SKU rules differ from the proposed model | Match failures or a data model rewrite | Inventory lead samples at least three feed/catalogue pairs and resolves A-01 to A-03 before schema or parser commitments. |
| Files are snapshots, deltas, delayed extracts or corrections | Omissions or out-of-order updates could misstate availability | Product owner confirms omission and source timestamp rules. Technical lead tests delayed deliveries and keeps rollback guarded. |
| Supplier data covers the same real-world item under several supplier feeds | Single-supplier catalogue may force duplicated products or fail pilot needs | Product owner validates which identifiers teams use and resolves A-01. Revisit scope if the pilot relies on consolidated offers. |
| Cost approval expectations require separation of duties | One reviewer approving their own upload may violate a partner policy | Owner checks A-04 with purchasing and security. Adjust role and approval rules before enabling pilot apply if needed. |
| No partner or permission to use actual feeds | The release cannot claim real-world workflow validation | Product owner secures A-07 before the pilot. Continue development on synthetic data while permission is pending. |
| Mailbox sender or extract time lacks trusted evidence | Scheduled delivery may admit invalid inputs or reject genuine corrections | Owner and supplier confirm sender, timing, allowed attachments and operational contact. Leave connector disabled until A-05 is accepted. |
| Hosting, private storage, email delivery or n8n unavailable | Deployment, recovery or automation cannot be demonstrated | Technical lead selects supported services within budget and verifies connectivity and backups in staging. |
| Concurrent imports, malformed files or expanding reports strain resources | Queued jobs time out, or the host becomes unstable | Technical lead bounds intake/processing, runs representative performance cases and watches job ages and error rates. |
| Tenant or role drift in exports and worker code | Private supplier or cost information is exposed | Technical lead shares scope checks across entry points and runs cross-company and field-level negative tests with each increment. |
| Current tenant is too large for pilot ceilings | Pilot results would be unrepresentative | Product owner checks volume, cadence and required attachments before agreeing to caps. Time the representative files on declared capacity. |

## Partner validation plan

The product owner identifies one willing business and a stock manager plus a second role-holder. Agree in writing on the supplier scope, data fields and environment, tasks users may perform, retention, intended evidence and permission for screenshots, timings and any subsequent use. Start with a synthetic dry run. For authorized files, observe the baseline workflow, then run the equivalent StockSync task set through an agreed pilot workspace, including cases with unmatched SKUs, price review and a retry or rollback. Record time, errors, reviewer feedback and observed gaps. The business decides whether any change or exported result may be used operationally. [Evaluation protocol](EVALUATION_REQUIREMENTS.md#test-protocol) · [Pilot data handling](SECURITY_REQUIREMENTS.md#proposed-pilot-data-handling)
