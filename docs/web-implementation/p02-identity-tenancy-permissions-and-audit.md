# P02 web implementation plan — identity, tenancy, permissions and audit

**Status:** In implementation review as of 2 December 2026. The [Phase 2 completion plan](../p02-project-access-and-identity-plan.md) records the product flows and acceptance criteria. [Decision 0022](../decisions/0022-p02-project-administration-and-account-linking.md) updates the [approved baseline](../decisions/0019-p02-product-runtime.md). See the [backend plan](../backend-implementation/p02-identity-tenancy-permissions-and-audit.md) for the corresponding persistence and authorization work.

## P02.1 Projects and access management

- Change the workspace entry to **Your projects**. Show the user's projects and their current membership, incoming invitations, and their own join requests. Offer **Create project** with the new-project scope from the proposal. Keep signed-in empty and authorization-outage states distinct.
- Give each project its own administration page for members, teams, project resources, join links, and requests. Show administrator controls according to the capabilities returned by FastAPI for that project. Support multiple project administrators and explicit role delegation. Show the last-administrator constraint and recoverable revision conflicts when applicable.
- Let an administrator invite a verified account via its account reference. Show accept and decline to the intended recipient and withdrawal to an administrator. Allow a signed-in person to submit a join request from the private link, see a pending decision, or withdraw it. Limit the pre-membership page to the approved join context. Route unknown and hidden projects to the same safe state. Reload authorization after each mutation and ensure project switch, prefetch and direct URLs respect the same access boundary.

## P02.2 Sign-in and account methods

- Keep the configured loopback origin, existing `/sign-in` page, and Google and GitHub sign-in callbacks. Google and GitHub verify provider identity. Azure delivers password verification and recovery links. Keep generic feedback on ordinary sign-in and recovery. Use browser-bound confirmation for mail links, encrypted Secure HttpOnly host-only cookies, and exact same-origin CSRF checks. Successful sign-out returns to home. Show a warning if canonical revocation is unconfirmed.
- Add **Account → Sign-in methods** to list connected Google, GitHub, and email/password methods. Initiate current-method reauthentication, then separately prove and confirm the new method. Show confirmation, cancellation, retry, failure to connect a method, and blocked last-method removal without disclosing another account. Provide explicit confirmation before unlinking. After a committed change prompts a fresh login, return to sign-in with a generic reason. Successful login through any linked method opens the same project memberships.
- Keep sign-in distinct from linking in browser state and callbacks. Only the originating active account/session can finish the intent. Protect all account settings and decline cross-origin writes.

## P02.3 and P02.4 Scoped tools and independent approvals

- Pass browser actions to the existing same-origin BFF and use FastAPI's returned capabilities to render controls. Include a project inventory tool entry point that resolves access on every call. Indicate denied, unavailable, and stale results safely. Render only authorized results even when an action originated in a tool or a generated proposal.
- Add an approvals inbox and proposal detail within a project. Show exact before/after state, target scope, revision, expiry, requester, and decision or outcome. Other projects' proposals are outside the page's authorization.
- Guide eligible users through passkey enrollment and user-verified confirmation on the configured trusted origin. Provide explicit recovery for expired, cancelled, unavailable, and origin-mismatch cases. The local HTTP profile can still serve normal sign-in. Sensitive actions use the configured trusted HTTPS profile for acceptance.
- Refresh approval and capability status after each action. Surface review, rejection, expiry, material change, and once-only apply outcomes. Link the project audit history to visible proposal and operation details.

## P02.5 Audit and owner verification

- Add project audit filtering by correlation, scope and time with bounded paging. Display ordered records and safe actor/action details. Keep linked sign-in security activity scoped to the owning account and authorized security view. Keep accessible names, visible focus and meaningful error and loading states on all new pages.
- Verify with two independently authorized accounts in the configured web and API runtime. Exercise creation and delegation, invitation and join review, a sibling-project denial, sign-in through linked methods with stable membership, tool authorization, passkey confirmation, and correlated audit reconstruction. Record the browser results in [project status](../../PROJECT_STATUS.md).
