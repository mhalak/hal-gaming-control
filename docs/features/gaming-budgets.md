# Gaming budgets & bonuses

[← Feature index](../../README.md#feature-gaming-budgets) · [All guides](../README.md)

[← Local mode](local-mode.md) · [Track applications →](tracked-applications.md)

<table>
  <tr>
    <td width="32%" valign="middle">
      <img src="../assets/illustrations/gaming-budgets-portrait.webp" width="100%" alt="King-dad giving golden gaming-time bonus coins to his two unimpressed children and the HAL robot">
    </td>
    <td valign="middle">
      <h3>By royal decree: bonus minutes for everyone!</h3>
      <p>Our king loves handing out bonus minutes. Smart Parent Bonus adjusts only the limits that need to move.</p>
    </td>
  </tr>
</table>

Even royal decrees have rules: bonus time goes to the child's PC you choose, not every gaming device in the kingdom.

**Development preview (HA 0.7.0):** Daily budget, Weekly budget, Weekend bonus and **Add 30 minutes** are available in source. Test the installed version on your own PC.

## Set the gaming budgets

1. In Home Assistant, open **Settings → Devices & services → HAL Gaming Control**.
2. Open your child's **PC device page**.
3. Set **Daily budget** (0–600 min, 10-minute steps) and **Weekly budget** (0–4200 min, 60-minute steps).
4. Check the gaming-time readings with a short game session.

**Daily and weekly budgets are separate.** The new **Gaming budget remaining** sensor combines the active daily quota, weekly quota and allowed-hour deadline: the smallest finite remaining allowance is the effective budget. Quotas decrease with verified gaming time; an allowed-hour deadline approaches even while idle. The separate **Daily budget remaining** and **Weekly budget remaining** percentage sensors still exist.

## Give extra time

Press **Add 30 minutes** for the chosen PC, or call the existing Add bonus action with 1–600 minutes. With verified accounting and enabled finite rules, Smart Parent Bonus grants that much additional *effective* time, adjusting each active limit by only its necessary shortfall. Configured recurring quotas and hours are unchanged.

| Remaining daily / weekly / allowed window (min) | Effective before → after +30 | Temporary adjustments (min) |
| --- | --- | --- |
| 120 / 300 / 360 | 120 → 150 | Daily +30 |
| 0 / 20 / 15 | 0 → 30 | Daily +30, weekly +10, schedule +15 |
| 180 / 60 / 360 | 60 → 90 | Weekly +30 |
| 60 / 120 / 15 | 15 → 45 | Schedule +30 |

A schedule bonus extends the absolute end of the current window. At 21:45, a +30-minute schedule-limited grant changes a 22:00 deadline to 22:30. The extended clock runs even when the child is not playing. At 22:30 the extension expires; it is not a bank of unused gaming minutes. A fresh grant after an expired window can reopen it from the grant time. As a conservative source-preview policy, a grant before the first allowed window of the local day is rejected rather than silently opening it early.

Daily adjustments reset at local midnight, weekly adjustments at the next local Monday, and schedule extensions at their absolute deadline (including across midnight). A quota reset can therefore change the effective limiter during a temporary overnight window. Screen idle and Weekend bonuses remain daily-only. Unknown/offline accounting, disabled rules or no finite effective limit reject new smart grants; they do not invent remaining time. Unlimited gaming remains a separate override.

Each grant is one transaction, not three separate bonuses. See [Budget Overview and Undo](budget-overview.md) for the receipt, original grant history and cancellation rules. Existing legacy daily grants are preserved.

**Source preview (#241):** requires an installed build containing the smart-control changes. No release or deployment is implied.

### Sync bonus with other devices — the sibling peace treaty

“How come she can still play and I can't?!” Open **Sync with other devices** on the PC with less time left and select the other PC. Each option shows the extra time, device name and remaining time, for example `+13 min – Child PC (15 min remaining)`. If one child has 2 minutes remaining and another has 15, the selected PC receives a 13-minute Sync Bonus. It does not matter whether the difference came from playtime, Parent Bonus, Screen Off Bonus or different configured budgets.

The comparison uses the current effective remaining allowance (the smallest active daily, weekly or schedule limit), not the sum of bonuses. Only loaded peers with fresh, verified accounting and finite enabled budgets participate; offline, unknown, unlimited, disabled, suspended and fully cancelled peers are skipped. The target must also be eligible. Whole-second top-ups never round up; differences below one second are a no-op. All eligible finite peers appear, even if their effective remaining time is the same or lower. For example, `0 min – Child PC (15 min remaining)` or `-20 min – Child PC (5 min remaining)` are informational rows. Selecting them does nothing and never deducts time. Only positive differences within the grant cap are actionable; larger differences are shown as limit exceeded. With no eligible peer, the list contains only Select device; the existing select's sync_status attribute distinguishes an empty list from a calculation error. The preview refreshes every five seconds; selection rechecks the chosen peer and recalculates the difference before granting. A stale or now-ineligible source is rejected, never replaced with another PC. Smart Parent Bonus adjusts only the applicable limits and records one timestamped Sync Bonus with normal Undo rules. The selected PC alone changes. This is a one-time administrator action, not continuous synchronization: children finish together only if they keep playing at the same pace and their policies do not change. Gaming penalties and persistent suspensions are not copied or lifted. The native `hal_gaming_control.sync_bonus` action requires both `device_id` (recipient) and `source_device_id` (reference), using HA device registry IDs. The old button is replaced by a native Select entity; existing button-based automations must be updated. Differences above 600 minutes are rejected rather than partially granted.


## Allowed gaming hours

The PC's Configuration section has **Schedule enabled** plus two independent allowed-hour windows: **Weekday allowed from/until** (Mon–Fri) and **Weekend allowed from/until** (Sat–Sun). Weekend hours initially inherit the saved weekday hours until explicitly edited, avoiding policy changes on upgrade. The daily windows may cross midnight, anchored to their starting day; they use HA local time. **Gaming rules enabled** must also be ON for schedule restrictions to apply. They never alter recorded gaming time or issue Windows commands.

## Other options

- **Unlimited gaming:** Bypasses applicable budgets without deleting playtime history.
- **Weekend bonus:** Configure 0–600 extra minutes (10-minute steps), added to the Daily budget on each Saturday and Sunday. For example, 120 daily + 60 weekend = 180 min on each weekend day. Weekly budget is unchanged. The obsolete **Weekend daily limit** replacement rule is retired; old stored values are ignored and the new bonus starts at 0 until you change it.
- **Screen idle bonus:** [Automatically enabled](screen-idle-bonus.md) on HA 0.13.1+. When evidence proves eligible inactivity before a Windows screen-OFF event, a daily bonus can be granted. Since HA 0.13.4, fresh OFF observations keep new gaming time paused even when the OFF transition happened hours earlier. Neither bonus nor OFF detection changes historical usage or the weekly limit.
- **Budget Overview:** [Source preview](budget-overview.md) (#93). Native dashboard receipt with daily/weekly gauges and itemized bonuses; only available after the corresponding HA integration update.

## Good to know

**Daily gaming time** and **Weekly gaming time** are readable text sensors (for example, `11h 51m 3s` instead of `711m 3s`). Their separate **Daily gaming time (minutes)** / **Weekly gaming time (minutes)** numeric duration sensors remain available under diagnostics for graphs and automations. The numeric value is still in **minutes**, but starting with HA 0.13.13 it shows only **completed whole minutes** (e.g. 59m 37s → `59 min`, not 60). The underlying accounting and actual restriction thresholds still use confirmed seconds, and missing/invalid readings remain unavailable. Offline PCs can leave gaps in gaming history. **Missing data isn't zero playtime.**

**Uptime** appears as a readable `d h m s` text in Direct MQTT on HA 0.13.13 and in native MQTT once Windows agent 0.4.1 refreshes its existing discovery entry. The entity ID is preserved, but its former numeric Uptime state changes to text; use the `uptime_seconds` attribute (Direct MQTT) or `system_uptime_seconds` on **Active game** for numeric values. **Gaming restriction** uses supported gamepad icons for permitted/restricted/unknown states; an icon is not itself an authorization signal.

Don't use budget readings alone to trigger automatic game closing. Test the exact PC and version first.

*The +10 coins in the cartoon are royal decoration, not another released button.*

**Preview clean start:** Budget numbers use new entity IDs; older *_limit number and old percent-budget sensor entities are retired from the entity registry. Existing Recorder history is not purged. Fresh installations default to a 4200-minute weekly allowance; older saved unlimited (-1) values stay unlimited until configured; the new weekly slider accepts only 0–4200 in 60-minute steps.

**For developers:** [Original technical notes](../reference/features/gaming-budgets-preview-notes.md) · [HA reference](../reference/ha_integration_technical.md).

More: [Controls & automations](parent-actions.md) · [Known limitations](../known_limitations.md)

---

**Explore more features:** [← Local mode](local-mode.md) · [Track applications →](tracked-applications.md)


## Gaming Penalty (source candidate, #282)

Parents can use **Remove 30 minutes** or the device-scoped `hal_gaming_control.add_penalty` action (1–600 minutes). The deduction is capped at verified available time, applies to today's effective allowance regardless of limiting budget, and does not change measured play or configured budgets. **Cancel today's gaming** (`hal_gaming_control.cancel_today`) is a separate suspension through local midnight, including when no finite quota exists. Both are reversible from the Budget Overview via the ⛔ entry. Ordinary bonuses cannot bypass a complete cancellation; undo the cancellation first. Where a deduction exceeds the current unpenalized balance, undo a penalty before granting more time to avoid an unintended grant against penalty debt. Unlimited gaming and disabled rules retain their explicit override behavior. Penalties remain device-local and expire at midnight; no automatic commands or automations are installed. The existing opt-in restriction enforcement automation handles verified restricted foreground play. Partial deductions need fresh finite budget evidence; full cancellation can be recorded offline. Confirm real-PC acceptance before enabling enforcement. Native HA button permissions apply, with an additional administrator check; use the native administrator action for automation. No Windows protocol change.


### Gaming suspended — no expiry

The **Gaming suspended** switch and administrator action `hal_gaming_control.set_suspended` (device_id, enabled) are independent of daily penalties. Enabling suspension atomically clears Unlimited; Unlimited cannot be enabled until suspension is lifted. Suspension takes priority even with normal rules disabled, survives midnight and HA restarts, and is never lifted by ordinary bonuses, profile copying or policy changes. Disabling it restores current normal policy, not the old Unlimited state. Usage remains measured, and enforcement still requires fresh tracked foreground evidence and an owner-configured restriction automation. The switch works while the PC is offline. No Windows command is sent by the switch itself.


### Unlimited bonus (development candidate, #164)

Unlimited gaming still measures actual tracked foreground play. HA records the override boundaries per device and credits only their overlap with confirmed gameplay, independently for the current day and week. Per-game daily limits also exclude the verified Unlimited overlap; raw daily, weekly and per-game measurements are unchanged. The compensation does not extend schedule windows, cancel penalties or lift a suspension. Activating Gaming suspended closes the active Unlimited interval atomically. Existing Unlimited sessions at first upgrade start compensation from the migration observation, never retroactively. Midnight/week boundaries use local time; offline and unconfirmed intervals are not credited. The Screen Off Bonus excludes verified seconds already covered by Unlimited, including partial overlap. Coverage remains incomplete when telemetry has gaps. This is development work, not part of the prepared HA 0.16.1 release.


## Public holidays (development candidate, #140)

Configuration: explicitly enable country-wide public holidays in the native per-PC Configure menu and confirm the supported country and loaded annual calendar. No locale is inferred from the PC or household. A verified weekday public holiday uses the existing Weekend bonus and Weekend allowed hours; the weekly cap and real playtime do not change. Saturday/Sunday holidays do not double the bonus. An overnight window follows its starting local date, so a holiday window ending at 02:00 may continue into a normal weekday. If the country or annual cache is missing or invalid, ordinary weekday/weekend rules remain in force and holiday status is unknown. The historical smart-bonus intent freezes the calendar used when granting time so later calendar changes do not rewrite replay history.

Open Configure → Public holidays, enable the feature, explicitly select a country, review the current year count and sample dates, then confirm. HA resolves its own native Holiday integration requirements rather than pinning a competing library version; calculation uses python-holidays locally, nationwide public category only, no regional subdivision. HA may need its usual package installation on first use. The validated cache persists the previous, current and next local calendar years, and refreshes on year turnover (hourly check independent of MQTT). On load errors, preserve the last cache and show unknown if no verified current year exists. Disable without deleting the other device settings. The configuration and refresh behavior are development candidates pending final CI and real HA validation. No Windows protocol change or deployment.
