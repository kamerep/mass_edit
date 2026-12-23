#!/usr/bin/env bash
# Run the checks of an Odoo Runbot build, then the Bruno webhook tests.
#
#   ODOO_BIN=/path/to/odoo-bin ci/runbot.sh
#
# PostgreSQL is reached through the usual PGHOST, PGPORT, PGUSER and PGPASSWORD
# variables. PYTHON, BRU, ADDONS_PATH and BASE_PORT can be set as well.
# Databases get a unique name and are dropped at the end.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ODOO_BIN=${ODOO_BIN:?Set ODOO_BIN to the path of odoo-bin}
PYTHON=${PYTHON:-python3}
BRU=${BRU:-bru}
ODOO_DIR=$(dirname "$ODOO_BIN")
ADDONS_PATH=${ADDONS_PATH:-$ODOO_DIR/odoo/addons,$ODOO_DIR/addons},$ROOT
BASE_PORT=${BASE_PORT:-8180}
MODULE=server_action_mass_edit
RESULTS=$ROOT/ci-results
PREFIX=mass_edit_ci_$$
WORK=$(mktemp -d)
PIDS=()
export PYTHONDONTWRITEBYTECODE=1

cleanup() {
    [ ${#PIDS[@]} -eq 0 ] || kill "${PIDS[@]}" 2>/dev/null
    wait
    for build in demo nodemo hook; do
        dropdb --if-exists --force "${PREFIX}_$build" 2>/dev/null
    done
    rm -rf "$WORK"
}
trap cleanup EXIT

mkdir -p "$RESULTS"
rm -f "$RESULTS"/{demo,nodemo,hook,server,receiver}.log "$RESULTS"/bruno.{log,html,xml}

for offset in 0 1 2 3 4 5 6 7; do
    if (exec 3<>"/dev/tcp/127.0.0.1/$((BASE_PORT + offset))") 2>/dev/null; then
        echo "Port $((BASE_PORT + offset)) is in use: set BASE_PORT" >&2
        exit 2
    fi
done

# odoo <build> <port offset> [options]
odoo() {
    local build=$1 port=$((BASE_PORT + $2))
    shift 2
    "$PYTHON" "$ODOO_BIN" -c /dev/null -d "${PREFIX}_$build" \
        --db-filter "^${PREFIX}_$build\$" --addons-path "$ADDONS_PATH" \
        --data-dir "$WORK/data_$build" --http-interface 127.0.0.1 \
        --http-port "$port" --gevent-port $((port + 1)) --max-cron-threads 0 "$@"
}

# Install then upgrade with the tests, as in the Runbot builds
build_tests() {
    local build=$1 offset=$2
    shift 2
    odoo "$build" "$offset" -i $MODULE --test-tags /$MODULE --stop-after-init "$@" &&
        odoo "$build" "$offset" -u $MODULE --test-tags /$MODULE --stop-after-init
}

# Runbot also fails a build on warnings, and a run without tests proves nothing
check_tests() {
    local log=$RESULTS/$1.log
    ! grep -E ' (WARNING|ERROR|CRITICAL) |^Traceback' "$log" &&
        [ "$(grep -cE ' 0 failed, 0 error\(s\) of [1-9][0-9]* tests' "$log")" -eq 2 ]
}

webhook_tests() {
    local receiver=$((BASE_PORT + 7)) url=http://127.0.0.1:$((BASE_PORT + 4))
    export RECEIVER_URL=http://127.0.0.1:$receiver/odoo VARS_FILE=$WORK/vars.json
    odoo hook 4 -i $MODULE,base_automation,contacts --stop-after-init \
        >"$RESULTS/hook.log" 2>&1 || return 1
    "$PYTHON" "$ODOO_BIN" shell -c /dev/null -d "${PREFIX}_hook" --no-http \
        --addons-path "$ADDONS_PATH" --data-dir "$WORK/data_hook" \
        <"$ROOT/ci/webhook_setup.py" >>"$RESULTS/hook.log" 2>&1
    [ -s "$VARS_FILE" ] || return 1

    "$PYTHON" "$ROOT/ci/webhook_receiver.py" "$receiver" >"$RESULTS/receiver.log" 2>&1 &
    PIDS+=($!)
    # exec, so that the PID is the one of Odoo and not of a subshell
    (
        exec "$PYTHON" "$ODOO_BIN" -c /dev/null -d "${PREFIX}_hook" \
            --db-filter "^${PREFIX}_hook\$" --addons-path "$ADDONS_PATH" \
            --data-dir "$WORK/data_hook" --http-interface 127.0.0.1 \
            --http-port $((BASE_PORT + 4)) --gevent-port $((BASE_PORT + 5)) \
            --max-cron-threads 0
    ) >"$RESULTS/server.log" 2>&1 &
    PIDS+=($!)
    for _ in $(seq 60); do
        curl -fsS -o /dev/null "$url/web/health" 2>/dev/null && break
        sleep 0.5
    done

    local vars=()
    while IFS= read -r pair; do
        vars+=(--env-var "$pair")
    done < <("$PYTHON" -c 'import json, sys
for item in json.load(open(sys.argv[1])).items(): print("%s=%s" % item)' "$VARS_FILE")
    # admin/admin is the default account of the throwaway database
    (cd "$ROOT/bruno" && "$BRU" run --env local "${vars[@]}" \
        --env-var base_url="$url" --env-var receiver_url="http://127.0.0.1:$receiver" \
        --env-var database="${PREFIX}_hook" --env-var password=admin \
        --reporter-html "$RESULTS/bruno.html" --reporter-junit "$RESULTS/bruno.xml" \
        --reporter-skip-all-headers) 2>&1 | tee "$RESULTS/bruno.log"
}

build_tests demo 0 --with-demo >"$RESULTS/demo.log" 2>&1 &
demo=$!
build_tests nodemo 2 >"$RESULTS/nodemo.log" 2>&1 &
nodemo=$!
webhook_tests
webhooks=$?
wait $demo
demo=$?
wait $nodemo
nodemo=$?

status=0
report() {
    if [ "$2" -eq 0 ]; then echo "PASS  $1"; else echo "FAIL  $1"; status=1; fi
}
echo
check_tests demo && [ $demo -eq 0 ]
report "install, upgrade and tests with demo data" $?
check_tests nodemo && [ $nodemo -eq 0 ]
report "install, upgrade and tests without demo data" $?
report "Bruno webhooks" $webhooks
echo "Logs: $RESULTS"
exit $status
