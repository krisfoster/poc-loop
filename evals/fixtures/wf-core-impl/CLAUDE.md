# Health beacon

A small health service: one route that says whether it is up, one that lists the last answers. Python, managed with `uv`.

## Spike Loop project

Project spec: `spec/`. All paths are relative to the repo root. At session start read `spec/PROJECT.md`, `spec/DESIGN.md` and the Project rules in `spec/CONSTITUTION.md`. Work is tracked as GitHub issues with state labels (`docs/issues.md` of the spike-loop plugin): never set or remove a `state:` or `in-progress` label by hand except to unblock an issue. Follow `spec/CONSTITUTION.md`: its tooling, its tests and its Project rules. Decisions after the design is agreed are ADRs under `spec/adr/`.
