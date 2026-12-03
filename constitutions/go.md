# Constitution: Go
Applies to: `go.mod` in the PoC directory
Prerequisites: go golangci-lint

## Tooling

| Job | Tool | Command |
|---|---|---|
| Format check | gofmt | `gofmt -l .` (passes when it prints nothing) |
| Lint | go vet, golangci-lint | `go vet ./...` and `golangci-lint run` |
| Type check | the compiler | `go build ./...` |
| Tests | go test | `go test ./...` |

## Tests

- Tests sit next to the code in `*_test.go` files.
- Test the success check's logic first, then each function you add, including its error returns. Table-driven tests keep this short.
- Keep tests fast and offline: no network calls and no real services.
- For code with an invariant, add a property test with `rapid` (`pgregory.net/rapid`), for example a round trip: `rapid.Check(t, func(t *rapid.T) { s := rapid.String().Draw(t, "s"); if decode(encode(s)) != s { t.Fatalf("round trip changed %q", s) } })`. Guidance, not a gate.

## Coverage

Report command: `go test -coverprofile=coverage.out ./...`
Report file: `coverage.out`
Format: gocover
Excluded: `*_test.go`, generated files (first line `// Code generated ... DO NOT EDIT.`), `vendor/`
Floor: 80% of new or changed lines

## Setup

Nothing to add beyond `golangci-lint` on the machine: `golangci-lint run` needs no config file, and its default linters include `errcheck`, which catches an ignored error that `go vet` passes. When you add a property test, add `rapid` too: `go get pgregory.net/rapid`. Add `coverage.out` to `.gitignore`.

```sh
go test -coverprofile=coverage.out ./...
```
