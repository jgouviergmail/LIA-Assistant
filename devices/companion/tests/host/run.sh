#!/bin/sh
# Builds and runs the host tests of the companion firmware, inside the host image.
#
# Each test file names the source directories it needs on its first lines (one line or more,
# each within the code's 100 columns):
#     /* sources: components/eyes_core/src components/inputs/src */
#     /* sources: components/json_lite/src */
# Every *.c of those directories is compiled with the test; their sibling include/ directories
# are added to the include path. Usage: run.sh [test_name ...]
set -eu

src=/src
out=/tmp/companion-tests
mkdir -p "$out"

# Undefined behaviour (an index out of its array, an overflow, a shift too far) stops the test on
# the spot: trapped, no runtime library needed (the image's libc is musl).
flags="-std=c11 -O2 -g -Wall -Wextra -Werror -Wshadow -Wdouble-promotion -Wfloat-conversion \
-fsingle-precision-constant -fsanitize=undefined -fsanitize-undefined-trap-on-error \
-D_POSIX_C_SOURCE=200809L -DHOST_FIXTURES_DIR=\"$src/tests/host/fixtures\""

if [ "$#" -gt 0 ]; then
    tests=""
    for name in "$@"; do
        tests="$tests $src/tests/host/$name.c"
    done
else
    tests=$(ls "$src"/tests/host/test_*.c)
fi

status=0
count=0
for test in $tests; do
    name=$(basename "$test" .c)
    dirs=$(sed -n '1,4s|^/\* sources: \(.*\) \*/$|\1|p' "$test" | tr '\n' ' ')
    sources=""
    includes="-I$src/tests/host -I$src/config"
    for dir in $dirs; do
        sources="$sources $(ls "$src/$dir"/*.c)"
        includes="$includes -I$src/$dir -I$src/$(dirname "$dir")/include"
    done
    # shellcheck disable=SC2086
    if gcc $flags $includes "$test" $sources -lm -o "$out/$name"; then
        "$out/$name" || status=1
    else
        echo "BUILD FAILED: $name"
        status=1
    fi
    count=$((count + 1))
done

if [ "$status" -eq 0 ]; then
    echo "ALL PASSED ($count test files)"
else
    echo "FAILED"
fi
exit "$status"
