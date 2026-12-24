"""Проверка настроек задержки основного робота без сети и PostgreSQL."""
import tempfile
import unittest
from pathlib import Path

from src.config import load_config


class CrawlerConfigTests(unittest.TestCase):
    def read_logic(self, settings):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.yaml"
            path.write_text("db: {}\nlogic:\n  " + settings, encoding="utf-8")
            return load_config(path)["logic"]

    def test_domain_delays(self):
        logic = self.read_logic("delay_seconds: 0.5\n  domain_delays: {topwar.ru: 1.5}")
        self.assertEqual(logic["domain_delays"]["topwar.ru"], 1.5)
        self.assertEqual(logic["delay_seconds"], 0.5)

    def test_invalid_delays(self):
        for settings in ["delay_seconds: -1", "domain_delays: [1, 2]",
                         "domain_delays: {topwar.ru: .nan}", "delay_seconds: true"]:
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                self.read_logic(settings)

    def test_invalid_wiki_settings(self):
        for setting in ["wiki_categories: []", "wiki_categories: Войны", "wiki_depth: -1",
                        "wiki_prefetch_articles: 0", "wiki_exclude_categories: '['"]:
            with self.subTest(setting=setting), self.assertRaises(ValueError):
                self.read_logic("sources:\n    - domain: ru.wikipedia.org\n      " + setting)
