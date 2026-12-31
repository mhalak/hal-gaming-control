# Changelog — HAL Gaming Control

[← Project home](../README.md) · [Guides](README.md)

Kids call them new levels. Developers call them releases. Parents call them *“What did you change this time?”*

This is the **human-readable development changelog**. For full technical release notes, see [HA release history](ha_releases.md) and the [Windows deployment guide](windows_deployment.md).

> **Preview software, not a deployment log.** Version numbers below describe changes recorded in source; they do **not** prove that a tagged GitHub Release, a signed Windows installer or an update on any real PC/HA instance exists. Always check the deployed build and the [current compatibility/deployment instructions](known_limitations.md).

**Current source (Preview 64):** **Home Assistant 0.19.11** and **Windows agent 0.5.8**. For the latest declared versions, see [`release.json`](../release.json).

**🚨 BREAKING CHANGE** means an upgrade can require manual action or break compatibility with prior configs, entity IDs or MQTT payloads. Follow the linked migration instructions before updating; do not assume a normal in-place upgrade is safe.

## Home Assistant integration

### 0.19.11 — Foreground accounting continuity

- Keep saving confirmed play history beyond 8,192 intervals.
- Skip gaps when an MQTT snapshot is lost and resume counting on the next consecutive matching pair.

### 0.19.10 — Restriction reason popup (#312, #313)

- Add an optional `show_restriction_popup: true` field to the existing native `terminate_game` action, alongside `require_restriction: true`. Show the authoritative restriction reason only after a correlated successful Windows process-exit confirmation.
- Explain exhausted daily/weekly/game budgets, scheduled hours, penalties, cancellations and parent suspension. Reuse the existing popup v2 renderer with hidden countdown and progress; preserve ordinary manual controls and existing warning automations.
- Requires Windows agent 0.5.7 advertising exit confirmation and popup v2. Older agents retain existing termination behavior without the new popup. Missing, rejected, expired or duplicate results do not open the notice. Enable the option explicitly in the enforcement automation after compatible updates; no new automatic enforcement is installed.
- Preview 62; physical acceptance remains outstanding. No storage migration or entity ID changes.

### 0.19.9 — Show signed Sync differences (#309, #310)
- Show every eligible finite Sync peer, including zero and negative remaining-time differences, so a shared schedule deadline is visible instead of producing an empty list.
- Zero, negative and above-cap rows are informational only; selecting them never grants or deducts gaming time. Positive eligible rows retain explicit source selection, fresh validation, exact-second grants and Undo.
- Expose sync_status on the existing Select to distinguish an empty list from a calculation error. No new entities or Windows protocol changes.
- Preview 61 / Windows 0.5.6 unchanged. Physical validation remains outstanding.

### 0.19.8 — Sync remaining gaming time with device selection (#307)
- Sync now matches the remaining effective gaming time of an explicitly selected PC, not the sum of discretionary bonuses. The native dropdown previews the extra duration, friendly device name and remaining time; it refreshes every five seconds and rechecks the selected source on execution.
- Exclude offline, unknown, unlimited, disabled, suspended and cancelled sources, and peers without a positive eligible difference. Record the source name and identity with each new exact-second Sync Bonus; preserve existing Undo, budgets and gaming history.
- **Migration:** replace references to the retired Sync button with the native Select entity. The administrator action `hal_gaming_control.sync_bonus` now requires both `device_id` and `source_device_id` (HA device registry IDs).
- Preview 60 / Windows 0.5.6 unchanged. No Windows protocol or binary changes; supervised physical validation remains outstanding.

### 0.19.7 — HA-authoritative termination clean cut (#280)
- Retire the old direct Terminate game button and fixed PRESS command. The existing Terminate active game button and native terminate_game service retain the verified one-process protocol and entity ID.
- Remove obsolete local game names and action selections from HA configuration, keep Lock PC and device-scoped registry identity. Profile Copy no longer transfers the retired actions option; budgets, tracked apps, bonus journals and Recorder history are preserved.
- Requires Windows 0.5.6 for guaranteed targeted capability even with a stale local catalog. Replace zero-crossing enforcement automations with the native restriction_violated trigger; physical validation remains outstanding.

### 0.19.6 — Closed schedule receipt and restriction diagnostics
- Show a closed schedule explicitly even when it permits zero minutes, and identify the adjusted daily accounting.
- Allow an explicit parent bonus to temporarily open a closed window before the first scheduled start; keep recurring settings and suspension/penalty guards unchanged.
- Report missing verified termination capability during sustained restricted play in the existing Error state sensor. No automatic enforcement or MQTT contract change.

### 0.19.5 — Native diagnostic Activity causes (#296)
- Record a concise native Logbook cause per semantic Error state transition, linked to the actual sensor state context. Preserve full incident evidence in attributes; no event for unchanged state/reason. Native frontend rendering depends on HA version and Recorder filters.

### 0.19.4 — Diagnostic incident evidence (#296)
- Explain readiness transitions with structured, sanitized snapshots of receive/accept ages, clock delta, foreground/display evidence and remote diagnostic status. Retain the last eight completed non-OK intervals, counts and durations since integration load; no new sensor or accounting change. Native Activity cause attribution is a follow-up.

### 0.19.3 — Windows diagnostics (#291)
- Read-only, nonce-bound Windows fault reports enrich the same Error state entity. Missing or unsupported remote diagnostics do not imply health; existing v3 telemetry and accounting are unchanged.

### 0.19.2 — Budget Overview initialization (#294)
- Preserve the default TOTAL row and unknown usage when all budget amounts are non-numeric; prevent select setup from failing with a TypeError.

### 0.19.1 — Error state diagnostics (#291)
- One always-enabled diagnostic sensor per device; bounded, prioritized HA errors and safe clock-skew details, independently of normal telemetry readiness.
- HA-only diagnostic scope; Windows diagnostic reporting is a follow-up. Existing accounting and MQTT v3 acceptance remain unchanged.

### 0.19.0 — Public holidays (#140)
- Explicitly select a supported country and confirm local public holiday data; verified dates use existing weekend budget and schedule rules.
- Preserve overnight start dates, historical bonus replay, validated Profile Copy and separate Sync/Unlimited credits. Default off; source candidate only.

### 0.18.0 — Sync bonus (#276)
- One-shot exact-second parent top-up to match the largest current-day discretionary bonus; no peer mutation or automatic sync.
- Preserve separate verified Unlimited credit and existing Undo rules. Journal v2 requires a compatible backup for downgrade. Source candidate only.

### 0.17.0 — Verified Unlimited bonus (#164)
- Compensate verified gaming during Unlimited without rewriting recorded usage or double-counting Screen Off Bonus overlap.
- Preserve device-local journal, suspension precedence and existing MQTT contract. Source candidate only.

### 0.16.2 — Verified telemetry recovery (#288)
- Recover subscriber-only MQTT reconnects, re-arm foreground on accepted epoch changes and log invalid telemetry without log flooding.
- Preserve verified history, v3 freshness and anti-replay checks. Requires synchronized PC and HA clocks.
- Windows 0.5.3 clears stale private receipts and starts a new publisher epoch after a clock step. No protocol shape change or deployment yet.

### 0.16.1 — Repeated restriction enforcement and Gaming Penalty (#280, #282)
- Native opt-in violation trigger for restricted tracked gameplay, including relaunches and late offers.
- Guarded termination rechecks current rules; existing warning trigger and Windows agent remain unchanged.
- Daily gaming penalties and complete day cancellation, with reversible native controls; source candidate only.
- Source candidate; verify on a real PC before enabling enforcement.

### 0.16.0 — Profile Copy and Configure icons (#266)
- Copy another PC’s persistent configuration in one native dropdown submission, including offline sources.
- Preserve the destination’s identity, gaming history, bonus grants and active Unlimited override; never transfer Windows installation authorization.
- Add four Configure menu pictograms and regression tests. Windows 0.5.2 and Unified MQTT v3 unchanged.

### 0.15.1 — MQTT thread-safety hotfix (#263)
- Dispatch termination offers, popup events and discovery callbacks on the HA event loop.
- Notify only the termination button when a capability changes rather than refreshing all coordinator listeners.
- Pair with Windows 0.5.2 for termination offers bound to the actual verified Unified v3 observation.

### 0.15.0 — Smart Budget and smart warnings (#241–#243, #258)
- Central effective remaining time, minimal per-limit parent bonus adjustments, independent reset/expiry and replay-based Undo.
- Dynamic budget receipt and native threshold trigger; automatic popup values and independent visibility with v2. Existing entity IDs and Unified MQTT v3 preserved.
- Source candidate only; verify on the actual PC before deployment.

### 0.14.1 — Popup response events (#8)
- Validate non-retained device-scoped popup response IDs, require the latest popup/button IDs and expose the `hal_gaming_control_popup_response` HA event for automations.
- A response cannot grant time or terminate a game on its own. Unified MQTT v3 monitoring and existing HA actions stay unchanged.

### 0.14.0 — Native HA device actions and popup orchestration (#6, #8)
- Register five administrator-only device-scoped actions: `hal_gaming_control.lock_pc`, `.terminate_game`, `.add_bonus`, `.set_unlimited`, and `.popup` (upsert/hide, time, bar and response buttons).
- Share the one-shot HA/Windows terminate offer between the existing manual button and the native action. No direct `button.press` call from the action and no alternative arbitrary-PID termination path.
- Popup action is **capability-gated**: it refuses agents not advertising `popup_ui_protocol: 1`. Windows 0.4.1 has **no popup renderer**; this HA source version is an API/transport preview, not a working end-to-end popup. No agent version or Unified MQTT v3 changes.
- Add native service descriptions, translations, icons and HA runtime regressions. No automatic enforcement or deployment.

### 0.13.13 — Whole-minute diagnostics, readable Uptime and visible Gaming restriction (#136)
- Daily/weekly **Gaming time (minutes)** diagnostics now show completed integer minutes (floor), while parent-facing H/M/S, Recorder segments, exact-second policy and budgets are unchanged.
- Direct MQTT Uptime shows `d h m s` as text with the same entity ID; native MQTT Uptime gets an equivalent text template via Windows agent **0.4.1** without changing telemetry topic, payload or discovery unique ID. Existing numeric Uptime consumers should read `system_uptime_seconds` on Active game (or `uptime_seconds` on Direct Uptime) instead.
- Replace nonexistent `mdi:gamepad-off` with real gamepad-variant/outline icons in Gaming restriction. Policy stays passive and unchanged. No device has been updated by this source revision.

### 0.13.12 — No decorative Budget separators, minus-first alignment
- Removes both native dropdown divider options, leaving a clean list of allowances, bonuses, TOTAL, Gaming Session and Remaining Budget.
- Gaming Session now starts with a minus as its first character, followed by one figure space before the number. TOTAL stays the default selection, including after Parent Undo. Windows remains 0.4.0; gaming accounting is unchanged.

### 0.13.11 — Marketplace cleanup and native Budget overview polish
- Removes the redundant Local-first introductory paragraph so the illustrated **100% local** feature appears first and explains the architecture once. Its dedicated guide stays linked.
- Shortens the decorative Budget dropdown dividers, adds a small indent and typographic minus to Gaming Session, and restores **∑ TOTAL** as the selected row (also after Undo). Remaining Budget stays as a read-only last line. No changes to accounting or Windows agent.

### 0.13.10 — Native Budget overview: used and remaining minutes
- Adds two read-only separator lines, cumulative today's Gaming Session minutes and the always-current ∑ Remaining Budget below ∑ TOTAL. Maintains aligned numbers and ⛔ bonus Undo with no exposed internal grant IDs.
- Conservative whole-minute display rounds consumed up and remaining down; unavailable usage stays Unknown. Daily/weekly accounting remains exact in seconds, and Windows stays at 0.4.0.

### 0.13.9 — Dynamic monitor status on Active game
- When the Windows monitor goes OFF, the existing Active game sensor retains the **currently verified foreground game name**, such as Roblox, and switches its icon from monitor to monitor-off. OFF continues to suspend gaming-time charging independently.
- Stale, disconnected or unknown foreground evidence is never presented as a current game. No new sensor or MQTT protocol change; Windows stays 0.4.0.

### 0.13.8 — Budget overview dropdown formatting
- Align minute values using figure-space padding, Title Case labels and a dedicated visually spaced ⛔ action column. Total remains the ∑ row.
- Hide all opaque grant IDs; identical Parent bonuses in the same minute use #1/#2 instead. Existing authenticated instant Undo and per-second eligibility checks are unchanged.

### 0.13.7 — One-tap Parent bonus Undo in Budget overview
- The native select always displays ∑ TOTAL. Only unspent, removable Parent bonuses display a trailing ⛔; selecting one as an authenticated HA administrator immediately cancels it and returns to the updated total.
- Revalidates full grant identity and exact-second usage at selection time; children, anonymous actions and automation calls cannot cancel.
- Removes the clipped plain-text Budget overview sensor and retires old Prepare/Confirm services. The detailed budget receipt remains in the daily budget sensor attributes.

### 0.13.6 — Two native per-PC Budget overview views
- Adds a read-only Budget overview row to every PC's Sensors section. Short daily/weekly remaining summary is visible directly; tap for a complete text breakdown of base allowance, individual bonus sources, played/remaining time and coverage warnings.
- The existing Parent bonus Undo dropdown becomes an ordered budget receipt, showing individual Parent and Screen off bonuses plus a locked total. Only untouched Parent grants are selectable, and Undo is rejected if removing the grant would exceed the reduced daily allowance. No dashboard YAML required.
- Uses existing verified receipt data and displays missing data, rules disabled and Unlimited explicitly. Windows 0.4.0 unchanged; no release or deployment implied.

### 0.13.5 — Parent Bonus Undo labels
- The Undo dropdown now shows time, bonus duration and **Parent Bonus**. Opaque IDs are hidden unless two grants otherwise have identical labels; internal cancellation safety stays unchanged.

### 0.13.4 — Screen OFF duration accounting correction (#212)
- Treat a display state freshly re-observed by Windows as current even when its OFF/ON event occurred hours earlier. Fresh OFF now stops new gaming-time charges, including after HA restarts while screen remains OFF.
- Regression coverage for hours-old transitions and stale samples. Windows stays 0.4.0; MQTT v3-only protocol and stored usage remain unchanged.

### 0.13.3 — Screen OFF accounting reliability (#209, #210)
- Stops accruing gaming time when a fresh OFF report has an invalid display-event receipt; only a verified ON and new foreground sample can resume charging. No unsupported-display false bonus.
- Active game shows the validated display state, with the rejected incoming state shown separately when different. HA-only fix; Windows remains 0.4.0.

### 0.13.2 — Readable MQTT configuration (#207)
- Reorganizes the read-only MQTT configuration information into readable Connection, Broker, Gaming PC and Help sections.

### 0.13.1 — Automatic Screen idle (#204)
- Removes the experimental screen-idle toggle. Verified OFF automatically stops new gaming time; unsupported/unknown display data does not block verified foreground tracking.

### 0.13.0 — BREAKING: Unified MQTT v3 only (#201)
- One mandatory v3 telemetry stream for all PC monitoring; no protocol toggle, v2 subscription or scalar Uptime fallback.
- Stale protocol options are removed without affecting budgets, tracked applications, bonuses or history. Devices are enrolled using the Windows hostname and v3 discovery capability.
- Review the [v3 clean-cut deployment guide](unified_mqtt_telemetry.md) before updating.


### 0.12.0 — Unified MQTT telemetry v3 (Preview 19, #176)
- Adds a strict per-PC v3 JSON telemetry consumer with freshness, device, replay and reconnect checks, plus source-specific display and uptime diagnostics.
- **Historical note:** this was an experimental opt-in in 0.12.0. HA 0.13.0 removes that option and requires v3 on every enrolled PC. [Current setup](unified_mqtt_telemetry.md).

### 0.11.0 — Experimental Screen Idle bonus (#92)
- Adds replay-safe screen display event processing, safer accounting during unverified intervals and an optional daily Screen Idle bonus.
- **Not automatically enabled**; real-PC acceptance testing is still required.

### 0.10.0 — Signed Windows MQTT OTA installation (#166)
- Adds optional advanced settings and guarded HA coordination for approved, signed Windows updates.
- Staging/installation depends on a locally trusted, explicitly provisioned Windows updater. **OFF by default**, not an automatic update mechanism. [Security and setup details](mqtt_ota.md).

### 0.9.0 — Parent bonus history and Undo (#165)
- Each new Parent bonus grant gets a traceable record; the Budget Overview shows active and cancelled grants.
- Admins can select a grant and explicitly prepare/confirm **Undo**. Existing anonymous bonuses are not given invented histories.

### 0.8.0 — Budget Overview (#93)
- Native HA daily/weekly budget receipt with base allowance, Weekend bonus, Parent bonus, time used and remaining time.
- Displays Unlimited gaming and disabled daily quota distinctly; no automatic enforcement change.

### 0.7.2 — Terminate active game (#155)
- Adds a HA-controlled **manual** termination button for a verified, tracked foreground game, guarded by a short-lived device-scoped authorization token.
- Requires compatible Windows 0.2.9 for rule-free PCs; does not terminate arbitrary apps or automate enforcement.

### 0.7.1 — Safer manual controls (#155)
- Legacy **Terminate game** only appears as available when the Windows agent genuinely supports it.
- Windows 0.2.8 rule-free installations keep **Lock PC** without a misleading terminate action.

### 0.7.0 — 🚨 BREAKING CHANGE: new HA domain (#146)
- Renames the integration to **HAL Gaming Control** and adopts only `custom_components/hal_gaming_control` (`hal_gaming_control`).
- **No in-place migration:** remove older project config entries/packages, install the new integration, re-enroll PCs and re-enter HA-local app mappings, budgets, bonuses and schedules. Old entity IDs and Recorder continuity are **not guaranteed**.
- Applies when coming from `smarthouse_gaming` (0.5.x), `parental` (0.6.0) or `parental_control` (0.6.1). **Read the [clean-cut installation guide](domain-clean-cut.md) first.**

### 0.6.1 — 🚨 BREAKING / SUPERSEDED: `parental_control` (#5)
- Temporary, incompatible HA domain rename from `parental` to `parental_control`, still requiring uninstall/re-enrollment.
- **Do not install**: superseded by 0.7.0 after an unrelated integration was found using that domain.

### 0.6.0 — 🚨 BREAKING / SUPERSEDED: `parental` (#5)
- First clean-cut replacement for the former `smarthouse_gaming` domain; **no automatic config or entity migration**.
- **Do not install**: replaced first by 0.6.1, then 0.7.0.

### 0.5.2 — Verified termination offer identity (#263)
- Bind one-use termination offers to the exact successfully published Unified v3 epoch, sequence and foreground timestamp. No additional monitoring topic, longer lifetime or relaxed authorization.
- Keep the existing two-second telemetry cadence and single-offer-per-observation limit.

### 0.5.14 — Weekday and weekend gaming schedules (#138)
- Separate allowed-from/until windows for weekdays and weekends.
- Existing weekday settings survive; unconfigured weekends inherit weekday times rather than unexpectedly changing access.

### 0.5.13 — Per-PC gaming schedule (#135)
- Adds native Schedule enabled / Allowed from / Allowed until controls, including overnight intervals and safe defaults.
- Reports schedule-based restriction reasons without automatically locking or closing a game.

### 0.5.12 — Gaming restriction sensor (#3)
- Introduces per-PC **Gaming rules enabled** and a passive Gaming restriction binary sensor with reasons.
- The sensor signals restrictions; it **does not** send enforcement commands by itself.

### 0.5.11 — ⚠️ ENTITY-ID CHANGE: gaming budgets (#116)
- Renames the old limit controls to **Daily budget**, **Weekly budget** and additive **Weekend bonus**, with new number entity IDs.
- **Existing automations referencing old limit entity IDs need review.** Also improves minute-based duration presentation.

### 0.5.10 — Clearer Save changes button
- Labels the last Tracked applications editor action **Save changes** and clarifies when edits actually persist.

### 0.5.9 — Better app detection preview
- Shows clearer, safe raw executable/Java signature details and distinguishes Not tracked, Idle and Unavailable.

### 0.5.8 — Configure menu labels fixed
- Restores readable Options Flow labels and avoids stale translation placeholders.

### 0.5.7 — Stable detected-app enrollment
- Captures trusted foreground evidence when entering the app editor, so switching windows doesn't invalidate a draft immediately.

### 0.5.6 — Simpler Configure flow
- Reduces Configure to MQTT information and Tracked applications editing, with a clearer recent-app snapshot.

### 0.5.5 — Single-page Tracked applications editor
- Consolidates adding, renaming and removing applications into one HA-native form with validation against real detected processes.

### 0.5.4 — Clean-start history option
- Adds narrowly guarded helpers for the owner's deliberate **fresh-history** approach; no blanket Recorder deletion.
- **History note:** manual migration/reset can discard old gaming history. It is **not** automatic; review exact entity IDs before any purge.

### 0.5.3 — Legacy activity entity retirement candidate (#67)
- Consolidates HA-owned Active game/time entities and stops instantiating old direct-MQTT activity entity classes.
- **Compatibility note:** old activity entities require exact-owner, gated cleanup after verified cutover; do not mass-delete registry entries or Recorder data.

### 0.5.2 — HA-owned foreground accounting (#4)
- Introduces per-PC confirmed-only foreground state, application aliases and accounting; rejects unsupported guesses during offline/stale periods.
- Source candidate requiring staged migration validation.

### 0.5.1 — Detect and manage tracked applications (#7)
- Safe Windows foreground candidates, including vetted Java signatures; HA Add/Rename/Remove app mappings.
- Preview candidate, not proof of deployment.

### 0.5.0 — Safety and release groundwork
- Adds HA version diagnostics, read-only MQTT settings, an additive Weekend bonus calculation foundation and removes legacy automatic action-selector execution.
- Preparation for later capabilities; not an announcement that all those features are active.

### 0.4.3 — Scoped foreground telemetry
- Adds scoped Active game/Gaming active reporting, with freshness and device-isolation checks.

### 0.4.2 — Public-preview preparation
- Renames the public-facing integration to SmartHouse Parental Control, adds MQTT configuration info and HACS packaging work.

### 0.4.1 — Limit slider fix
- Restores the disabled/fallback slider positions without changing stored limit semantics.

### 0.4.0 — Windows version diagnostic
- Adds a per-PC sensor showing the Windows agent's reported version.

### 0.3.0 — Parent bonus and native budget controls
- Adds the per-device **Add 30 minutes** action, daily/weekend/weekly controls and live updates.

### 0.2.0 — Unlimited gaming
- Adds a persistent, per-device Unlimited gaming switch and simplifies weekend quota behavior.

### 0.1.0 — First integration
- Initial HA integration and Windows agent protocol used during early development.

## Windows agent

### 0.5.8 — Bound memory use during Windows session polling (#326)
- Reuse the WTS structure types when checking session lock state. Earlier builds could exhaust system memory over several days of continuous polling.
- Each query still reads and releases its own response. No configuration, Home Assistant or MQTT changes are required.

### 0.5.7 — Confirm process exit for restriction popup (#312, #313)
- Wait up to one second for verified process exit after issuing the existing targeted termination request; do not report success on timeout.
- Advertise `terminate_exit_confirmation_protocol: 1` for the compatible HA 0.19.10 notice. Existing targeted command/result envelopes and unified v3 monitoring are retained. No local policy or new popup renderer.
- Private trusted build and supervised physical acceptance are separate from HA Marketplace publication.

### 0.5.6 — HA-authoritative termination clean cut (#280)
- Ignore and retire the obsolete local Windows `games` configuration, remove local process scanning and fixed mass termination, always advertise targeted termination. The retained v1 discovery schema still includes an empty `games` array; unified v3 and the verified targeted command envelope are unchanged.
- Remove the unused named-game v1 publisher. Preserve foreground identity, device scope, one-use tokens and process/session verification. Existing configuration files are not rewritten by the running service; remove the obsolete key during supervised rollout.

### 0.5.5 — Read-only Windows diagnostics (#291)
- Report clock discontinuity, invalid metadata/snapshot and failed telemetry publication on a separate device-scoped diagnostic request/response channel. No new control commands or v3 fallback.

### 0.5.4 — HAL Systems popup footer (#275)
- Embed the approved banner wordmark locally; remove Powered by text, center the transparent logo and let the window fit content.
- No changes to protocol or enforcement. Real Windows DPI and frozen-package visual acceptance remain required.

### 0.5.3 — Telemetry recovery (#288)
- Recover from wall-clock steps and discard stale private termination receipts; retain the v3 contract.

### 0.5.1 — Always-on-top warning popup (#8)
- The HAL warning window requests topmost stacking by default. Refreshes never force keyboard focus, raise or reopen the window. Exclusive fullscreen and initial OS activation still require physical testing.
- Windows-only patch; HA 0.15.0 and both MQTT contracts are unchanged. Source candidate only.

### 0.5.0 — Popup v2 (#258)
- Independent countdown/progress visibility and animation, update-only refresh, no reopening dismissed windows. Separate capability advertisement preserves v1.
- Local fixed-form renderer; no Windows budget authority or automatic commands. Physical acceptance pending.

### 0.4.3 — SignPath OSS preparation (#9)
- New public Code signing policy, Windows download/status page and Privacy policy: explicitly distinguish unsigned source/CI candidates from trusted public distribution. SignPath approval and a prior Windows release remain outstanding.
- Generate matching Windows product/version PE resources for the HAL-owned service and updater before packaging; keep bundled third-party libraries outside the SignPath signing scope.
- Add an explicitly owner-triggered unsigned candidate workflow limited to reviewed main: builds/tests and checks version metadata and absent Authenticode signatures, uploads a one-day CI artifact. It **cannot** sign, publish releases, execute an installer or deploy. HA integration source and version remain **0.14.1**; Windows source is **0.4.3 / Preview 40**.

### 0.4.2 — HAL themed Windows popup (#8)
- Strict popup UI v1 MQTT receiver with separate protected SYSTEM-to-user named pipe and one non-elevated user-session window.
- Blue-dot HAL branding, live local visual countdown, smoothly shrinking bar and 0–3 equal-width HA-configured response buttons; close or button clicks return validated IDs to HA.
- Hide stale, disconnected or locked-session views. Windows never calculates gaming budgets or authorizes grants. Source only: no signed Windows binary or supervised physical PC rollout.

### 0.4.1 — Native MQTT Uptime display formatting (#136)
- The **existing** Uptime discovery config formats the unchanged Unified MQTT v3 integer seconds as `d h m s`, with no unit or duration device class for this text state. Keep the same unique ID and topic; no new telemetry or commands.
- HA Direct MQTT uses the corresponding HA-side formatting in **0.13.13**. Windows 0.4.0 and HA 0.13.13 remain wire-compatible, but native MQTT Uptime stays numeric until Windows 0.4.1 publishes updated retained discovery config. No new binary/signing/live deployment is implied.

Windows agent version numbers are **separate** from HA versions, even when they share a number.

### 0.4.0 — 🚨 BREAKING CHANGE: Windows hostname is the only device identity (Preview 21, #191)
- The **actual Windows computer name** is now mandatory for *both* the MQTT routing `device_id` and the discovered `name`. The agent reads the OS hostname at runtime: neither value can be overridden by `config.yaml`, and the previously persisted `device_id` file is ignored.
- **Required action:** remove any old `device:` section from the protected Windows `config.yaml` before starting 0.4.0; otherwise the service deliberately fails to start. Prepare the MQTT broker's **per-PC ACL** for the new Windows-hostname topic prefix and keep a backup of the old configuration.
- **🚨 New HA device:** existing prefixes such as `SmartHouse/Gaming/old_pc_id` are **not** automatically renamed to the current hostname. Re-enroll each PC in HA, enable Unified MQTT v3 for the new entry, and review tracked apps, limits, bonuses, schedules and automations. Previous Recorder history is **not** automatically merged. Clear *only* exact obsolete retained MQTT entries after the replacement works; do not wipe shared topics or Recorder history.
- **Windows computer renames change MQTT identity again.** No automatic identity migration, physical rollout, trusted signed package or OTA acceptance is implied. Follow the [supervised hostname migration](windows_deployment.md#agent-040-preview-21--breaking-hostname-only-device-identity) and [MQTT v3 upgrade guide](unified_mqtt_telemetry.md).

### 0.3.0 — 🚨 BREAKING CHANGE: v3-only monitoring (Preview 20, #176)
- Replaces legacy read-only MQTT monitoring state publishers with one scoped **Unified MQTT telemetry v3** JSON packet per PC.
- Safely tombstones old retained agent-owned scalar states; keeps native Uptime discovery identity while sourcing uptime from v3. Commands, availability, OTA and enrollment remain separate.
- **Required action:** install/configure compatible **HA 0.12.0+**, opt in to v3 on each PC, then deploy Windows 0.3.0 under supervision. **Old v2-only HA cannot consume this monitoring stream.** Rollback needs **both** a compatible prior Windows agent and HA source selection. [Upgrade and rollback procedure](unified_mqtt_telemetry.md).
- **Source readiness only:** no physical pilot, signed build or deployed fleet is implied.

### 0.2.12 — Stable updater identity (Preview 18)
- Fixes the separate updater status client to reuse the protected, persistent per-install device ID; validates conflicting/invalid identity configurations.

### 0.2.11 — Signed OTA Install handoff (Preview 17, #166)
- Adds explicit, protected local trust bootstrap for signed MQTT OTA installation.
- **Opt-in and default-off**; the service must not install arbitrary staged archives.

### 0.2.10 — MQTT OTA staging only (Preview 15, #166)
- Adds a gated, **stage-and-ACK only** MQTT package receiver. No installation or execution of staged content.

### 0.2.9 — Verified manual game termination (#155)
- Supports HA-owned one-shot termination offers for exact, verified tracked foreground games on rule-free PCs.

### 0.2.8 — MQTT-only setup (#155)
- New installations can configure the local broker without maintaining a Windows `games` list.
- Legacy Terminate game remains available only on PCs with local rules; Lock PC remains supported.

### 0.2.7 — Automatic PC identity (#155)
- Uses the Windows computer name and stores a stable per-install device ID in protected ProgramData.

### 0.2.6 — Retire old activity discovery (#67)
- Stops advertising old Windows-derived Current game / In game / Gaming active / Active game discovery; HA takes ownership of the user-facing state.
- **Compatibility note:** validate the HA cutover before removing legacy discovery data.

### 0.2.5 — Foreground identity v2
- Adds non-retained, privacy-limited per-PC foreground identity telemetry independent of local game rules.

### 0.2.4 — Safe app candidate transport
- Introduces bounded executable/Java identity and expiring enrollment candidates to support HA-managed tracked apps.

### 0.2.3 — Release provenance preparation
- Allocated alongside HA 0.5.0 for reviewed Windows packaging and source-build identification.

Older experimental Windows agent versions share the [early HA/agent history](ha_releases.md); the repository does not provide a verified independent release log for each early Windows patch.

---

**Still unsure what version is safe?** The changelog tells you what changed; the [known limitations](known_limitations.md), [Windows deployment guide](windows_deployment.md) and [HA clean-cut instructions](domain-clean-cut.md) tell you what you must verify before installing.

*The only thing with more revisions than the code is the phrase “just five more minutes.”*
