"""FinkWatchtower - Phase P4 prototype.

Implements the three main use cases from Phase 3:
  UC003 - report an incident (any logged-in user, usually an employee)
  UC006 - assign an incident to an analyst (team manager)
  UC007 - investigate an incident (analyst)

Run with:  python app.py   and open http://127.0.0.1:5000
"""
import os
from functools import wraps

import psycopg
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for

import queries as q
from db import close_conn, get_conn, query, query_one

app = Flask(__name__)
app.secret_key = os.environ.get("FW_SECRET_KEY", "dev-only-change-me")
app.teardown_appcontext(close_conn)

ROLE_EMPLOYEE = "Вработен"
ROLE_ANALYST = "Аналитичар"
ROLE_MANAGER = "Менаџер на тим"

SEVERITY = {"low": "Ниска", "medium": "Средна", "high": "Висока", "critical": "Критична"}
STATUS = {"new": "Нов", "assigned": "Доделен", "in_progress": "Во истрага",
          "resolved": "Решен", "closed": "Затворен"}
EVIDENCE_TYPES = {"screenshot": "Слика од екран", "log": "Лог", "file": "Датотека", "email": "Е-пошта"}
INDICATOR_TYPES = {"ip": "IP адреса", "domain": "Домен", "url": "URL", "hash": "Хеш", "email": "Е-пошта"}

# Longest text each column accepts (see sql/schema_creation.sql).
MAX_LENGTH = {"title": 200, "description": 1000, "indicator": 500}


@app.context_processor
def labels():
    return dict(MAX_LENGTH=MAX_LENGTH, SEVERITY=SEVERITY, STATUS=STATUS, EVIDENCE_TYPES=EVIDENCE_TYPES,
                INDICATOR_TYPES=INDICATOR_TYPES, ROLE_ANALYST=ROLE_ANALYST, ROLE_MANAGER=ROLE_MANAGER)


@app.template_filter("dt")
def format_datetime(value):
    return value.strftime("%d.%m.%Y %H:%M") if value else ""


def clean_text(name):
    """Text from the form: one character per line break (as maxlength counts it), no NUL characters."""
    return request.form.get(name, "").replace("\r\n", "\n").replace("\x00", "").strip()


def too_long(value, field):
    """Show a message and return True if the text does not fit in its column."""
    if len(value) <= MAX_LENGTH[field]:
        return False
    flash(f"Текстот е предолг: дозволени се најмногу {MAX_LENGTH[field]} знаци.", "error")
    return True


@app.errorhandler(psycopg.OperationalError)
def database_unavailable(error):
    app.logger.error("Database error: %s", error)
    return render_template("db_error.html"), 503


# ---------- login ----------

@app.before_request
def load_user():
    g.user = None
    if "user_id" in session:
        g.user = query_one(q.CURRENT_USER, {"user_id": session["user_id"]})
        if g.user is None:
            session.clear()


def login_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("login"))
            if roles and g.user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


@app.route("/login", methods=["GET", "POST"])
def login():
    users = query(q.LOGIN_USERS)
    if request.method == "POST":
        user_id = request.form.get("user_id", type=int)
        if user_id in {u["user_id"] for u in users}:
            session["user_id"] = user_id
            return redirect(url_for("home"))
        flash("Изберете корисник од листата.", "error")
    return render_template("login.html", users=users)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required()
def home():
    notifications = query(q.UNREAD_NOTIFICATIONS, {"user_id": g.user["user_id"]})
    return render_template("home.html", notifications=notifications)


@app.route("/notifications/<int:notification_id>")
@login_required()
def open_notification(notification_id):
    row = query_one(q.MARK_NOTIFICATION_READ,
                    {"notification_id": notification_id, "user_id": g.user["user_id"]})
    if row and row["incident_id"]:
        return redirect(url_for("incident_details", incident_id=row["incident_id"]))
    return redirect(url_for("home"))


# ---------- shared incident pages ----------

def load_incident(incident_id):
    incident = query_one(q.INCIDENT_DETAILS, {"incident_id": incident_id})
    if incident is None:
        abort(404)
    params = {"incident_id": incident_id}
    return dict(incident=incident,
                impacts=query(q.INCIDENT_IMPACTS, params),
                activities=query(q.INCIDENT_ACTIVITIES, params),
                indicators=query(q.INCIDENT_INDICATORS, params))


@app.route("/incidents/<int:incident_id>")
@login_required()
def incident_details(incident_id):
    return render_template("incident.html", **load_incident(incident_id))


@app.route("/my-reports")
@login_required()
def my_reports():
    return render_template("my_reports.html", incidents=query(q.MY_REPORTS, {"user_id": g.user["user_id"]}))


def add_activity(cur, incident_id):
    """Create one activity of the incident (has_activity) and link it to all of its impacts (has_impact)."""
    cur.execute(q.ADD_ACTIVITY, {"user_id": g.user["user_id"], "incident_id": incident_id})
    activity_id = cur.fetchone()["activity_id"]
    cur.execute(q.LINK_ACTIVITY_TO_IMPACTS,  {"activity_id": activity_id, "incident_id": incident_id})
    if cur.rowcount == 0:
        raise ValueError("Инцидентот нема засегнато средство.")
    return activity_id


# ---------- UC003: report an incident ----------

@app.route("/incidents/new", methods=["GET", "POST"])
@login_required()
def report_incident():
    types = query(q.UC003_INCIDENT_TYPES)
    assets = query(q.UC003_ASSETS)
    form = request.form
    if request.method == "POST":
        title = clean_text("title")
        description = clean_text("description")
        severity = form.get("severity")
        type_id = form.get("type_id", type=int)
        asset_id = form.get("asset_id", type=int)
        if (not title or not description or severity not in SEVERITY
                or type_id not in {t["type_id"] for t in types}
                or asset_id not in {a["asset_id"] for a in assets}):
            flash("Пополнете ги сите полиња.", "error")
        elif not too_long(title, "title") and not too_long(description, "description"):
            conn = get_conn()
            with conn.transaction(), conn.cursor() as cur:
                cur.execute(q.UC003_INSERT_INCIDENT, {
                    "title": title, "description": description, "severity": severity,
                    "reporter_id": g.user["user_id"], "type_id": type_id})
                incident_id = cur.fetchone()["incident_id"]
                cur.execute(q.UC003_INSERT_IMPACT, {
                    "impact_level": severity, "incident_id": incident_id, "asset_id": asset_id})
                cur.execute(q.UC003_NOTIFY_MANAGERS, {"incident_id": incident_id})
            flash("Инцидентот е пријавен. Менаџерот на тимот е известен.", "ok")
            return redirect(url_for("incident_details", incident_id=incident_id))
    return render_template("report.html", types=types, assets=assets, form=form)


# ---------- UC006: assign an incident ----------

@app.route("/assign")
@login_required(ROLE_MANAGER)
def assign_list():
    return render_template("assign_list.html", incidents=query(q.UC006_UNASSIGNED))


@app.route("/assign/<int:incident_id>", methods=["GET", "POST"])
@login_required(ROLE_MANAGER)
def assign_incident(incident_id):
    data = load_incident(incident_id)
    analysts = query(q.UC006_ANALYSTS)
    if request.method == "POST":
        analyst_id = request.form.get("analyst_id", type=int)
        if analyst_id not in {a["user_id"] for a in analysts}:
            flash("Изберете аналитичар од листата.", "error")
        else:
            conn = get_conn()
            with conn.transaction(), conn.cursor() as cur:
                cur.execute(q.UC006_ASSIGN, {"analyst_id": analyst_id, "incident_id": incident_id})
                if cur.fetchone() is None:
                    flash("Инцидентот веќе е доделен.", "error")
                    return redirect(url_for("assign_list"))
                activity_id = add_activity(cur, incident_id)
                cur.execute(q.ADD_STATUS_CHANGE, {"incident_id": incident_id, "activity_id": activity_id, "old_status": "new", "new_status": "assigned"})
                cur.execute(q.UC006_NOTIFY_ANALYST, {"incident_id": incident_id})
            flash("Инцидентот е доделен. Аналитичарот е известен.", "ok")
            return redirect(url_for("assign_list"))
    return render_template("assign.html", analysts=analysts, **data)


# ---------- UC007: investigate an incident ----------

@app.route("/investigate")
@login_required(ROLE_ANALYST)
def investigate_list():
    return render_template("investigate_list.html",
                           incidents=query(q.UC007_MY_ASSIGNED, {"user_id": g.user["user_id"]}))


def my_incident(incident_id):
    data = load_incident(incident_id)
    if data["incident"]["assignee_id"] != g.user["user_id"]:
        abort(403)
    return data


@app.route("/investigate/<int:incident_id>")
@login_required(ROLE_ANALYST)
def investigate(incident_id):
    data = my_incident(incident_id)
    params = {"incident_id": incident_id}
    related = {}
    for row in query(q.UC007_RELATED_INCIDENTS, params):
        related.setdefault(row["indicator_id"], []).append(row)
    return render_template("investigate.html", related=related, **data)


@app.route("/investigate/<int:incident_id>/start", methods=["POST"])
@login_required(ROLE_ANALYST)
def start_investigation(incident_id):
    conn = get_conn()
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(q.UC007_START, {"incident_id": incident_id, "user_id": g.user["user_id"]})
        if cur.fetchone() is None:
            abort(403)
        activity_id = add_activity(cur, incident_id)
        cur.execute(q.ADD_STATUS_CHANGE, {"incident_id": incident_id, "activity_id": activity_id, "old_status": "assigned", "new_status": "in_progress"})
    flash("Истрагата е започната.", "ok")
    return redirect(url_for("investigate", incident_id=incident_id))


def require_in_progress(incident_id):
    data = my_incident(incident_id)
    if data["incident"]["status"] != "in_progress":
        abort(400)
    return data


@app.route("/investigate/<int:incident_id>/step", methods=["POST"])
@login_required(ROLE_ANALYST)
def add_step(incident_id):
    require_in_progress(incident_id)
    description = clean_text("description")
    if not description:
        flash("Опишете го чекорот.", "error")
    elif not too_long(description, "description"):
        conn = get_conn()
        with conn.transaction(), conn.cursor() as cur:
            activity_id = add_activity(cur, incident_id)
            cur.execute(q.UC007_ADD_STEP, {"incident_id": incident_id, "activity_id": activity_id, "description": description})
        flash("Чекорот е зачуван.", "ok")
    return redirect(url_for("investigate", incident_id=incident_id))


@app.route("/investigate/<int:incident_id>/evidence", methods=["POST"])
@login_required(ROLE_ANALYST)
def add_evidence(incident_id):
    require_in_progress(incident_id)
    evidence_type = request.form.get("evidence_type")
    description = clean_text("description")
    if evidence_type not in EVIDENCE_TYPES:
        flash("Изберете тип на доказ.", "error")
    elif not too_long(description, "description"):
        conn = get_conn()
        with conn.transaction(), conn.cursor() as cur:
            activity_id = add_activity(cur, incident_id)
            cur.execute(q.UC007_ADD_EVIDENCE, {"incident_id": incident_id, "activity_id": activity_id, "evidence_type": evidence_type, "description": description or None})
        flash("Доказот е зачуван.", "ok")
    return redirect(url_for("investigate", incident_id=incident_id))


@app.route("/investigate/<int:incident_id>/indicator", methods=["POST"])
@login_required(ROLE_ANALYST)
def add_indicator(incident_id):
    require_in_progress(incident_id)
    assets = {i["asset_id"] for i in query(q.INCIDENT_IMPACTS, {"incident_id": incident_id})}
    asset_id = request.form.get("asset_id", type=int)
    indicator_type = request.form.get("indicator_type")
    value = clean_text("value")
    if (asset_id not in assets
            or indicator_type not in INDICATOR_TYPES or not value):
        flash("Изберете средство, тип и внесете вредност.", "error")
    elif not too_long(value, "indicator"):
        conn = get_conn()
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(q.UC007_SAVE_INDICATOR, {"value": value, "indicator_type": indicator_type})
            indicator_id = cur.fetchone()["indicator_id"]
            cur.execute(q.UC007_OBSERVE, {"asset_id": asset_id, "indicator_id": indicator_id})
        flash("Индикаторот е зачуван.", "ok")
    return redirect(url_for("investigate", incident_id=incident_id))


if __name__ == "__main__":
    app.run(debug=os.environ.get("FW_DEBUG") == "1")