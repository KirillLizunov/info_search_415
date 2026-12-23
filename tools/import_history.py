"""Import the existing history corpus into the project PostgreSQL schema."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.config import load_config
from src.db import connect, create_tables

COLUMNS = (
    "id", "url", "normalized_url", "html", "clean_text", "title", "author", "publish_date",
    "source", "fetch_timestamp", "last_fetch_attempt", "last_modified_header", "etag_header",
)
SOURCE_QUERY = """
    SELECT id, url, normalized_url, raw_html, clean_text, title, author, published_at, source_name,
           fetch_timestamp, last_fetch_attempt, last_modified_header, etag_header
    FROM documents ORDER BY id
"""
HEADER = b"PGCOPY\n\xff\r\n\0" + bytes(8)
END = struct.pack("!h", -1)
LEN = struct.Struct("!i")
BIGINT = struct.Struct("!q")


def copy_row(row):
    fields = list(row)
    # PostgreSQL TEXT requires UTF-8 without NUL. The source SQLite retains the original HTML bytes.
    fields[3] = fields[3].decode("utf-8", errors="replace").replace("\0", "\ufffd")
    fields[0] = LEN.pack(fields[0])
    for index in (9, 10):
        fields[index] = BIGINT.pack(fields[index])
    result = [struct.pack("!h", len(fields))]
    for value in fields:
        if value is None:
            result.append(LEN.pack(-1))
        else:
            if isinstance(value, str):
                value = value.encode("utf-8")
            result.extend((LEN.pack(len(value)), value))
    return b"".join(result)


class CopyDigest:
    def __init__(self):
        self.hash = hashlib.sha256()

    def write(self, data):
        self.hash.update(data)


def migrate(source_path, config_path):
    if not source_path.is_file():
        raise FileNotFoundError(source_path)
    wal = Path(str(source_path) + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("Для импорта нужен закрытый снимок без непустого WAL.")
    source = sqlite3.connect(source_path.resolve().as_uri() + "?immutable=1&mode=ro", uri=True)
    conn = connect(load_config(config_path))
    try:
        by_source = dict(source.execute("SELECT source_name, count(*) FROM documents GROUP BY source_name"))
        expected = sum(by_source.values())
        if not expected:
            raise ValueError("Пустой исходный корпус.")
        conn.set_client_encoding("UTF8")
        create_tables(conn)
        with conn, conn.cursor() as cur:
            cur.execute("LOCK TABLE documents IN ACCESS EXCLUSIVE MODE")
            cur.execute("SELECT count(*) FROM documents")
            if cur.fetchone()[0]:
                raise RuntimeError("Целевая таблица documents уже содержит данные. Выберите пустую базу.")
            names = ",".join(COLUMNS)
            copy_in = f"COPY documents ({names}) FROM STDIN (FORMAT binary)"
            source_hash = hashlib.sha256(HEADER)
            buffer = io.BytesIO(HEADER)
            buffer.seek(0, io.SEEK_END)

            def send_batch():
                buffer.write(END)
                buffer.seek(0)
                cur.copy_expert(copy_in, buffer)
                buffer.seek(0)
                buffer.truncate()
                buffer.write(HEADER)

            for number, row in enumerate(source.execute(SOURCE_QUERY), 1):
                payload = copy_row(row)
                source_hash.update(payload)
                buffer.write(payload)
                if buffer.tell() >= 8 * 1024 * 1024:
                    send_batch()
                if number % 5000 == 0:
                    print(f"PostgreSQL: {number} / {expected}", flush=True)
            if buffer.tell() > len(HEADER):
                send_batch()
            source_hash.update(END)
            cur.execute("SELECT source,count(*) FROM documents GROUP BY source")
            if dict(cur.fetchall()) != by_source:
                raise RuntimeError("Не совпадают количества документов по источникам.")
            print("Проверка всех полей по SHA-256…", flush=True)
            target = CopyDigest()
            cur.copy_expert(f"COPY (SELECT {names} FROM documents ORDER BY id) TO STDOUT (FORMAT binary)", target)
            if target.hash.digest() != source_hash.digest():
                raise RuntimeError("Содержимое PostgreSQL не совпадает с исходным снимком.")
            cur.execute("SELECT setval(pg_get_serial_sequence('documents','id'),max(id)) FROM documents")
        return dict(documents=expected, sources=by_source,
                    copy_sha256=source_hash.hexdigest(), verified_columns=list(COLUMNS))
    finally:
        source.close()
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "data/history_corpus.sqlite3")
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    args = parser.parse_args()
    result = migrate(args.source, args.config)
    destination = ROOT / "results/history_import.json"
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Проверено {result['documents']} документов. {destination}")
