# JARVIS development guidelines

JARVIS has two goals. Build a fully independent, local-first intelligent home automation system and teach its owner the complete engineering process from the bottom up. Apply these guidelines throughout the workspace, including to documentation and setup work.

## Non-negotiable project requirements

- **Independence.** ChatGPT and Codex are development tools only. The deployed application must run independently of them and require no ChatGPT subscription, OpenAI API key, paid AI API, mandatory cloud service, or recurring software fee. Prefer free, open-source, locally executable software with suitable licenses. Run all essential AI inference locally and store household data, configuration, and memory locally.
- **Reliable local control.** Separate AI intelligence from device control. Prefer lightweight deterministic logic for routine automation and use local AI for complex reasoning and conversation. Keep basic automation and device control working if the local LLM stops or fails, and provide manual control when automation is unavailable. Keep permission enforcement outside the AI so it cannot bypass security permissions. Design replaceable modules to avoid vendor lock-in and account for limited RAM and processing capacity.
- **Independent deployment and recovery.** Provide standalone startup without VS Code or Codex and support automatic startup after Windows boots. Document how to install dependencies, recover from failures, reinstall JARVIS on another computer, and back up and restore the installation's data and configuration. Document all dependencies and their licenses.
- **Release verification.** Run and record all six [acceptance tests](docs/architecture.md#acceptance-tests) before declaring JARVIS complete. Treat independence, offline operation, LLM failure, restart recovery, and owner-led rebuilding as release conditions.

## Before making changes

1. Inspect the existing project and preserve existing files, settings, and documentation. Update existing work in place when a change is needed.
2. Explain the objective of each development task before implementation. Describe the expected result and how it will be verified.
3. Explain why each technology, library, protocol, or architecture is selected. For a major architectural decision, present the alternatives and their trade-offs, then obtain the owner's approval before proceeding.
4. Explain what each terminal command does and why it is needed before executing it. A batch can share one introduction if it explains each command. Execute routine, safe development commands directly. Ask before administrator-level changes, WSL or Docker installation, and destructive work. Preserve working software and system-wide security settings.

## While implementing

5. For every file created or modified, explain its name and location, purpose, important functions and classes, inputs and outputs, dependencies, and interactions with other modules. If a category does not apply to a documentation or configuration file, say so briefly.
6. Write clean, modular, beginner-readable code. Use descriptive names, meaningful comments for non-obvious logic, and docstrings that explain the contract of functions and classes where needed.
7. Avoid unnecessary frameworks and dependencies. Create modules for current requirements and defer future-phase placeholders.
8. Keep core functionality available offline while the local network remains operational. Explain any network dependency and its effect on offline operation. Account for the development laptop's 16 GB of shared working memory when choosing tooling, background services, and test workloads.
9. Keep passwords, API keys, and other secrets out of source, logs, terminal output, and Git. Use sample values in documentation and examples.

## Testing, documentation, and review

10. Test each feature independently before integrating it. Report actual results and any verification that remains blocked. When something fails, explain the observed error, its root cause when known, the fix, and how the fix was verified.
11. Maintain [README.md](README.md) for project orientation and setup, [docs/architecture.md](docs/architecture.md) for the current design and decision status, and [docs/development_log.md](docs/development_log.md) for the engineering record.
12. After each completed task, update the development log with what was implemented, why, the commands executed, the files created or modified, concepts learned, test results, remaining issues, and the next recommended step. Summarize commands without recording secret values.
13. At the end of every phase, give a beginner-friendly explanation of what was built, how it fits together, and what the tests established. Stop for the owner's review before starting the next phase.

## Git workflow

Use a feature branch for each phase. Review requirements, architecture, implementation, tests, security, documentation and the Git diff in that order. Commit meaningful changes locally and obtain owner approval before publishing or merging. GitHub is development infrastructure only, never a runtime dependency. Keep public repository content free of household identifiers and private configuration.
