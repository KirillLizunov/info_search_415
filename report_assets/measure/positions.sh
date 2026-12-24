#!/bin/bash
set -eu
mkdir -p build measure
g++ -std=c++17 -O2 -I. "$(dirname "$0")/position_bench.cpp" src/ir/{engine,extensions,skips,query_normalizer}.cpp lab03/funcs/tokenizer.cpp lab04/funcs/stemmer.cpp -o build/position_bench
build/position_bench "${1:-data/advanced/positions.ir}" > measure/position_bench.json
cat measure/position_bench.json
