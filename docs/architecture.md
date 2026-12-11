# Architecture

## Current state

JARVIS has a verified virtual device foundation and a verified interactive command engine and SQLite persistence, with local events pending verification. Physical device integrations remain pending.

| Workspace component | Role and interaction |
| --- | --- |
| `.venv/` | Uses the installed Python 3.12 runtime and holds project-local packages. It runs development scripts and is excluded by `.gitignore`. |
| `.vscode/settings.json` | Supplies the Python extension with the workspace-relative interpreter path. |
| `.gitignore` | Tells Git to exclude generated files, local environments, caches, logs, and common secret files. |
| `AGENTS.md` and `README.md` | Define the development workflow and show how to check the local environment. |
| `docs/development_log.md` | Records decisions, verification evidence, open issues, and phase boundaries. |

## Constraints for future design

JARVIS must be a fully independent, local-first intelligent home automation system. The development process must also teach the project owner to understand, maintain, and rebuild it from the bottom up. The following are requirements for future work.

### Runtime independence

- Use ChatGPT and Codex only during development. The deployed application must run without either tool, a ChatGPT subscription, OpenAI API keys, paid AI APIs, mandatory cloud services, or recurring software fees.
- Run all essential AI inference locally. Store household data, configuration, and memory locally. Core functionality must work with internet access disconnected and the local network still operational. Explain any optional cloud integration and its offline behavior before proposing it for approval.
- Prefer free, open-source, locally executable software with licenses suitable for the project.

### Device control and AI

- Separate AI intelligence from device control. Keep basic automation and device control working when the local LLM is stopped or fails. Provide a manual control path when automation is unavailable.
- Prefer lightweight deterministic logic for routine tasks. Use local AI for complex reasoning and conversation.
- Enforce device permissions independently of the AI. AI-generated actions must go through the same authorization checks as other requests and must never bypass them.
- Define module interfaces that allow implementations to be replaced without tying the system to one vendor.
- Account for the Windows 11 development laptop's 16 GB RAM and available processing capacity when evaluating development tools and runtime services.
- Keep credentials local and out of source, logs, and Git. Define a credential storage approach when a feature needs it.
- Give each feature an independent test and use its results to guide integration.

### Deployment and recovery

- Provide a standalone way to start JARVIS without VS Code or Codex. Support automatic startup after Windows boots.
- Document all dependencies and their licenses. Provide instructions to install dependencies, recover from failures, and reinstall JARVIS on another computer.
- Provide backup and restoration procedures for the local data, configuration, and memory needed to recover an installation.

## Acceptance tests

Run all six tests against the deployed application and record the results before declaring the project complete. These tests are pending until a deployable application exists.

| # | Test | Pass condition |
| --- | --- | --- |
| 1 | Close Codex and VS Code, then use the standalone startup mechanism. | JARVIS starts with both tools closed. |
| 2 | Install and run JARVIS without a ChatGPT subscription or OpenAI API key. | Setup and operation succeed without either. |
| 3 | Disconnect internet access while keeping the local network operational. | Core functionality, including essential local AI inference, works over the available local environment. |
| 4 | Stop the local LLM and exercise basic device commands and routine automation. | Basic device control and automation still work. |
| 5 | Restart the Windows computer with automatic startup configured. | JARVIS starts automatically and resumes normal operation with its saved local configuration and data. |
| 6 | Have the project owner use the documentation alone to explain the system, carry out a maintenance task, and rebuild JARVIS on another computer or a clean environment. | The owner can understand, maintain, and rebuild the application with the documented steps. |

## Decisions for the first feature review

Choose one concrete automation to define the inputs, expected outputs, and failure cases. If a physical device is involved, compare options supported by that device. A direct local interface may need fewer services. An MQTT broker may help if multiple components need to exchange events and adds a service to operate. The device, feature requirements, offline behavior, and resource cost will inform the choice. Record the alternatives, trade-offs, and owner approval here before selecting a protocol or runtime architecture.

## Phase 2A implementation

`BaseDevice` defines identity, power and status. `VirtualDevice` implements simulated availability and common state; `VirtualTV` and `VirtualLight` add their own controls. `DeviceManager` accepts any `BaseDevice`, rejects duplicate IDs and returns registered devices. `src.main` wires the objects together without network access. This separates interface, implementation and composition. Simulated settings can be changed while powered off; offline commands fail without changing state. Status is a snapshot of last known state, not a guarantee of live physical state. Persistence, authorization, real adapters and command routing are deferred.

## Phase 2B implementation

Owner approved a deterministic command engine rather than an LLM or external parsing framework. `command_parser.parse_command` transforms text into a frozen `Command` dataclass without device access. `CommandDispatcher.execute` validates structured input, resolves demo aliases and explicitly routes supported actions through the existing registry; it returns a `CommandResult` with success, message and exit flag. `cli.run_cli` owns terminal input/output and injects these functions for testing. The original demo remains available. No shell execution, dynamic method lookup or external dependency is introduced. Device-specific dispatch currently uses concrete virtual classes; capability interfaces and authorization must be designed before physical or AI integrations. This phase is not a security authorization boundary. Status is last-known state; settings remain mutable while powered off as in Phase 2A.

## Phase 2C implementation

SQLite was approved over JSON (no built-in transactions) and a server database (extra service). `StateStore` owns schema version 1, parameterized SQL, snapshots and history. `PersistentSession` restores supported virtual registrations and settings, delegates commands to the existing dispatcher, then commits snapshots and sanitized history together. `persistent_cli` provides a separate entry point. Availability resets online on restart; no physical device commands are replayed. A failed database write rolls back SQL changes, reports possible unsaved RAM changes and stops the session with a failure exit code. Startup errors stop without resetting data. This is a single-session design, not concurrent-writer safe at the application level. History has no retention policy yet. Registration is restored from snapshots; no interactive add/remove command is introduced. Authorization, physical state reconciliation and backup tooling are deferred.

## Phase 3A implementation

Selected a synchronous in-process event bus for simplicity and zero external services rather than asynchronous queues or MQTT. `Event` is a frozen dataclass with topic, action, outcome, optional device ID, immutable scalar change tuples and UTC timestamp. `EventBus` supports exact-topic subscription, unsubscribe, ordered delivery and isolated ordinary handler exceptions. `PersistentSession` publishes after database commit; storage failure emits only `storage.failed`. No raw input is included. Only changed power, volume, mute and brightness generate device events; startup restoration and external availability changes do not. The CLI offers optional tracing and generic handler-failure warnings. Nested publication and nested session commands are rejected; handlers must be trusted, fast, observational and single-threaded. No durable event delivery, replay, automation, concurrency or external broker is provided. A process crash after commit may lose notifications. Future automation must queue actions outside callbacks and enforce authorization independently.

## Phase 3B implementation

Owner approved structured event-condition-action rules over hardcoded callbacks or AI decisions. Frozen Rule, Trigger and Condition objects validate field types and allowlisted mutation commands. Conditions are equality checks against online devices. AutomationEngine subscribes to committed device changes and queues matching enabled rules; it drains FIFO outside callbacks, rechecking conditions before execution through PersistentSession. Each rule ID is admitted at most once per root command, with a default cap of 16 admissions including skipped rules. Ordinary action failures are reported and isolated; storage failure stops the chain and CLI. The opt-in movie-mode example is disabled by default. Rules and outcomes are in memory; command history still records actions without source attribution. No persistent rules, scheduling, concurrent execution, durable queue, authorization or conflict resolution yet. Rule ordering is deterministic but not a priority policy. Root and automation actions commit separately, not atomically. Only trusted virtual-device rules are supported.

## Phase 3C — Scheduler

Standard-library polling with an injectable timezone-aware clock. Schedule objects validate mutation commands and optional equality conditions. UTC instants and fixed elapsed intervals are supported, not calendar/DST-aware daily schedules. Each due occurrence is consumed before execution; missed intervals coalesce into one execution, backward clock changes do not replay consumed occurrences in the same process. Conditions skipped and failures are not retried. Scheduler invokes AutomationEngine outside callbacks; each occurrence gets a bounded automation chain. A separate opt-in CLI uses a bounded input queue and daemon input thread; main thread alone owns device and SQLite operations, polling every 200 ms when idle. Simultaneous schedules run in definition order. Storage failure stops the loop. Schedules and execution markers are memory-only; restart may repeat a configured occurrence. No durable scheduling, priority, calendar recurrence, or hard real-time guarantee. The CLI demo is one-shot and explicit. Console output can interleave with the input prompt.

### Phase 3C.1 console stabilization

Interactive Windows TTY uses standard-library msvcrt polling on the main thread, 50 ms idle sleep and at most 128 keys per poll. Partial ASCII input is retained during scheduled messages; simple carriage-return redraw assumes a single display line. Backspace and Enter supported; extended keys ignored, overlong/non-ASCII input rejected. No full line editor, history or guaranteed wrapped-line rendering. Portable fallback uses a one-slot queue and acknowledgement event; scheduled messages can still interrupt blocking input prompts. Existing scheduler and automation semantics unchanged. Actual Windows terminal behavior requires owner testing.

## Phase 3D — Persistent automation

StateStore migrates v0/v1 to v2 under BEGIN IMMEDIATE, preserving device/history rows. AutomationStore serializes validated dataclasses as JSON with UTC ISO timestamps and integer microsecond intervals; primary keys prevent duplicate definitions. Saved mode loads and validates definitions before executing commands. Scheduler atomically claims occurrence and advances next_due before executing via AutomationEngine; completion is recorded separately. Crash between claim and completion leaves claimed (unknown outcome), never automatically retried. This is at-most-once admission, not exactly-once execution. Overdue schedules coalesce on explicit saved startup, including overdue one-shot actions. Single-owner process only; concurrent device sessions unsupported. Rules and schedules are add-only via Python API; demo seed atomic, no overwrite, no general editor or deletion yet. History is local and unbounded. No automatic activation in existing CLI modes. No automatic backup or downgrade; owner should back up closed databases. Corrupt saved definitions fail startup rather than reset. No new dependencies.

## Phase 3E.1 — command authorization

CommandOrigin enum is assigned by trusted adapters, not parsed from command text. Dispatcher checks PermissionPolicy before routing any action. Manual retains existing allowlist; automation and schedule each have immutable configurable subsets of device mutation actions. Unknown origins denied. Session events carry sanitized origin; history schema remains v2 and records action/outcome only. Scheduled root commands are schedule origin; triggered rules are automation origin, independently authorized. Denied commands produce failed completion, no device change; consumed scheduled occurrences remain consumed. Default manual origin preserves legacy trusted Python API; arbitrary in-process code can bypass or impersonate origins, so future untrusted adapters must not expose this API directly. No authentication, target-specific grants, persisted policies, CLI configuration or durable origin audit yet. Central dispatcher chosen over scattered adapter checks; OS isolation deferred until external adapters exist.

## Phase 1.12 — Physical discovery and proposed integration

Owner experiments support direct local Sony JSON-RPC for power/mute/status and IRCC for relative volume. See [compatibility](tv_compatibility.md) and [test report](hardware_test_report.md). Direct transport avoids a broker or cloud dependency; ADB and external IR hardware are deferred because verified native interfaces suffice for tested operations. Proposed standard-library HTTP transport, separate Sony adapter, capability-aware dispatcher and explicit private configuration. No implementation yet. Distinguish reachable, authenticated, observed state, acknowledged mutation and uncertain outcome; external volume unknown. Power/mute read-back is not independent soundbar telemetry. No blind mutation retries or physical state replay on startup. Automatic activation/unmute/increase must fail closed when applicable safety limits cannot be verified. Existing virtual-class dispatch and virtual-only persistence need redesign before integration. Physical manual remote remains fallback. Pending safety branch is separate and must be verified before autonomous hardware use. Full application offline acceptance remains pending.

## Phase 1.13A — HTTP transport

Owner approved synchronous urllib.request over third-party clients or raw sockets. HTTPTransport accepts literal RFC 1918 IPv4 only, fixed HTTP port 80, simple absolute paths, JSON/XML content types and printable ASCII PSK/SOAP headers. ProxyHandler({}) disables environment proxies and a redirect handler rejects redirects. One POST attempt, default 5-second socket timeout (0.1–30 configurable; not a total wall-clock deadline), default and maximum 1 MiB response cap, request body cap 1 MiB. Only HTTP 200 accepted for tested Sony contracts. HTTPResponse is immutable raw status/body; protocol validation deferred. Sanitized exceptions distinguish access rejection, other HTTP status, timeout, network failure and oversized body. No raw exception text in normal messages; do not log traceback locals, request headers or raw response. Private address validation is not network isolation or peer authentication; plain HTTP PSK requires trusted LAN. No retry, device state inference, configuration loader, CLI or automation wiring. Caller must treat failed mutations as uncertain. Python standard library only (Python PSF license; no added packages).

## Phase 1.13B — Sony JSON-RPC

Owner approved a separate synchronous standard-library client over unchanged HTTPTransport. Dependency injection requires a callable post returning HTTPResponse. Service allowlist system/audio, method syntax ASCII identifier up to 64 characters, versions 1.0/1.1/1.2 (not a per-method compatibility matrix), params list of native JSON values with string keys, finite numbers, depth at most 64 and encoded size at most 1 MiB. IDs start at 1 per client, allocated before validation, never reused within instance, not persistent or concurrency-safe. UTF-8 response must be HTTP 200, JSON object with exactly id and one of result/results/error; exact integer ID, array success, plural results only for getMethodTypes. Error is two-element array of signed 32-bit integer and string; only code retained. Duplicate keys, nonfinite numbers, oversized/deep/malformed responses rejected. Transport errors propagate unchanged, no retries. Protocol validation is not method-specific semantic validation, authorization or physical state verification. Strict envelope may reject future firmware extensions. No hardware wiring, new packages or storage changes.

## Phases 1.13C–F and initial supervised Sony control

The approved Python path uses the TV's existing LAN interface. The private JSON loader reads a bounded UTF-8 document from ignored `config/local/tv.json`, validates host, PSK and timeout, and builds the existing transport. Injected JSON-RPC and IRCC clients share that transport in the console. The existing transport and JSON-RPC interfaces are reused as-is. The batch uses the Python standard library.

The IRCC client builds a fixed SOAP 1.1 action and validates an empty namespaced acknowledgement or recognized SOAP fault in an HTTP 200 response. It rejects unexpected structures, markup declarations and oversized payloads. The only command names are relative volume up and down. The Sony controller resolves their device codes from a fresh remote capability read before sending a volume command. The code validation checks canonical Base64. The device supplies the meaning of the advertised mapping. Non-200 status handling follows the existing transport and does not parse a discarded SOAP fault body. Transport failures, access rejection, invalid protocol responses and device errors remain distinguishable.

`SonyTVController` interprets specific RPC result shapes, keeps unique identifiers and raw audio data out of console summaries, and routes one explicit request per mutation. The read-only diagnostic runs a fixed command list. The manual console requires an interactive terminal and explicit mutation enablement. Commands originate with the operator, and nothing is replayed on startup or retried by the clients. This is a trusted in-process control path and has no wiring to virtual devices, automation, scheduling, persistence or AI. The pending Phase 3E.2 safety branch is separate.

A validated response reports device state or acknowledges a request. Actual soundbar or TV behavior requires owner observation. External absolute volume has no supported control or authoritative read-back. The HTTP PSK travels in clear text on the trusted LAN. Live Python hardware verification is tracked separately from earlier owner-run discovery experiments.


### Supervised Python hardware verification — 2026-12-09

Owner verification passed: 176 automated tests, virtual demo, supervised physical TV/audio control, five-minute standby recovery, manual remote coexistence, cross-room diagnostics and offline physical control. See [the detailed verification record](sony_tv_manual_test.md). Extended terrace reliability testing is deferred. Physical adapter integration, hardware safety/permissions and full standalone deployment acceptance remain pending. No runtime code changed during documentation finalization.


### Phase 1.16B — Capability foundation

Owner approved explicit standard-library ABC capability interfaces and a manual-only physical integration path. Phase 3 remains paused. `src/devices/capabilities.py` defines optional mute, absolute volume, relative volume and brightness contracts; existing BaseDevice supplies power. VirtualTV and VirtualLight explicitly implement their existing capabilities without changing their method bodies or snapshots. `tests/test_capabilities.py` adds five tests for membership, abstract enforcement and preserved behavior. Changes published on a separate feature branch via GitHub; local Python execution pending. Next: verify the component and full regression suite before capability-based dispatch. No hardware or database changes.


### Phase 1.16C — Capability dispatch

Phase 1.16B owner verification at 273fb4c: five component tests (0.002s), all 181 tests (2.267s), exit codes zero, original demo, clean diff and working tree. Phase 1.16C replaces concrete virtual type checks with explicit capability ABCs and adds `volume up <device>` / `volume down <device>` grammar and strict direct-command validation. Relative volume is manual-only; automatic allowlists remain unchanged. Eight new tests use a simulated capability implementation, with no physical adapter registered. Local execution pending (expected 189 tests). Existing aliases and database schema unchanged. Physical outcome semantics and target-specific safety gates are required before registering physical hardware. Next: state and outcome models after owner review.


### Phase 1.16D — State and outcome models

Phase 1.16C owner verification: eight component tests (0.002s), 189 total (2.164s), exit codes zero, manual grammar/capability rejection, original demo and clean diff/tree. Exact local SHA and full manual sequence not supplied. Phase 1.16D adds immutable scalar observations with unknown/observed/stale/unsupported quality, explicit invalidation and process-local monotonic freshness; stale values are separate from current values in JSON snapshots. CommandResult retains existing positional arguments and adds outcome evidence (verified, acknowledged, rejected, unknown), with consistent Boolean flags. Legacy results default to verified/rejected; physical paths must explicitly classify evidence in later phases. Existing virtual snapshots and persistence schema unchanged. Eleven new tests; expected 200 total, local execution pending. No hardware access or new dependencies. Next: Sony adapter after owner review.


### Phase 1.16E — Isolated Sony adapter

Phase 1.16D owner verification: 11 component tests (0.004s), 200 total (2.572s), exit codes zero, exact manual state/outcome examples, original demo and clean diff/tree. Exact local SHA not supplied. SonyTVDevice reuses the controller, exposes cached observations with a provisional ten-second freshness window, explicit read-only refresh, power/mute readback and relative-volume acknowledgement without numerical inference. Communication/protocol mutation failures conservatively yield unknown and latch further mutations; acknowledged but failed/mismatched readback also latches. Unsupported advertised direction is rejected. No latch reset yet; later supervised recovery required. Dispatcher temporarily denies non-VirtualDevice mutations, including direct adapter registration, until hardware policy and outcome routing are implemented. No application registration, physical I/O tests, persistence changes or dependencies. Fourteen new mock tests; expected 214 total, local execution pending. Readback establishes TV-reported state only, not physical soundbar effect. Next: controlled registration and safety integration.


### Phase 1.16F — Read-only physical registration

Phase 1.16E owner verification: 214 tests (2.371s), exit zero, exact simulated adapter demonstration, original demo and clean diff/tree. Separate component output and exact local SHA not supplied. `python -m src.cli --sony-tv` explicitly registers sony-tv using existing ignored configuration; default CLI never loads it. Startup/help/list use no network; explicit manual status uses PhysicalStateReader, with sanitized communication errors. Physical mutations remain denied. Persistent manager rejects nonvirtual registration. Invalid configuration exits 1 with virtual-only fallback instructions. Nine new mock tests, expected 223 total; local verification pending. No hardware required for this checkpoint, no schema or dependency changes. Next: supervised hardware safety and outcome routing.


### Phase 1.16G — Supervised hardware policy

Phase 1.16F owner verification: nine component tests (0.017s), 223 total (2.418s), exit zero, CLI help, exact mock registration demonstration, original demo, ignored private config and clean diff/tree; exact SHA not supplied. HardwarePolicy defaults disabled and allows only manual power, mute and relative volume. CLI requires --sony-tv --allow-mutations and interactive stdin/stdout; power-on, unmute and volume-up require per-operation CONFIRM after a warning about unknown absolute volume. Dispatcher checks capability and uncertainty before confirmation, propagates explicit outcomes, and preserves virtual behavior. No numerical audio ceiling is claimed. Thirteen mock tests added; expected 236 total, local execution pending. Trusted in-process callers can bypass CLI supervision; no sandbox. Uncertainty latch remains process-local, no recovery yet; physical tests deferred. Do not use real mutation mode until H/I review and physical verification session.


### Phase 1.16H — Durable supervised recovery

Phase 1.16G owner verification: 13 component tests (0.013s), 236 total (2.371s), exit zero, expected argparse rejection exit 2, exact mock safety demo, original demo and ignored config/clean diff/tree. Exact SHA not supplied. Supervised CLI uses a separate ignored data/sony-safety.sqlite3 marker, initially blocked, with SQLite FULL synchronous commits before mutations and an OS lock file held across operation/recovery. Unknown or mismatched readback retains marker; acknowledged relative operation clears marker without claiming numerical feedback. `recover sony-tv` requires fresh reported power/mute/output and explicit RECOVER after physical inspection, never replay. Read-only status does not unlock. Missing marker starts blocked, corrupt/unavailable storage denies mutation. Twelve mock tests, expected 248 total, local execution pending. Direct injected builder/adapter without store retains earlier in-memory behavior for tests/trusted callers; CLI mutation mode always supplies store. OS locking only coordinates cooperating instances using same path; standalone Sony console and physical remote bypass it. No protection against deliberate local file tampering, filesystem rollback or all power-loss scenarios. No real hardware use until I/J review. Read-only CLI does not load durable marker. Next: communication failure handling and review.


### Phase 1.16I — First failure-handling checkpoint

H owner verification: 12 component tests (0.361s), 248 total (2.562s), exit zero, expected mock recovery output, original demo, ignored paths and clean diff/tree. Exact SHA not supplied. I first checkpoint validates HTTP Content-Length and conflicting framing, conservatively classifies unexpected adapter mutation/readback exceptions, retains in-memory uncertainty on interruption, rejects expired recovery observations, and supplies durable marker to read-only CLI. Six tests added; expected 254 total, execution pending. Existing persistent manager already virtual-only. Remaining review: standalone manual console bypass, direct builder/adapter without durable store, actual subprocess crash/lock tests, read-only marker initialization side effects, protocol integration mocks compatibility, full source review. No real hardware mutations authorized yet. Recovery freshness check is cache age only, not proof of unchanged physical state. HTTP timeout remains per socket operation, not total deadline.


### Phase 1.16I.2 — Shared physical safety boundary

I.1 owner verification: 254 tests in 2.462s, exit 0, clean diff/tree after correcting integration HTTP header fixtures. I.2 standalone manual console now maps its existing commands through CommandDispatcher and SonyTVDevice, shares the default durable marker with integrated CLI, and adds `recover` (type RECOVER after physical inspection). Power on, unmute and volume up require CONFIRM. Both terminal streams must be interactive. Supported builder and standalone session reject mutation mode without a store; adapter without store is read-only. Status uses SQLite read-only URI and missing marker is blocked without creating files. Existing mutation tests now use isolated initialized temporary stores; seven new process/interface tests expected 261 total, not executed here. Child os._exit tests committed marker survival and lock release, not power loss or a crash during real transmission. Low-level controller remains trusted protocol API, not an authorization boundary; direct adapter calls with a store do not enforce operator confirmation, which belongs to dispatcher. Arbitrary Python, remote control, alternate paths and local tampering remain outside protection. Older manual instructions above are superseded by these recovery/confirmation requirements. No physical mutations until local verification and final review.


## Phase 1.16J–L — Owner hardware acceptance (2026-12-10)

Owner ran seven process safety tests (0.333 s) and all 261 regression tests (4.887 s), both exit 0. Expected argparse rejection appeared in tests. Exact local SHA and final repeated regression output not supplied. Earlier I.2 manual shared-marker demonstration, original virtual demo, ignored private paths and clean diff/tree passed. Final source review covered dispatcher, adapter, recovery store and both consoles. No production code changed in this acceptance update.

Integrated CLI registered virtual TV/light and physical Sony TV; initial observations unknown, absolute external volume unsupported. Read-only mutations denied; blocked marker prevented physical commands. Recovery initially failed, later succeeded with explicit RECOVER; incorrect confirmation casing rejected. All six supported mutations succeeded: relative volume acknowledged, power and mute matched TV readback. Owner confirmed physical effects, remote reconciliation, laptop Wi-Fi interruption and restoration, virtual independence and normal final hardware state. Standby full status refresh failed safely; active refresh recovered. No actual interrupted mutation transmission tested; subprocess/fault injection covers modeled uncertainty, not physical power loss.

Offline baseline 16:06:56, isolation checkpoint 16:08:42, restored checkpoint 16:15:50 local time. Both external HTTPS endpoints succeeded before/after and failed certificate trust validation during isolation (curl 60, cause unknown; not proof alone). Owner confirmed continuous physical WAN disconnection, no alternative connection, all six physical effects and fresh process startup before reconnection. Local ping 4/4, mean 5 ms, TCP 80 and diagnostic successful. Virtual volume 45 and brightness 75 verified; fresh CLI starts with default virtual state by design. Final pre-reconnection external probe not supplied; 7m08s checkpoint interval is not exact outage duration. Raw logs, cookies, credentials and private network identifiers excluded.

Accepted scope: supervised manual local control only. Standby partial-state reconciliation and recovery rejection diagnostics remain improvement items; ten-second recovery freshness is cached age, not proof of unchanged physical state. Absolute soundbar volume and independent soundbar telemetry unavailable. Physical automation remains disabled; persistent manager virtual-only. HTTP plaintext on trusted LAN, no port forwarding; low-level trusted callers and physical remote outside dispatcher boundary. No mandatory cloud or LLM runtime for tested control. Full deployment acceptance remains separate. Owner confirmed physical acceptance and requested Phase 1 completion; repository merge awaits explicit review approval and final local revision checks. Phase 3 draft PR remains frozen until merge.


## Phase 3E.2R — Safety reconciliation

Post-merge main f669c6d owner verified 261 tests in 3.837 s, exit 0 and clean synchronized tree. Owner approved fresh branch from that revision; frozen PR 9 preserved. Ported immutable DeviceLimits and DeviceSafetyPolicy and 20 original tests. Dispatcher retains physical path, confirmation and recovery unchanged; configured limits must target registered virtual devices, capability checks precede numerical checks, power-on checks existing absolute settings. Configured virtual relative-volume requests fail closed; unconfigured relative capability remains compatible. PersistentSession forwards optional policy and remains virtual-only. Four cross-layer mock tests cover physical policy rejection, confirmation, automatic denial and unknown outcome with independent virtual limits. Expected 285 tests, local execution pending. No dependencies, schema changes or live hardware required. Limits are injected programmatically, not persisted or CLI-configured; unmute exposure and continuous enforcement remain outside this checkpoint. Next: component and full regression tests, review and owner approval.

## Phase 3E.3 — Virtual command conflicts

The owner approved a polling turn as the conflict window. The Windows console polls its editor once and the portable console reads one queue item or reaches its existing 200 ms timeout. Both pass the selected command to `Scheduler.run_turn`, which samples the UTC clock once before dispatch. A command collected after this cutoff belongs to a later turn. `Scheduler.tick` runs an automatic-only turn. The standalone `AutomationEngine.execute_text` runs one root and its rule chain. Direct persistent commands still work without scheduling.

1. Execute and commit the ready manual command. A successful `exit` leaves due occurrences unclaimed. A rejected manual command without a session stop leaves the due schedules eligible.
2. Walk schedules due at the sampled instant in definition order. Claim each occurrence and advance its cursor before checking its conditions against live committed state. These conditions can see earlier manual and schedule writes. Rule effects from this turn are deferred. Fixed-interval coalescing and at-most-once admission continue to apply.
3. Drain admitted rules in one FIFO across roots and descendants. Evaluate each rule's conditions immediately before its action. A descendant joins the tail behind rules already admitted from other roots. Each rule can be admitted once per root, with the existing default of 16 admissions per root and a shared default of 256 per turn. A caller that configures a per-root limit above 256 raises the default shared cap to that limit. Conditions that later skip or writes that later conflict still count toward admission. Unadmitted rules increment the root's suppression counter.

The dispatcher resolves aliases and checks permissions, capability, state-dependent activation limits and virtual availability before calling the resolver. The resolver keys a write by the registered device ID and `powered`, `muted`, `volume`, or `brightness`. Relative volume shares the volume key and cannot be coalesced. A successful SQLite commit reserves the property for the rest of the turn, including a successful idempotent request. An opposing request is `conflict_suppressed` and an identical absolute write is `coalesced`. Neither invokes a device setter or produces a change event. Other properties remain eligible and their normal safety checks still apply. Each turn starts with an empty resolver and leaves earlier commits in place.

SQLite continues to store command history and state together. A command storage error yields `unknown`, stops the session and ends mutation for the turn. A scheduler claim or completion storage error stops the scheduler. Deferred rules that cannot run after a stop receive `aborted`, and an already committed schedule root with failed or aborted rules reports `partial_failure`. Schedule roots with admitted rules record completion after deferred processing. A process interruption can leave an occurrence `claimed` after its root committed and before any of its rules ran. Existing cursor and claim semantics prevent replay of that occurrence. Saved schedule history accepts `conflict_suppressed` and `coalesced` in the existing schema. The virtual arbitration gate runs after the branch to physical control, which retains its supervised policy and recovery path.

## Phase 3E.4 — Manual override

The owner approved explicit overrides with persisted expiration. The persistent parser accepts `override <seconds> <absolute device command>` and `cancel override <device> <property>` for manual callers. Durations are 1–3,600 whole seconds in unsigned ASCII decimal without leading zeros. The scope is the registered virtual device ID and one writable property from `powered`, `muted`, `volume`, or `brightness`. The ordinary parser used by hardware, saved rules, and schedule definitions has no override grammar.

The dispatcher checks origin, arguments, capability, availability, and safety, including power-on checks against current settings. Activation becomes effective only after SQLite commits the virtual write, command history, active override, and lifecycle event together. Replacement updates the same scope and records a new activation. A failed replacement that rolls back preserves the previous override and snapshot. The active row tracks the deadline. The committed device snapshot supplies the protected value, so later manual writes use normal safety checks and do not move the deadline. An automatic request matching that value coalesces, and an automatic request that would change it reports `override_suppressed`. Other properties keep their ordinary behavior and must still pass cross-property safety checks. Conflicts within a turn continue to use the Phase 3E.3 resolver when the override permits a write.

The session checks expiration before each command and during scheduler polls without manual input. At the monotonic deadline a scope expires, so an operation sampled exactly at that deadline can proceed after expiration commits. Cancellation and expiration delete the active row and record the lifecycle event without restoring a value or creating device work. The scheduler still consumes suppressed occurrences. A later eligible occurrence can run through normal admission.

The saved UTC start plus the duration defines the restart deadline. Startup validates every scope and timestamp, then derives the remaining time from wall time, clamped to zero and the original duration. While the process runs, wall-clock jumps do not move the monotonic deadline. An inaccurate clock at restart can shorten an override or extend the remaining time up to the original duration for that startup. Repeated restarts with a clock that stays behind can repeat that extension. An offline system has no independent reference for elapsed time across shutdown. Lifecycle timestamps reflect the local wall clock as displayed in UTC and rows are read in database insertion order.

Schema version 3 adds `manual_overrides` and `override_events` in the existing migration transaction. It preserves legacy device, command, rule, schedule, and occurrence data. Lifecycle rows record UTC time, canonical virtual device ID, property, and activation, expiration, or cancellation. The most recent 1,024 rows are retained by insertion order. A malformed active row fails startup and is retained for inspection. If a lifecycle transaction cannot be confirmed, the runtime stops mutation so it cannot release an override or claim a new one from uncertain state. A fresh session reloads both the committed snapshot and its active overrides from SQLite. The saved schedule store records `override_suppressed` as a terminal outcome. Physical control continues through its separate supervised path.
