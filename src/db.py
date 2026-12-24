# Моя задача в этом файле — Низкоуровневые операции с PostgreSQL для робота.
# Я читаю части файла так: Подключение → создание схемы → проверка наличия URL → подсчёт записей. Извлечение HTML выполняется в краулере.
# Команды запуска и структура проекта: README.md.

import psycopg2
from psycopg2.extras import execute_values
from psycopg2.extensions import connection as PgConnection

from src.config import get_database_config


def connect(config: dict) -> PgConnection:
    """
    Создаёт подключение к PostgreSQL.
    """
    db_config = get_database_config(config)

    return psycopg2.connect(**db_config)


def create_tables(conn: PgConnection) -> None:
    """
    Создаёт таблицы документов и очереди адресов.
    """
    with conn.cursor() as cursor:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id SERIAL PRIMARY KEY,

                url TEXT NOT NULL,
                normalized_url TEXT NOT NULL UNIQUE,

                html TEXT NOT NULL,
                clean_text TEXT,

                title TEXT,
                author TEXT,
                publish_date TEXT,

                source TEXT NOT NULL,

                fetch_timestamp BIGINT NOT NULL,
                last_fetch_attempt BIGINT NOT NULL,

                last_modified_header TEXT,
                etag_header TEXT
            );
            """
        )

        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_documents_source
            ON documents(source);
            """
        )

        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_documents_last_fetch_attempt
            ON documents(last_fetch_attempt);
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS frontier (
                id BIGSERIAL PRIMARY KEY,
                url TEXT NOT NULL UNIQUE,
                source TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'in_progress', 'done', 'error')),
                attempts INTEGER NOT NULL DEFAULT 0,
                locked_at TIMESTAMPTZ,
                result TEXT,
                error TEXT,
                added_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            );
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_frontier_status_id
            ON frontier(status, id);
            """
        )

    conn.commit()


def document_exists(
    conn: PgConnection,
    normalized_url: str,
) -> bool:
    """
    Проверяет наличие документа по нормализованному URL.
    """
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT 1
            FROM documents
            WHERE normalized_url = %s
            LIMIT 1;
            """,
            (normalized_url,),
        )

        return cursor.fetchone() is not None


def count_documents(conn: PgConnection) -> int:
    """
    Возвращает число документов в БД.
    """
    with conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM documents;")
        return cursor.fetchone()[0]


class Frontier:
    """Очередь адресов для основного обхода сайтов."""

    def __init__(self, conn: PgConnection):
        self.conn = conn

    def resume(self):
        """Восстанавливает незавершённые задания после остановки робота."""
        with self.conn, self.conn.cursor() as cursor:
            # Блокировка действует до закрытия соединения. Только один робот
            # может управлять задержками сайтов и возвращать прерванные задания.
            cursor.execute("SELECT pg_try_advisory_lock(hashtext('mai_ir.frontier'))")
            if not cursor.fetchone()[0]:
                raise RuntimeError("Обход уже запущен в другом процессе.")

        self.reset_interrupted()
        with self.conn, self.conn.cursor() as cursor:
            cursor.execute("SELECT EXISTS (SELECT 1 FROM frontier)")
            if not cursor.fetchone()[0]:
                return None
            return self.pending(cursor)

    def reset_interrupted(self):
        with self.conn, self.conn.cursor() as cursor:
            cursor.execute("""
                UPDATE frontier
                SET status = 'pending', locked_at = NULL, updated_at = now()
                WHERE status = 'in_progress'
            """)

    def pending(self, cursor):
        cursor.execute("""
            SELECT url, source FROM frontier
            WHERE status = 'pending' ORDER BY id
        """)
        return cursor.fetchall()

    def known_wikipedia_urls(self):
        """Уже известные статьи не расходуют лимит новых адресов."""
        with self.conn, self.conn.cursor() as cursor:
            cursor.execute("""
                SELECT normalized_url FROM documents
                WHERE normalized_url LIKE 'https://ru.wikipedia.org/wiki/%'
                UNION ALL
                SELECT url FROM frontier
                WHERE url LIKE 'https://ru.wikipedia.org/wiki/%' AND status <> 'error'
            """)
            return {row[0] for row in cursor}

    def add(self, urls):
        """Добавляет адреса в порядке обхода и пропускает повторы."""
        unique_urls = {}
        for url, source in urls:
            unique_urls.setdefault(url, source)

        with self.conn, self.conn.cursor() as cursor:
            execute_values(cursor, """
                INSERT INTO frontier (url, source)
                VALUES %s
                ON CONFLICT (url) DO UPDATE
                SET status = 'pending', result = NULL, error = NULL, updated_at = now()
                WHERE frontier.status = 'error'
            """, unique_urls.items(), page_size=1000)
            cursor.execute("""
                UPDATE frontier AS f
                SET status = 'done', result = 'existing', updated_at = now()
                FROM documents AS d
                WHERE f.status = 'pending' AND f.url = d.normalized_url
            """)
            return self.pending(cursor)

    def claim(self, url: str) -> bool:
        """Фиксирует начало обработки до отправки HTTP-запроса."""
        with self.conn, self.conn.cursor() as cursor:
            cursor.execute("""
                UPDATE frontier
                SET status = 'in_progress', attempts = attempts + 1,
                    locked_at = now(), updated_at = now(), error = NULL
                WHERE url = %s AND status = 'pending'
            """, (url,))
            return cursor.rowcount == 1

    def finish(self, url: str, result: str, status: str = "done", error=None):
        """Фиксирует результат вместе с записью статьи, если она была скачана."""
        with self.conn, self.conn.cursor() as cursor:
            cursor.execute("""
                UPDATE frontier
                SET status = %s, result = %s, error = %s,
                    locked_at = NULL, updated_at = now()
                WHERE url = %s AND status = 'in_progress'
            """, (status, result, error, url))
            if cursor.rowcount != 1:
                raise RuntimeError(f"Адрес не найден среди обрабатываемых: {url}")
