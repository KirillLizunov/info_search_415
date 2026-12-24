#!/bin/bash
# Профили трех отдельных исполняемых файлов с общим набором объектов ядра.
set -eu
mkdir -p build/coverage measure
dir="$PWD/build/coverage"
export LLVM_PROFILE_FILE="$dir/%m-%p.profraw"
opts=(-std=c++17 -O0 -fprofile-instr-generate -fcoverage-mapping)
common=(src/ir/engine.cpp src/ir/extensions.cpp src/ir/skips.cpp src/ir/query_normalizer.cpp lab03/funcs/tokenizer.cpp lab04/funcs/stemmer.cpp)
objects=()
for f in "${common[@]}"; do
  obj="$dir/$(basename "$f").o"
  clang++ "${opts[@]}" -c "$f" -o "$obj"
  objects+=("$obj")
done
flag=(-std=c++17 -O0 -fprofile-instr-generate -fcoverage-mapping)
clang++ "${flag[@]}" tests_lr3_4/unit/*.cpp "$dir/tokenizer.cpp.o" "$dir/stemmer.cpp.o" -o "$dir/lang"
clang++ "${flag[@]}" tests_lr7_13/unit.cpp "${objects[@]}" -o "$dir/search"
clang++ "${flag[@]}" tests_lr7_13/extensions.cpp "${objects[@]}" -o "$dir/ext"
"$dir/lang" > "$dir/lang.txt"
"$dir/search" > "$dir/search.txt"
"$dir/ext" > "$dir/ext.txt"
xcrun llvm-profdata merge -sparse "$dir"/*.profraw -o "$dir/profiles.profdata"
xcrun llvm-cov report "$dir/lang" -object "$dir/search" -object "$dir/ext" -instr-profile="$dir/profiles.profdata" "${common[@]}" src/ir/base.h > measure/coverage.txt
cat measure/coverage.txt
