# Architecture research and guides

Two layers, kept in step:

| Layer | Where | What it is |
|---|---|---|
| Research | `docs/architecture/research/` | Long, cited, dated notes: every version, licence and recommendation with its source and the date it was checked. Stays in the repo; it is not installed with the plugin. |
| Guides | `plugins/spike-loop/architecture/` | One page per language (`python.md`, `node.md`, `go.md`) plus `datastores.md` and `running.md`: the default for each kind of job, the alternatives and when to pick them, and what to avoid. Installed with the plugin, so skills can read them. |

The guides are distilled from the research, never written separately. Each guide has a `Checked:` date and an `Evidence:` link to the research document it comes from. A guide's `Checked:` date is the date its facts were last verified, not the date the file was edited.

## How users see the age

`plugins/spike-loop/scripts/guide_age.py` reads every guide's `Checked:` date and prints the oldest, with `guides: stale` when it is more than 183 days (about 6 months) old. `/spike-loop:poc-help` prints one line about it only when the guides are stale. The Shape step in `/spike-loop:poc-start` and `/spike-loop:poc-design` say so when they read stale guides, and, when a choice depends on a version, a licence or whether a project is still maintained and the guides are stale or silent on it, offer `/spike-loop:poc-research <that fact>` and keep the fact as an open question until it is checked. The design reviewer checks such facts itself when the guide it relies on is more than 6 months old.

## Refreshing

Refresh when any of these holds: `guide_age.py` says `stale`; a release, end of life or licence change touches a guide's default or its "Avoid" list (the 2025 and 2026 examples: MinIO Community Edition archived, Redpanda's licence, TypeScript 7, Bitnami images moved); or an eval or a user finds a guide recommending something that no longer holds.

1. **Research first.** Update the research document for the topic (`python.md`, `node.md`, `go.md`, `databases.md` or `architecture.md` under `research/`). For a full refresh, rerun the original brief for that topic: public sources only, every version, licence and recommendation cited with the date checked, opinions labelled with whose they are, and a "Could not verify" list. Change the document's `Checked:` line to the new date.
2. **Then the guide.** Update the matching guide in `plugins/spike-loop/architecture/` from the research, never from memory: its table, its notes and its "Avoid" entries. Set its `Checked:` date to the research date. If the research did not re-check a guide, leave that guide's date alone, so the oldest date stays honest.
3. **Keep them consistent.** The same tool must not be recommended in one guide and avoided in another (the first research run disagreed on htmx and on Redis versus Valkey). Grep the guides and research for each name you changed.
4. **Check.** Run `python3 -m unittest tests.test_architecture_guides tests.test_guide_age`, `typos` on every changed file, and look for em dashes. Then run the Shape and design evals once (`poc-start/shape-*`, `poc-design/*`, `design-review/*`), because a changed default changes what they propose and review.
5. **Record it.** One CHANGELOG line naming what changed in the guides and why.
