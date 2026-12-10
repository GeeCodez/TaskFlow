TaskFlow --- Next Development TODO
Scope: Build the organization module only. Do not begin project
functionality in this change set.

Working approach: Complete one phase at a time. Keep each change
small, reviewable, and tested before moving to the next phase. Do not
generate the entire module in one large implementation.

Agent instructions
1. Read AGENTS.md before making any changes.
2. Read the latest entries in agents.log to understand the current
   project state and determine the next log number.
3. Keep changes limited to the current phase. Do not implement later
   phases early.
4. Log every activity in agents.log, adding a new numbered entry in
   the required format. Never overwrite or delete existing entries.
5. Follow the existing project conventions and reuse existing
   functionality. Do not add unnecessary apps, models, abstractions, or
   duplicate code.
6. After completing a phase, summarize what changed, the files
   affected, tests run, and anything that needs a decision. Stop and
   wait before starting the next phase.
Phase 1 --- Review and finalize the organization models
Goal: Confirm that the existing models support the organization
actions before building on top of them.
- [ ] Review Organization, OrganizationRole, and
  OrganizationMembership.
- [ ] Confirm the meaning of Organization.is_active and
  OrganizationMembership.is_active.
- [ ] Confirm the unique constraint on (organization, user) and the
  intended reactivation behavior for previously inactive memberships.
- [ ] Confirm that organization creation records the creator in
  created_by and creates an OWNER membership.
- [ ] Review ownership-transfer and owner-removal/leave constraints.
- [ ] Identify only necessary model changes; do not add speculative
  fields or models.
- [ ] If model changes are needed, implement them and create the
  required migration.
- [ ] Run relevant model/migration checks.
Exit condition: The organization models and their lifecycle rules
are agreed and stable.
Phase 2 --- Build organization serializers
Goal: Add the simplest serializers needed for the agreed API
behavior.
- [ ] Implement OrganizationSerializer for organization creation and
  representation.
- [ ] Implement one OrganizationMembershipSerializer initially; do
  not create separate serializers for every membership action without
  a demonstrated need.
- [ ] Make server-controlled fields read-only, including IDs,
  timestamps, organization assignment where determined by the URL, and
  active status.
- [ ] Ensure the client cannot choose the initial OWNER role during
  organization creation or assign privileged roles when adding a
  member.
- [ ] Define how membership fields are represented to ordinary members
  versus organization OWNER/ADMIN, without exposing unnecessary
  personal information.
- [ ] Add serializer validation only where it belongs; keep
  business-operation rules in services.
- [ ] Add focused serializer tests.
Exit condition: The serializers accept only intended client input
and return the agreed representation.
Phase 3 --- Implement organization service functions
Goal: Put organization business operations in service functions
rather than embedding multi-step business logic in views.

Implement and test the following operations:
- [ ] create_organization: create the organization and its creator's
  OWNER membership atomically.
- [ ] update_organization: update permitted organization details.
- [ ] deactivate_organization: deactivate the organization without
  physically deleting it.
- [ ] add_organization_member: add a user, or reactivate an existing
  inactive membership where appropriate.
- [ ] remove_organization_member: deactivate a membership while
  preserving its record.
- [ ] leave_organization: allow a member to leave, subject to
  ownership safeguards.
- [ ] change_member_role: apply the agreed OWNER/ADMIN
  role-management rules.
- [ ] transfer_organization_ownership: transfer OWNER status
  atomically and preserve a valid owner.
- [ ] Use database transactions for operations that update multiple
  related records.
- [ ] Raise clear, predictable errors for invalid operations.
Exit condition: Each service function enforces its business rules
independently of HTTP views and has focused tests.
Phase 4 --- Implement organization permissions and visibility rules
Goal: Centralize authorization checks and define which organization
data each user can access.
- [ ] Implement a reusable check for active organization membership.
- [ ] Implement a reusable check for organization OWNER or ADMIN.
- [ ] Implement a reusable check for organization OWNER.
- [ ] Enforce the agreed role rules for adding/removing members,
  changing roles, deactivation, and ownership transfer.
- [ ] Ensure inactive members cannot access organization resources.
- [ ] Define member-directory visibility: ordinary members receive
  basic member information; OWNER/ADMIN may receive approved
  administrative fields.
- [ ] Ensure users can retrieve only organizations in which they have
  an active membership.
- [ ] Ensure organization detail access is limited to active members.
- [ ] Test both allowed and denied cases, including attempts to access
  another organization's records.
Exit condition: Authorization and visibility rules are explicit,
reusable, and tested.
Phase 5 --- Build the OrganizationViewSet
Goal: Expose organization-level operations through a controlled DRF
API.

Implement the agreed organization endpoints:
- [ ] POST /api/organizations/ --- create an organization.
- [ ] GET /api/organizations/ --- list the authenticated user's
  active organizations.
- [ ] GET /api/organizations/{id}/ --- retrieve organization
  details.
- [ ] PATCH /api/organizations/{id}/ --- update organization
  details.
- [ ] DELETE /api/organizations/{id}/ --- perform soft deactivation,
  not physical deletion.
- [ ] Connect the viewset to the appropriate serializer, service
  functions, permissions, and scoped querysets.
- [ ] Ensure client-supplied fields cannot override server-controlled
  values.
- [ ] Add focused API tests for success, validation errors, and
  authorization failures.
Exit condition: Organization CRUD/lifecycle endpoints work and
enforce the agreed rules.
Phase 6 --- Build the OrganizationMembershipViewSet
Goal: Expose membership operations without allowing users to bypass
organization rules.

Implement the agreed membership endpoints:
- [ ] GET /api/organizations/{organization_id}/members/ --- list
  members visible to the requester.
- [ ] POST /api/organizations/{organization_id}/members/ --- add a
  member.
- [ ]
  GET /api/organizations/{organization_id}/members/{membership_id}/
  --- retrieve membership information subject to visibility rules.
- [ ]
  PATCH /api/organizations/{organization_id}/members/{membership_id}/
  --- change a member's role only when authorized.
- [ ]
  DELETE /api/organizations/{organization_id}/members/{membership_id}/
  --- remove/deactivate a member only when authorized.
- [ ] POST /api/organizations/{organization_id}/leave/ --- allow the
  current user to leave, subject to ownership safeguards.
- [ ] POST /api/organizations/{organization_id}/transfer-ownership/
  --- transfer ownership only when authorized.
- [ ] Ensure membership lookups are scoped to the organization in the
  URL.
- [ ] Delegate business operations to services rather than
  implementing them directly in view methods.
- [ ] Add focused API tests for each action and its permission
  boundaries.
Exit condition: Membership endpoints work without exposing or
modifying memberships across organizations.
Phase 7 --- URLs, API behavior, and integration testing
Goal: Make the organization API coherent and verify the complete
request flow.
- [ ] Register the viewsets and configure nested organization
  membership routes.
- [ ] Confirm URL names, HTTP methods, status codes, and response
  shapes.
- [ ] Test the full flow: create organization → confirm creator is
  OWNER → add member → view members → change role → remove member.
- [ ] Test leaving an organization and transferring ownership.
- [ ] Test inactive organization and inactive membership behavior.
- [ ] Test cross-organization access attempts and role-escalation
  attempts.
- [ ] Run the relevant test suite and project checks.
- [ ] Update API documentation or README examples for the organization
  endpoints.
Exit condition: The organization module passes its tests and its API
behavior is documented.
Phase 8 --- Review and handoff
Goal: Close the organization change set cleanly before starting
project functionality.
- [ ] Review the diff for unrelated changes, duplicated logic, and
  unnecessary complexity.
- [ ] Confirm service functions own business operations and views
  remain focused on HTTP concerns.
- [ ] Confirm permission checks and queryset scoping both protect
  access.
- [ ] Confirm tests cover both permitted and forbidden actions.
- [ ] Report completed phases, files changed, migrations, tests run,
  and known limitations.
- [ ] Update agents.log.
- [ ] Stop. Do not start project models, serializers, services,
  permissions, or views until the organization module is reviewed and
  approved.
Final scope boundary: Project creation, project membership, project
roles, tasks, submissions, and project permissions are outside this
TODO. They will be planned as a separate change set after the
organization module is complete.