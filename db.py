"""
Database connection and operations module.
Supports both PyMySQL (recommended for Cloud/Serverless/Render) and mysql-connector-python.
Provides connection pooling, SSL support, parameterized query execution, transaction handling, and schema initialization.
"""
import os
import re
import queue
import threading
from config import Config

# Detect available database driver
HAS_PYMYSQL = False
HAS_MYSQL_CONNECTOR = False

try:
    import pymysql
    from pymysql.cursors import DictCursor
    HAS_PYMYSQL = True
except ImportError:
    pass

if not HAS_PYMYSQL:
    try:
        import mysql.connector
        from mysql.connector import pooling
        HAS_MYSQL_CONNECTOR = True
    except ImportError:
        pass


class PyMySQLCursorWrapper:
    """Wraps PyMySQL cursor to safely escape literal % signs in SQL."""
    def __init__(self, raw_cursor):
        self._raw_cursor = raw_cursor

    def execute(self, query, args=None):
        if args:
            query = re.sub(r'(?<!%)%(?!s)', '%%', query)
        return self._raw_cursor.execute(query, args)

    def executemany(self, query, args):
        if args:
            query = re.sub(r'(?<!%)%(?!s)', '%%', query)
        return self._raw_cursor.executemany(query, args)

    def __iter__(self):
        return iter(self._raw_cursor)

    def __getattr__(self, name):
        return getattr(self._raw_cursor, name)


class PyMySQLConnectionWrapper:
    """
    Wraps PyMySQL connection to provide pooling return on close and compatibility
    with mysql-connector-python methods like conn.cursor(dictionary=True).
    """
    def __init__(self, raw_conn, pool=None):
        self._raw_conn = raw_conn
        self._pool = pool
        self._closed = False

    def cursor(self, dictionary=False, cursor=None, **kwargs):
        if dictionary or cursor is None:
            raw_cur = self._raw_conn.cursor(DictCursor)
        else:
            raw_cur = self._raw_conn.cursor(cursor)
        return PyMySQLCursorWrapper(raw_cur)

    def close(self):
        if not self._closed:
            if self._pool is not None:
                self._pool.return_connection(self._raw_conn)
            else:
                try:
                    self._raw_conn.close()
                except Exception:
                    pass
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def __getattr__(self, name):
        return getattr(self._raw_conn, name)


class PyMySQLPool:
    """Thread-safe connection pool for PyMySQL cloud connections."""
    def __init__(self, max_size=5):
        self.max_size = max_size
        self._pool = queue.Queue(maxsize=max_size)

    def _create_raw_connection(self):
        ssl_config = None
        if Config.DB_SSL or 'tidbcloud.com' in (Config.DB_HOST or ''):
            ssl_config = {'ssl': True}
        return pymysql.connect(
            host=Config.DB_HOST,
            port=int(Config.DB_PORT),
            user=Config.DB_USER,
            password=Config.DB_PASSWORD,
            database=Config.DB_NAME,
            ssl=ssl_config,
            autocommit=False,
            cursorclass=DictCursor,
            connect_timeout=15,
            charset='utf8mb4'
        )

    def get_connection(self):
        try:
            raw_conn = self._pool.get_nowait()
            try:
                raw_conn.ping(reconnect=False)
            except Exception:
                try:
                    raw_conn.close()
                except Exception:
                    pass
                raw_conn = self._create_raw_connection()
        except queue.Empty:
            raw_conn = self._create_raw_connection()
        return PyMySQLConnectionWrapper(raw_conn, pool=self)

    def return_connection(self, raw_conn):
        try:
            self._pool.put_nowait(raw_conn)
        except queue.Full:
            try:
                raw_conn.close()
            except Exception:
                pass


_pymysql_pool = None
def get_pymysql_pool():
    global _pymysql_pool
    if _pymysql_pool is None:
        _pymysql_pool = PyMySQLPool(max_size=5)
    return _pymysql_pool


def get_db_connection():
    """
    Returns a MySQL database connection configured for local or cloud operation.
    Automatically enables SSL for TiDB Cloud Serverless or when DB_SSL is True.
    """
    if HAS_PYMYSQL:
        return get_pymysql_pool().get_connection()

    elif HAS_MYSQL_CONNECTOR:
        conn_params = {
            'host': Config.DB_HOST,
            'port': int(Config.DB_PORT),
            'user': Config.DB_USER,
            'password': Config.DB_PASSWORD,
            'database': Config.DB_NAME,
            'autocommit': False
        }
        if Config.DB_SSL or 'tidbcloud.com' in (Config.DB_HOST or ''):
            conn_params['ssl_disabled'] = False
        return mysql.connector.connect(**conn_params)

    else:
        raise RuntimeError("No MySQL driver installed. Please install pymysql or mysql-connector-python.")


def query_db(query, args=(), one=False, commit=False):
    """
    Executes a parameterized SQL query safely.
    Returns list of dict rows or single dict if one=True.
    If commit=True, commits and returns lastrowid.
    """
    conn = get_db_connection()
    try:
        if args and HAS_PYMYSQL:
            query = re.sub(r'(?<!%)%(?!s)', '%%', query)
        cursor = conn.cursor(dictionary=True)
        cursor.execute(query, args)
        if commit:
            conn.commit()
            last_id = cursor.lastrowid
            cursor.close()
            return last_id
        rv = cursor.fetchall()
        cursor.close()
        return (rv[0] if rv else None) if one else rv
    except Exception as e:
        if commit:
            try:
                conn.rollback()
            except Exception:
                pass
        raise e
    finally:
        try:
            conn.close()
        except Exception:
            pass


def init_db(schema_path=None):
    """
    Executes schema.sql statements against MySQL / TiDB server to initialize tables & seed data.
    """
    if schema_path is None:
        schema_path = os.path.join(os.path.dirname(__file__), 'schema.sql')

    if HAS_PYMYSQL:
        ssl_config = {'ssl': True} if (Config.DB_SSL or 'tidbcloud.com' in (Config.DB_HOST or '')) else None
        conn = pymysql.connect(
            host=Config.DB_HOST,
            port=int(Config.DB_PORT),
            user=Config.DB_USER,
            password=Config.DB_PASSWORD,
            ssl=ssl_config,
            autocommit=True,
            charset='utf8mb4'
        )
        with conn.cursor() as cursor:
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{Config.DB_NAME}`;")
            cursor.execute(f"USE `{Config.DB_NAME}`;")

            if os.path.exists(schema_path):
                with open(schema_path, 'r', encoding='utf-8') as f:
                    sql_script = f.read()

                clean_lines = []
                for line in sql_script.splitlines():
                    stripped = line.strip()
                    if not stripped.startswith('--'):
                        clean_lines.append(line)

                clean_sql = '\n'.join(clean_lines)
                for statement in clean_sql.split(';'):
                    stmt = statement.strip()
                    if stmt and not stmt.upper().startswith('CREATE DATABASE') and not stmt.upper().startswith('USE '):
                        try:
                            cursor.execute(stmt)
                        except Exception:
                            pass
        conn.close()

    elif HAS_MYSQL_CONNECTOR:
        conn = mysql.connector.connect(
            host=Config.DB_HOST,
            port=int(Config.DB_PORT),
            user=Config.DB_USER,
            password=Config.DB_PASSWORD,
            autocommit=True
        )
        cursor = conn.cursor()
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{Config.DB_NAME}`;")
        cursor.execute(f"USE `{Config.DB_NAME}`;")

        if os.path.exists(schema_path):
            with open(schema_path, 'r', encoding='utf-8') as f:
                sql_script = f.read()
            for statement in sql_script.split(';'):
                stmt = statement.strip()
                if stmt:
                    try:
                        cursor.execute(stmt)
                    except Exception:
                        pass
        cursor.close()
        conn.close()
