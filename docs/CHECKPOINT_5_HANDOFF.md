# FoodBridge Checkpoint 5 handoff

The original handoff below records the baseline and planning scope. The whole-donation amendment supersedes its serving-based flow and split acceptance criteria. The final scope uses one location per organisation and recipient-only verification. Use the current [decisions](DECISIONS.md) and [walkthrough](SHOWCASE_CHECKPOINT_5.md) for implementation and verification.

**Current status:** Checkpoint 5 was accepted and tagged `v0.4.0` at `d6ccd03` on `main`. The following sections preserve the original planning handoff. Use the acceptance record for the released scope and the hosted Android plan for the next milestone. [Checkpoint 5 acceptance](SHOWCASE_CHECKPOINT_5.md) · [Hosted Android plan](ANDROID_APK_HOSTED_PLAN.md)

## Accepted starting point

| Item | Accepted state |
| --- | --- |
| Repository and working branch | `amitg21/FoodBridge` at `C:\Users\amitg\Projects\FoodBridge`. Develop Checkpoint 5 on `develop`. |
| `develop` and `origin/develop` | `e6a4c6cb168d4fffe9d0d57fd5e3c2b2b61143b8`, the accepted Checkpoint 4 implementation. |
| `main` and `origin/main` | `2caee20c3f21571d1ff789a7ec0abc02721017ea`, the approved milestone merge. Its tree matches the accepted implementation. |
| Database | Development and disposable MySQL at Alembic `0010` with clean schema comparisons. The guarded development upgrade preserved 417 original rows across 13 tables. |
| Checkpoint 4 acceptance | 702 backend tests, 125 mobile tests and all five integrated physical Android checklist groups passed. TypeScript, ESLint, Ruff, `pip check`, the local Expo manifest check and the Android development bundle export passed. The backend run reported 22 existing SQLAlchemy deprecation warnings. |
| Native workflow | Windows PowerShell 5.1, native MySQL, physical Android 13 over USB ADB, Expo `58.0.26`, Expo Go `58.0.5`, React Native `0.88.1`, Expo Router `58.0.32` and `react-native-maps@1.29.11`. Keep the installed Node, npm and JDK baseline. |

The commit hashes describe the accepted branch tips at handoff. Inspect current refs, the working tree and installed manifests when the new thread starts. The handoff edits can be present as working-tree changes.

## What Checkpoint 5 must deliver

- **Role-specific Home.** Make Home the default authenticated root and preserve onboarding, verification and session restoration. Donor tabs are **Home, Donations, History, Profile**. Recipient tabs are **Home, Browse, Pickups, Profile**. Use the approved Home actions and summaries for each role, keep discovery and active pickup entry points, and verify Android Back from the new root.
- **Backend-derived statistics.** Show completed servings and distinct confirmed pickups for the authenticated organisation. Use committed `COMPLETED` reservations, their serving quantities and the appropriate donor or recipient association. Keep listing and active pickup activity separate. Plan how to handle organisations with no activity, access changes, refresh, retries and account switching. Reconcile a split donation across two recipient organisations using the same committed pickup records.
- **Final UI and accessibility.** Keep FoodBridge’s emerald `#16834D` branding. Refine the welcome/authentication, Home, discovery, donation, pickup, history and Profile workflows as a consistent Android experience. Cover accessible labels and touch targets, readable type and contrast, adaptive layouts, Android Back and loading, empty, error and offline states.
- **Portfolio release evidence.** Update the README and reproducible Windows/Android setup, architecture diagrams, screenshots and a synthetic walkthrough. Demonstrate geographic discovery, split reservation, OTP confirmation and reconciled Home totals on Android 13. Run focused development checks followed by one consolidated backend and mobile run and record physical acceptance against the approved matrix.

## Accepted behaviour to preserve

- Five-field synthetic donations and their lifecycle, the edit freeze after reservation, and historical request and declared-donation compatibility.
- Direct serving reservations, cancellation, expiry, concurrency, exactly-once completion and account-isolated OTP retention with fresh status revalidation.
- Verification and reverification, owned synthetic primary locations and legacy manual origins. Preserve scoped access to existing pickups and history.
- City and radius filters, shared geographic map and list results, coarse discovery data, manual and schematic fallbacks, immutable pickup destinations and authorised directions. Keep exact pickup details out of dashboard, history and discovery responses.
- Keep discovery, demo accounts, locations, handovers, metrics and portfolio media synthetic. Continue using the approved local workflow. Installable builds, signing, publishing, hosting, dependency upgrades, schema changes and Git release actions need their applicable separate decisions or approvals.

## First deliverable in the new thread

Return one inspection-based technical plan. List the verified baseline and any drift. Propose the aggregate queries and authorisation model, API contract, metric definitions, navigation and screen hierarchy, UI design direction, implementation order, and test and portfolio evidence. Identify actual decisions or blockers and whether a migration or new dependency is needed. Keep the first pass read-only and wait for approval before implementation.

Trace core scope to matrix rows **1, 28, 30, 34 and 36** for identity, Home metrics, final UX, verification workflow and portfolio materials. Include rows **2–11, 13–21 and 32** where the plan touches frozen authentication, geography, pickup, history, compatibility or offline behaviour. Use rows **29, 31, 35, 37 and 38** to identify excluded metrics, optional polish, deferred deployment work, separate release decisions and product exclusions.

Read these before planning.

- [Repository instructions](../AGENTS.md), [roadmap](../ROADMAP.md), [approved matrix and screen inventory](FOODBRIDGE_VISION_PROPOSAL.md), and [product requirements](PROJECT_SPEC.md).
- [Architecture](ARCHITECTURE.md), [decisions](DECISIONS.md), [API](API.md), and [database](DATABASE.md).
- [Posting and browsing acceptance](SHOWCASE_CHECKPOINT_1.md), [reservations and privacy acceptance](SHOWCASE_CHECKPOINT_2.md), [OTP acceptance](SHOWCASE_CHECKPOINT_3.md), and [geographical discovery acceptance](SHOWCASE_CHECKPOINT_4.md).
