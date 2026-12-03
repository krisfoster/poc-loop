# Constitution: all PoCs

These rules hold for every PoC, whatever its language. The language constitution that follows adds the tooling and the tests. `/spike-loop:poc-harden` checks them before a PoC is packaged.

## Repository

- No secret is ever committed: no keys, tokens, passwords or connection strings in code, config or docs. Secrets live in `.env`, which is listed in `.gitignore` and never committed.
- `.env.example` lists every variable the code reads, with a dummy value or an empty one.
- A public repo holds no customer names, deal details or internal hostnames. Keep them in `poc-spec/` only if `poc-spec/` is in `.gitignore`.

## Tests and coverage

- Write unit tests as you build, not at the end. Test the logic behind the success check in `poc-spec/POC.md` first.
- At least 80% of the lines you add or change must be covered by the unit tests. `/spike-loop:poc-harden` measures this against the commit the PoC started from (`Base:` in the `POC.md` header line) and blocks below it, as it blocks on failing tests and on format, lint or type errors. You can go on below the floor only by saying so, and the override is written to `poc-spec/LOG.md`.
- Coverage counts lines run, not checks made. A test must assert the behaviour it covers.
- Code with an invariant (parsing and serialising, a round trip, a calculation with a rule that always holds) gets a property test as well as example tests: the test states the rule and a library tries many generated inputs against it. The language constitution names the library. This is guidance: `/spike-loop:poc-harden` does not check it, and the reviewer may flag such code without one as a minor finding.
