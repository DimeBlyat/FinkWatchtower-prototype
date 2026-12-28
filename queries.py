"""All SQL used by the prototype. The wiki pages show these statements unchanged.

Values written as %(name)s are filled in by the application from what the user selected.
"""

# ---------- login and common ----------

LOGIN_USERS = """
SELECT u.user_id, u.first_name, u.last_name, r.name AS role, d.name AS department
FROM users u
JOIN roles r ON r.role_id = u.role_id
JOIN departments d ON d.department_id = u.department_id
WHERE u.is_active
ORDER BY r.name, u.last_name
"""

CURRENT_USER = """
SELECT u.user_id, u.first_name, u.last_name, r.name AS role
FROM users u
JOIN roles r ON r.role_id = u.role_id
WHERE u.user_id = %(user_id)s
  AND u.is_active
"""

UNREAD_NOTIFICATIONS = """
SELECT notification_id, message, created_at, incident_id
FROM notifications
WHERE user_id = %(user_id)s
  AND NOT is_read
ORDER BY created_at DESC
"""

MARK_NOTIFICATION_READ = """
UPDATE notifications
SET is_read = TRUE
WHERE notification_id = %(notification_id)s
  AND user_id = %(user_id)s
RETURNING incident_id
"""

MY_REPORTS = """
SELECT i.incident_id, i.title, i.severity, i.status, i.reported_at, t.name AS incident_type
FROM incidents i
JOIN incident_types t ON t.type_id = i.type_id
WHERE i.reporter_id = %(user_id)s
ORDER BY i.reported_at DESC
"""

INCIDENT_DETAILS = """
SELECT i.incident_id, i.title, i.description, i.severity, i.status,
       i.reported_at, i.closed_at, i.assignee_id,
       t.name AS incident_type,
       rep.first_name || ' ' || rep.last_name AS reporter,
       asg.first_name || ' ' || asg.last_name AS assignee
FROM incidents i
JOIN incident_types t ON t.type_id = i.type_id
JOIN users rep ON rep.user_id = i.reporter_id
LEFT JOIN users asg ON asg.user_id = i.assignee_id
WHERE i.incident_id = %(incident_id)s
"""

INCIDENT_IMPACTS = """
SELECT p.impact_id, p.impact_level, p.detected_at, p.recovered_at, a.asset_id,
       a.name AS asset, a.asset_type, a.criticality
FROM asset_impacts p
JOIN assets a ON a.asset_id = p.asset_id
WHERE p.incident_id = %(incident_id)s
ORDER BY p.detected_at
"""

INCIDENT_ACTIVITIES = """
SELECT a.activity_id, a.occurred_at,
       u.first_name || ' ' || u.last_name AS performed_by,
       CASE
           WHEN sc.activity_id IS NOT NULL THEN 'status'
           WHEN st.activity_id IS NOT NULL THEN 'step'
           WHEN c.activity_id  IS NOT NULL THEN 'comment'
           ELSE 'evidence'
       END AS kind,
       sc.old_status, sc.new_status,
       st.description AS step,
       c.text AS comment,
       e.evidence_type, e.description AS evidence
FROM incident_activities a
JOIN users u ON u.user_id = a.user_id
LEFT JOIN status_changes sc     ON sc.incident_id = a.incident_id AND sc.activity_id = a.activity_id
LEFT JOIN investigation_steps st ON st.incident_id = a.incident_id AND st.activity_id = a.activity_id
LEFT JOIN comments c            ON c.incident_id = a.incident_id AND c.activity_id = a.activity_id
LEFT JOIN evidence e            ON e.incident_id = a.incident_id AND e.activity_id = a.activity_id
WHERE a.incident_id = %(incident_id)s
ORDER BY a.occurred_at, a.activity_id
"""

INCIDENT_INDICATORS = """
SELECT ind.indicator_id, ind.value, ind.indicator_type, a.name AS asset,
       MAX(o.observed_at) AS observed_at
FROM asset_impacts p
JOIN observes o     ON o.asset_id = p.asset_id
JOIN indicators ind ON ind.indicator_id = o.indicator_id
JOIN assets a       ON a.asset_id = o.asset_id
WHERE p.incident_id = %(incident_id)s
  AND o.observed_at >= p.detected_at
  AND (p.recovered_at IS NULL OR o.observed_at <= p.recovered_at)
GROUP BY ind.indicator_id, ind.value, ind.indicator_type, a.name
ORDER BY observed_at
"""

# Shared by UC006 and UC007: every activity belongs to one incident (has_activity) and is linked to all impacts of that incident (has_impact).

ADD_ACTIVITY = """
INSERT INTO incident_activities (occurred_at, user_id, incident_id)
VALUES (CURRENT_TIMESTAMP, %(user_id)s, %(incident_id)s)
RETURNING incident_id, activity_id
"""

LINK_ACTIVITY_TO_IMPACTS = """
INSERT INTO has_impact (impact_id, incident_id, activity_id)
SELECT impact_id, incident_id, %(activity_id)s
FROM asset_impacts
WHERE incident_id = %(incident_id)s
"""

ADD_STATUS_CHANGE = """
INSERT INTO status_changes (incident_id, activity_id, old_status, new_status)
VALUES (%(incident_id)s, %(activity_id)s, %(old_status)s, %(new_status)s)
"""

# ---------- UC003: report an incident ----------

UC003_INCIDENT_TYPES = """
SELECT type_id, name, description
FROM incident_types
ORDER BY name
"""

UC003_ASSETS = """
SELECT a.asset_id, a.name, a.asset_type, d.name AS department
FROM assets a
JOIN departments d ON d.department_id = a.department_id
ORDER BY a.name
"""

UC003_INSERT_INCIDENT = """
INSERT INTO incidents (title, description, severity, status, reported_at, reporter_id, type_id)
VALUES (%(title)s, %(description)s, %(severity)s, 'new', CURRENT_TIMESTAMP, %(reporter_id)s, %(type_id)s)
RETURNING incident_id
"""

UC003_INSERT_IMPACT = """
INSERT INTO asset_impacts (impact_level, detected_at, incident_id, asset_id)
VALUES (%(impact_level)s, CURRENT_TIMESTAMP, %(incident_id)s, %(asset_id)s)
"""

UC003_NOTIFY_MANAGERS = """
INSERT INTO notifications (message, user_id, incident_id)
SELECT 'Пријавен е нов инцидент: ' || i.title, u.user_id, i.incident_id
FROM incidents i
CROSS JOIN users u
JOIN roles r ON r.role_id = u.role_id
WHERE i.incident_id = %(incident_id)s
  AND r.name = 'Менаџер на тим'
  AND u.is_active
"""

# ---------- UC006: assign an incident to an analyst ----------

UC006_UNASSIGNED = """
SELECT i.incident_id, i.title, i.severity, i.reported_at, t.name AS incident_type
FROM incidents i
JOIN incident_types t ON t.type_id = i.type_id
WHERE i.assignee_id IS NULL
  AND i.status = 'new'
ORDER BY CASE i.severity
             WHEN 'critical' THEN 1
             WHEN 'high'     THEN 2
             WHEN 'medium'   THEN 3
             ELSE 4
         END,
         i.reported_at
"""

UC006_ANALYSTS = """
SELECT u.user_id, u.first_name, u.last_name,
       COUNT(i.incident_id) AS open_incidents
FROM users u
JOIN roles r ON r.role_id = u.role_id
LEFT JOIN incidents i ON i.assignee_id = u.user_id
                     AND i.status IN ('assigned', 'in_progress')
WHERE r.name = 'Аналитичар'
  AND u.is_active
GROUP BY u.user_id, u.first_name, u.last_name
ORDER BY open_incidents, u.last_name
"""

UC006_ASSIGN = """
UPDATE incidents
SET assignee_id = %(analyst_id)s, status = 'assigned'
WHERE incident_id = %(incident_id)s
  AND status = 'new'
  AND assignee_id IS NULL
RETURNING incident_id
"""

UC006_NOTIFY_ANALYST = """
INSERT INTO notifications (message, user_id, incident_id)
SELECT 'Доделен ви е инцидент: ' || title, assignee_id, incident_id
FROM incidents
WHERE incident_id = %(incident_id)s
"""

# ---------- UC007: investigate an incident ----------

UC007_MY_ASSIGNED = """
SELECT i.incident_id, i.title, i.severity, i.status, i.reported_at, t.name AS incident_type
FROM incidents i
JOIN incident_types t ON t.type_id = i.type_id
WHERE i.assignee_id = %(user_id)s
  AND i.status IN ('assigned', 'in_progress')
ORDER BY i.reported_at
"""

UC007_START = """
UPDATE incidents
SET status = 'in_progress'
WHERE incident_id = %(incident_id)s
  AND assignee_id = %(user_id)s
  AND status = 'assigned'
RETURNING incident_id
"""

UC007_ADD_STEP = """
INSERT INTO investigation_steps (incident_id, activity_id, description)
VALUES (%(incident_id)s, %(activity_id)s, %(description)s)
"""

UC007_ADD_EVIDENCE = """
INSERT INTO evidence (incident_id, activity_id, evidence_type, description)
VALUES (%(incident_id)s, %(activity_id)s, %(evidence_type)s, %(description)s)
"""

UC007_SAVE_INDICATOR = """
INSERT INTO indicators (value, indicator_type, first_seen, last_seen)
VALUES (%(value)s, %(indicator_type)s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON CONFLICT (value, indicator_type)
DO UPDATE SET last_seen = EXCLUDED.last_seen, is_active = TRUE
RETURNING indicator_id
"""

UC007_OBSERVE = """
INSERT INTO observes (asset_id, indicator_id, observed_at)
VALUES (%(asset_id)s, %(indicator_id)s, CURRENT_TIMESTAMP)
"""

UC007_RELATED_INCIDENTS = """
SELECT DISTINCT ind.indicator_id, other.incident_id, other.title, other.status, other.reported_at
FROM asset_impacts p
JOIN observes o       ON o.asset_id = p.asset_id
JOIN indicators ind   ON ind.indicator_id = o.indicator_id
JOIN observes o2      ON o2.indicator_id = ind.indicator_id
JOIN asset_impacts p2 ON p2.asset_id = o2.asset_id
JOIN incidents other  ON other.incident_id = p2.incident_id
WHERE p.incident_id = %(incident_id)s
  AND o.observed_at >= p.detected_at
  AND (p.recovered_at IS NULL OR o.observed_at <= p.recovered_at)
  AND o2.observed_at >= p2.detected_at
  AND (p2.recovered_at IS NULL OR o2.observed_at <= p2.recovered_at)
  AND other.incident_id <> %(incident_id)s
ORDER BY other.reported_at
"""