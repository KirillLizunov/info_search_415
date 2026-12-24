# Базовый робот для ЛР2.
# Я читаю части файла так: URL/sitemap → robots.txt и задержка → HTML → текст → PostgreSQL; отдельные блоки сохраняют очередь и проверяют обновления.
# Команды запуска и структура проекта: README.md.

# ЛР2. ПОИСКОВЫЙ РОБОТ
# Версия с поясняющими комментариями для защиты.
#
# Общая схема работы:
# 1) читаем config.yaml;
# 2) подключаемся к PostgreSQL;
# 3) получаем URL из категорий, sitemap и оглавлений;
# 4) нормализуем и фильтруем URL;
# 5) проверяем robots.txt;
# 6) скачиваем HTML;
# 7) извлекаем чистый текст и метаданные;
# 8) сохраняем документ в БД;
# 9) фиксируем результат обработки URL в таблице frontier;
# 10) после основного обхода проверяем старые документы на изменения.

from __future__ import annotations

import hashlib
import argparse

import json
import math

import pickle

import re

import signal

import sys

import time

from collections import deque
from email.utils import parsedate_to_datetime

from pathlib import Path

from urllib.parse import parse_qs, urljoin, quote, unquote, urlparse, urlunparse

from urllib.robotparser import RobotFileParser

import requests

from bs4 import BeautifulSoup
from bs4.exceptions import ParserRejectedMarkup

from lxml import etree

# Корень проекта MAI-IR.
# Нужен, чтобы корректно находить src/ и crawler_state.pkl.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:

    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_config

from src.db import (

    Frontier,
    connect,

    count_documents,

    create_tables,

    document_exists,

)

# Старый файл нужен для первого переноса очереди в PostgreSQL.
STATE_FILE = PROJECT_ROOT / "crawler_state.pkl"

# URL: нормализация
def normalize_url(url: str) -> str:

    """

    Приводит URL к каноническому виду.

    Удаляет query-параметры и fragment.

    """

    # Разбиваем URL на scheme / domain / path / query / fragment.
    parsed = urlparse(url)

    scheme = parsed.scheme.lower() or "https"

    netloc = parsed.netloc.lower()

    path = parsed.path or "/"

    return urlunparse(

        (

            scheme,

            netloc,

            path,

            "",

            "",

            "",

        )

    )

# Определение источника по домену
def get_source_name(url: str) -> str:

    """

    Определяет источник по доменному имени.

    """

    domain = (urlparse(url).hostname or "").lower()

    if domain == "ru.wikipedia.org":
        return "Русская Википедия"
    if domain in ("topwar.ru", "www.topwar.ru"):
        return "Военное обозрение"

    return "Неизвестный источник"

# Фильтрация: статья это или служебная страница
def qualifies_as_article(url: str) -> bool:

    """

    Отделяет страницы статей от служебных страниц.

    """

    parsed = urlparse(url)

    domain = (parsed.hostname or "").lower()

    path = parsed.path.lower()

    if parsed.scheme.lower() not in ("http", "https"):
        return False

    if domain == "ru.wikipedia.org":
        return path.startswith("/wiki/") and bool(path[6:]) and ":" not in unquote(path[6:])
    if domain in ("topwar.ru", "www.topwar.ru"):
        return bool(re.fullmatch(r"/\d+-[^/]+\.html", path))

    return False

# Sitemap: загрузка XML и извлечение <loc>
def request_with_retries(session, url: str, *, retry_429: bool = True, **kwargs):
    """Повторяет временные сетевые ошибки, 429 и ошибки сервера."""
    for attempt in range(3):
        try:
            response = session.get(url, **kwargs)
            if (retry_429 and response.status_code == 429) or 500 <= response.status_code < 600:
                response.raise_for_status()
            return response
        except RobotsDenied:
            raise
        except requests.RequestException as error:
            if attempt == 2:
                raise
            delay = 5 * (attempt + 1)
            if error.response is not None and error.response.status_code == 429:
                delay = max(delay, retry_after_seconds(error.response))
            print(f"[retry] Повтор запроса через {delay} с: {url}")
            time.sleep(delay)


def fetch_sitemap_urls(

    sitemap_url: str,

    session: requests.Session,

) -> list[str]:

    """

    Загружает sitemap и извлекает значения <loc>.

    """

    try:

        response = request_with_retries(session,

            sitemap_url,

            timeout=30,

        )

        response.raise_for_status()

        root = etree.fromstring(response.content)

        result: list[str] = []

        for element in root.xpath(

            '/*[local-name()="sitemapindex"]/*[local-name()="sitemap"]/*[local-name()="loc"]'
            ' | /*[local-name()="urlset"]/*[local-name()="url"]/*[local-name()="loc"]'

        ):

            if element.text:

                result.append(element.text.strip())

        return result

    except Exception as error:

        print(

            f"[sitemap] Ошибка загрузки "

            f"{sitemap_url}: {error}"

        )

        return []

class RobotsDenied(requests.RequestException):
    """Сайт запретил обход указанного адреса."""


class CrawlerSession(requests.Session):
    """Применяет правила сайта ко всем запросам робота, включая перенаправления."""

    def __init__(self, logic):
        super().__init__()
        self.headers["User-Agent"] = logic.get("user_agent", "MAI-InfoSearch")
        self.respect_robots = logic.get("respect_robots_txt", True)
        self.delay_seconds = logic.get("delay_seconds", 1)
        self.domain_delays = logic.get("domain_delays", {})
        self.robots_cache = {}
        self.ready_at = {}

    def robots(self, url):
        if not self.respect_robots:
            return None

        parsed = urlparse(url)
        root = f"{parsed.scheme}://{parsed.netloc}"
        if root not in self.robots_cache:
            parser = RobotFileParser(f"{root}/robots.txt")
            try:
                # Отдельный запрос исключает повторный вызов проверки robots.txt.
                response = requests.get(parser.url, headers={"User-Agent": self.headers["User-Agent"]},
                                        timeout=30)
                if response.status_code in (401, 403):
                    parser.disallow_all = True
                elif response.status_code == 404:
                    parser.allow_all = True
                else:
                    response.raise_for_status()
                    # RobotFileParser принимает только целые секунды.
                    lines = response.content.decode("utf-8-sig", errors="replace").splitlines()
                    for i, line in enumerate(lines):
                        match = re.fullmatch(r"\s*Crawl-delay\s*:\s*(\d*\.\d+)\s*(?:#.*)?", line, re.I)
                        if match:
                            lines[i] = f"Crawl-delay: {math.ceil(float(match[1]))}"
                    parser.parse(lines)
            except requests.RequestException as error:
                print(f"[robots] Не удалось получить {parser.url}: {error}")
                parser = None
            self.robots_cache[root] = parser
            host = parsed.hostname
            delay = self.effective_delay(host, parser)
            self.ready_at[host] = time.monotonic() + delay
            print(f"[robots] {host}: интервал между запросами {delay:g} с")
        return self.robots_cache[root]

    def allowed(self, url):
        parser = self.robots(url)
        return parser is None or parser.can_fetch(self.headers["User-Agent"], url)

    def delay_for(self, url):
        """Берём большую из локальной задержки и ограничений сайта."""
        host = urlparse(url).hostname
        return self.effective_delay(host, self.robots(url))

    def effective_delay(self, host, parser):
        local = self.domain_delays.get(host, self.delay_seconds)
        if parser is None:
            return local

        agent = self.headers["User-Agent"]
        rate = parser.request_rate(agent)
        interval = rate.seconds / rate.requests if rate and rate.requests else 0
        return max(local, parser.crawl_delay(agent) or 0, interval)

    def send(self, request, **kwargs):
        url = request.url
        if not self.allowed(url):
            raise RobotsDenied(f"Обход запрещён в robots.txt: {url}")

        host = urlparse(url).hostname
        wait = self.ready_at.get(host, 0) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.ready_at[host] = time.monotonic() + self.delay_for(url)
        return super().send(request, **kwargs)


# Метаданные: title / author / publish_date
# Сначала JSON-LD, затем запасные варианты под конкретный сайт.
def extract_metadata(

    html: str,

    url: str,

) -> tuple[str, str, str | None]:

    """

    Извлекает заголовок, автора/авторов и дату публикации.

    Для обеих площадок сначала проверяет JSON-LD, затем поля HTML.

    """

    soup = BeautifulSoup(

        html,

        "html.parser",

    )

    title = ""

    author = ""

    publish_date = None

    def parse_jsonld_author(value) -> str:

        """

        Разбирает поле author из JSON-LD.

        author может быть:

        - строкой;

        - объектом;

        - списком объектов.

        """

        names: list[str] = []

        if isinstance(value, str):

            if value.strip():

                names.append(value.strip())

        elif isinstance(value, dict):

            name = value.get("name")

            if isinstance(name, str) and name.strip():

                names.append(name.strip())

        elif isinstance(value, list):

            for item in value:

                parsed_name = parse_jsonld_author(item)

                if parsed_name:

                    names.extend(

                        name.strip()

                        for name in parsed_name.split(",")

                        if name.strip()

                    )

        return ", ".join(dict.fromkeys(names))

    # =========================================================

    # JSON-LD

    # =========================================================

    for script in soup.find_all(

        "script",

        type="application/ld+json",

    ):

        raw_data = script.string

        if not raw_data:

            continue

        try:

            data = json.loads(raw_data)

        except (json.JSONDecodeError, TypeError):

            continue

        # JSON-LD может быть вложенным: обходим структуру через стек.
        stack = [data]

        while stack:

            item = stack.pop()

            if isinstance(item, list):

                stack.extend(item)

                continue

            if not isinstance(item, dict):

                continue

            if not title:

                headline = item.get("headline")

                if isinstance(headline, str):

                    title = headline.strip()

            if not author:

                parsed_author = parse_jsonld_author(

                    item.get("author")

                )

                if parsed_author:

                    author = parsed_author

            if not publish_date:

                date_value = item.get(

                    "datePublished"

                )

                if date_value:

                    publish_date = str(

                        date_value

                    ).split("T")[0]

            stack.extend(item.values())

    # =========================================================

    # Заголовок — запасной вариант

    # =========================================================

    if not title:

        title_tag = soup.find("h1")

        if title_tag:

            title = title_tag.get_text(

                " ",

                strip=True,

            )

    def meta_value(*keys):
        for key in keys:
            tag = soup.find("meta", attrs=key)
            if tag and tag.get("content", "").strip():
                return tag["content"].strip()
        return ""

    if not title:
        title = meta_value({"property": "og:title"})
    if not author:
        author = meta_value({"name": "author"}, {"property": "author"},
                            {"property": "article:author"})
    if not publish_date:
        value = meta_value({"property": "article:published_time"},
                           {"name": "date"}, {"name": "publish_date"})
        if not value:
            tag = soup.select_one("article time[datetime], .full-story time[datetime]")
            value = tag["datetime"] if tag else ""
        if value:
            publish_date = value.strip().split("T")[0] or None
    return title, author, publish_date


# У каждого источника свой контейнер с текстом статьи.
def extract_clean_text(

    html: str,

    url: str,

) -> str:

    """

    Извлекает основной текст статьи.

    """

    soup = BeautifulSoup(

        html,

        "html.parser",

    )

    domain = urlparse(url).hostname
    if domain in ("ru.wikipedia.org", "topwar.ru", "www.topwar.ru"):
        selector = ".mw-parser-output" if domain == "ru.wikipedia.org" else ".full-story-text"
        body = soup.select_one(selector)
        if body is None:
            return ""
        for element in body.select("script,style,nav,aside,iframe,footer,form,.infobox,.navbox,.mw-editsection,"
                                   ".reflist,.references,.banner-full-story,[id^=yandex_rtb]"):
            element.decompose()
        return re.sub(r"\s+", " ", body.get_text(" ", strip=True)).strip()

    return ""


def parse_article_response(response, url: str):
    """Пропускает не-HTML ответы и повреждённую разметку без остановки обхода."""
    content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
    if content_type not in ("text/html", "application/xhtml+xml"):
        print(f"[skip] Не HTML ({content_type or 'нет Content-Type'}): {url}")
        return None
    try:
        clean_text = extract_clean_text(response.text, url)
        if not clean_text:
            print(f"[skip] Не удалось выделить текст статьи: {url}")
            return None
        title, author, publish_date = extract_metadata(response.text, url)
    except (ParserRejectedMarkup, AssertionError) as error:
        print(f"[parse] Некорректная разметка: {url}: {error}")
        return None
    return clean_text, title, author, publish_date

# Сохранение одного документа в PostgreSQL
def store_document(

    conn,

    original_url: str,

    normalized_url: str,

    html: str,

    clean_text: str,

    title: str,

    author: str,

    publish_date: str | None,

    source: str,

    fetch_timestamp: int,

    last_modified: str | None,

    etag: str | None,

) -> bool:

    """

    Добавляет документ в текущую транзакцию.

    """

    with conn.cursor() as cursor:

        cursor.execute(

            """

            INSERT INTO documents (

                url,

                normalized_url,

                html,

                clean_text,

                title,

                author,

                publish_date,

                source,

                fetch_timestamp,

                last_fetch_attempt,

                last_modified_header,

                etag_header

            )

            VALUES (

                %s, %s, %s, %s,

                %s, %s, %s, %s,

                %s, %s, %s, %s

            )

            ON CONFLICT (normalized_url)

            DO NOTHING;

            """,

            (

                original_url,

                normalized_url,

                html,

                clean_text,

                title,

                author,

                publish_date,

                source,

                fetch_timestamp,

                fetch_timestamp,

                last_modified,

                etag,

            ),

        )

        # Транзакцию завершает frontier.finish вместе с изменением статуса.
        return cursor.rowcount == 1

# Построение очереди URL из sitemap.
# После сбора URL источники чередуются для баланса корпуса.
def wikipedia_category_urls(source, session, known=(), *, show=False, page_limit=None):
    """Обход в ширину. Сначала начальные категории, затем их подкатегории."""
    base = "https://ru.wikipedia.org/wiki/"
    roots = source.get("wiki_categories")
    if roots is None:
        roots = [unquote(urlparse(url).path).removeprefix("/wiki/Категория:")
                 for url in source.get("start_urls", [])]
    depth_limit = source.get("wiki_depth", 0)
    limit = source.get("wiki_prefetch_articles", 5000)
    exclude = re.compile(source.get("wiki_exclude_categories", "(?!)"))
    queue = deque()
    categories = set()
    pages = set()
    seen = {unquote(url) for url in known}
    urls = []

    def add_category(name, depth):
        name = name.replace("_", " ").strip()
        if not name or name in categories or depth > depth_limit:
            return
        categories.add(name)
        if exclude.search(name):
            if show:
                print(f"[Исключена] {name}")
            return
        queue.append((name, depth))

    for name in roots:
        add_category(name, 0)

    while queue:
        name, depth = queue.popleft()
        address = base + quote("Категория:" + name.replace(" ", "_"), safe=":")
        pending = deque([address])
        while pending:
            if page_limit is not None and len(pages) >= page_limit:
                return urls
            url = pending.popleft()
            if url in pages:
                continue
            pages.add(url)
            if not session.allowed(url):
                print(f"[robots] Запрещён обход: {unquote(url)}")
                continue
            try:
                response = request_with_retries(session, url, timeout=30)
                response.raise_for_status()
            except requests.RequestException as error:
                print(f"[Википедия] {name}: {error}")
                continue
            if show:
                print(f"[Глубина {depth}] {name}")
            soup = BeautifulSoup(response.content, "html.parser")
            # Беру ссылки только из списков категории, без меню и текста страницы.
            for link in soup.select("#mw-pages .mw-category-group a[href]"):
                target = urljoin(url, link["href"])
                if urlparse(target).hostname != "ru.wikipedia.org" or not qualifies_as_article(target):
                    continue
                title = unquote(urlparse(target).path[6:]).replace(" ", "_")
                article = base + quote(title, safe="()_")
                if unquote(article) in seen:
                    continue
                seen.add(unquote(article))
                urls.append(article)
                if show:
                    print(f"  [Статья] {title.replace('_', ' ')}")
                if len(urls) >= limit:
                    return urls

            if depth < depth_limit:
                for link in soup.select("#mw-subcategories .mw-category-group a[href]"):
                    target = urlparse(urljoin(url, link["href"]))
                    path = unquote(target.path)
                    if target.hostname == "ru.wikipedia.org" and path.startswith("/wiki/Категория:"):
                        add_category(path.removeprefix("/wiki/Категория:"), depth + 1)

            # Следующая страница того же списка не увеличивает глубину.
            for link in soup.select("#mw-pages a[href], #mw-subcategories a[href]"):
                target = urlparse(urljoin(url, link["href"]))
                params = parse_qs(target.query)
                if (target.scheme == "https" and target.netloc == "ru.wikipedia.org"
                        and ("pagefrom" in params or "subcatfrom" in params)
                        and "pageuntil" not in params and "subcatuntil" not in params
                        and (unquote(target.path) == unquote(urlparse(address).path)
                             or (target.path == "/w/index.php" and
                                 params.get("title", [""])[0].replace("_", " ") == "Категория:" + name))):
                    pending.append(target._replace(fragment="").geturl())
    return urls


def collect_urls(

    config: dict,

    session: requests.Session,
    known_wiki=(),

) -> deque[tuple[str, str]]:

    """

    Собирает URL статей из категорий и sitemap

    и чередует документы разных источников.

    """

    logic = config["logic"]

    urls_by_source: list[tuple[str, list[str]]] = []

    for source in logic["sources"]:

        source_name = source["name"]

        source_urls: list[str] = []

        # set нужен для быстрого удаления дублей URL.
        seen: set[str] = set()

        if source["domain"] == "ru.wikipedia.org":
            source_urls = wikipedia_category_urls(source, session, known_wiki)
            print(f"{source_name}: найдено {len(source_urls)} подходящих URL")
            urls_by_source.append((source_name, source_urls))
            continue

        for start_url in source["start_urls"]:
            print(

                f"\nЗагрузка sitemap: {start_url}"

            )

            root_urls = fetch_sitemap_urls(

                start_url,

                session,

            )

            for current_url in root_urls:

                parsed = urlparse(current_url)
                if parsed.hostname != urlparse(start_url).hostname:
                    continue
                if parsed.path.lower().endswith((".xml", ".xml.gz")):

                    candidates = fetch_sitemap_urls(

                        current_url,

                        session,

                    )

                else:

                    candidates = [current_url]

                for candidate in candidates:

                    normalized = normalize_url(

                        candidate

                    )

                    if urlparse(normalized).hostname != urlparse(start_url).hostname or normalized in seen:

                        continue

                    if not qualifies_as_article(

                        normalized

                    ):

                        continue

                    seen.add(normalized)

                    source_urls.append(normalized)

        print(

            f"{source_name}: найдено "

            f"{len(source_urls)} подходящих URL"

        )

        urls_by_source.append(

            (

                source_name,

                source_urls,

            )

        )

    # FIFO-очередь; в main элементы будут браться через popleft().
    queue: deque[tuple[str, str]] = deque()

    max_length = max(

        (

            len(urls)

            for _, urls in urls_by_source

        ),

        default=0,

    )

    for index in range(max_length):

        for source_name, urls in urls_by_source:

            if index < len(urls):

                queue.append(

                    (

                        urls[index],

                        source_name,

                    )

                )

    return queue

class SourceQueues:
    """Очереди по доменам с FIFO внутри каждого сайта."""

    def __init__(self, urls):
        self.queues = {}
        self.ready_at = {}
        for url, source in urls:
            host = urlparse(url).hostname or ""
            self.queues.setdefault(host, deque()).append((url, source))
        self.ready_at = dict.fromkeys(self.queues, 0.0)

    def __bool__(self):
        return bool(self.queues)

    def next_host(self):
        return min(self.queues, key=self.ready_at.__getitem__)

    def pop(self, host):
        queue = self.queues[host]
        item = queue.popleft()
        if not queue:
            del self.queues[host]
        return item

    def put_back(self, host, item):
        self.queues.setdefault(host, deque()).appendleft(item)


def retry_after_seconds(response) -> float:
    """На 429 соблюдаем Retry-After; без него даём сайту минуту отдыха."""
    value = response.headers.get("Retry-After", "").strip()
    if value.isascii() and value.isdigit() and len(value) <= 15:
        return float(value)
    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.utcoffset() is not None:
            return max(0.0, retry_at.timestamp() - time.time())
    except (ValueError, TypeError, OverflowError):
        pass
    return 60.0


class QueueReader(pickle.Unpickler):
    """В старом файле очереди достаточно списков, кортежей и простых значений."""

    def find_class(self, module, name):
        raise pickle.UnpicklingError("Неизвестный объект в файле очереди")


def load_state():
    """Читает старую очередь при первом запуске с пустой таблицей."""
    if not STATE_FILE.exists():
        return None

    with STATE_FILE.open("rb") as file:
        return QueueReader(file).load()


# MD5-хеш полезного содержимого документа.
# HTML не включён, чтобы изменения рекламы/разметки не считались
# изменением самой статьи.
def build_document_hash(

    title: str,

    author: str,

    publish_date: str | None,

    clean_text: str,

) -> str:

    """

    Строит хеш содержимого документа.

    """

    value = (

        f"{title}|"

        f"{author}|"

        f"{publish_date}|"

        f"{clean_text}"

    )

    return hashlib.md5(

        value.encode(

            "utf-8",

            errors="ignore",

        )

    ).hexdigest()

# Повторная проверка сохранённых документов на изменения.
# ETag / Last-Modified -> 304 или повторный парсинг + сравнение хешей.
def run_update_phase(

    conn,

    config: dict,

    session: requests.Session,

    should_stop=None,
    document_limit=None,

) -> None:

    """

    Проверяет сохранённые документы на изменения.

    """

    logic = config["logic"]

    update_interval = int(

        logic.get(

            "update_interval_seconds",

            604800,

        )

    )

    # Текущее Unix-время в секундах.
    current_time = int(time.time())

    with conn.cursor() as cursor:

        cursor.execute(

            """

            SELECT

                url,

                normalized_url,

                clean_text,

                title,

                author,

                publish_date,

                last_modified_header,

                etag_header

            FROM documents

            WHERE last_fetch_attempt < %s

            ORDER BY last_fetch_attempt ASC, id ASC
            LIMIT %s;

            """,

            (

                current_time - update_interval,
                document_limit,

            ),

        )

        documents = cursor.fetchall()

    if not documents:

        print(

            "\nНет документов, "

            "требующих повторной проверки."

        )

        return

    print(

        f"\nПроверка обновлений: "

        f"{len(documents)} документов"

    )

    updated_count = 0

    for (

        original_url,

        normalized_url,

        old_clean_text,

        old_title,

        old_author,

        old_publish_date,

        old_last_modified,

        old_etag,

    ) in documents:

        if should_stop is not None and should_stop():
            print("\nПроверка обновлений остановлена.")
            break

        # Заголовки условного запроса: сервер может вернуть 304 без HTML.
        headers = {}

        if old_last_modified:

            headers[

                "If-Modified-Since"

            ] = old_last_modified

        if old_etag:

            headers[

                "If-None-Match"

            ] = old_etag

        print(

            f"[update] {normalized_url}"

        )

        try:

            response = request_with_retries(session,

                original_url,

                headers=headers,

                timeout=30,

                allow_redirects=True,

            )

        except requests.RequestException as error:

            print(

                f"[update] Ошибка запроса: "

                f"{error}"

            )

            with conn.cursor() as cursor:

                cursor.execute(

                    """

                    UPDATE documents

                    SET last_fetch_attempt = %s

                    WHERE normalized_url = %s;

                    """,

                    (

                        current_time,

                        normalized_url,

                    ),

                )

            conn.commit()

            continue

        # 304 Not Modified: сервер подтвердил, что документ не изменился.
        if response.status_code == 304:

            print(

                "[update] Документ "

                "не изменился (304)."

            )

            with conn.cursor() as cursor:

                cursor.execute(

                    """

                    UPDATE documents

                    SET last_fetch_attempt = %s

                    WHERE normalized_url = %s;

                    """,

                    (

                        current_time,

                        normalized_url,

                    ),

                )

            conn.commit()

            continue

        if response.status_code != 200:

            print(

                f"[update] HTTP "

                f"{response.status_code}"

            )

            with conn.cursor() as cursor:

                cursor.execute(

                    """

                    UPDATE documents

                    SET last_fetch_attempt = %s

                    WHERE normalized_url = %s;

                    """,

                    (

                        current_time,

                        normalized_url,

                    ),

                )

            conn.commit()

            continue

        print("[update] HTTP 200: сравнение содержимого статьи.")
        final_url = normalize_url(

            response.url

        )

        if not qualifies_as_article(

            final_url

        ):

            print(

                "[update] После редиректа "

                "получена не статья."

            )


            continue

        article = parse_article_response(response, final_url)
        if article is None:
            continue
        new_clean_text, new_title, new_author, new_publish_date = article

        old_hash = build_document_hash(

            old_title or "",

            old_author or "",

            old_publish_date,

            old_clean_text or "",

        )

        new_hash = build_document_hash(

            new_title or "",

            new_author or "",

            new_publish_date,

            new_clean_text,

        )

        # При 200 сравниваем полезное содержимое локально по хешу.
        if old_hash == new_hash:

            print(

                "[update] Содержимое "

                "не изменилось."

            )

            with conn.cursor() as cursor:

                cursor.execute(

                    """

                    UPDATE documents

                    SET

                        last_fetch_attempt = %s,

                        last_modified_header = %s,

                        etag_header = %s

                    WHERE normalized_url = %s;

                    """,

                    (

                        current_time,

                        response.headers.get(

                            "Last-Modified"

                        ),

                        response.headers.get(

                            "ETag"

                        ),

                        normalized_url,

                    ),

                )

            conn.commit()

            continue

        new_normalized_url = normalize_url(

            final_url

        )

        new_fetch_timestamp = int(

            time.time()

        )

        with conn.cursor() as cursor:

            cursor.execute(

                """

                UPDATE documents

                SET

                    url = %s,

                    normalized_url = %s,

                    html = %s,

                    clean_text = %s,

                    title = %s,

                    author = %s,

                    publish_date = %s,

                    source = %s,

                    fetch_timestamp = %s,

                    last_fetch_attempt = %s,

                    last_modified_header = %s,

                    etag_header = %s

                WHERE normalized_url = %s;

                """,

                (

                    original_url,

                    new_normalized_url,

                    response.text,

                    new_clean_text,

                    new_title,

                    new_author,

                    new_publish_date,

                    get_source_name(

                        final_url

                    ),

                    new_fetch_timestamp,

                    new_fetch_timestamp,

                    response.headers.get(

                        "Last-Modified"

                    ),

                    response.headers.get(

                        "ETag"

                    ),

                    normalized_url,

                ),

            )

        conn.commit()

        updated_count += 1

        print(

            "[update] Документ обновлён."

        )


    print(

        f"\nПроверка завершена. "

        f"Обновлено документов: "

        f"{updated_count}"

    )

# ============================================================
# MAIN — главный сценарий работы робота.
# ============================================================
def prepare_queue(frontier, config, session, rescan=False, init_only=False):
    """Восстанавливает очередь и при необходимости добавляет новые адреса."""
    queue = frontier.resume()
    if queue is None:
        state = load_state()
        if state:
            print("Перенос очереди из crawler_state.pkl в PostgreSQL...")
            queue = frontier.add(
                (normalize_url(url), source) for url, source in state["queue"]
                if qualifies_as_article(url)
            )

    if not init_only and (rescan or not queue):
        print("Получение URL из категорий и sitemap...")
        discovered = collect_urls(config, session, frontier.known_wikipedia_urls())
        queue = frontier.add(
            (normalize_url(url), source) for url, source in discovered
            if qualifies_as_article(url)
        )

    return queue or []


def main(config_path: str, rescan: bool = False, init_only: bool = False) -> None:

    config = load_config(config_path)

    logic = config["logic"]

    max_documents = int(logic.get("max_documents", 100))

    conn = connect(config)

    session = CrawlerSession(logic)

    try:
        create_tables(conn)
        frontier = Frontier(conn)
        saved_count = count_documents(conn)
        queue = prepare_queue(frontier, config, session, rescan,
                              init_only or saved_count >= max_documents)
        print(f"URL в очереди: {len(queue)}")
        print(f"Документов уже сохранено: {saved_count}")
        if init_only:
            return

        # В памяти распределяем адреса по сайтам для независимых задержек.
        pending = SourceQueues(queue)
        queue.clear()
        crawl(conn, frontier, pending, session, config, saved_count)
    finally:
        session.close()
        conn.close()


def crawl(conn, frontier, pending, session, config, saved_count):
    logic = config["logic"]
    max_documents = int(logic.get("max_documents", 100))

    # Флаг мягкой остановки по Ctrl+C.
    interrupted = False

    def handle_interrupt(

        _signal,

        _frame,

    ):

        nonlocal interrupted

        interrupted = True

        print(

            "\nПолучен Ctrl+C. "

            "Завершаю текущую операцию..."

        )

    previous_handler = signal.signal(signal.SIGINT, handle_interrupt)

    try:
        while (

            pending

            and saved_count < max_documents

        ):

            if interrupted:

                break

            host = pending.next_host()
            wait = pending.ready_at[host] - time.monotonic()
            if wait > 0:
                time.sleep(min(wait, 1.0))
                continue

            url, source_name = pending.pop(host)

            if not frontier.claim(url):
                continue

            if not qualifies_as_article(url):
                frontier.finish(url, "filtered")
                continue

            with conn:
                existing = document_exists(conn, url)
            if existing:
                frontier.finish(url, "existing")
                continue

            if not session.allowed(url):
                print(

                    f"[robots] Запрещено: {url}"

                )

                frontier.finish(url, "robots")
                continue

            print(

                f"[{saved_count + 1}] {url}"

            )

            try:

                response = request_with_retries(session,

                    url,

                    retry_429=False,

                    timeout=30,

                    allow_redirects=True,

                )

            except RobotsDenied as error:
                print(f"[robots] {error}")
                frontier.finish(url, "robots")
                continue
            except requests.RequestException as error:

                print(

                    f"[request] Ошибка: {error}"

                )

                frontier.finish(url, "retry", status="pending", error=str(error))
                print("Соединение не восстановилось. Очередь сохранится; повторите запуск позже.")
                return

            delay = session.delay_for(url)
            if response.status_code == 429:
                pause = max(delay, retry_after_seconds(response))
                frontier.finish(url, "retry", status="pending", error="HTTP 429")
                pending.put_back(host, (url, source_name))
                pending.ready_at[host] = time.monotonic() + pause
                print(f"[HTTP 429] {host}: пауза {pause:.1f} с")
                continue
            pending.ready_at[host] = time.monotonic() + delay

            if response.status_code != 200:

                print(

                    f"[HTTP "

                    f"{response.status_code}] "

                    f"{url}"

                )

                frontier.finish(url, "http", status="error", error=f"HTTP {response.status_code}")
                continue

            final_url = normalize_url(

                response.url

            )

            if not qualifies_as_article(

                final_url

            ):

                print(

                    "Редирект ведёт не "

                    "на статью."

                )

                frontier.finish(url, "redirect")
                continue

            # Из HTML выделяем только полезный текст статьи.
            article = parse_article_response(response, final_url)
            if article is None:
                frontier.finish(url, "empty")
                continue
            clean_text, title, author, publish_date = article

            timestamp = int(time.time())

            inserted = store_document(

                conn=conn,

                original_url=url,

                normalized_url=final_url,

                html=response.text,

                clean_text=clean_text,

                title=title,

                author=author,

                publish_date=publish_date,

                source=source_name,

                fetch_timestamp=timestamp,

                last_modified=response.headers.get(

                    "Last-Modified"

                ),

                etag=response.headers.get(

                    "ETag"

                ),

            )

            frontier.finish(url, "new" if inserted else "existing")
            if inserted:
                saved_count += 1

    except BaseException:
        if not conn.closed:
            conn.rollback()
            frontier.reset_interrupted()
        raise

    finally:
        signal.signal(signal.SIGINT, previous_handler)

    if interrupted:
        print("\nСостояние сохранено.")

    print(

        f"\nВсего документов в корпусе: "

        f"{saved_count}"

    )

    if not interrupted:

        update_conn = connect(config)

        try:

            run_update_phase(

                conn=update_conn,

                config=config,

                session=session,

                should_stop=lambda: interrupted,

            )

        finally:

            update_conn.close()

# Точка входа:
# python lab02/crawler.py config.yaml
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Скачивание корпуса статей")
    parser.add_argument("config", help="Путь к config.yaml")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--init-queue", action="store_true",
                       help="Перенести сохранённую очередь в PostgreSQL без сетевого обхода")
    modes.add_argument("--show-categories", action="store_true",
                       help="Показать отбор статей Википедии на семи страницах без записи в БД")
    modes.add_argument("--rescan", action="store_true",
                        help="Повторно обойти категории и sitemap и дополнить сохранённую очередь")
    modes.add_argument("--update-only", action="store_true", help="Только повторная проверка сохранённых статей, без обхода")
    parser.add_argument("--limit", type=int, default=3, help="Число статей в режиме --update-only")
    parser.add_argument("--update-interval", type=int, default=None, help="Интервал проверки в секундах только на этот запуск")
    args = parser.parse_args()
    if args.show_categories:
        logic = load_config(args.config)["logic"]
        with CrawlerSession(logic) as session:
            for source in logic["sources"]:
                if source["domain"] == "ru.wikipedia.org":
                    urls = wikipedia_category_urls(source, session, show=True, page_limit=7)
                    print(f"Отобрано статей: {len(urls)}. Очередь и база не изменялись.")
    elif args.update_only:
        if args.limit < 1 or (args.update_interval is not None and args.update_interval < 0):
            parser.error("Лимит должен быть положительным, интервал — неотрицательным")
        config = load_config(args.config)
        if args.update_interval is not None:
            config['logic']['update_interval_seconds'] = args.update_interval
        conn = connect(config)
        try:
            with CrawlerSession(config["logic"]) as session:
                print(f"Повторная проверка: максимум {args.limit} статей; интервал {config['logic'].get('update_interval_seconds', 604800)} с.")
                run_update_phase(conn, config, session, document_limit=args.limit)
        except KeyboardInterrupt:
            conn.rollback()
            print("\nПовторная проверка остановлена.")
        finally:
            conn.close()
    else:
        main(args.config, rescan=args.rescan, init_only=args.init_queue)
