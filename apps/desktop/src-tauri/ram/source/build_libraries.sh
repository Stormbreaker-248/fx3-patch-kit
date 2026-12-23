#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work.
# Builds the three libraries of battpct_inside_fx3_v1 from the FX3 kit's helper readcheck.c, with that kit's flags.
# usage: PY=<python with ziglang 0.13.0> build_libraries.sh <kit's helper folder> <folder to write to>
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
command -v cygpath >/dev/null && HERE="$(cygpath -m "$HERE")"
for P in "i36 36" "i37 37" "i38 38"; do
  set -- "$1" "$2" $P
  "${PY:-python3}" -m ziglang cc -target aarch64-linux-gnu -std=gnu11 -O1 -Wall -Wextra -Werror -fPIC -shared -nostdlib -ffreestanding \
    -fno-stack-protector -fno-builtin -fno-asynchronous-unwind-tables -Wl,-soname,libJit.so -Wl,--no-undefined -Wl,-z,now -g0 -s \
    -Wl,-z,max-page-size=4096 -DLEVEL=$4 "-DPB_H=\"$HERE/expected_pb_battpct_inside_fx3_v1.h\"" "$1/readcheck.c" -o "$2/libJit_fx3_$3.so"
  sha256sum "$2/libJit_fx3_$3.so"
done
