# StockSync user flows and navigation

**Phase 1 | Proposed routes and interaction design**

The signed-in header shows the active company, a company switcher and the account menu. The sidebar uses Dashboard, Suppliers, Products, Imports, Reports and Settings, with links and actions shown according to membership. The mobile layout collapses the sidebar into a keyboard-operable menu. Every company page identifies its active company. Direct links still require server authorization. [Permissions](MVP_SCOPE.md#permissions)

## Page inventory

Company pages sit below `/companies/{company}/`. The routes are planning names.

| Page or section | Route | What users see and do |
| --- | --- | --- |
| Sign up, verify, sign in, reset | `/account/…` | Register, verify email, sign in, request or complete reset, sign out. |
| Company selection and invitations | `/companies/`, `/invitations/{token}/` | Join a company, create one, or select from active memberships. |
| Dashboard | `dashboard/` | Availability cards and chart, permitted recent updates, alerts, failures and activity. |
| Supplier list and detail | `suppliers/`, `suppliers/{supplier}/` | Search, add or edit, deactivate or restore, view contacts, catalogue, mappings and synchronization history with permitted fields. |
| Products and detail | `products/`, `products/{product}/` | Search, filter, paginate, create or archive, inspect supplier observations and history. Link to bulk load and stock-only exports where authorized. |
| Imports and upload | `imports/`, `imports/new/` | Jobs by supplier, kind, status or origin. Select stock feed or catalogue load, configure upload and open status. |
| Import review and result | `imports/{job}/` | Validation progress, error details, unmatched rows, stock/cost diff, approve, reject, refresh stale preview or roll back where eligible. |
| Reports | `reports/{report}/` | Availability, out-of-stock, supplier, cost changes, unmatched SKUs and synchronization. Select permitted filters, inspect results and export CSV or XLSX. |
| Company settings and members | `settings/`, `settings/members/` | Company profile, currency, time zone, invitations, role changes and membership removal. |
| Mappings | `settings/mappings/` | Supplier mappings by file type with revision history. Also reachable from supplier detail. |
| Automation and notifications | `settings/automation/`, `settings/notifications/` | Connector settings and execution log, per-supplier mode, recipients and notification outcomes. |
| Audit | `settings/audit/` | Filter authorized audit history by date, event and actor. Open the permitted linked record. |

## F-01 — Create or join a company

1. A new user registers with email and verifies it. The sign-in flow returns the user to the requested authorized company context or opens the company selector.
2. To create a company, the user enters company name, currency and time zone, then lands on its empty dashboard as Owner. Setup actions link to creating a supplier and inviting teammates.
3. To join an existing company, the recipient follows an invitation, verifies the matching email and accepts. The account gains one scoped membership. For an invalid or expired invitation, show an actionable error and direct the recipient to the inviting Owner for a fresh invitation.
4. In the company switcher, choosing another membership opens that company's dashboard. Protected URLs check company access on each request. For an unknown or inaccessible company, offer a return to the company selector without revealing company details.
5. Users who lose access to their password request a reset and receive a generic acknowledgment. A valid link permits a new password and returns to sign-in. Expired links offer a fresh-request path. [Account stories](USER_STORIES.md#us-01--account-and-company)

## F-02 — Prepare suppliers and the catalogue

1. A Manager creates a supplier, adds approved contact details, and saves a CSV or XLSX mapping revision. The page explains required SKU and quantity columns, optional cost and the XLSX sheet choice.
2. From Products, the Manager creates the first item with opening quantity and cost or selects bulk catalogue load, chooses the supplier and downloads the fixed template. Search and filters show the submitted records after approval.
3. Bulk upload displays queued and validation states, then a create-only preview or actionable field and row errors. If the review is approved and the submitted keys are still available, create all products and show the result. A conflicting key leaves the catalogue unchanged and prompts correction and resubmission.
4. Managers can archive or restore a product, or deactivate or restore a supplier. Confirmation explains the impact on matching and reports. Inactive records stay reachable from history for permitted users. [Catalogue stories](USER_STORIES.md#us-05--product-catalogue)

## F-03 — Upload, review and apply a stock feed

1. An Operator chooses an active supplier and mapping revision in Imports, adds the source extract time, then selects a CSV or XLSX file. The confirmation shows supplier, mapping and time zone. Submission returns a job link with progress states that remain available after navigation.
2. The job validates the file. Repeated submissions return the existing job. Failed validation shows the failed fields, source row numbers where available and a reason to correct the file or mapping. A clean file with matches opens preview. The unmatched list explains what will be skipped.
3. The Manager inspects quantity, availability and cost differences, sees unchanged and unmatched counts, explicitly confirms cost changes and acknowledges unknown rows where present, then approves the current review or rejects with a reason.
4. During apply the page shows progress and prevents accidental duplicate actions. Success shows the committed counts and links to stock, cost and synchronization history. A valid no-change observation shows the source time and zero changed rows.
5. If a still-fresh preview is stale, the Manager refreshes and reviews the new differences. An expired source timestamp requires a newer extract. A transient failure offers a retry of the same approved revision when still valid. A completed duplicate returns the original result. [Stock rules](BUSINESS_RULES.md#state-approval-and-concurrency)

## F-04 — Resolve incorrect changes

1. A Manager opens an applied stock job in synchronization history, reviews the affected set and opens the rollback confirmation. The confirmation explains what values will be restored and that the source freshness watermark will remain.
2. The Manager supplies a reason and confirms. The result links the original job and the reversal. Product history shows both events.
3. If any affected product has changed or a rollback prerequisite fails, show the reason and leave the whole set unchanged. The Manager can request a fresh, corrected extract and send it through the standard review flow. [Recovery story](USER_STORIES.md#us-10--recovery-and-rollback)

## F-05 — Run and monitor scheduled email intake

1. The Owner configures the approved pilot mailbox and one supplier via the connector, selects mapping, time source and review mode, and confirms recipients. A synthetic attachment is used to verify the connection before enablement.
2. On schedule, n8n polls the mailbox, checks the approved sender and attachment conditions, supplies the approved source extract timestamp and sends each eligible attachment via the inbound webhook. The connector keeps message and attachment IDs and can read the status of its own jobs.
3. A manual-review feed or valid exception appears in Imports. A clean eligible automatic observation applies after server rechecks. The assigned manager follows a secure link on a review or failure event if enabled.
4. The run log identifies the delivery, attempts and job or terminal outcome. Transient errors retry on schedule, and invalid files surface validation details. For exhaustion, the Owner verifies configuration and the connector can retry a recoverable delivery with the original key. The normal manual upload flow remains available. [Scheduled automation story](USER_STORIES.md#us-11--scheduled-email-automation)

## F-06 — Examine availability and export reports

1. A Viewer opens Dashboard or Products, searches by SKU or product name, filters by supplier or availability, and checks the last supplier observation date.
2. In Reports the user selects an authorized report and filters it by supplier and applicable status or date. If results are empty, the page retains the filters and offers clearing them.
3. The user downloads CSV or XLSX. The export uses the same filters, company and field permissions. A Manager can additionally export supplier cost changes and unmatched or synchronization records where appropriate. [Reports story](USER_STORIES.md#us-12--reports-and-exports)

## F-07 — Administer access and investigate events

1. The Owner opens Settings, invites or revokes a member, changes a role or updates profile and notification preferences. The page explains validation and constraints before changes apply.
2. The Owner or Manager can locate supplier mapping changes, approvals, reversals and connector outcomes through permitted Audit and Automation views. Each event shows actor or service, timestamp, company and outcome.
3. A user facing a role restriction has a route back to an authorized view. A person with access to two companies can change company without carrying a draft or filter that refers to another company's data. [Settings story](USER_STORIES.md#us-14--settings-notifications-and-audit)

## F-08 — Submit and query through the API

1. An authorized session client requests paginated product, supplier or availability data using the selected company context. The response carries the permitted fields and consistent filters. Requests with an unknown object are handled without disclosing its existence.
2. An Owner, Manager or Operator with the applicable role submits the same import payload as the UI and receives a job reference or its existing equivalent. The status resource reports the same lifecycle and constrained details.
3. The connector authenticates separately to the inbound webhook, submits an authorized stock job with the delivery key and checks its scoped status. Authentication, limit and validation errors have stable codes that distinguish retryable from terminal outcomes. [API story](USER_STORIES.md#us-13--api-and-webhook)

## Interaction acceptance

- Use blue and white with sufficient contrast. Pair status colors with clear text. Show persistent status and concrete counts when known, with loading, empty, success and error states.
- Use semantic headings, form labels, error summaries linked to fields, visible focus and keyboard-accessible controls. Return focus after dialogs close. Make progress and status changes accessible to assistive technology.
- Present stock, low stock and out of stock as clear dashboard values. Use a chart with a text equivalent and current period context. Report supplier observation time explicitly.
- Keep tables usable on small screens with responsive wrapping or a labeled scroll region. Include stable pagination, filters, result count and explicit upload and export formats. Validate the scoped flows against the proposed accessibility target. [W3C WCAG 2.2](https://www.w3.org/TR/WCAG22/)
