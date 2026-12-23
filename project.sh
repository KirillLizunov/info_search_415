#!/bin/sh
set -eu
cd "$(dirname "$0")"
action=${1:-status}
if [ "$#" -gt 0 ]; then shift; fi
python=.venv/bin/python
if [ ! -x "$python" ]; then
    echo 'Создайте venv и установите зависимости по README.md.' >&2
    exit 1
fi
case "$action" in
    status) exec "$python" tools/project_status.py "$@" ;;
    build) exec "$python" -m tools.project.build "$@" ;;
    tests) exec "$python" -m tools.project.tests "$@" ;;
    export) exec "$python" lab03/export_texts.py --stream "$@" ;;
    rebuild) exec "$python" -m tools.project.pipeline "$@" ;;
    upgrade) exec "$python" -m tools.project.upgrade "$@" ;;
    search) exec "$python" lab08/search.py "$@" ;;
    web) exec "$python" lab08/web.py "$@" ;;
    stats) exec "$python" lab01/analyze_corpus.py "${1:-config.yaml}" ;;
    collect) exec "$python" lab02/crawler.py config.yaml "$@" ;;
    *) echo 'Команды: status build tests export rebuild upgrade search web stats collect' >&2; exit 2 ;;
esac
