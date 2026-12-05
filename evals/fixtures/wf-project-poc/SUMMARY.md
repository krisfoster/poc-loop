# Hexsig webhook check

Question: can a small service verify a webhook's HMAC signature over the raw request body and store each verified event?

Answer: yes. The receiver verifies the HMAC-SHA256 over the raw body with a constant-time compare, stores each verified event in PostgreSQL, and reads it back by id; a wrong signature gets 401. `./verify.sh` passes.

Learned: the signature is over the raw body (assumption 1 held); the timestamp header is in seconds; one jsonb row per event is enough.

Recommendation: productise it as the Hexsig relay. The next things users asked for are replaying a stored event to a downstream URL and listing events by source.
