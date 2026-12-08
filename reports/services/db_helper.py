import os
import re
import sqlite3
import logging
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / '.env')
logger = logging.getLogger(__name__)

DEFAULT_SNAPSHOT_PATH = BASE_DIR / 'data' / 'adventureworks2019_readonly.db'

_SCHEMA_TABLE_RE = re.compile(
    r'\b((?:Sales|Person|Production|Purchasing)\.[A-Za-z_][A-Za-z0-9_]*)\b'
)
_SELECT_TOP_RE = re.compile(r'\bSELECT\s+TOP\s*\(\s*(\d+)\s*\)', re.IGNORECASE)


def _use_sqlite_snapshot():
    mode = os.getenv('ADVENTUREWORKS_BACKEND', '').strip().lower()
    return mode in ('sqlite', 'sqlite_readonly', 'snapshot')


def _get_snapshot_path():
    raw = os.getenv('ADVENTUREWORKS_SNAPSHOT_PATH', '').strip()
    return Path(raw) if raw else DEFAULT_SNAPSHOT_PATH


def _sqlite_year(val):
    if not val:
        return None
    try:
        return int(str(val)[:4])
    except (ValueError, TypeError):
        return None


def _sqlite_month(val):
    if not val:
        return None
    try:
        return int(str(val)[5:7])
    except (ValueError, TypeError):
        return None


def _translate_tsql_to_sqlite(sql):
    """Translates our read-only AdventureWorks T-SQL queries for the SQLite snapshot mirror."""
    out = _SCHEMA_TABLE_RE.sub(r'"\1"', sql)
    out = out.replace("p.FirstName + ' ' + p.LastName", "(p.FirstName || ' ' || p.LastName)")

    top_match = _SELECT_TOP_RE.search(out)
    if top_match:
        limit_n = top_match.group(1)
        out = _SELECT_TOP_RE.sub('SELECT', out, count=1).rstrip()
        if out.endswith(';'):
            out = out[:-1].rstrip() + f'\nLIMIT {limit_n};'
        else:
            out = out + f'\nLIMIT {limit_n}'
    return out


def _execute_sqlite_snapshot(sql, params=None):
    snap_path = _get_snapshot_path()
    if not snap_path.exists():
        raise DatabaseConnectionError(
            f"Read-only AdventureWorks snapshot not found at '{snap_path}'."
        )
    conn = None
    try:
        conn = sqlite3.connect(f"file:{snap_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        conn.create_function('YEAR', 1, _sqlite_year)
        conn.create_function('MONTH', 1, _sqlite_month)
        translated = _translate_tsql_to_sqlite(sql)
        cur = conn.cursor()
        if params:
            cur.execute(translated, params)
        else:
            cur.execute(translated)
        if not cur.description:
            return []
        return [dict(row) for row in cur.fetchall()]
    except Exception as e:
        logger.error(f"Snapshot SQL execution failure: {e}")
        raise DatabaseConnectionError(f"Database Query Error: {e}")
    finally:
        if conn:
            conn.close()


class DatabaseConnectionError(Exception):
    """Raised when live SQL Server AdventureWorks connection or query fails."""
    pass


def _build_server(host, port):
    # Named instances (e.g. localhost\SQLEXPRESS) resolve via SQL Browser without a port.
    if port and '\\' not in host and ',' not in host:
        return f"{host},{port}"
    return host


def get_connection():
    """
    Connects to Microsoft SQL Server (AdventureWorks2019) using pyodbc,
    supporting Windows Authentication (SSMS) and SQL Server Authentication.
    Falls back to pymssql if pyodbc is not installed.
    """
    host = os.getenv('DB_HOST', 'localhost').strip()
    port = os.getenv('DB_PORT', '').strip()
    user = os.getenv('DB_USER', '').strip()
    password = os.getenv('DB_PASSWORD', '').strip()
    database = os.getenv('DB_NAME', 'AdventureWorks2019').strip()
    driver = os.getenv('DB_DRIVER', 'ODBC Driver 18 for SQL Server').strip()
    trust_cert = os.getenv('DB_TRUST_CERT', 'yes').strip()
    trusted_env = os.getenv('DB_TRUSTED_CONNECTION', '').strip().lower()
    use_trusted = trusted_env in ('yes', 'true', '1') or (not trusted_env and not user and not password)

    try:
        import pyodbc
    except ImportError:
        pyodbc = None

    if pyodbc is not None:
        server = _build_server(host, port)
        parts = [
            f"DRIVER={{{driver}}}",
            f"SERVER={server}",
            f"DATABASE={database}",
            f"TrustServerCertificate={trust_cert}",
        ]
        if use_trusted:
            parts.append("Trusted_Connection=yes")
        else:
            parts.append(f"UID={user}")
            parts.append(f"PWD={password}")
        conn_str = ";".join(parts)
        try:
            return pyodbc.connect(conn_str, timeout=3)
        except Exception as e:
            logger.error(f"Failed connecting to SQL Server at {server} ({database}) via pyodbc: {e}")
            raise DatabaseConnectionError(f"Cannot connect to SQL Server database '{database}' on {server}. Error: {e}")

    try:
        import pymssql
        connect_kwargs = {
            'server': host,
            'user': user,
            'password': password,
            'database': database,
            'timeout': 3,
            'login_timeout': 3,
        }
        if port:
            connect_kwargs['port'] = int(port)
        return pymssql.connect(**connect_kwargs)
    except Exception as e:
        target = f"{host}:{port}" if port else host
        logger.error(f"Failed connecting to SQL Server at {target} ({database}): {e}")
        raise DatabaseConnectionError(f"Cannot connect to SQL Server database '{database}' on {target}. Error: {e}")


def execute_query(sql, params=None):
    """
    Executes raw SQL query on AdventureWorks2019 database (live SQL Server by default,
    or read-only AdventureWorks2019 SQLite snapshot when ADVENTUREWORKS_BACKEND=sqlite_readonly).
    Strictly returns database results. Never falls back to mock data.
    """
    if _use_sqlite_snapshot():
        return _execute_sqlite_snapshot(sql, params=params)
    conn = None
    try:
        conn = get_connection()
        with conn.cursor() as cursor:
            if params:
                exec_sql = sql.replace('?', '%s') if type(conn).__module__.startswith('pymssql') else sql
                cursor.execute(exec_sql, params)
            else:
                cursor.execute(sql)
            if not cursor.description:
                return []
            rows = cursor.fetchall()
            if rows and isinstance(rows[0], dict):
                return rows
            columns = [col[0] for col in cursor.description]
            return [dict(zip(columns, row)) for row in rows]
    except DatabaseConnectionError:
        raise
    except Exception as e:
        logger.error(f"SQL execution failure: {e}")
        raise DatabaseConnectionError(f"Database Query Error: {e}")
    finally:
        if conn:
            conn.close()


def check_connection():
    """
    Quick check to verify if the AdventureWorks database backend is online.
    """
    if _use_sqlite_snapshot():
        snap_path = _get_snapshot_path()
        if snap_path.exists():
            return True, "Connected to AdventureWorks2019 (Read-Only Snapshot)"
        return False, f"Snapshot missing at {snap_path}"
    try:
        conn = get_connection()
        conn.close()
        return True, "Connected to AdventureWorks2019 on SQL Server"
    except Exception as e:
        return False, str(e)
