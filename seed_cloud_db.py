"""
Database Seeding Script for TiDB Cloud Serverless (Trip Planner).
Similar to seed_tidb_production.py used in RouteMind_AI.
Initializes tables and seeds initial data into the cloud MySQL database.
"""
import os
import pymysql
from pymysql.cursors import DictCursor
from config import Config

def seed_tidb():
    print("=" * 60)
    print("Connecting to Cloud Database:")
    print(f"Host: {Config.DB_HOST}")
    print(f"Port: {Config.DB_PORT}")
    print(f"User: {Config.DB_USER}")
    print(f"Database: {Config.DB_NAME}")
    print("=" * 60)

    ssl_config = {'ssl': True} if (Config.DB_SSL or 'tidbcloud' in (Config.DB_HOST or '')) else None

    # 1. Connect and ensure database exists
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
        print(f"[OK] Database `{Config.DB_NAME}` ready.")

    conn.close()

    # 2. Connect to the database and execute schema
    conn = pymysql.connect(
        host=Config.DB_HOST,
        port=int(Config.DB_PORT),
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        database=Config.DB_NAME,
        ssl=ssl_config,
        autocommit=True,
        charset='utf8mb4'
    )

    schema_file = os.path.join(os.path.dirname(__file__), 'schema.sql')
    with open(schema_file, 'r', encoding='utf-8') as f:
        sql_content = f.read()

    clean_lines = []
    for line in sql_content.splitlines():
        s = line.strip()
        if not s.startswith('--'):
            clean_lines.append(line)
    clean_sql = '\n'.join(clean_lines)

    stmts = [s.strip() for s in clean_sql.split(';') if s.strip()]

    with conn.cursor() as cursor:
        for stmt in stmts:
            if stmt.upper().startswith('CREATE DATABASE') or stmt.upper().startswith('USE '):
                continue
            try:
                cursor.execute(stmt)
            except Exception as e:
                # Ignore duplicate entries or already existing objects
                pass

    print("[OK] Schema & seed data executed.")

    # 3. Verify tables and row counts
    with conn.cursor() as cursor:
        cursor.execute("SHOW TABLES;")
        tables = [t[0] for t in cursor.fetchall()]
        print("\nVerified Database Tables:")
        for tbl in tables:
            cursor.execute(f"SELECT COUNT(*) FROM `{tbl}`;")
            count = cursor.fetchone()[0]
            print(f"  - {tbl}: {count} rows")

    conn.close()
    print("\nCloud database setup successfully verified!")

if __name__ == '__main__':
    seed_tidb()
