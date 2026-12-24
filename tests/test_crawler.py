# Моя задача в этом файле — Автопроверки: базовый робот, извлечение, обновление и восстановление состояния.
# Я читаю части файла так: Подготовка фикстур/подмен зависимостей → вызов рабочей функции → assert ожидаемого поведения. Группа входит в ./project.sh tests.
# Команды запуска и структура проекта: README.md.

"""Проверки фильтрации sitemap, ответов сервера и сохранения очереди.

Запуск: python -m unittest discover -s tests -p test_crawler.py
"""
import pickle
import tempfile
import unittest
from contextlib import ExitStack
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import requests
from bs4.exceptions import ParserRejectedMarkup
from lab02 import crawler


class CrawlerDelayTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.clock = 0.0
        self.session = crawler.CrawlerSession({
            "user_agent": "MAI-InfoSearch/2026",
            "domain_delays": {"topwar.ru": 1.5, "ru.wikipedia.org": 1.0},
            "delay_seconds": 0.5,
        })
        self.addCleanup(self.session.close)
        self.rules = SimpleNamespace(status_code=200, raise_for_status=Mock(),
                                     content=b"User-agent: *\nCrawl-delay: 3\nDisallow: /closed")
        self.get_rules = stack.enter_context(patch.object(requests, "get", return_value=self.rules))
        stack.enter_context(patch.object(crawler.time, "monotonic", side_effect=lambda: self.clock))
        stack.enter_context(patch.object(crawler.time, "sleep", side_effect=self.advance))
        self.send = stack.enter_context(patch.object(requests.Session, "send"))
        self.send.return_value = SimpleNamespace(status_code=200)
        self.url = "https://topwar.ru/123-test.html"

    def advance(self, seconds):
        self.clock += seconds

    def test_site_delay_and_cache(self):
        self.session.get(self.url)
        first = self.clock
        self.session.get(self.url)
        self.assertEqual(self.clock - first, 3)
        self.get_rules.assert_called_once()

    def test_local_delay_and_independent_hosts(self):
        self.rules.content = b"User-agent: *\nCrawl-delay: 1"
        wiki = "https://ru.wikipedia.org/wiki/Test"
        self.assertEqual(self.session.delay_for(self.url), 1.5)
        self.assertEqual(self.session.delay_for(wiki), 1)
        self.session.get(wiki)
        self.session.get(self.url)
        self.assertEqual(self.clock, 1.5)

    def test_fractional_delay_and_specific_agent(self):
        self.rules.content = b"User-agent: MAI-InfoSearch\nCrawl-delay: 2.5\nUser-agent: *\nCrawl-delay: 1"
        self.assertEqual(self.session.delay_for(self.url), 3)

    def test_request_rate(self):
        self.rules.content = b"User-agent: *\nRequest-rate: 2/10"
        self.assertEqual(self.session.delay_for(self.url), 5)

    def test_robots_disabled(self):
        self.session.respect_robots = False
        self.assertEqual(self.session.delay_for("https://example.org/"), 0.5)
        self.get_rules.assert_not_called()

    def test_missing_robots(self):
        self.rules.status_code = 404
        self.assertTrue(self.session.allowed(self.url))
        self.assertEqual(self.session.delay_for(self.url), 1.5)

    def test_disallowed_url_is_not_requested(self):
        with self.assertRaises(crawler.RobotsDenied):
            crawler.request_with_retries(self.session, "https://topwar.ru/closed")
        self.send.assert_not_called()

    def test_retry_respects_long_crawl_delay(self):
        self.rules.content = b"User-agent: *\nCrawl-delay: 8"
        self.send.side_effect = [requests.ConnectionError(), SimpleNamespace(status_code=200)]
        crawler.request_with_retries(self.session, self.url)
        self.assertEqual(self.clock, 16)


class CrawlerTests(unittest.TestCase):
    def exercise_update(self, status_code):
        """Проверяем настоящую фазу обновления без сети и рабочей БД."""
        conn=MagicMock()
        cursor=conn.cursor.return_value.__enter__.return_value
        url='https://ru.wikipedia.org/wiki/Бородино'
        cursor.fetchall.return_value=[(url,url,'article text','title','author',None,'yesterday','etag')]
        response=SimpleNamespace(status_code=status_code,url=url,headers={},text='html')
        config={'logic':{'delay_seconds':0,'update_interval_seconds':0}}
        with patch.object(crawler,'request_with_retries',return_value=response) as request, \
             patch.object(crawler,'parse_article_response',return_value=('article text','title','author',None)), \
             patch.object(crawler.time,'time',return_value=1000), \
             patch.object(crawler.time,'sleep'):
            crawler.run_update_phase(conn,config,Mock(),document_limit=1)
        self.assertEqual(cursor.execute.call_args_list[0].args[1],(1000,1))
        self.assertIn('LIMIT %s',cursor.execute.call_args_list[0].args[0])
        self.assertEqual(request.call_args.kwargs['headers'],{'If-Modified-Since':'yesterday','If-None-Match':'etag'})
        conn.commit.assert_called_once()
        self.assertNotIn('clean_text =',cursor.execute.call_args.args[0])

    def test_update_304_checks_headers_and_preserves_article(self):
        self.exercise_update(304)

    def test_update_200_compares_content_and_preserves_unchanged_article(self):
        self.exercise_update(200)

    def test_article_urls(self):
        for url, source in (
            ("https://ru.wikipedia.org/wiki/Куликовская_битва", "Русская Википедия"),
            ("https://topwar.ru/123-borodino.html", "Военное обозрение"),
            ("https://www.topwar.ru/123-borodino.html", "Военное обозрение"),
        ):
            with self.subTest(url=url):
                self.assertTrue(crawler.qualifies_as_article(url))
                self.assertEqual(crawler.get_source_name(url), source)

    def test_media_and_foreign_hosts(self):
        for url in (
            "https://ru.wikipedia.org/wiki/Категория%3AВойны",
            "https://ru.wikipedia.org/wiki/Файл:Карта.png",
            "https://ru.wikipedia.org/wiki/",
            "https://topwar.ru/uploads/123.jpg",
            "https://topwar.ru/123-karta.pdf",
            "https://topwar.ru/sitemap.xml",
            "https://topwar.ru.example.org/123-test.html",
            "ftp://topwar.ru/123-test.html",
        ):
            self.assertFalse(crawler.qualifies_as_article(url), url)

    def test_sitemap_excludes_nested_image_locations(self):
        response = Mock()
        response.status_code = 200
        response.content = b'''<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
          xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">
          <url><loc>https://topwar.ru/123-borodino.html</loc>
          <image:image><image:loc>https://topwar.ru/uploads/123.jpg</image:loc>
          </image:image></url></urlset>'''
        session = Mock()
        session.get.return_value = response
        self.assertEqual(crawler.fetch_sitemap_urls("https://topwar.ru/sitemap.xml", session),
                         ["https://topwar.ru/123-borodino.html"])
        response.content = b'''<sitemapindex><sitemap>
          <loc>https://topwar.ru/sitemap1.xml</loc></sitemap></sitemapindex>'''
        self.assertEqual(crawler.fetch_sitemap_urls("https://topwar.ru/sitemap.xml", session),
                         ["https://topwar.ru/sitemap1.xml"])

    def test_non_html_never_reaches_parser(self):
        for content_type in ("image/jpeg", "application/pdf", ""):
            response = SimpleNamespace(headers={"Content-Type": content_type})
            with patch.object(crawler, "extract_clean_text") as parser:
                self.assertIsNone(crawler.parse_article_response(response, "https://example.org/123"))
                parser.assert_not_called()

    def test_rejected_markup_does_not_abort_crawl(self):
        response = SimpleNamespace(headers={"Content-Type": "text/html"}, text="broken")
        with patch.object(crawler, "extract_clean_text", side_effect=ParserRejectedMarkup("bad HTML")):
            self.assertIsNone(crawler.parse_article_response(response, "https://example.org/123"))

    def test_valid_html_still_extracts_text_and_metadata(self):
        response = SimpleNamespace(headers={"Content-Type": "text/html; charset=utf-8"}, text="html")
        with patch.object(crawler, "extract_clean_text", return_value="article text"), \
             patch.object(crawler, "extract_metadata", return_value=("title", "author", None)):
            self.assertEqual(crawler.parse_article_response(response, "https://example.org/123"),
                             ("article text", "title", "author", None))

    def test_import_old_queue_once(self):
        queue = [("https://topwar.ru/123-test.html", "source")]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "crawler_state.pkl"
            path.write_bytes(pickle.dumps({"queue": queue, "saved_count": 100}))
            frontier = Mock()
            frontier.resume.side_effect = [None, []]
            frontier.add.side_effect = list
            with patch.object(crawler, "STATE_FILE", path):
                self.assertEqual(crawler.prepare_queue(frontier, {}, Mock(), init_only=True), queue)
                self.assertEqual(crawler.prepare_queue(frontier, {}, Mock(), init_only=True), [])
            frontier.add.assert_called_once()

    def test_html_fallback_without_jsonld(self):
        for url, selector, extra in (
            ("https://topwar.ru/123-test.html", "full-story-text", "banner-full-story"),
            ("https://ru.wikipedia.org/wiki/Бородино", "mw-parser-output", "infobox"),
        ):
            with self.subTest(url=url):
                html = f"""<meta name="author" content="Редакция">
                    <meta property="article:published_time" content="2026-01-02T10:00:00">
                    <nav>Меню</nav><h1>Бородино</h1><div class="{selector}">
                    <p>Первый абзац.</p><aside>Реклама</aside><div class="{extra}">Служебное</div>
                    <p>Второй абзац.</p></div><footer>Подвал</footer>"""
                self.assertEqual(crawler.extract_clean_text(html, url), "Первый абзац. Второй абзац.")
                self.assertEqual(crawler.extract_metadata(html, url), ("Бородино", "Редакция", "2026-01-02"))

    def test_missing_article_is_not_replaced_with_navigation(self):
        for url in ("https://topwar.ru/123-test.html", "https://ru.wikipedia.org/wiki/Бородино"):
            self.assertEqual(crawler.extract_clean_text("<nav><p>Меню</p></nav>", url), "")

    def test_dns_failure_then_recovery(self):
        session = Mock()
        response = SimpleNamespace(status_code=200)
        session.get.side_effect = [requests.ConnectionError("DNS failure"), response]
        with patch.object(crawler.time, "sleep") as sleep:
            self.assertIs(crawler.request_with_retries(session, "https://example.org", timeout=30), response)
            sleep.assert_called_once_with(5)

    def test_persistent_dns_failure_is_reported_after_three_attempts(self):
        session = Mock()
        session.get.side_effect = requests.ConnectionError("DNS failure")
        with patch.object(crawler.time, "sleep"), self.assertRaises(requests.ConnectionError):
            crawler.request_with_retries(session, "https://example.org", timeout=30)
        self.assertEqual(session.get.call_count, 3)

    def test_server_failure_then_recovery(self):
        session = Mock()
        response = requests.Response()
        response.status_code = 503
        recovered = SimpleNamespace(status_code=200)
        session.get.side_effect = [response, recovered]
        with patch.object(crawler.time, "sleep"):
            self.assertIs(crawler.request_with_retries(session, "https://example.org"), recovered)

    def test_crawler_uses_independent_delays_and_requeues_rate_limit(self):
        wiki = "https://ru.wikipedia.org/wiki/"
        topwar = "https://topwar.ru/123-test.html"
        stale = "https://example.org/h/book/01.html"
        urls = [(wiki + "A", "Wiki"), (wiki + "B", "Wiki"),
                (topwar, "Topwar"), (stale, "Removed source")]
        calls = []
        clock = [0.0]

        def advance(seconds):
            clock[0] += seconds

        def request(session, url, **kwargs):
            calls.append((url, clock[0]))
            if url == topwar and clock[0] == 0:
                return SimpleNamespace(status_code=429, headers={"Retry-After": "4"})
            return SimpleNamespace(status_code=200, url=url, text="html", headers={})

        config = {"logic": {"max_documents": 100, "respect_robots_txt": False,
                            "delay_seconds": 1.0, "domain_delays": {"ru.wikipedia.org": 0.5}}}
        with ExitStack() as stack:
            frontier = stack.enter_context(patch.object(crawler, "Frontier")).return_value
            frontier.resume.return_value = list(urls)
            stack.enter_context(patch.object(crawler, "load_config", return_value=config))
            stack.enter_context(patch.object(crawler, "connect", return_value=MagicMock()))
            stack.enter_context(patch.object(crawler, "create_tables"))
            stack.enter_context(patch.object(crawler, "count_documents", return_value=0))
            stack.enter_context(patch.object(crawler, "document_exists", return_value=False))
            stack.enter_context(patch.object(crawler.signal, "signal"))
            stack.enter_context(patch.object(crawler.time, "monotonic", side_effect=lambda: clock[0]))
            stack.enter_context(patch.object(crawler.time, "sleep", side_effect=advance))
            stack.enter_context(patch.object(crawler, "request_with_retries", side_effect=request))
            stack.enter_context(patch.object(crawler, "parse_article_response",
                                             return_value=("Текст", "Глава", "", None)))
            store = stack.enter_context(patch.object(crawler, "store_document"))
            stack.enter_context(patch.object(crawler, "run_update_phase"))
            crawler.main("unused.yaml")
        self.assertEqual(calls, [(wiki + "A", 0), (topwar, 0),
                                 (wiki + "B", 0.5), (topwar, 4)])
        self.assertEqual(store.call_count, 3)
        frontier.finish.assert_any_call(topwar, "retry", status="pending", error="HTTP 429")
        frontier.finish.assert_any_call(stale, "filtered")

    def test_retry_after_accepts_http_date_and_has_default_pause(self):
        response = SimpleNamespace(headers={"Retry-After": "Thu, 01 Jan 1970 00:01:00 GMT"})
        with patch.object(crawler.time, "time", return_value=15):
            self.assertEqual(crawler.retry_after_seconds(response), 45)
        response.headers = {}
        self.assertEqual(crawler.retry_after_seconds(response), 60)

    def test_network_outage_preserves_current_and_remaining_urls(self):
        queue = [("https://topwar.ru/123-test.html", "source"),
                 ("https://ru.wikipedia.org/wiki/Бородино", "source")]
        with ExitStack() as stack:
            frontier = stack.enter_context(patch.object(crawler, "Frontier")).return_value
            frontier.resume.return_value = list(queue)
            stack.enter_context(patch.object(crawler, "load_config", return_value={
                "logic": {"max_documents": 200000, "respect_robots_txt": False}}))
            connection = stack.enter_context(patch.object(crawler, "connect", return_value=MagicMock()))
            stack.enter_context(patch.object(crawler, "create_tables"))
            stack.enter_context(patch.object(crawler, "count_documents", return_value=100))
            stack.enter_context(patch.object(crawler, "document_exists", return_value=False))
            stack.enter_context(patch.object(crawler.signal, "signal"))
            stack.enter_context(patch.object(crawler, "request_with_retries",
                                           side_effect=requests.ConnectionError("DNS failure")))
            update = stack.enter_context(patch.object(crawler, "run_update_phase"))
            crawler.main("unused.yaml")
            frontier.finish.assert_called_once_with(queue[0][0], "retry", status="pending", error="DNS failure")
            connection.return_value.close.assert_called_once()
            update.assert_not_called()

    def test_rescan_adds_new_articles_to_database(self):
        old = ("https://topwar.ru/123-old.html", "source")
        new = ("https://topwar.ru/456-new.html", "source")
        frontier = Mock()
        frontier.resume.return_value = [old]
        frontier.add.side_effect = lambda urls: list(dict.fromkeys([old, *urls]))
        with patch.object(crawler, "collect_urls", return_value=deque([
                old, new, ("https://topwar.ru/123.jpg", "source")])):
            queue = crawler.prepare_queue(frontier, {}, Mock(), rescan=True)
        self.assertEqual(queue, [old, new])

    def test_rescan_keeps_pending_articles_if_sitemaps_are_unavailable(self):
        queue = [("https://topwar.ru/123-old.html", "source")]
        frontier = Mock()
        frontier.resume.return_value = queue
        frontier.add.return_value = queue
        with patch.object(crawler, "collect_urls", return_value=deque()):
            self.assertEqual(crawler.prepare_queue(frontier, {}, Mock(), rescan=True), queue)


class WikipediaCategoryTests(unittest.TestCase):
    def setUp(self):
        self.source = dict(name="Википедия", domain="ru.wikipedia.org",
                           wiki_categories=["Войны"], wiki_depth=2,
                           wiki_exclude_categories="(?i)шаблоны", wiki_prefetch_articles=10)
        self.session = Mock()
        self.session.allowed.return_value = True

    def page(self, articles=(), children=(), more=""):
        def links(names):
            return "".join(f'<a href="/wiki/{name}">{name}</a>' for name in names)
        html = (f'<div id="mw-pages"><div class="mw-category-group">{links(articles)}</div>{more}</div>'
                f'<div id="mw-subcategories"><div class="mw-category-group">'
                f'{links("Категория:" + name for name in children)}</div></div>'
                '<a href="/wiki/Меню">Меню</a>')
        return Mock(status_code=200, content=html.encode())

    def collect(self, *pages, known=(), **options):
        self.session.get.side_effect = pages
        urls = crawler.wikipedia_category_urls(self.source, self.session, known, **options)
        return [crawler.unquote(url).split("/wiki/")[1] for url in urls]

    def test_category_tree(self):
        root = self.page(["Армия", "Файл:Карта", "Категория:Техника"], ["Сражения", "Шаблоны"])
        child = self.page(["Армия", "Бородино"], ["Войны", "Сражения"])
        self.assertEqual(self.collect(root, child), ["Армия", "Бородино"])
        self.assertEqual(self.session.get.call_count, 2)

    def test_depth_and_pagination(self):
        self.source["wiki_depth"] = 0
        more = '<a href="/wiki/Категория:Войны?pagefrom=Б">Далее</a>'
        root = self.page(["Армия"], ["Сражения"], more)
        self.assertEqual(self.collect(root, self.page(["Битва"], more=more)), ["Армия", "Битва"])

    def test_only_new_addresses_count(self):
        self.source["wiki_prefetch_articles"] = 1
        known = ["https://ru.wikipedia.org/wiki/Армия"]
        self.assertEqual(self.collect(self.page(["Армия", "Флот", "Танк"]), known=known), ["Флот"])

    def test_category_robots_denied(self):
        self.session.allowed.return_value = False
        self.assertEqual(self.collect(), [])
        self.session.get.assert_not_called()

    def test_preview_page_limit(self):
        self.assertEqual(self.collect(self.page(["Флот"], ["Оружие"]), page_limit=1), ["Флот"])

    def test_category_urls_enter_queue(self):
        self.session.get.return_value = self.page(["Армия", "Флот"])
        config = {"logic": {"sources": [self.source]}}
        urls = crawler.collect_urls(config, self.session, ["https://ru.wikipedia.org/wiki/Армия"])
        self.assertEqual([(crawler.unquote(url), source) for url, source in urls],
                         [("https://ru.wikipedia.org/wiki/Флот", "Википедия")])


if __name__ == "__main__":
    unittest.main()
