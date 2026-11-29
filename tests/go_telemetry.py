"""Switch Go telemetry off in a test's temporary HOME.

Since Go 1.23 every `go` command starts telemetry, and unless the mode is `off` it starts a detached
child process (GO_TELEMETRY_CHILD=1) that keeps writing under $HOME after the parent exits. A test
that points HOME at a temporary directory and then removes it in tearDown races that child, and
shutil.rmtree fails now and then with "Directory not empty" on .../go/telemetry
(docs/constitutions/findings.md). Writing `off` to the mode file stops the child from starting.
"""
import os

# Where os.UserConfigDir puts Go's telemetry directory: macOS, then Linux and the rest.
TELEMETRY_DIRS = (os.path.join("Library", "Application Support", "go", "telemetry"),
                  os.path.join(".config", "go", "telemetry"))


def switch_off(home):
    """Write the telemetry mode file as `off` under home for every platform's location."""
    for rel in TELEMETRY_DIRS:
        d = os.path.join(str(home), rel)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "mode"), "w") as f:
            f.write("off")
