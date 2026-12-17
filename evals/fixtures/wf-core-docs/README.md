# Health beacon

A small health service for one team: the `api` module answers, the `store` keeps the answers. Python, managed with `uv`.

The `api` module has no health check yet: a caller cannot tell whether the service is up.

Run the checks with `./verify.sh`. The project files are under `spec/`; the runner's inbox for the `implement` eval cases is under `.spike-loop/`.
