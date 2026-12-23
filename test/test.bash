#!/bin/bash
# SPDX-FileCopyrightText: 2026 Riichi828
# SPDX-License-Identifier: BSD-3-Clause

export PYTHONUNBUFFERED=1
export RCUTILS_LOGGING_BUFFERED_STREAM=0

dir=~
[ "${1:-}" != "" ] && dir="$1"

res=0
ng () {
    echo "NG: ${1}行目で失敗しました (${2:-})"
    res=1
}

# 手元の別ノードと混ざらないようにドメインを分離し、Python出力を即時フラッシュする
export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-42}"
export PYTHONUNBUFFERED=1

source /opt/ros/jazzy/setup.bash
if [ ! -f "$dir/ros2_ws/install/setup.bash" ]; then
    echo "Error: $dir/ros2_ws/install/setup.bash not found."
    exit 1
fi
source "$dir/ros2_ws/install/setup.bash"

TMPDIR_TEST=$(mktemp -d)
PIDS=()

stop_bg () {
    local pid="$1"
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
        kill -INT -- "-$pid" 2>/dev/null || true
        sleep 0.5
        if kill -0 "$pid" 2>/dev/null; then
            kill -TERM -- "-$pid" 2>/dev/null || true
            sleep 0.5
        fi
        if kill -0 "$pid" 2>/dev/null; then
            kill -KILL -- "-$pid" 2>/dev/null || true
        fi
        wait "$pid" 2>/dev/null || true
    fi
}

cleanup () {
    for pid in "${PIDS[@]}"; do
        stop_bg "$pid"
    done
    rm -rf "$TMPDIR_TEST"
}
trap cleanup EXIT

wait_log_from () {
    local file="$1"
    local start_line="$2"
    local pattern="$3"
    local max_sec="${4:-10}"
    local max_i=$((max_sec * 5))
    local i
    for ((i=0; i<max_i; i++)); do
        if [ -f "$file" ] && tail -n +"$((start_line + 1))" "$file" | grep -Eq "$pattern"; then
            return 0
        fi
        sleep 0.2
    done
    return 1
}

get_linear_x () {
    timeout 5 ros2 topic echo --once /cmd_vel_out 2>/dev/null \
        | awk '/^linear:/{f=1; next} /^angular:/{f=0} f && $1=="x:"{print $2; exit}'
}

is_zero_float () {
    echo "$1" | grep -Eq '^-?0(\.0+)?$'
}

LAUNCH_LOG="$TMPDIR_TEST/launch.log"
STATE_LOG="$TMPDIR_TEST/state.log"
CMD_LOG="$TMPDIR_TEST/cmd.log"

setsid ros2 launch mood_broker mood_broker.launch.py \
    personality:=balanced \
    fatigue_gain:=50.0 \
    caution_gain:=50.0 \
    boredom_gain:=30.0 \
    cmd_timeout_sec:=0.8 > "$LAUNCH_LOG" 2>&1 &
LAUNCH_PID=$!
PIDS+=("$LAUNCH_PID")

setsid ros2 topic echo --full-length /mood/state std_msgs/msg/String > "$STATE_LOG" 2>&1 &
ECHO_PID=$!
PIDS+=("$ECHO_PID")

# 1. 起動と初期配信
wait_log_from "$STATE_LOG" 0 'personality=balanced' 15 \
    || ng "$LINENO" "initial /mood/state not received"

# 2. 放置で BORED
wait_log_from "$STATE_LOG" 0 'mode=BORED' 10 \
    || ng "$LINENO" "did not transition to BORED"

# 3. /mood/reset -> /mood/praise で ENERGETIC
RESET_OUT=$(timeout 10 ros2 service call /mood/reset std_srvs/srv/Trigger "{}" 2>&1)
echo "$RESET_OUT" | grep -q 'success=True' \
    || ng "$LINENO" "/mood/reset failed: $RESET_OUT"

START_LINE=$(wc -l < "$STATE_LOG")
PRAISE_OUT=$(timeout 10 ros2 service call /mood/praise std_srvs/srv/Trigger "{}" 2>&1)
echo "$PRAISE_OUT" | grep -q 'success=True' \
    || ng "$LINENO" "/mood/praise failed: $PRAISE_OUT"

wait_log_from "$STATE_LOG" "$START_LINE" 'mode=ENERGETIC' 8 \
    || ng "$LINENO" "did not transition to ENERGETIC after praise"

# 4. 負の速度で TIRED -> EXHAUSTED と出力クランプ
timeout 10 ros2 service call /mood/reset std_srvs/srv/Trigger "{}" > /dev/null 2>&1
START_LINE=$(wc -l < "$STATE_LOG")

setsid ros2 topic echo /cmd_vel_out > "$CMD_LOG" 2>&1 &
CMD_ECHO_PID=$!
PIDS+=("$CMD_ECHO_PID")

setsid ros2 topic pub -r 10 /cmd_vel_in geometry_msgs/msg/Twist \
    "{linear: {x: -0.6}}" > /dev/null 2>&1 &
PUB_PID=$!
PIDS+=("$PUB_PID")

wait_log_from "$STATE_LOG" "$START_LINE" 'mode=TIRED' 10 \
    || ng "$LINENO" "did not transition to TIRED"

wait_log_from "$STATE_LOG" "$START_LINE" 'mode=EXHAUSTED scale=0\.00' 10 \
    || ng "$LINENO" "did not transition to EXHAUSTED"

# 減速中に負の符号が維持されていたか確認
if ! awk '/^linear:/{f=1; next} /^angular:/{f=0} f && $1=="x:"{print $2}' "$CMD_LOG" \
    | grep -Eq '^-0\.[1-9]'; then
    ng "$LINENO" "negative linear.x was not preserved during motion"
fi

# 入力を流し続けたまま /cmd_vel_out が 0.0（または -0.0）に止まるか確認
sleep 0.4
CLAMPED_X=$(get_linear_x)
if ! is_zero_float "$CLAMPED_X"; then
    ng "$LINENO" "linear.x not clamped to 0.0 while EXHAUSTED (got: '$CLAMPED_X')"
fi

stop_bg "$PUB_PID"
stop_bg "$CMD_ECHO_PID"

# 5. /mood/rest で EXHAUSTED 解除
REST_OUT=$(timeout 10 ros2 service call /mood/rest std_srvs/srv/Trigger "{}" 2>&1)
echo "$REST_OUT" | grep -q 'success=True' \
    || ng "$LINENO" "/mood/rest failed: $REST_OUT"
echo "$REST_OUT" | grep -q 'exhausted=False' \
    || ng "$LINENO" "/mood/rest did not clear exhausted: $REST_OUT"

# 6. 急操作で CAUTIOUS
timeout 10 ros2 service call /mood/reset std_srvs/srv/Trigger "{}" > /dev/null 2>&1
START_LINE=$(wc -l < "$STATE_LOG")

setsid ros2 topic pub -r 10 /cmd_vel_in geometry_msgs/msg/Twist \
    "{linear: {x: 2.0}}" > /dev/null 2>&1 &
PUB_PID=$!
PIDS+=("$PUB_PID")

wait_log_from "$STATE_LOG" "$START_LINE" 'mode=CAUTIOUS scale=0\.40' 10 \
    || ng "$LINENO" "did not transition to CAUTIOUS"

stop_bg "$PUB_PID"

# 7. NaN 入力でクラッシュせず安全停止
timeout 10 ros2 service call /mood/reset std_srvs/srv/Trigger "{}" > /dev/null 2>&1
START_LINE=$(wc -l < "$STATE_LOG")

timeout 3 ros2 topic pub -r 10 /cmd_vel_in geometry_msgs/msg/Twist \
    "{linear: {x: .nan}}" > /dev/null 2>&1 || true

wait_log_from "$LAUNCH_LOG" 0 'Received non-finite cmd_vel' 8 \
    || ng "$LINENO" "non-finite warning not logged"

kill -0 "$LAUNCH_PID" 2>/dev/null \
    || ng "$LINENO" "node crashed after NaN input"

sleep 0.6
if tail -n +"$((START_LINE + 1))" "$STATE_LOG" | grep -Eqi '=(nan|inf|-inf)'; then
    ng "$LINENO" "non-finite value leaked into /mood/state"
fi

SAFE_X=$(get_linear_x)
if ! is_zero_float "$SAFE_X"; then
    ng "$LINENO" "linear.x not stopped safely after NaN (got: '$SAFE_X')"
fi

stop_bg "$ECHO_PID"
stop_bg "$LAUNCH_PID"

INVALID_LOG="$TMPDIR_TEST/invalid.log"
INVALID_STATE_LOG="$TMPDIR_TEST/invalid_state.log"

sleep 0.5
setsid ros2 run mood_broker mood_broker --ros-args \
    -p personality:=unknown \
    -p timer_period_sec:=-1.0 \
    -p fatigue_gain:=-5.0 \
    -p exhaust_threshold:=150.0 \
    -p recover_threshold:=99.0 > "$INVALID_LOG" 2>&1 &
INVALID_PID=$!
PIDS+=("$INVALID_PID")

setsid ros2 topic echo --full-length /mood/state std_msgs/msg/String > "$INVALID_STATE_LOG" 2>&1 &
INVALID_ECHO_PID=$!
PIDS+=("$INVALID_ECHO_PID")

wait_log_from "$INVALID_STATE_LOG" 0 'personality=balanced' 15 \
    || ng "$LINENO" "invalid param node did not fall back to balanced"

grep -q 'Unknown personality' "$INVALID_LOG" \
    || ng "$LINENO" "Unknown personality warning missing"
grep -q 'Out-of-range parameter' "$INVALID_LOG" \
    || ng "$LINENO" "Out-of-range parameter warning missing"
grep -q 'recover_threshold' "$INVALID_LOG" \
    || ng "$LINENO" "recover_threshold warning missing"

stop_bg "$INVALID_ECHO_PID"
stop_bg "$INVALID_PID"

if [ "$res" -ne 0 ]; then
    echo "--- launch.log ---"
    cat "$LAUNCH_LOG"
    echo "--- state.log (tail) ---"
    tail -n 30 "$STATE_LOG"
    echo "--- invalid.log ---"
    cat "$INVALID_LOG"
else
    echo "OK: all tests passed."
fi

exit "$res"
