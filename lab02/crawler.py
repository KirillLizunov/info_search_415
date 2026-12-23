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

from urllib.parse import quote, unquote, urlparse, urlunparse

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

    domain = urlparse(url).netloc.lower()

    if domain == "ru.wikipedia.org":
        return "Русская Википедия"
    if domain in ("topwar.ru", "www.topwar.ru"):
        return "Военное обозрение"

    if domain.endswith("biomolecula.ru"):

        return "Биомолекула"

    if domain.endswith("techinsider.ru"):

        return "Техинсайдер"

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

    if domain not in ("biomolecula.ru", "www.biomolecula.ru",
                      "techinsider.ru", "www.techinsider.ru"):
        return False

    # Медиафайлы и вложения не являются HTML-статьями.
    if Path(path.rstrip("/")).suffix not in ("", ".html", ".htm"):
        return False

    if "biomolecula.ru" in domain:

        excluded = (

            "/tag/",

            "/category/",

            "/authors/",

            "/search",

            "/user",

            "/profile",

        )

        if not path or path == "/":

            return False

        if any(path.startswith(prefix) for prefix in excluded):

            return False

        return True

    if "techinsider.ru" in domain:

        excluded = (

            "/author/",

            "/authors/",

            "/category/",

            "/tag/",

            "/search",

            "/sitemap",

        )

        if any(path.startswith(prefix) for prefix in excluded):

            return False

        return any(character.isdigit() for character in path)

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

    Поддерживает Biomolecula и TechInsider.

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

    # =========================================================

    # TECHINSIDER

    # =========================================================

    if "techinsider.ru" in url:

        if not author:

            for attrs in (

                {"name": "author"},

                {"property": "author"},

                {"property": "article:author"},

            ):

                meta = soup.find(

                    "meta",

                    attrs=attrs,

                )

                if meta and meta.get("content"):

                    author = meta["content"].strip()

                    break

        if not publish_date:

            for attrs in (

                {"property": "article:published_time"},

                {"name": "date"},

                {"name": "publish_date"},

            ):

                meta = soup.find(

                    "meta",

                    attrs=attrs,

                )

                if meta and meta.get("content"):

                    publish_date = (

                        meta["content"]

                        .strip()

                        .split("T")[0]

                    )

                    break


    # BIOMOLECULA


    elif "biomolecula.ru" in url:


        # Автор / авторы


        # У Biomolecula автор хранится в исходном HTML

        # в meta-теге:

        # \<meta content="Антон Чугунов" name="author">

        author_meta = soup.find(

            "meta",

            attrs={"name": "author"},

        )

        if author_meta and author_meta.get("content"):

            author = author_meta["content"].strip()

        # Запасной вариант:

        # если meta author вдруг отсутствует,

        # пробуем взять автора из видимого блока страницы.

        if not author:

            author_names: list[str] = []

            author_elements = soup.select(

                "ul.article-authors__list "

                "a.article-authors__link span"

            )

            for author_element in author_elements:

                name = author_element.get_text(

                    " ",

                    strip=True,

                )

                if name:

                    author_names.append(name)

            if author_names:

                author = ", ".join(

                    dict.fromkeys(author_names)

                )


        # Дата публикации


        if not publish_date:

            time_tag = soup.find("time")

            if time_tag:

                datetime_value = time_tag.get(

                    "datetime"

                )

                if datetime_value:

                    publish_date = (

                        datetime_value

                        .strip()

                        .split("T")[0]

                    )

        if not publish_date:

            meta = soup.find(

                "meta",

                attrs={

                    "property": "article:published_time"

                },

            )

            if meta and meta.get("content"):

                publish_date = (

                    meta["content"]

                    .strip()

                    .split("T")[0]

                )

        # Запасной вариант:

        # ищем дату вида "07 июня 2004".

        if not publish_date:

            page_text = soup.get_text(

                " ",

                strip=True,

            )

            match = re.search(

                r"\b(\d{1,2})\s+"

                r"(января|февраля|марта|апреля|мая|июня|"

                r"июля|августа|сентября|октября|ноября|декабря)"

                r"\s+(\d{4})\b",

                page_text,

                re.IGNORECASE,

            )

            if match:

                months = {

                    "января": 1,

                    "февраля": 2,

                    "марта": 3,

                    "апреля": 4,

                    "мая": 5,

                    "июня": 6,

                    "июля": 7,

                    "августа": 8,

                    "сентября": 9,

                    "октября": 10,

                    "ноября": 11,

                    "декабря": 12,

                }

                day = int(match.group(1))

                month = months[

                    match.group(2).lower()

                ]

                year = int(match.group(3))

                publish_date = (

                    f"{year:04d}-"

                    f"{month:02d}-"

                    f"{day:02d}"

                )

    if not title:
        heading = soup.find("h1")
        if heading:
            title = heading.get_text(" ", strip=True)
    return title, author, publish_date

# Основной текст статьи
# TechInsider: articleBody из JSON-LD.
# Biomolecula: основной HTML-контейнер + очистка параграфов.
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
        for element in body.select("script,style,nav,aside,iframe,.infobox,.navbox,.mw-editsection,"
                                   ".reflist,.references,.banner-full-story,[id^=yandex_rtb]"):
            element.decompose()
        return re.sub(r"\s+", " ", body.get_text(" ", strip=True)).strip()

    if "techinsider.ru" in url:

        for script in soup.find_all(

            "script",

            type="application/ld+json",

        ):

            if not script.string:

                continue

            try:

                data = json.loads(script.string)

            except json.JSONDecodeError:

                continue

            stack = [data]

            while stack:

                item = stack.pop()

                if isinstance(item, list):

                    stack.extend(item)

                elif isinstance(item, dict):

                    body = item.get("articleBody")

                    if isinstance(body, str) and body.strip():

                        return body.strip()

                    stack.extend(item.values())

        # Некоторые статьи не содержат articleBody в JSON-LD.
        # Ищем только основной блок статьи, не весь текст страницы.
        for container in soup.select('[itemprop="articleBody"], article'):
            for tag in container.select('script, style, nav, footer, aside, form, figure'):
                tag.decompose()
            paragraphs = [p.get_text(" ", strip=True) for p in container.find_all("p")]
            text = " ".join(p for p in paragraphs if p)
            if text:
                return re.sub(r"\s+", " ", text).strip()

    if "biomolecula.ru" in url:

        container = soup.find(

            "div",

            class_="mainbar__insert",

        )

        if container is None:

            return ""

        for tag in container.find_all(

            [

                "script",

                "style",

                "nav",

                "footer",

                "aside",

            ]

        ):

            tag.decompose()

        paragraphs: list[str] = []

        for paragraph in container.find_all("p"):

            text = paragraph.get_text(

                " ",

                strip=True,

            )

            if len(text) < 20:

                continue

            if re.match(

                r"^(рисунок|автор|спонсор)",

                text,

                re.IGNORECASE,

            ):

                continue

            paragraphs.append(text)

        text = " ".join(paragraphs)

        text = re.sub(

            r"\[\d+(?:\s*[,–-]\s*\d+)*\]",

            "",

            text,

        )

        text = re.sub(

            r"\s+",

            " ",

            text,

        )

        return text.strip()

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
def wikipedia_category_urls(start_url, session):
    """Читает страницы категории Википедии с постраничной выдачей."""
    title = unquote(urlparse(start_url).path).removeprefix("/wiki/")
    params = dict(action="query", list="categorymembers", cmtitle=title, cmtype="page",
                  cmnamespace=0, cmlimit=500, format="json")
    endpoint = "https://ru.wikipedia.org/w/api.php"
    if not session.allowed(endpoint):
        return []
    urls = []
    while True:
        response = request_with_retries(session, endpoint, params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
        for member in data["query"]["categorymembers"]:
            slug = quote(member["title"].replace(" ", "_"), safe="()_")
            urls.append("https://ru.wikipedia.org/wiki/" + slug)
        if "continue" not in data:
            return urls
        params.update(data["continue"])


def collect_urls(

    config: dict,

    session: requests.Session,

) -> deque[tuple[str, str]]:

    """

    Собирает URL статей из sitemap

    и чередует документы разных источников.

    """

    logic = config["logic"]

    urls_by_source: list[tuple[str, list[str]]] = []

    for source in logic["sources"]:

        source_name = source["name"]

        source_urls: list[str] = []

        # set нужен для быстрого удаления дублей URL.
        seen: set[str] = set()

        for start_url in source["start_urls"]:
            if urlparse(start_url).hostname == "ru.wikipedia.org":
                pages = wikipedia_category_urls(start_url, session)
                source_urls.extend(url for url in pages if url not in seen and qualifies_as_article(url))
                seen.update(pages)
                continue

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
        print("Получение URL из sitemap...")
        discovered = collect_urls(config, session)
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
    modes.add_argument("--rescan", action="store_true",
                        help="Повторно собрать sitemap и дополнить сохранённую очередь")
    modes.add_argument("--update-only", action="store_true", help="Только повторная проверка сохранённых статей, без обхода")
    parser.add_argument("--limit", type=int, default=3, help="Число статей в режиме --update-only")
    parser.add_argument("--update-interval", type=int, default=None, help="Интервал проверки в секундах только на этот запуск")
    args = parser.parse_args()
    if args.update_only:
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
