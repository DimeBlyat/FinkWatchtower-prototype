"""Database connection for the FinkWatchtower prototype.

Connection settings come from environment variables, so no password is stored in the code:
FW_DB_HOST, FW_DB_PORT, FW_DB_NAME, FW_DB_USER, FW_DB_PASSWORD.
"""
import os

import psycopg
from flask import g
from psycopg.rows import dict_row


def get_conn():
    if "db" not in g:
        g.db = psycopg.connect(
            host=os.environ.get("FW_DB_HOST", "localhost"),
            port=os.environ.get("FW_DB_PORT", "5432"),
            dbname=os.environ.get("FW_DB_NAME", "postgres"),
            user=os.environ.get("FW_DB_USER", "postgres"),
            password=os.environ.get("FW_DB_PASSWORD", ""),
            options="-c search_path=project",
            autocommit=True,  # multi-statement changes use explicit transactions
            row_factory=dict_row,
        )
    return g.db


def close_conn(_error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def query(sql, params=None):
    with get_conn().cursor() as cur:
        cur.execute(sql, params or {})
        return cur.fetchall()


def query_one(sql, params=None):
    rows = query(sql, params)
    return rows[0] if rows else None
