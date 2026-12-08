# P2.4e physical Android acceptance

**Superseded on 2026-12-07 before completion.** This procedure remains as historical evidence. Use the [Checkpoint 1 procedure](SHOWCASE_CHECKPOINT_1.md) for current acceptance.

Use Windows PowerShell 5.1, a physical Android 13 phone and the SDK 58 Expo Go runtime. Use fictional donor and recipient organisations, dedicated synthetic accounts and fictional location labels. The accepted baseline is 651 backend tests, 89 mobile tests and Alembic `0006` on both schemas. The P2.4b native operation-key check is already accepted. Retain the synthetic records and their cancellation history.

The disposable MySQL regression and the development upgrade to `0006` passed. Resume physical acceptance with the updated bundle and confirm backend health and readiness before the phone checks. [Accepted migration and backup evidence](P2_4_OPTIONAL_PREPARATION_MIGRATION.md#accepted-result-2026-12-07)

The installed Expo `58.0.26` compatibility map and SDK 58 Expo Go both use the community date/time picker `9.2.1`. FoodBridge uses its bundled Android calendar and clock modules directly. Restart Metro with the command below. Existing package pins and the lockfile are unchanged. [Expo SDK 58 date and time picker](https://docs.expo.dev/versions/v58.0.0/sdk/date-time-picker/)

## Start the USB loopback session

Start FastAPI with the existing development environment in one PowerShell window.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

Start Metro in a second window.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\mobile'
$adb = 'C:\Users\amitg\AppData\Local\Android\Sdk\platform-tools\adb.exe'
& $adb -d shell getprop ro.build.version.release
& $adb -d shell dumpsys package host.exp.exponent | Select-String -Pattern '^\s*versionName=' | Select-Object -First 1
& $adb -d reverse tcp:8000 tcp:8000
if ($LASTEXITCODE -ne 0) { throw 'API USB forwarding failed.' }
& $adb -d reverse tcp:8081 tcp:8081
if ($LASTEXITCODE -ne 0) { throw 'Metro USB forwarding failed.' }
$env:EXPO_PUBLIC_API_BASE_URL = 'http://127.0.0.1:8000/api/v1'
npm exec -- expo start --go --localhost --port 8081 --clear
```

Open the app in Expo Go. Use an existing verified synthetic owner for each role and a synthetic nonverified organisation and MEMBER fixture for read-only checks. The Gate 1 procedure covers onboarding and verification. Keep login details, keys and full response bodies out of acceptance notes. [Gate 1 procedure](GATE_1_ACCEPTANCE.md)

## Device checks

| Group | Steps and expected results |
| --- | --- |
| Donor and locations | Sign in as the verified donor owner. Open **Owned locations** and add two fictional locations. If their labels repeat, the list and picker show IDs to distinguish them. There are no address or coordinate inputs. Sign out and back in to confirm rediscovery. Open **Donor dashboard** and check the OPEN view, category filter, detail navigation and history filters. |
| Donation lifecycle | Check the main meal fields. Under **Available for pickup until**, use the native calendar and clock, verify the local display, then dismiss a second selection and check that the value stays intact. Try an invalid serving count and correct it. Complete the food declaration and publish without opening **Additional food details**. Verify **Preparation time unknown** in detail and history. Edit quantity alone and confirm preparation remains unknown and attestation stays fixed. Under **Additional food details**, dismiss **Just prepared** once, then explicitly confirm it or use **Select time**. Save with fresh attestation and verify a known time is shown. Use **Mark preparation time unknown** and attest again. Check that the pickup deadline stayed fixed. Change the pickup time once and check both confirmation actions. Cancel and verify read-only history. |
| Recipient lifecycle | Sign in as the verified recipient owner and use a synthetic owned location. Try capacity greater than demand, `1.0000` km and an end before the start. Correct them and publish with nonempty category and storage selections. Use the native calendar and clock for **Available from** and **Available until**, check the readable local dates and the future indicator, and edit both times once. Try creating another OPEN request at that location. Expect the occupied-location message. Cancel the original, verify its history and publish a new request at that location. |
| Reads, pagination and privacy | With at least 21 matching synthetic records, use **Load more** and confirm totals, deduplication and reset on refresh or filter change. Check location pagination with a populated synthetic list. As a nonverified owner and as a synthetic MEMBER, verify scoped reads and unavailable supply/demand writes. A pending owner can add a synthetic location. Check a wrong-role deep link and a valid detail link for another synthetic organisation. After logout, Back and protected deep links must keep content protected. After switching accounts, the prior rows, drafts and pending actions must be absent. |
| Offline and recovery | Load a dashboard and detail. Stop only Uvicorn, then refresh or return to the app. Existing reads are marked read-only. Restart Uvicorn and refresh. For mutation recovery, stop Uvicorn after the writable form is ready and submit once. Resume the API and refresh access. An ambiguous keyed create or cancel offers **Retry the same update**. An ambiguous PATCH or location create offers a current read and explicit review. If a receipt succeeds and the follow-up read fails, use **Retry current read**. Confirm one recovered creation and that current detail controls the displayed lifecycle. |
| Accessibility and cleanup | With TalkBack and enlarged text, check labels, feedback, calendar and clock dialogs, and scrolling with the keyboard open. Verify ordinary dates show no offset controls. In a device zone with a repeated time, confirm the form offers both offsets. For a skipped time, verify the form requests a different time. While a picker is open, leave the screen or background Expo Go and confirm the old selection cannot overwrite the form when you return. Restore the original device time zone after the check. Sign out and stop Metro and Uvicorn. |

While signed in, close and reopen Expo Go and verify session restoration and location rediscovery. To check an elapsed state, use a separate synthetic request location and a short future availability window. Wait until it ends, then confirm the record still shows OPEN alongside the elapsed notice, loses edit and cancel actions, and continues to occupy its location slot.

To exercise a protected detail link, run this in a third PowerShell window with Metro running. Use a synthetic record UUID.

```powershell
$adb = 'C:\Users\amitg\AppData\Local\Android\Sdk\platform-tools\adb.exe'
$syntheticId = [guid]::Parse((Read-Host 'Synthetic donation UUID'))
& $adb -d shell am start -W -a android.intent.action.VIEW -d "exp://127.0.0.1:8081/--/donations/$syntheticId" -p host.exp.exponent
```

Donor declarations do not certify food safety or guarantee allergen absence. Unknown allergens remain ineligible for future matching. Serving and capacity balances are arithmetic. Elapsed OPEN records keep their lifecycle, and an elapsed request retains its location slot. P2.5 owns expiry processing.

Record the date, Android and Expo Go versions, outcome for each group, and any unavailable fixtures or device checks. P2.4e and Gate 2 remain open until acceptance is recorded.

Unknown preparation is allowed for publication. The future automatic matching policy requires a known preparation time. A known time still must precede the pickup deadline and be at or before the server clock.
