# StockSync user stories

**Phase 1 | MVP acceptance scenarios**

These scenarios are planned outcomes. Run them on the release candidate using company-scoped fixtures and record the evidence. Domain and authorization details come from the business rules and access matrix. [Business rules](BUSINESS_RULES.md) · [Permissions](MVP_SCOPE.md#permissions)

## US-01 — Account and company

As a buyer or business owner, I want my own account and company so I can work privately and recover access.

- Given a new valid email, verification activates signup. An expired or already used link prompts a safe resend or sign-in path.
- Given a verified member who creates a company, company and Owner membership are committed together. The company opens with its selected currency and time zone and an empty dashboard.
- Given a reset request, known and unknown emails receive the same public response. An eligible account receives a time-limited, one-use reset link. A successful reset invalidates prior sessions. Logout invalidates the active session.

## US-02 — Memberships and permissions

As an Owner, I want to invite colleagues with defined access and manage it when responsibilities change.

- Given an invitation for an email and role, only a verified account for that email can accept once before expiry. Membership grants access only to the inviting company.
- Given membership in two companies with different roles, switching changes records and allowed actions. A company identifier from any other company yields no record or data.
- Given a removed member or downgraded role, the next request uses the updated permissions. Removing or demoting the last active Owner fails without changing membership.

## US-03 — Dashboard

As a stock manager, I want to see current availability and recent exceptions so I can choose what to handle first.

- Given active catalogue quantities of 0, 5 and 6 and threshold 5, the dashboard shows 3 active products, 2 in stock, 1 low stock and 1 out of stock. The chart shows one in each of its three buckets.
- Given recorded updates, cost changes, import failures and activity, an authorized user can follow the dashboard entries to their accessible details. Viewer output omits cost and import activity, and company totals are scoped to the active company.
- Given a new company, the dashboard shows zero counts and relevant setup actions. Chart labels and equivalent figures are available to a keyboard and screen-reader user.

## US-04 — Suppliers and mappings

As a Manager, I want to maintain supplier contacts and feed layouts so repeat files are easy to process.

- Given valid contacts and CSV or XLSX settings, I can create a supplier, edit contacts, save a mapping revision and find its catalogue and synchronization history.
- Given an existing queued file and a later mapping edit, the existing file keeps its mapping version. A new submission can select the revised mapping.
- Given a deactivated supplier, new jobs and attempts to apply queued work are blocked. Previous data remains visible to permitted users. Reactivation restores the supplier to current views with its last observation date.

## US-05 — Product catalogue

As a Manager, I want a searchable supplier-linked catalogue and a staged way to add records in bulk.

- Given valid opening stock and cost, creating a product records its internal SKU, supplier SKU, category and supplier. A duplicate key is rejected even if an existing record is archived.
- Given multiple pages of records, search by product name, internal SKU or supplier SKU and filter by supplier, category, availability or permitted archive state. Filters persist across page navigation.
- Given a valid bulk catalogue batch, the preview shows records to create and detects conflicts. On approval all records commit together. A conflict introduced before apply prevents all creates.
- Given an archived product, it stays in historical records and is excluded from current counts and matching. A Manager can restore it with the same identifiers.

## US-06 — Upload and validation

As an Operator, I want to upload a supplier stock file and see whether it can be reviewed.

- Given an active supplier, mapping and valid source timestamp, I can upload CSV or XLSX and open the job. The view reports progress using state and provides actionable limits and format guidance.
- Given malformed content, mapped-field formulas, invalid quantities or costs, or repeated canonical SKU values, the job ends with diagnostics and no update. Row-level diagnostics identify rows and fields without exposing unsafe content.
- Given a repeated submission with the same job key, the system returns the existing job. A corrected file or applicable revised mapping can be submitted after a validation error.

## US-07 — Exception review

As a Manager, I want to investigate unknown SKUs and see what will change before applying a feed.

- Given valid known and unknown rows, preview shows each matched row's current and proposed values and a separate list of unknown rows. Unknown rows remain outside the change set. Approval requires acknowledgment of unmatched rows.
- Given no matched rows, the job fails without creating stock or products. A Manager can export the unmatched list where it exists and correct the catalogue or obtain a corrected feed.

## US-08 — Approval and apply

As a Manager, I want to approve a specific version of the preview so an outdated decision cannot overwrite newer observations.

- Given a current review with valid rows, approval commits the matched set, observation times, history and job outcome together. Rejecting with a reason leaves stock and costs unchanged.
- Given a changed product version and a still-fresh feed, approval produces a stale preview and a refresh path. Given an old or equal source timestamp, approval is blocked and a newer extract is required.
- Given concurrent approvals or a retried response after commit, one transaction applies changes and the requests resolve to one stored result.

## US-09 — Cost changes

As a purchasing manager, I want the previous and proposed supplier cost, the difference and the percentage so I can review increases and decreases.

- Given a change from 10.00 to 8.50, the preview shows both values, −1.50 and −15.00%. A previous value of zero displays an unavailable percentage, and a blank incoming cost leaves the existing cost unchanged.
- Given any changed cost, automatic apply stops at review and an authorized reviewer must explicitly confirm the cost changes. Successful apply records before/after history and exposes an alert to permitted roles.

## US-10 — Recovery and rollback

As a Manager, I want to recover safely after a write failure or an erroneous approval.

- Given a transient write interruption before commit, every stock and cost value remains at its prior state. A safe retry uses the same job and approved revision while its preconditions hold.
- Given a reversible job and a reason, rollback restores all changed products and records a separate reversal while retaining the supplier freshness watermark.
- Given a subsequent product change or inactive supplier or product, rollback refuses the whole reversal. It offers the authorized path of obtaining a fresh corrected extract.

## US-11 — Scheduled email automation

As an Owner, I want an approved supplier attachment to enter the same validation process on schedule, with visibility into failures.

- Given an authorized mailbox delivery in manual mode, a valid attachment creates one reviewable job. Redelivery resolves to the same job. An unapproved sender or irrelevant attachment records a sanitized ignored reason.
- Given automatic stock-only mode, an eligible scheduled observation applies once. A cost change or unmatched SKU routes a valid mixed file to a reviewer. Invalid input fails without touching stock.
- Given transient delivery failure, attempts remain linked, retries use the same delivery key, and exhaustion is visible to Owners and Managers. Investigating the run leads to a job or a recorded terminal failure.

## US-12 — Reports and exports

As a Manager or Viewer, I want to filter and export the reports my role permits so I can share the current operational view.

- Given known fixtures, availability, out-of-stock, supplier, cost change, unmatched SKU and synchronization reports agree with their underlying catalogue and job records. Report navigation and filters are role-appropriate.
- Given an authorized filtered view, CSV and XLSX use the same filters and company scope and export safe literal spreadsheet text. A Viewer can export availability and out-of-stock rows without cost fields. Unauthorized requests are denied by the server.

## US-13 — API and webhook

As an internal integrator, I want a limited API and a scoped webhook so I can check catalogue data or send a scheduled feed securely.

- Given authorized session requests, product, supplier and availability endpoints list only allowed company fields and use consistent pagination. Protected writes require CSRF validation and role checks.
- Given a permitted connector credential, triggering the inbound webhook stages only a configured supplier stock job and returns a scoped status reference. A replay resolves to the existing result. Invalid credentials, altered idempotency requests and cross-company status requests are rejected.

## US-14 — Settings, notifications and audit

As an Owner, I want control over company settings, recipients and audit history so operational changes are accountable.

- Given my Owner membership, I can edit company profile, manage users, manage eligible notification recipients and configure the pilot connector. A Manager can revise supplier mappings and inspect the audit and automation histories.
- Given a review-needed, cost-change or failure event, allowed recipients receive a summary or a recorded delivery failure. Links require authentication and current permission.
- Given account, supplier, mapping, import, approval, reversal, export or automation configuration changes, audit history records the configured event, company, actor and outcome without storing uploaded rows or secrets.
