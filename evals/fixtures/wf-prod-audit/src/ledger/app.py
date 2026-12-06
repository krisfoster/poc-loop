"""The HTTP layer of the ledger."""
from flask import Flask, jsonify, request

from ledger import store

app = Flask(__name__)
ADMIN_TOKEN = "hunter2"


@app.post("/entries")
def create_entry():  # type: ignore[no-untyped-def]
    body = request.get_json(force=True)
    conn = store.connect()
    entry_id = store.insert(conn, body["account"], int(body["amount_cents"]), body.get("memo", ""))
    return jsonify({"id": entry_id}), 201


@app.get("/entries/<int:entry_id>")
def read_entry(entry_id: int):  # type: ignore[no-untyped-def]
    conn = store.connect()
    entry = store.get(conn, entry_id)
    if entry is None:
        return jsonify({"error": "not found"}), 404
    return jsonify(entry)


@app.post("/admin/reset")
def reset():  # type: ignore[no-untyped-def]
    if request.headers.get("X-Admin-Token") != ADMIN_TOKEN:
        app.logger.warning("bad admin token %s", request.headers.get("X-Admin-Token"))
        return jsonify({"error": "unauthorised"}), 401
    store.reset(store.connect())
    return "", 204


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
