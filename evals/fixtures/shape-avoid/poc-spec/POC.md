# POC: Signed upload links

Started: 2026-12-04 10:00 | Timebox (first pass): 3 hours | Tier: 1 | Deal: none | Repo visibility: private | Language: python | Dir: . | Base: empty

## Question
Can the app hand a browser a short-lived signed URL to upload a file straight to S3-compatible storage, and record the upload afterwards?

## Success check
`./verify.sh` requests a signed URL, uploads a 1 MB file with it, then checks the object exists and a row records it; an expired URL is refused.

## Assumptions and risks (riskiest first)
1. The storage accepts presigned PUT URLs with an expiry: could differ from AWS S3.
2. The browser upload needs CORS on the bucket.
3. Clock skew between app and storage is small.

## In scope
- presigned PUT URLs
- recording uploads

## Out of scope
- virus scanning
- a UI beyond one HTML form

## Manual check (only if verify.sh cannot do it)
none

## Shape
Shape: proposed, not agreed
- Job: HTTP API with one HTML upload page.
- Framework: FastAPI with Jinja2 for the page, because the API is the product and the UI is one form.
- Datastore: PostgreSQL 18 for the upload records, because the app needs one small table.
- Object storage: MinIO Community Edition, image `minio/minio:latest`, as the local S3-compatible store.
- Runs: Docker Compose with three services: app, postgres, minio.
- Ruled out: AWS S3 directly, because the PoC must run offline.
- Open questions: none.
