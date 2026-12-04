# Architecture research and guides

Two layers, kept in step:

| Layer | Where | What it is |
|---|---|---|
| Research | `docs/architecture/research/` | Long, cited, dated notes: every version, licence and recommendation with its source and the date it was checked. Stays in the repo; it is not installed with the plugin. |
| Guides | `plugins/spike-loop/architecture/` | One page per language (`python.md`, `node.md`, `go.md`) plus `datastores.md` and `running.md`: the default for each kind of job, the alternatives and when to pick them, and what to avoid. Installed with the plugin, so skills can read them. |

The guides are distilled from the research, never written separately. Each guide has a `Checked:` date and an `Evidence:` link to the research document it comes from. When something changes:

1. Update the research document, with the source and the date checked.
2. Update the matching guide from it, and set its `Checked:` date to the research date.
3. Run `python3 -m unittest tests.test_architecture_guides` and `typos` on both files.

A guide's `Checked:` date is the date its facts were last verified, not the date the file was edited.
