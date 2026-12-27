import csv
import io
import json
import os
import tempfile
import threading
from queue import Queue, Empty
from pathlib import Path

from flask import Flask, Response, render_template, request
from werkzeug.security import check_password_hash, generate_password_hash
from dataclasses import replace

from core.registrar_client import AllotmentStatus, KFintechClient, LinkIntimeClient, RegistrarClientError
from utils.file_parser import FileParsingError, parse_pan_list

app = Flask(__name__)
PROJECT_ROOT = Path(__file__).resolve().parent
PAN_FILE = PROJECT_ROOT / "pans.csv"
NO_ALLOTMENT_MESSAGE = "No allotment record found."

APP_USERNAME = os.getenv("APP_USERNAME", "admin")
APP_PASSWORD = os.getenv("APP_PASSWORD", "magnifico")
APP_PASSWORD_HASH = generate_password_hash(APP_PASSWORD)

if not PAN_FILE.exists():
    PAN_FILE.write_text("PAN\n", encoding="utf-8")


@app.before_request
def require_basic_auth():
    authorization = request.headers.get("Authorization", "")
    if authorization.startswith("Basic "):
        import base64
        import binascii

        try:
            encoded = authorization.split(" ", 1)[1]
            username, password = base64.b64decode(encoded).decode("utf-8").split(":", 1)
            if username == APP_USERNAME and check_password_hash(APP_PASSWORD_HASH, password):
                return None
        except (ValueError, UnicodeDecodeError, binascii.Error):
            pass

    return Response(
        "Authentication required.",
        status=401,
        headers={"WWW-Authenticate": 'Basic realm="MAGNIFICO", charset="UTF-8"'},
    )


def write_pan_file(pans):
    unique_pans = []
    for pan in pans:
        normalized = str(pan).strip().upper()
        if normalized and normalized not in unique_pans:
            unique_pans.append(normalized)
    with PAN_FILE.open("w", newline="", encoding="utf-8") as pan_file:
        writer = csv.writer(pan_file)
        writer.writerow(["PAN"])
        writer.writerows([[pan] for pan in unique_pans])
    return unique_pans


def is_no_allotment_record(message: str) -> bool:
    return message.strip() == NO_ALLOTMENT_MESSAGE


def mask_pan(pan: str) -> str:
    pan = pan.strip().upper()
    if len(pan) <= 4:
        return pan
    return f"{pan[:2]}{'*' * (len(pan) - 4)}{pan[-2:]}"


def load_ipo_list():
    ipos = []
    seen = set()

    try:
        for ipo in LinkIntimeClient().fetch_ipo_list():
            ipo_id = str(ipo["id"])
            key = ("linkintime", ipo_id)
            if key not in seen:
                seen.add(key)
                ipos.append({**ipo, "source": "linkintime", "value": f"linkintime:{ipo_id}"})
    except Exception:
        pass

    try:
        for ipo in KFintechClient().fetch_ipo_list():
            ipo_id = str(ipo["id"])
            key = ("kfintech", ipo_id)
            if key not in seen:
                seen.add(key)
                ipos.append(ipo)
    except Exception:
        pass

    return ipos


def parse_ipo_selection(selection: str):
    if ":" in selection:
        source, ipo_id = selection.split(":", 1)
        return source, ipo_id
    return "linkintime", selection


def get_registrar_client(selection: str):
    source, _ = parse_ipo_selection(selection)
    return KFintechClient() if source == "kfintech" else LinkIntimeClient()


def mask_name(name: str) -> str:
    return name.strip()


@app.route("/")
def index():
    try:
        ipo_list = load_ipo_list()
        return render_template("index.html", results=None, ipo_list=ipo_list)
    except Exception:
        return render_template("index.html", results=None, ipo_list=[], error="Unable to load the IPO list.")


@app.route("/pan-management", methods=["POST"])
def pan_management():
    action = request.form.get("action", "")
    try:
        pans = parse_pan_list(str(PAN_FILE))
        if action == "add":
            pan = request.form.get("pan", "").strip().upper()
            if len(pan) != 10:
                return Response("PAN must contain exactly 10 characters.", status=400)
            pans = write_pan_file([*pans, pan])
        elif action == "remove":
            remove_pan = request.form.get("pan", "").strip().upper()
            pans = write_pan_file([pan for pan in pans if pan != remove_pan])
        elif action == "upload":
            uploaded = request.files.get("pan_file")
            if not uploaded or not uploaded.filename:
                return Response("Choose a PAN CSV or Excel file.", status=400)
            suffix = "." + uploaded.filename.rsplit(".", 1)[-1].lower()
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary_file:
                temporary_file.write(uploaded.read())
                temporary_path = temporary_file.name
            try:
                pans = write_pan_file(parse_pan_list(temporary_path))
            finally:
                os.unlink(temporary_path)
        return Response(json.dumps({"pans": pans}), mimetype="application/json")
    except Exception as error:
        return Response(str(error), status=400)


@app.route("/check", methods=["POST"])
def check():
    ipo_id = request.form.get("ipo_id", "").strip()

    if not ipo_id:
        return render_template("index.html", results=None, ipo_list=load_ipo_list(), error="Select an IPO.")

    try:
        pans = parse_pan_list(str(PAN_FILE))
        source, registrar_ipo_id = parse_ipo_selection(ipo_id)
        client = KFintechClient() if source == "kfintech" else LinkIntimeClient()
        results = []

        for pan in pans:
            try:
                results.append(client.fetch_allotment_status(registrar_ipo_id, pan))
            except RegistrarClientError as error:
                results.append(AllotmentStatus(
                    pan=pan,
                    is_allotted=False,
                    units_allotted=0,
                    message=f"Error: {error}",
                ))

        visible_results = results
        masked_results = [
            replace(result, pan=mask_pan(result.pan), applicant_name=result.applicant_name.strip())
            for result in visible_results
        ]
        return render_template("index.html", results=masked_results, ipo_id=ipo_id, ipo_list=load_ipo_list())
    except FileParsingError as error:
        return render_template("index.html", results=None, ipo_list=load_ipo_list(), error=str(error))
    except Exception as error:
        return render_template("index.html", results=None, ipo_list=load_ipo_list(), error=f"Unexpected error: {error}")


@app.route("/stream")
def stream():
    ipo_id = request.args.get("ipo_id", "").strip()
    if not ipo_id:
        return Response("", status=400)

    def events():
        try:
            pans = parse_pan_list(str(PAN_FILE))
            event_queue = Queue()

            def process_pans():
                try:
                    event_queue.put({"type": "start", "total": len(pans), "ipo_id": ipo_id, "pans": [mask_pan(pan) for pan in pans]})
                    _, worker_ipo_id = parse_ipo_selection(ipo_id)
                    client = get_registrar_client(ipo_id)

                    for index, pan in enumerate(pans):
                        event_queue.put({"type": "checking", "index": index, "pan": mask_pan(pan)})
                        try:
                            status = client.fetch_allotment_status(worker_ipo_id, pan)
                            if is_no_allotment_record(status.message):
                                event_queue.put({
                                    "type": "skip",
                                    "index": index,
                                    "pan": mask_pan(pan),
                                    "applicant_name": "",
                                    "units_allotted": 0,
                                    "is_allotted": False,
                                    "message": NO_ALLOTMENT_MESSAGE,
                                })
                                continue
                            event_queue.put({
                                "type": "result",
                                "index": index,
                                "pan": mask_pan(pan),
                                "is_allotted": status.is_allotted,
                                "units_allotted": status.units_allotted,
                                "applicant_name": status.applicant_name.strip(),
                                "message": status.message,
                            })
                        except RegistrarClientError as error:
                            event_queue.put({
                                "type": "result",
                                "index": index,
                                "pan": mask_pan(pan),
                                "is_allotted": False,
                                "units_allotted": 0,
                                "applicant_name": "",
                                "message": f"Error: {error}",
                            })

                    event_queue.put({"type": "done"})
                except Exception as error:
                    event_queue.put({"type": "error", "message": str(error)})

            worker = threading.Thread(target=process_pans, daemon=True)
            worker.start()

            while True:
                try:
                    payload = event_queue.get(timeout=5)
                except Empty:
                    yield ": keep-alive\n\n"
                    continue

                yield f"data: {json.dumps(payload)}\n\n"
                if payload["type"] in ("done", "error"):
                    break
        except Exception as error:
            yield f"data: {json.dumps({'type': 'error', 'message': str(error)})}\n\n"

    return Response(events(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Content-Encoding": "identity"})


@app.route("/export", methods=["POST"])
def export():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["PAN", "Applicant Name", "Status", "Units Allotted", "Message"])

    for row in request.get_json(silent=True).get("results", []):
        writer.writerow([
            row.get("pan", ""),
            row.get("applicant_name", "").strip(),
            "Allotted" if row.get("is_allotted") else "Not Allotted",
            row.get("units_allotted", 0),
            row.get("message", ""),
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=ipo-allotment-results.csv"},
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
