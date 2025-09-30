import os
import sys
import argparse
import psycopg2
import psycopg2.extras

DEFAULT_DB_URL = os.getenv("CRDB_URL") or "postgresql://smriti:14IoOzwofyHsi1RhXlnC2g@transaction-flow-16380.j77.aws-ap-south-1.cockroachlabs.cloud:26257/defaultdb?sslmode=require"
DEFAULT_TABLE = os.getenv("CRDB_TABLE") or "public.merkle"


def parse_args():
    parser = argparse.ArgumentParser(description="Query Merkle data from CockroachDB")
    parser.add_argument("--db", dest="db_url", default=DEFAULT_DB_URL, help="CockroachDB connection URL")
    parser.add_argument("--table", dest="table", default=DEFAULT_TABLE, help="Schema qualified table, e.g. public.merkle")
    parser.add_argument("--creator", dest="creator", required=True, help="Creator address to filter (case-insensitive)")
    parser.add_argument("--limit", dest="limit", type=int, default=50, help="Limit rows printed (preview)")
    return parser.parse_args()


def connect(db_url: str):
    conn = psycopg2.connect(db_url, cursor_factory=psycopg2.extras.RealDictCursor)
    conn.set_session(autocommit=True)
    return conn


def query_rows(conn, table: str, creator: str, limit: int):
    sql = f"""
        SELECT
          to_address,
          value,
          campaign_id,
          creator
        FROM {table}
        WHERE lower(creator) = lower(%s)
        ORDER BY campaign_id
        LIMIT %s
    """
    with conn.cursor() as cur:
        cur.execute(sql, (creator, limit))
        return cur.fetchall()


def count_rows(conn, table: str, creator: str) -> int:
    sql = f"SELECT count(1) AS cnt FROM {table} WHERE lower(creator) = lower(%s)"
    with conn.cursor() as cur:
        cur.execute(sql, (creator,))
        r = cur.fetchone()
        return int(r.get("cnt") if isinstance(r, dict) else r[0])


def main():
    args = parse_args()
    creator = args.creator.strip()

    try:
        conn = connect(args.db_url)
    except Exception as e:
        print(f"Failed to connect to DB: {e}")
        sys.exit(1)

    try:
        total = count_rows(conn, args.table, creator)
        rows = query_rows(conn, args.table, creator, args.limit)
    except Exception as e:
        print(f"Query failed: {e}")
        sys.exit(1)
    finally:
        try:
            conn.close()
        except Exception:
            pass

    print(f"Creator: {creator}")
    print(f"Total rows: {total}")
    print("\nPreview (first {n} rows):".format(n=len(rows)))
    print("to_address,value,campaign_id,creator")
    for r in rows:
        print(f"{str(r.get('to_address','')).strip()},{r.get('value')},{str(r.get('campaign_id','')).strip()},{str(r.get('creator','')).strip()}")


if __name__ == "__main__":
    main()
