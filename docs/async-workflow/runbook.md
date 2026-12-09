# Runbook: the workflow runner

The runbook ships with the plugin so it is at hand where the runner is: [`plugins/spike-loop/runner/README.md`](../../plugins/spike-loop/runner/README.md). It covers what the runner needs, how to start it (by hand, from cron or from a Pane loop), its home directory and `runs.log`, what to do when an issue is blocked, how to stop it, and what it never does.

Before the first unattended session on a machine, sign `sbx` in and run the probe once:

```
op run --env-file ~/.config/spike-loop/owner-name.env -- sh "<plugin>/runner/runner" --repo owner/name --probe
```

It reports the exit code of a help call inside a sandbox over an empty clone, whether a GitHub token was visible to the session (it must not be), and the hosts the session reached (the model API only). Record the result in `findings.md` as P6.
