# Development log

## 2026-12-07 — Development environment and documentation foundation

### What and why

Created a Python 3.12 virtual environment so JARVIS can manage packages independently. Pointed the VS Code Python extension to that environment and added ignore rules for local and generated files. Added the project guidelines and documentation so each development phase can be explained, verified, and reviewed before the next one starts.

### Commands and checks

| Command or operation | Purpose |
| --- | --- |
| `Get-Location`, `Get-ChildItem`, `Get-Item`, `Get-Content`, and `rg --files` | Confirm the workspace, inspect the existing layout and configuration, and look for project sources, manifests, and documentation. |
| `git status --short --branch`, `git --version`, `node --version`, `npm.cmd --version`, `code --version`, and `uv --version` | Check repository status and report installed development tool versions. |
| `Get-Command`, `python --version`, `py -0p`, and full-path `python.exe --version` and `python.exe -m pip --version` | Diagnose the shell aliases and verify the actual Python and pip installation. |
| Full-path `python.exe -m venv .venv` | Create the local environment with the existing Python 3.12.10 installation. |
| `.\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel` and offline installs with `--no-index` | Try the package index, then use local package caches after the connection was blocked. The newer setuptools wheel was recovered from the local uv cache and its file hashes checked against its wheel manifest. |
| `git init --bare` in a temporary directory and `git check-ignore` using the JARVIS workspace | Verify the ignore rules independently of any repository initialization in JARVIS. |
| `.\.venv\Scripts\python.exe -m pip check`, `.\.venv\Scripts\python.exe -m wheel version`, and a temporary `.py` smoke test | Verify dependency consistency and prove that the configured interpreter executes a Python file. |
| `.\.venv\Scripts\python.exe -` with a PowerShell here-string | Run the foundation verification script without adding a project file. It read the Markdown and VS Code settings, invoked a temporary Python file through the configured interpreter, and used a temporary Git repository to check ignore rules. |

### Files created or modified

| Path | Change |
| --- | --- |
| `.venv/` | Created the project-local Python environment and installed packaging tools. |
| `.vscode/settings.json` | Configured the VS Code workspace interpreter. |
| `.gitignore` | Added rules for virtual environments, secrets, caches, dependency directories, and logs. |
| `AGENTS.md` | Recorded the owner's permanent teaching and development guidelines. |
| `README.md` | Documented project status, environment checks, and how to find project guidance. |
| `docs/architecture.md` | Documented the current workspace, design constraints, and decisions for review. |
| `docs/development_log.md` | Recorded the setup and documentation phase. |

The pre-existing `debug.log` was preserved.

### Concepts learned

- A virtual environment isolates the project's Python packages. Running its executable directly also avoids depending on shell aliases or activation.
- A workspace interpreter setting is portable because `${workspaceFolder}` resolves to the opened folder.
- `.gitignore` controls whether untracked paths are picked up by Git. File naming conventions and careful handling are still needed for secrets.
- A smoke test shows that a basic execution path works. Feature tests will establish JARVIS behavior after the feature exists.

### Test results

- Python 3.12.10 ran a temporary script through the interpreter path configured in VS Code. The script confirmed that it was running inside `.venv`.
- The environment contains pip 26.3, setuptools 84.2.1, and wheel 0.41.3. `pip check` found no broken requirements.
- Git matched representative files for each ignore category and allowed `.env.example` and `.vscode/settings.json` to be tracked.
- Git 2.56.1, Node.js 20.9.0, npm 10.2.5, VS Code 1.149.0, and uv 0.13.10 were verified in the environment setup.
- After adding the documentation, all four Markdown files and seven relative links passed validation. The configured interpreter passed another Python file smoke test, and `pip check` passed again. Git verified five ignored paths and six paths that can be tracked, including the four new documents.

### Remaining issues

- The `python` and `py` Windows aliases failed in the setup shell. The installed Python executable worked by its full path, and `.venv` provides a working interpreter for JARVIS.
- The online package upgrade failed because the shell could not connect to the package index. The offline install worked with cached packages. Current online versions were unverified.
- Node.js 20 is end-of-life. Node.js 26 LTS is the recommended upgrade. JARVIS has no Node.js manifest to establish a project requirement. [Official Node.js release status](https://nodejs.org/en/about/previous-releases)
- `pytest`, Ruff, CMake, MSVC `cl`, and Mosquitto were unavailable on `PATH` during the setup check. Their necessity depends on future feature requirements. The workspace has no application source or initialized Git repository.

### Next recommended step

Review and approve the setup phase. At the next phase, choose one small automation to define and test independently, then review protocol and tool choices against its requirements before implementation.

## 2026-12-07 — Local-first project requirements

- **What and why.** Made independent operation and bottom-up learning explicit project objectives. Recorded requirements for local inference and data, device control during LLM failures, deployment, recovery, and owner-led rebuilding. Added six acceptance tests so the eventual release can be checked against those requirements.
- **Commands executed.** `Get-ChildItem -Force` inspected the workspace layout. `Get-Content -LiteralPath` read the guidelines, README, architecture notes, and development log. `.\.venv\Scripts\python.exe -` ran a read-only documentation check from a PowerShell here-string.
- **Files modified.** `AGENTS.md` states the permanent requirements. `README.md` summarizes the commitments for readers. `docs/architecture.md` defines the design and deployment requirements and lists the acceptance tests. `docs/development_log.md` records this change.
- **Concepts learned.** Runtime independence means an installed system can operate without the tools used to build it. Separating AI from device control allows routine automation to continue if the local LLM is unavailable.
- **Test results.** The documentation check passed for three requirements documents, nine relative links and anchors, and all six acceptance test entries.
- **Remaining issues.** The six application acceptance tests require a deployable JARVIS installation and are pending. The project remains at the documentation phase.
- **Next recommended step.** Review the requirements before selecting the first automation and comparing its design options.

## Phase 2A — Virtual device foundation

The initial Git commit and public GitHub repository were verified. The Windows Codex command runner remained blocked before execution; development moved to a GitHub feature branch. Added an abstract device contract, in-memory TV and light implementations, a registry, deterministic demo and standard-library unit tests. Physical discovery remains pending; see `tv_compatibility.md`. No real device was contacted. No local execution or Windows test result is claimed here. Run `python -m unittest discover -s tests -v` and `python -m src.main` before merging. Next: owner review and local verification.

## Phase 2A — Local verification

Owner-provided Windows PowerShell output at merge commit `e94f7c6` confirmed a clean synchronized main branch. The virtual device demo completed, handled the simulated TV outage and continued controlling the light. `python -m unittest discover -s tests -v` passed all 13 tests in 0.004 seconds. The merge preceded local testing; future phases must pass local tests and receive owner approval before merging. Physical device compatibility and final deployment acceptance tests remain pending.

## Phase 2B — Deterministic command engine

Created a feature branch from the verified Phase 2A merge. Added `src/core/command_parser.py`, `src/core/command_dispatcher.py`, `src/cli.py` and three corresponding test files. Updated README and architecture. The parser uses an explicit grammar and immutable dataclasses; the dispatcher validates direct structured commands and allowlists actions; the CLI injects input/output for tests. Added 13 test methods covering parsing, validation, dispatch, offline isolation, recovery and CLI lifecycle. Existing 13 tests remain unchanged. GitHub connector operations created the branch and committed files; no local Windows commands were executed by the connector. Public-safe demo identifiers only. Local verification pending: `python -m src.main`, `python -m unittest discover -s tests -v`, `python -m src.cli`. Do not merge until local tests pass and the owner approves. Persistence, physical adapters and authorization remain pending.

## Phase 2B — Local verification

Owner-provided Windows output at `c43e5c9` confirms all 26 tests passed in 0.006 seconds (13 existing, 5 parser, 6 dispatcher, 2 CLI). Original demo completed with offline isolation. Interactive list, invalid volume rejection with unchanged state, valid volume, power, mute/unmute, unknown device, unsupported command, uppercase input and exit passed. Interactive light controls were not manually exercised; automated tests covered them. Owner approved merge after verification. Only documentation changes follow the tested commit before merge.

## Phase 2C — SQLite persistence

After owner approval, merged verified Phase 2B and created a separate persistence branch. Added `src/core/state_store.py`, `src/core/persistent_session.py`, `src/persistent_cli.py` and `tests/test_persistence.py`. Updated README and architecture. SQLite schema version 1 uses device snapshots and sanitized timestamped action outcomes in one transaction per command. The existing demo and CLI are unchanged. Added eight tests for restart, history privacy, rejected commands, transient availability, rollback, schema rejection, malformed snapshots and CLI restart. GitHub operations created and updated files; no local execution claimed. Run `python -m unittest discover -s tests -v` (34 expected), `python -m src.main` and a persistent CLI restart test. Local verification and owner approval required before merge. Single-session only; database failures stop persistent operation; no hardware access or new dependencies.

## Phase 2C — Local verification

Owner-provided Windows output at `53f4e69` confirms all 34 tests passed in 0.614 seconds, including 26 regression tests and eight persistence tests. Manual persistent CLI restored TV power, volume 7 and mute, and light power and brightness 65 after exit and restart. Invalid volume 150 was rejected. SQLite test file was 16,384 bytes; read-only SQL inspection confirmed both device snapshots. Git check-ignore confirmed database exclusion and working tree was clean. Direct command-history inspection and rerunning the original demo were not supplied for this phase; automated history and regression tests passed. Owner explicitly approved merge on this evidence. Only documentation changes follow the tested commit before merge.

## Phase 3A — Event bus

Merged Phase 2C after owner approval and created a separate feature branch. Added `src/core/event_bus.py`, `tests/test_event_bus.py`, `tests/test_session_events.py`; modified persistent session and CLI; updated README and architecture. Introduced publish/subscribe, immutable event payloads, synchronous ordered callbacks and post-commit notifications. Storage failures do not emit success events; handler exceptions are isolated and nested commands rejected. Added 12 tests (six bus, six integration); 46 total expected. GitHub connector operations created commits; no local test execution claimed. Verify full unittest suite, original demo and persistent CLI with `--trace-events` before merge. No new packages or physical device access. Events are ephemeral and single-threaded; automation rules and durable delivery are not implemented.

## Phase 3A — Local functional verification

Owner-provided Windows output confirms 46 tests passed in 0.704 seconds (34 regression and 12 event tests). Original demo passed with offline isolation. Manual trace showed nine command completions (eight successful, one invalid) and four device changes. Repeated volume 7 produced no device-change event; volume 150 was rejected. Restart restored TV power on, volume 7, unmuted, and light power on, brightness 75, without startup change events. Manual status and unsupported text checks were not supplied; automated coverage passed. Local branch, commit and clean-tree confirmation remain pending. Expected tested code revision is `1dfb1de`; owner approval is conditional on confirming that revision. This documentation-only commit records evidence without merging.

Owner subsequently confirmed local branch `feature/phase-3a-event-bus`, tested HEAD `1dfb1de`, clean working tree and ignored test database. Conditional merge approval is satisfied; subsequent commits are documentation only.

## Phase 3B — Structured automation

Confirmed Phase 3A tested revision and merged after conditional owner approval. Created separate feature branch. Added automation_rule, condition_evaluator, action_queue, automation_engine and test_automation modules; updated persistent CLI and documentation. Implemented immutable validated ECA rules, FIFO draining outside callbacks, condition rechecks, per-chain rule deduplication and admission limit, failure reporting and opt-in movie mode. Ten new tests cover success, persistence, false conditions, disabled rules, invalid/idempotent commands, loops, limits, action failure, validation, ordering and chain reset. 56 tests expected; local execution pending. GitHub connector created commits, no local commands executed. Verify full suite, original demo, and movie mode enabled/disabled before merge. No new dependencies or hardware access. Rules remain in memory; no scheduler or durable automation history.

## Phase 3B — Owner verification

Owner confirmed 56 tests passed in 0.981 seconds, including ten automation tests. Local HEAD a8450e0 on feature/phase-3b-automation was clean and test database ignored. Manual fallback without movie mode retained brightness 85 after TV power-on; restored state and event tracing worked. Enabled movie mode manual transcript and original demo output were not supplied. Owner explicitly approved merge and standard-library Phase 3C scheduler on a separate branch.

## Phase 3C — Local scheduling

Merged approved Phase 3B after recording verification. Added scheduler.py, scheduler_cli.py and test_scheduler.py. Standard-library UTC scheduling, injected clock, one-time and fixed interval schedules, in-process duplicate prevention, coalesced missed intervals, optional conditions and existing automation engine integration. Ten new tests cover timing, recurrence, backward clock, integration, conditions, failure isolation, storage stop, timezone conversion, validation and CLI exit. Expected 66 tests; not executed locally. Verify full suite and idle demo before merge. Decisions: 200 ms idle poll, 32 input queue slots, explicit one-shot demo, no persistent schedules or calendar recurrence. No hardware or external dependencies.

## Phase 3C — Owner verification and console stabilization

Owner Windows output at clean HEAD 11ef144 confirms 66 tests passed in 1.344 seconds, original demo passed, both test databases ignored. Idle scheduled light-on succeeded, light was manually turned off, manual volume 25 and brightness 75 worked; exact idle waiting duration not independently established. Movie-mode demo scheduled light-on then manual TV-on reduced brightness 75 to 20. First manual run showed overlapping prompts, unsupported commands and TV remained off despite attempted power-on; exact cause of invalid input not established. Owner approved stabilization before merge. Updated scheduler_cli.py with Windows msvcrt nonblocking keyboard polling and main-thread prompt redraw, bounded editing, fallback command acknowledgement and shutdown reporting. Added seven fake-keyboard/thread regression tests; 73 expected, not executed locally. Windows real console verification required. No new dependencies; PR remains unmerged.

## Phase 3C.1 — Owner verification

Owner confirmed 73 tests passed in 1.515 seconds at clean HEAD 27c409b; test database ignored. Manual runs showed autonomous scheduling, orderly prompts and responses, valid commands, restored settings, Movie Mode brightness 20, TV volume 35, normal exit and interruption shutdown. Incomplete commands were rejected. Partial input preservation during notification, manual backspace and exact paste method were not conclusively demonstrated; simulated tests passed. Owner accepted remaining gaps and approved merge and Phase 3D on separate branch.

## Phase 3D — Persistent automation implementation

Merged approved PR6 at 2380e12. Created feature/phase-3d-persistence. Updated state_store.py with transactional v2 migration; added automation_store.py for validated rule/schedule serialization and durable claim/finish/history; integrated scheduler.py and scheduler_cli.py explicit --saved and --seed-demo modes. Added twelve tests for migration, roundtrip, disabled rules, restart, recurring cursor, interrupted claim, stale cursor, rollback, corruption, atomic seed, saved rule integration and skipped conditions. Expected 85 tests; not executed locally. Decisions: at-most-once admission, no automatic retry, coalesce overdue on explicit saved startup, add-only API, UTC microseconds, single owner. Verify migration, saved mode restart and history before merge. No hardware or dependencies.

## Phase 3D owner verification

Owner reported 85 tests passed in 1.559 seconds at clean HEAD caf546d. Original demo passed. Saved schedule executed once; Movie Mode restored across restart, brightness 75 and 80 both reduced to 20. Duplicate seed rejected. Read-only SQL confirmed schema 2, one rule, consumed schedule and exactly one applied occurrence. Copied v1 database migrated with TV on volume 35 unmuted and light on brightness 20. Both test databases ignored; remote branches main and active feature only. Exact restart wait not established; actual crash recovery not manually tested. At-most-once admission can miss actions, concurrent sessions unsupported, history unbounded. Owner approved merge and Phase 3E.1.

## Phase 3E.1 — deterministic permissions

Merged approved PR7 at 3936e72; created feature/phase-3e1-permissions. Inspected AGENTS and existing dispatcher/session/engine/scheduler/events. Added permissions.py with enum and frozen allowlists; dispatcher enforces before routing, session propagates sanitized event origin, automation and scheduler assign distinct origins. Nine tests cover manual fallback, unknown origin, automatic exit, direct dispatcher, denied rule, scheduled rule attribution, denied schedule, invalid policy and grammar spoofing. Expected 94 tests, not executed locally. Default permissions preserve existing device actions; owner can inject restrictive policy in Python. No database migration, dependencies or hardware changes. Origin not durable; trusted in-process boundary only. Next: owner local tests and manual saved-mode regression, then review before merge.

## Phase 3E.1 owner verification

Owner confirmed 94 tests passed with exit code 0 (verbose run 1.566 seconds) at clean HEAD 5d9e321. Original demo, saved schedule, Movie Mode, manual fallback, denied automation/schedule/unknown origin/automatic exit and distinct manual/schedule/automation events verified. Three local databases ignored; only main and active remote branch listed. Origin remains event-only, policy injected in Python, action-level only, trusted callers not authentication or sandbox. Owner approved merge and Phase 3E.2.

## Phase 1.12 — Hardware discovery documentation (2026-12-08)

Owner resumed Phase 1 using PowerShell ping, Test-NetConnection, Invoke-WebRequest JSON-RPC/IRCC, Start-Sleep and curl HTTPS checks. Verified authentication, power, relative volume, mute, five-minute standby and WAN-disconnected hardware operations; external absolute volume rejected and feedback unavailable. Initial isolation attempt inconclusive due TCP true; controlled retest showed router unreachable responses, TLS rejection and local API success. Final 15 checklist items supported by owner observations/transcript; TCP anomaly unresolved. See hardware_test_report.md for detailed evidence. Owner approved separate documentation branch from main, no merge. Updated compatibility, README and architecture; added test report; preserved existing history. GitHub connector used for branch and file commits, no local execution claimed. Concepts: protocol introspection, application-level errors despite HTTP 200, acknowledgement versus observed state, TLS identity versus TCP reachability, offline isolation. No runtime changes or dependencies. Local review and regression suite (94 expected on main baseline) pending. Next: owner review, then separately approved standard-library transport. Pending safety PR remains untouched; no autonomous physical control.

### Phase 1.12 owner verification

Owner tested revision 57d10df on Windows: 94 tests in 1.617 seconds, OK, exit code 0; original virtual demo passed including failure isolation. Git diff showed five documentation files only (+68/-4), branch synchronized and clean; config/local/tv.json ignored. Owner subsequently confirmed documentation review and explicitly approved PR #10 merge. No physical runtime changes or additional hardware tests in this phase.

## Phase 1.13A — Local HTTP transport

Owner approved separate branch from merged main 4d37541, standard library only. Inspected AGENTS, README, architecture, compatibility and log; created communication package, errors, HTTP transport and 14 mock-based tests via GitHub connector. Selected urllib.request for no added dependencies; RFC 1918 literals, fixed port, strict paths/header values, no proxy/redirect/retry, bounded socket timeout and response bytes, sanitized failures. HTTP 200 is transport success only. No physical requests or existing engine changes. Tests cover address/config validation, request contract, SOAP header, response limits, HTTP errors, network/timeout/read failure and opener configuration. Expected 14 independent and 108 total tests; execution pending owner Windows verification. No total wall-clock deadline, encryption, network sandbox, live redirect test or protocol parsing. Next: owner verification and review, then JSON-RPC phase after approval.

### Phase 1.13A owner verification

Owner verified revision a76c645 on Windows Python 3.12.10: 14 transport tests in 0.298 seconds and 108 total tests in 1.927 seconds, both OK with exit code 0. Manual private IPv4 acceptance, public IP and URL rejection, transport construction and original virtual demo passed. Seven files, 301 insertions before this log update; private configuration ignored, branch synchronized and clean. Owner confirmed source review and approved PR #11 merge. Live network verification and total wall-clock deadline remain outstanding; no physical requests performed.

## Phase 1.13B — Sony JSON-RPC client

Owner approved separate branch from main b754b64, preserve HTTP transport, standard library only. Inspected AGENTS, transport/errors, README, architecture and log. Via GitHub connector created branch, extended errors, added json_rpc.py and test_json_rpc.py, updated three documents. Learned serialization, UTF-8, dependency injection, request correlation, strict envelope validation and exception propagation. Implemented 32 mocked test methods covering request construction, IDs, invalid inputs, duplicate keys, nonfinite numbers, malformed envelopes, Sony plural introspection, sanitized error 40800 and transport failure propagation. Expected 32 independent and 140 total tests; execution pending owner Windows verification. No physical calls, runtime integration or new dependencies. IDs consumed even on local validation failure; strict envelope and depth/code bounds are deliberate compatibility restrictions. Next owner verification/review, then IRCC after approval.

## Phase 1.13B baseline merge and supervised Sony development

Owner reported 140 tests passed in 2.318 seconds with exit code 0. PR #12 merged at `d05ece9`. Static review verified the six-file scope, 32 JSON-RPC test methods, unchanged HTTP transport and no trailing whitespace on added lines. Local PowerShell startup failed with a sandbox helper setup error, so the exact tested local revision, local checkout state and independent suite/demo results were unverified. The Phase 3E.2 safety PR remained open as a draft.

The owner approved the combined communication and supervised control architecture and publication on a dedicated GitHub branch. The batch adds the private configuration loader and dummy example, strict Sony SOAP client, Sony controller, shared console formatting, read-only diagnostic, manual console, four test files, and an owner hardware runbook. Inputs distinguish validated local settings, allowlisted method contracts, and explicit operator commands. Outputs distinguish request acknowledgement, TV-reported state, and owner-observed physical behavior. The test design covers strict parsing, unsupported operations, redaction and the one-attempt mutation policy. The implementation uses only the Python standard library. Physical commands and router changes were outside the publication.

Attempted local commands included `git status --short --branch`, `git rev-parse HEAD` and `git branch -avv`. The Windows runner failed before starting them through PowerShell or Command Prompt. GitHub connector operations verified the published baseline and prepared the feature branch and draft review. Local checkout and synchronization checks, Python execution, component tests, the full suite, the virtual demonstration, and the Git ignore-rule and working-tree checks remain pending. The 36 new test methods bring the expected total to 176 if all are collected. Complete these software checks before the consolidated owner [hardware session](sony_tv_manual_test.md).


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

The owner approved the polling-turn design and deferred rule execution. A polling turn gives manual input priority, then due schedules, then event rules. Keeping a record of the first committed write per canonical device property prevents a rule from undoing a higher-priority write during the turn. SQLite command commits and durable schedule claims are separate transactions. Deferring rules can leave a claim without a final disposition if the process is interrupted after the schedule root commits. The consumed occurrence is not replayed. [Execution details](architecture.md#phase-3e3--virtual-command-conflicts)

| File | Role |
| --- | --- |
| `src/core/conflict_resolver.py` | `VirtualMutation` maps a validated action to a device-property key. `ConflictResolver.check` returns a disposition and `committed` reserves the first accepted write after commit. |
| `src/core/command_dispatcher.py` | The optional virtual guard receives a validated mutation after safety checks, including the power-on check against existing settings. `CommandResult.status` exposes conflict and coalescing outcomes to callers. |
| `src/core/persistent_session.py` | Passes validated mutations to the resolver and registers successful writes after `StateStore.record` commits. A storage exception returns an unknown command outcome and stops the session. |
| `src/core/automation_engine.py` | `turn`, `start_chain`, and `drain` share one resolver and a FIFO across roots. Each `CommandChain` owns its existing bounded `ActionQueue` and outcome list. |
| `src/core/scheduler.py` | `run_turn` takes optional manual input, samples the clock, consumes due occurrences, and returns manual and scheduled results. `_claim` and `_finish` preserve durable occurrence handling. |
| `src/core/automation_store.py` | `finish` accepts the two new schedule outcomes in the existing SQLite table. |
| `src/scheduler_cli.py` | Both input loops pass one ready command to `_report_turn`, which runs the shared scheduler entry point and renders schedule and rule outcomes. |
| `tests/test_conflict_resolution.py` | Uses temporary SQLite files, an injected UTC clock and simulated failures to verify ordering, property arbitration, storage ambiguity and durable schedule consumption. |
| `tests/test_automation.py`, `tests/test_scheduler_console.py` | Exercise loop suppression and compare ready and late manual input through the Windows editor and portable queue. |
| `README.md`, `docs/architecture.md`, `docs/development_log.md` | Document use, the approved ordering change, the engineering decisions and verification. These files have no runtime interfaces. |

`git pull --ff-only`, revision and status checks verified clean `main` at `3e9f0469c8e99bbe2c81b5dc9782c49273ff657b`. The bare `python` alias did not start Python. `py -3.12 -m unittest discover -s tests -q` verified 285 baseline tests. `git switch -c` created `feature/phase-3-completion`. The project interpreter `./.venv/Scripts/python.exe --version` reported Python 3.12.10. Using that interpreter, focused `unittest` discovery passed 14 conflict tests, 18 scheduler and console tests, and 22 automation and persistence tests. Full discovery passed 300 tests. The physical CLI's argument rejection output is expected from a test. `git diff` and `git diff --check` cover the code, tests and documentation review before the local checkpoint.

The phase uses the standard library and local temporary databases for testing. The physical dispatcher, hardware recovery marker and process lock remain outside arbitration. Testing of the Windows editor used a mocked keyboard. Full deployment acceptance is still pending. The next milestone is owner review of the proposed time-limited manual override.

## Phase 3E.4 — Manual override

The owner approved a persisted property override. Using the committed device snapshot as the protected value keeps ordinary manual control available without copying the value into a second table. The SQLite row records the deadline, and its activation is part of the transaction that saves the manual device write. Monotonic deadlines isolate the running process from wall-clock changes. Restart uses local UTC with the original duration as a cap. [Timing and storage decisions](architecture.md#phase-3e4--manual-override)

| File | Role |
| --- | --- |
| `src/core/manual_override.py` | `ManualOverride` validates stored scope fields and time bounds. `ManualOverrides` restores active timers, compares automatic writes with the current property state, and prepares activation, expiration, and cancellation events for SQLite. |
| `src/core/command_parser.py` | `parse_persistent_command` validates explicitly timed manual activation and cancellation requests. It returns a parsed write, an override request, or a syntax error. |
| `src/core/command_dispatcher.py`, `src/core/conflict_resolver.py` | The virtual guard receives the canonical scope and current value after dispatcher checks. The shared disposition enum carries `override_suppressed` through the result API. |
| `src/core/persistent_session.py` | Applies manual-origin checks, stages activation around dispatch, and updates the timer only after `StateStore.record` succeeds. Handles expiration and cancellation and stops on an uncertain write. |
| `src/core/state_store.py`, `src/core/automation_store.py` | Migrate to schema 3, store bounded lifecycle history, commit changes atomically, and finalize suppressed occurrences without replay. |
| `src/core/scheduler.py`, `src/scheduler_cli.py` | Check for expiration on polls with no manual input and report any failure before admitting new scheduled work. |
| `tests/test_manual_override.py`, `tests/test_automation_store.py` | Test input, timing, restart, migration, permissions, safety, arbitration, and injected failures with temporary databases. |
| `README.md`, `docs/architecture.md`, `docs/development_log.md` | Describe the owner commands, timing model, and verification. These files have no runtime interfaces. |

`git status` and `git rev-parse` verified the clean Phase 3E.3 checkpoint. `git ls-remote` showed that the live frozen branch and PR #9 head both match the local remote-tracking ref at `b2c582d3f27382e39cfd2300da0e78cdf003f0d6`. The older local branch at `87171efa5badeb6f3124fc06d2fdf2057911cd96` is seven commits behind. The query updated no refs. Focused `unittest` discovery with the Python 3.12.10 virtual environment passed 18 override, 14 conflict, and 12 persistence tests. Full discovery passed 318 tests. A simulated rollback left both state and activation unchanged. A simulated lost commit response stopped the session and a restart found both parts of the atomic write. `git diff` and `git diff --check` cover the code, tests, and documentation review before the local checkpoint.

The suite used temporary databases and mocked hardware. The offline clock model depends on accurate wall time at restart. Full deployment acceptance remains pending. The next milestone is owner review of failure detection and recovery.

## Phase 3E.5 — Virtual failure recovery

The owner approved a durable virtual intent and scoped recovery. A UUID identifies the same operation from pre-setter intent through its transaction, event notifications, and possible recovery. The SQLite receipt distinguishes a confirmed command from an interrupted one even when the process loses its response before publishing events. Pending intents and incomplete schedule claims are inspected at startup. Recovery accepts the last committed snapshot and avoids compensating mutations. [Execution and recovery boundaries](architecture.md#phase-3e5--virtual-failure-recovery)

| File | Role |
| --- | --- |
| `src/core/operation_intent.py` | `OperationIntent` assigns and validates UUIDs, UTC timestamps, origin, action, and device scope without raw input or secrets. |
| `src/core/state_store.py` | Migrates schema 4, checks required tables and database integrity, writes operation intents, and commits the resulting status with the snapshot and any override transaction. `recover_operations` records explicit reconciliation. |
| `src/core/persistent_session.py`, `src/core/device_manager.py` | Verify effects and storage, isolate an interrupted virtual device, restore its committed state, and gate scoped recovery. `restore_virtual` replaces only an existing virtual instance. |
| `src/core/manual_override.py` | `verify_storage` compares active in-memory override windows with their committed records before scoped recovery or manual fallback. |
| `src/core/command_dispatcher.py`, `src/core/command_outcome.py`, `src/core/command_parser.py` | Add disposition and operation identifiers, distinguish an executed failure from a rejection, and recognize `recover virtual` in the persistent parser. The ordinary hardware grammar stays separate. |
| `src/core/event_bus.py`, `src/core/automation_engine.py` | Carry optional operation IDs on events and rule outcomes. The engine supports manual-only operation after a verified scheduler fault. |
| `src/core/scheduler.py`, `src/core/automation_store.py` | Inspect incomplete claims, preserve their cursors, and distinguish a verified scheduler-only failure from a shared storage failure. |
| `src/persistent_cli.py`, `src/scheduler_cli.py` | Report recovery scopes and interrupted occurrences at startup and present manual fallback. |
| `tests/test_virtual_recovery.py` | Tests verification, intent and completion failures, ambiguous outcomes, scoped isolation, explicit recovery, malformed records, supported migrations, and abrupt subprocess exits. |
| `tests/test_automation_store.py`, `tests/test_conflict_resolution.py`, `tests/test_manual_override.py`, `tests/test_persistence.py`, `tests/test_scheduler.py` | Adapt existing assertions and legacy fixtures to schema 4 and the new recovery outcomes while preserving behavior checks. |
| `README.md`, `docs/architecture.md`, `docs/development_log.md` | Describe operation, the recovery procedure, changed behavior, and verification. These files have no runtime interfaces. |

`git status` and `git log` established the clean `b988d6d` starting point. The first full `unittest` run identified legacy test fixtures that still contained the schema 4 table, a fault double that did not accept the operation ID, and assertions tied to old failure outcomes. After updating those expectations, malformed snapshot validation was also asserted at the new database boundary. Focused discovery passed 18 recovery, 18 override, 18 scheduler and console, 14 conflict, 12 automation store, and 8 persistence tests. Full discovery passed all 336 tests in 19.303 seconds on the project Python 3.12.10 interpreter. The physical argument rejection printed by the suite is expected.

A Python `perf_counter_ns` check ran 100 sequential virtual writes on a temporary database. Median intent and completion writes were 14.63 ms and 14.72 ms. Median end-to-end time was 30.52 ms and p95 was 38.52 ms. No durability settings changed. Subprocess tests terminated after intent commit and after completion commit and verified that neither consumed schedule occurrence was replayed. Those tests cover process interruption. Power-loss and full deployment acceptance remain pending. `git diff` and `git diff --check` cover the local review. The next milestone is owner review of durable audit architecture.

## Phase 3E.6 — Local audit

The owner approved bounded audit in the virtual SQLite database. Adding evidence to the state transaction avoids a second write that could fail independently. Considered a separate log file for direct inspection, but it could not provide the same atomicity. Lifecycle logging now uses the structured audit table so the older override history does not outlive its retention policy. The in-process commit ID follows a virtual operation, and the polling turn correlation connects distinct roots and their rules without storing command text. [Audit architecture](architecture.md#phase-3e6--local-audit)

| File | Role |
| --- | --- |
| `src/core/audit.py`, `src/audit_cli.py` | Define allowed records, pseudonyms, transactional retention, and the bounded read-only JSON Lines inspector. |
| `src/core/state_store.py`, `src/core/operation_intent.py` | Migrate schema 5, import legacy lifecycle evidence, persist correlation, and commit audit evidence with virtual state and operation receipts. |
| `src/core/persistent_session.py`, `src/core/command_dispatcher.py`, `src/core/event_bus.py`, `src/core/manual_override.py` | Produce structured policy and safety decisions, correlate events and recovery, and record override lifecycle changes within their transaction. |
| `src/core/automation_engine.py`, `src/core/scheduler.py`, `src/core/automation_store.py` | Share turn correlation and write rule and occurrence outcomes, including durable claim and restart inspection evidence. |
| `tests/test_audit.py`, `tests/test_automation_store.py`, `tests/test_manual_override.py`, `tests/test_virtual_recovery.py` | Test structured evidence, safe write failures, stable privacy aliases, retention, restart, and supported migrations with temporary files. |
| `README.md`, `docs/architecture.md`, `docs/development_log.md` | Document operation, retention, architecture, verification, and the acceptance review. These files have no runtime interfaces. |

`git status`, `git log`, and the interpreter version check verified the Phase 3E.5 starting point and Python 3.12.10. The first integration run caught seven test fixture errors from simulating old schemas with new tables or columns left in place. The legacy fixtures now recreate the appropriate schema. The focused tests and complete suite, the original virtual demo, a socket-blocked smoke test, `git diff --check`, and read-only frozen-ref comparisons were run for acceptance. No hardware or production database was touched.

The final benchmark used Python `perf_counter_ns` around the actual intent, completion, and end-to-end calls for 100 sequential brightness writes after one warm-up on a temporary database. Median intent and completion writes were 16.25 ms and 16.55 ms. Median end-to-end time was 34.44 ms and p95 was 40.37 ms. The whole SQLite file grew by 81,920 bytes, from 73,728 to 155,648 bytes, while audit rows increased from 2 to 202. Against Phase 3E.5 the median intent cost increased by 1.62 ms and median command time by 3.92 ms. This single-machine sample includes filesystem variability and the footprint of all tables and indexes. [Measurement context](architecture.md#phase-3e6--local-audit)

## Phase 3 software acceptance review

Reviewed the integration feature branch against `3e9f0469c8e99bbe2c81b5dc9782c49273ff657b`. The separate local checkpoints were `9195ec545c113d0c37e1516cf1a76fde4ae81f69` for conflict resolution, `b988d6d370eccf0018a57660ddea96c85b0e154a` for overrides, `df376a0a48b1c9ab57c0308154f2ad730fd25645` for recovery, and the Phase 3E.6 commit containing this review. The current frozen remote branch and PR #9 head both resolve to `b2c582d3f27382e39cfd2300da0e78cdf003f0d6`. The local frozen branch is still at `87171efa5badeb6f3124fc06d2fdf2057911cd96`. The branch was neither merged nor removed.

| Verification | Tests | Python-reported time | Exit |
| --- | ---: | ---: | ---: |
| Baseline regression at `3e9f046` | 285 | 8.738 s | 0 |
| Audit | 15 | 1.995 s | 0 |
| Virtual recovery | 18 | 3.888 s | 0 |
| Automation store | 12 | 1.228 s | 0 |
| Scheduler and consoles | 18 | 2.331 s | 0 |
| Manual override | 18 | 2.635 s | 0 |
| Final full regression | 351 | 24.950 s | 0 |

| Requirement | Evidence |
| --- | --- |
| Independent manual control | Persistent commands work without enabling automation. A verified scheduler-only failure pauses rules and schedules while retaining manual input. Shared storage uncertainty stops persistent writes. |
| Deterministic conflict resolution | Tests cover aliases, independent properties, priority, FIFO ties, coalescing, queue bounds, and equivalent Windows editor and portable input cutoffs. |
| Persistent timed overrides | Restart, both wall-clock jump directions, exact monotonic expiration, replacement, manual interaction, cancellation, and durable suppression passed. |
| Permissions and activation safety | Denials and safety checks run before virtual arbitration and intent creation. Tests cover existing volume or brightness during activation. |
| Durable schedule admission | Claims and cursor changes are atomic. Coalesced, suppressed, and interrupted claims remain consumed. Evidence supports at-most-once admission. |
| Interrupted operations | Subprocess exits before and after completion commit preserved the appropriate snapshot and recovery scope. Earlier committed rules retained their effects. |
| Audit and migration | Tests cover privacy, correlation, failure rollback, both retention limits, recovery evidence preservation, read-only inspection, and migration from schemas 0–4 to 5. |
| Physical restrictions | The virtual registry excludes physical devices. Existing mocked confirmation, recovery marker, and process-lock tests passed. No live device mutations were performed. |
| Original demo and offline independence | `python -m src.main` exited 0 with the expected virtual TV failure and continued light control. A separate Phase 3 smoke test exited 0 with socket APIs blocked and OpenAI credential variables removed in that process. It exercised manual control, a persisted override, a scheduled suppression, reopening the database, and audit inspection. |
| Git and documentation | Reviewed the combined requirements, design, implementation, tests, safety boundaries, docs, and diff. `git diff --check` passed. The local integration branch is ready for owner review. |

Combined changed files include documentation (`README.md`, `docs/architecture.md`, `docs/development_log.md`), entry points (`src/audit_cli.py`, `src/persistent_cli.py`, `src/scheduler_cli.py`), and core modules (`audit.py`, `automation_engine.py`, `automation_store.py`, `command_dispatcher.py`, `command_outcome.py`, `command_parser.py`, `conflict_resolver.py`, `device_manager.py`, `event_bus.py`, `manual_override.py`, `operation_intent.py`, `persistent_session.py`, `scheduler.py`, `state_store.py` in `src/core`). The nine changed test files are `test_audit.py`, `test_automation.py`, `test_automation_store.py`, `test_conflict_resolution.py`, `test_manual_override.py`, `test_persistence.py`, `test_scheduler.py`, `test_scheduler_console.py`, and `test_virtual_recovery.py` in `tests`.

Phase 3 verifies the software automation and safety scope. Windows keystrokes and hardware were mocked. Actual power loss, a physical WAN disconnect, Windows boot or automatic startup, running with development tools closed, LLM failure, and the owner-led rebuild on another computer remain unverified. The phase contains no deployed local LLM to exercise. Full project release still depends on the six deployment acceptance tests. The runtime retains its single-owner database contract, an inaccurate wall clock can affect restart expiry and audit age pruning, and ordinary receipts and audit records are not forensic evidence. [Deployment acceptance tests](architecture.md#acceptance-tests)

### Draft pull request description

**Title** — Complete Phase 3 virtual automation, safety, recovery, and audit

This change adds deterministic arbitration for concurrent-in-turn virtual requests, persistent property overrides, durable intents and explicit recovery, and local structured audit with bounded retention. It keeps routine manual control independent of the scheduler and preserves the supervised hardware path. Existing local SQLite versions 0–4 migrate transactionally to schema 5.

Verification used Python 3.12.10, temporary databases, simulated failures, subprocess interruptions, and mocked hardware. All 351 regression tests passed. The original virtual demo and a socket-blocked persistence and scheduling smoke test exited 0. Reviewers should focus on priority and condition timing, transaction ordering and recovery scopes, schema migration, and the limits of audit evidence. Deployment and physical acceptance are still separate. No push or merge is requested by this draft.

### Proposed Phase 4 and 5 offline conversation prototype

The first owner-facing milestone is one spoken question and one spoken answer while the laptop runs JARVIS locally. Keep this prototype independent of device mutation, account identification, persistent conversation memory, and always-on microphone capture.

1. **Phase 4, local text conversation.** Define a small interface around a replaceable local inference process. Evaluate a quantized 1–3B model on the 16 GB laptop, verify its license and offline startup, and measure text quality, peak memory, and latency with a fixed prompt set. Start with short, session-only context and keep the device CLI available if inference stops.
2. **Phase 5, push-to-talk voice.** Connect local audio capture, speech recognition, the Phase 4 text interface, and local speech synthesis. Select the input and output devices explicitly and let the owner stop or mute playback. Keep recordings and transcripts ephemeral by default. Verify with the owner-selected language and a small set of spoken prompts.
3. **Prototype review.** Run from a standalone launcher with networking unavailable after provisioning the models. Complete a spoken exchange, capture first-response latency and peak RAM, verify that cancellation works, and stop inference to confirm ordinary manual control remains available. Choose runtimes and model assets only after reviewing the Windows setup, licenses, quality, and memory trade-offs with the owner.
