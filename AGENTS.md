# FoodBridge — instructions for Codex

## Mission and source of truth
FoodBridge is an Android-first portfolio showcase for geographic discovery, fictional multi-item donations, exclusive whole-donation reservations and secure pickup confirmation. Development and demonstrations use synthetic data exclusively.

Read this file, `ROADMAP.md`, and the relevant documents in `docs/` before changing code. `PROJECT_SPEC.md` defines scope; `ARCHITECTURE.md` defines system boundaries; `DATABASE.md`, `API.md` and `MATCHING_ALGORITHM.md` define technical contracts; `DECISIONS.md` records rationale. If they conflict, identify the conflict before implementation and propose a documented resolution. Do not silently change the agreed scope.

Reference the applicable rows of the [approved requirements traceability matrix](docs/FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix) in every checkpoint plan and in final release acceptance. Preserve accepted requirements, checkpoint evidence, and historical decisions.

Checkpoint 5 is accepted as `v0.4.0`. Use the [acceptance record](docs/SHOWCASE_CHECKPOINT_5.md) for the released local workflow and the [D5 acceptance record](docs/RAILWAY_DEPLOYMENT.md#d5-acceptance-and-local-delivery) for the signed Android APK. Verify the current Git baseline before implementation.

D3 local and D4 hosted evidence are recorded in the [Railway runbook](docs/RAILWAY_DEPLOYMENT.md#d4-acceptance-on-railway-trial). D4 closed on Railway Trial after private Linux and MySQL checks, public HTTPS and hosted workflow acceptance. Follow the runbook for the recurring Free transition. Continue local testing with native Windows and physical Android.

## Environment and stack
- Windows native development; PowerShell, Git, VS Code, Node 24, npm, Python launcher (`py`), JDK 17, Android SDK 36 (37 also installed), ADB, and native MySQL on localhost:3306. Physical Android 13 phone; no emulator, Docker, WSL or virtualization required locally.
- Mobile: React Native, Expo, TypeScript, Expo Router; npm and committed lockfile. Start with Expo Go where supported; use a compatible development build when native modules require it.
- Backend: Python, FastAPI, Pydantic, SQLAlchemy, Alembic, PyMySQL, pytest. Start with installed Python 3.14; verify dependencies; if incompatible, propose a supported side-by-side Python version. Do not change system installations without approval.
- Database: existing MySQL Windows service; check actual server version and compatibility. Use a dedicated application account, never root at runtime.
- The accepted Checkpoint 4 map baseline uses `react-native-maps@1.29.11` in Expo Go `58.0.5` on physical Android 13, with map, list, schematic and manual selection available. Additional map or routing providers, device location and custom builds require separate decisions. The core demo requires no external dataset, developer-supplied map key or cloud account.

## npm commands on Windows
- Use `npm` and `npx` in all new development instructions. Run `npm ci` for a clean locked install, `npm install` for an approved dependency change, and `npm run` to list or run project scripts.
- From `mobile/`, start USB Metro with `npm exec -- expo start --go --localhost --port 8081 --clear`. Check Expo compatibility with `npx expo install --check`.
- If Node.js or npm is unavailable in PowerShell, check `Get-Command node,npm,npx`, `nvm list`, and the NVM configuration and PATH first. The [README troubleshooting section](README.md#troubleshoot-nodejs-and-npm-on-windows) has the verified absolute Node.js fallback. Preserve historical execution records as recorded.

## Non-negotiable scope
- Roles: donor, recipient, collector (later), administrator. Organisation-scoped permissions and recipient verification. Self-registration never grants administrator or verified status.
- Showcase: the five checkpoints in `ROADMAP.md` govern the synthetic donation form, geographically scoped discovery for both roles, whole-donation reservation and release, secure in-app OTP pickup, history and role-specific dashboards. Preserve the accepted Checkpoints 1 through 4 records as historical evidence. The approved Checkpoint 5 change replaces split reservations for new listings.
- Geographic discovery is a core requirement. Apply city and distance filters on the server, share eligible map and list results, keep markers coarse, and allow manual location selection. Keep exact details and directions within authorised access to immutable pickup destinations. Leave existing unmapped locations unmapped until explicitly assigned.
- Donor owners can post and use nearby discovery after confirming their location. Donor Home, Profile, onboarding and Location omit verification badges, requests and pending-approval wording, including for historically approved donors. Account suspensions still apply. Recipients confirm a server-validated pin before first-time verification and need recipient approval to browse and reserve. The admin verification queue lists recipient organisations. Eligible owners can change location without a new review. Use the saved pin for discovery and new donations. Support place search and direct map placement. Preserve the pickup location recorded on earlier donations.
- Superseded: recipient demand forms, request-driven matching and rematching, and automatic allocation. Preserve existing request and declared-donation data and archived acceptance evidence. Keep superseded request and saved-location workflows out of the active app router.
- Deferred beyond the showcase: collector logistics, inbox and push notifications, a full administrator dashboard, advanced simulations and benchmarks. Checkpoint 5 includes scoped donation and pickup statistics.
- Excluded: event surplus prediction, event datasets, QR verification, SMS OTP, paid-service requirements, unnecessary ML, microservices, payments and public donor home addresses.
- Use synthetic data and simulated handovers throughout development. Real operation requires separate operational/legal review, including recipient approval, authorised adult collection partners and food-handling procedures. Do not claim automated food safety certification.

## Working protocol
1. Read relevant files and inspect the existing repository, branch, dependencies and working tree. Do not overwrite unrelated user changes or replace the existing README without retaining useful content.
2. Pick exactly one unchecked roadmap task (or the specific task requested). State a brief plan and acceptance criteria. Ask before broad architecture changes, destructive migrations, paid services, system installations or public deployment.
3. Implement the smallest vertical slice possible. Business logic belongs in backend services; algorithms must be deterministic pure functions where practical. Keep API routes thin and use typed schemas.
4. Add positive, negative and permission tests; run relevant checks. Do not hide failures, skip tests just to pass CI, fabricate benchmarks or claim tests not run. Record environmental blockers and manual device checks honestly.
5. Update impacted docs and roadmap checkboxes only when criteria are verified. Report changed files, commands, test results, limitations and suggested next task. Stop at the requested boundary.
6. Never commit secrets, real addresses, tokens, passwords, signing keys, OTP values or personal data. Do not print them in logs. Never delete existing MySQL data or reset a non-test database. Do not push or merge without user direction.

## Git version control policy
- For Railway preparation on `develop`, wait for explicit owner approval before committing or pushing. See the [Railway runbook](docs/RAILWAY_DEPLOYMENT.md) for the separate D4 deployment and D5 APK approvals.
- Create a focused Git commit after each successfully completed roadmap task. Verify the task's acceptance criteria and run the relevant tests, lint checks and type checks before committing. Leave failed or unverified implementations uncommitted.
- Update `ROADMAP.md` only when the task is genuinely complete.
- Review `git status` and `git diff`, including the staged diff, to ensure the commit includes only task-related changes. Keep unrelated changes out of the commit.
- Use descriptive Conventional Commits messages.
- Never commit credentials, local `.env` files, generated dependencies, virtual environments or sensitive information. Keep the tracked `.env.example` limited to safe defaults and empty secret placeholders.
- Get explicit user approval before pushing, merging branches, opening pull requests or creating release tags. Force-pushing or rewriting existing Git history requires explicit user approval.
- After each successful commit, report its hash, message, branch and working tree status.

## Branching and release policy
- Use `develop` as the primary development branch and continue work there after each phase release. Keep `main` stable and functional.
- Merge `develop` into `main` only after the phase is complete and its documented gate acceptance criteria pass. Run the full regression suite and complete a code review before the phase merge.
- Prepare a pull request summary covering implemented features, test results, known limitations and remaining work. Recommend a semantic version tag for each completed phase. Follow the approval requirements above when opening the pull request, merging or creating the tag.

## Engineering conventions
- Use `/api/v1`, JSON, UTC ISO-8601 timestamps and the errors in API.md. Use food items for showcase donations. Integer servings remain part of the older compatibility contracts. Server time is authoritative.
- Keep `/api/v1/health` independent of DB credentials and JWT/OTP secrets. Readiness uses DB credentials and authentication requires its JWT secret. Checkpoint 3 handover verification requires a separate OTP secret. Optional integrations stay disabled unless explicitly enabled and configured.
- Enforce access control on each resource/action, not only UI visibility. Passwords use Argon2id; tokens are short-lived with revocable refresh sessions. In-app OTP is for handover, not login; use secure random codes, keyed digest, expiry, attempt limit and atomic consumption.
- Prevent overselling supply and demand with MySQL transactions, row locks in stable order, unique constraints and idempotency. Use migrations, not schema auto-creation in production. Test concurrency against MySQL, not solely SQLite.
- Bind each new showcase donation to the donor's current primary location at publication. Lock the donation when competing organisations reserve it and persist the exclusive hold atomically. OTP completion consumes the active reservation and closes the whole donation in the same transaction.
- Use parameterized ORM queries, validated inputs, bounded pagination and request sizes. Avoid logging secrets or exact pickup coordinates. Only assigned participants may view precise pickup details.
- Provide loading, empty, error and offline states; cached data is read-only. All acceptance, reservations and OTP operations require server connectivity. Accessibility: contrast, labels, readable sizes and touch targets.
- Keep dependencies minimal; pin compatible versions and commit lockfiles. No real API keys in mobile source. Route API keys live on backend.
- Simulation must use separate database or isolated in-memory fixtures; never mutate live records or send real notifications.

## Definition of done
A task is done only after its explicit acceptance criteria are met, relevant tests pass, authorization and edge cases are covered, documentation is updated, and any unverified manual checks are stated. A working local prototype is not a claim of production readiness.
