# Constitution: Node/TypeScript
Applies to: `package.json` in the PoC directory
Prerequisites: node npm prettier eslint tsc

## Tooling

Every tool is a development dependency of the project and runs through `npm exec --no --`, which uses the project's own copy and never downloads one.

| Job | Tool | Command |
|---|---|---|
| Format check | prettier | `npm exec --no -- prettier --check .` |
| Lint | eslint | `npm exec --no -- eslint .` |
| Type check | tsc | `npm exec --no -- tsc --noEmit` (TypeScript only, when there is a `tsconfig.json`) |
| Tests | vitest | `npm exec --no -- vitest run` |

A project that already uses Jest keeps it: its report command is `npm exec --no -- jest --coverage --coverageReporters=lcov`, and its report file is `coverage/lcov.info` (Jest collects coverage only when asked, and writes it to `coverage/` unless `coverageDirectory` names another directory). The report lists only files a test loads; the coverage gate still counts a new file missing from it as uncovered.

## Tests

- Tests sit next to the code as `*.test.ts` or `*.test.js`, or under `__tests__/`.
- Test the success check's logic first, then each function you add, including its error paths.
- Keep tests fast and offline: no network calls and no real services.
- For code with an invariant, add a property test with fast-check, for example a round trip: `fc.assert(fc.property(fc.string(), (s) => decode(encode(s)) === s))`, with `import fc from "fast-check"`. Guidance, not a gate.

## Coverage

Report command: `npm exec --no -- vitest run --coverage --coverage.reporter=lcov`
Report file: `coverage/lcov.info`
Format: lcov
Excluded: `*.test.*`, `*.spec.*`, `__tests__/`, `*.config.*`, `node_modules/`, `dist/`, `build/`
Floor: 80% of new or changed lines

## Setup

```sh
npm install --save-dev vitest @vitest/coverage-v8 prettier eslint @eslint/js
npm install --save-dev typescript@~6.0 typescript-eslint   # for a TypeScript PoC
```

Keep TypeScript on 6.0. typescript-eslint 8 supports TypeScript up to 6.0 (`peer typescript >=4.8.4 <6.1.0`), and TypeScript 7 does not yet ship the compiler API it loads, so with TypeScript 7 installed `npm install typescript-eslint` stops with a dependency conflict. In a PoC that already has TypeScript 7, run `npm install --save-dev typescript@~6.0`. Move to 7 once typescript-eslint supports it.

ESLint needs a config file. Name it `eslint.config.mjs`: written with `import`, a `.js` file fails in a package that is not `"type": "module"`. For JavaScript:

```js
import js from "@eslint/js";

export default [
  { ignores: ["coverage/", "dist/", "node_modules/"] },
  js.configs.recommended,
];
```

For TypeScript, with a `tsconfig.json`:

```js
import js from "@eslint/js";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["coverage/", "dist/", "node_modules/"] },
  js.configs.recommended,
  tseslint.configs.recommended,
);
```

In `vitest.config.ts` (or `.js`), set the coverage provider and where the report goes:

```ts
import { defineConfig } from "vitest/config";
export default defineConfig({
  test: { coverage: { provider: "v8", reporter: ["lcov"], reportsDirectory: "coverage" } },
});
```

When you add a property test, add fast-check too: `npm install --save-dev fast-check`.

Add `coverage/` to `.gitignore`.
