#!/bin/bash
set -eu
mkdir -p measure build
g++ -std=c++17 -O2 -I. "$(dirname "$0")/tokens.cpp" src/ir/{engine,extensions,skips,query_normalizer}.cpp lab03/funcs/tokenizer.cpp lab04/funcs/stemmer.cpp -o build/token_time
build/token_time >measure/token_time.csv
cat measure/token_time.csv
