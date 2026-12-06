import os

from flask import Flask, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from screening import CheckServiceError, screen_batch

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
PORT = int(os.environ.get("PORT", "8070"))
CHECK_TIMEOUT = float(os.environ.get("CHECK_TIMEOUT_SECONDS", "3"))

# Keep this order when combining reasons, since a transaction can fail several checks.
CHECKS = (
    ("amount", os.environ.get("AMOUNT_URL", "http://fgamount:8071")),
    ("blocklist", os.environ.get("BLOCKLIST_URL", "http://fgblocklist:8073")),
    ("velocity", os.environ.get("VELOCITY_URL", "http://fgvelocity:8072")),
    ("card total", os.environ.get("CARD_TOTAL_URL", "http://fgcardtotal:8074")),
)


@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response


@app.errorhandler(RequestEntityTooLarge)
def batch_too_large(_error):
    return jsonify(error="Request body exceeds 1 MiB."), 413


@app.route("/", methods=["GET", "POST"])
@app.route("/screen", methods=["GET", "POST"])
def screen():
    if request.method == "POST":
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or "items" not in body:
            return jsonify(error="Missing required JSON field 'items'."), 400
        items = body["items"]
        if not isinstance(items, str):
            return jsonify(error="JSON field 'items' must be a string."), 400
    else:
        items = request.args.get("items")
        if items is None:
            return jsonify(error="Missing required query parameter 'items'."), 400

    try:
        return jsonify(screen_batch(items, CHECKS, CHECK_TIMEOUT))
    except CheckServiceError as error:
        app.logger.warning("The %s check failed (%s)", error, error.__cause__)
        return jsonify(error=f"Screening unavailable because the {error} check failed."), 502


@app.get("/health")
def health():
    return jsonify(status="ok")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT)
