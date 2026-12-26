#!/usr/bin/env bash
# verify.sh - bc16's answer to the shared grind gate (the shared verify.sh execs this file when it is executable).
#
# Prints progress to stdout, the full transcript to a log file, and ends with exactly one line:
#
#   VERDICT: PASS|FAIL(build)|FAIL(tests)|FAIL(grep)|ENV(<reason>)|UNSUPPORTED — <details> — log: <path>
#
# Exit codes: 0 PASS, 1 FAIL(*), 2 ENV(*), 3 UNSUPPORTED / usage error.
#
# Usage: scripts/verify.sh --repo <dir> [--scope build|full|impacted|<test module> ...] [--grep-file <file>]
#                          [--log <file>] [--step-timeout <minutes>] [--no-kill]
#   --scope build      the pipeline build (buildos, buildtools, buildapps, makedisc) and a syntax check of every
#                      tracked Python file; no tests.
#   --scope full | impacted | none
#                      run_tests.py --group unit, then --group e2e --changed origin/master --tier quick.
#                      Never the full suite.
#   --scope <module>  (repeatable) those test modules only, a path (src/tests/test_x.py) or a dotted name
#                      (tests.test_x, test_x); e2e modules run through run_tests.py --module, the others
#                      with unittest from the directory of their suite.
#   --grep-file       one ERE per line; plain line = must NOT match tracked files, "+<ere>" = MUST match,
#                     blank lines and lines starting with "#" are ignored.
#   --no-kill         skip killing leftover processes running inside the repo.
#
# Environment overrides (used by the tests, so that no real build or suite runs):
#   BC16_VERIFY_PYTHON     interpreter (default python3)
#   BC16_VERIFY_BUILD      build command, run with bash -c in src/ (default the pipeline above)
#   BC16_VERIFY_RUN_TESTS  command replacing "<python> run_tests.py", run in the repo root
#   BC16_VERIFY_UNITTEST   command replacing "<python> -m unittest", run in the suite directory

set -u

REPO=""
SCOPE=()
GREP_FILE=""
LOG=""
STEP_TIMEOUT=25
KILL=1

need_value() {
  if [ $# -lt 2 ]; then echo "VERDICT: UNSUPPORTED — option $1 needs a value — log: none"; exit 3; fi
}

while [ $# -gt 0 ]; do
  case "$1" in
    --repo) need_value "$@"; REPO="${2:-}"; shift 2 ;;
    --scope) need_value "$@"; SCOPE+=("${2:-}"); shift 2 ;;
    --grep-file) need_value "$@"; GREP_FILE="${2:-}"; shift 2 ;;
    --log) need_value "$@"; LOG="${2:-}"; shift 2 ;;
    --step-timeout) need_value "$@"; STEP_TIMEOUT="${2:-}"; shift 2 ;;
    --no-kill) KILL=0; shift ;;
    *) echo "VERDICT: UNSUPPORTED — unknown argument: $1 — log: none"; exit 3 ;;
  esac
done

if [ -z "$REPO" ] || [ ! -d "$REPO" ]; then
  echo "VERDICT: UNSUPPORTED — --repo <dir> is required and must exist — log: none"
  exit 3
fi
REPO="$(cd "$REPO" && pwd)"
case "$STEP_TIMEOUT" in ''|*[!0-9]*) echo "VERDICT: UNSUPPORTED — --step-timeout needs whole minutes — log: none"; exit 3 ;; esac

PY="${BC16_VERIFY_PYTHON:-python3}"
TMP_BASE="${TMPDIR:-${TEMP:-/tmp}}"
[ -n "$LOG" ] || LOG="$(mktemp "$TMP_BASE/grind-verify-$(date +%Y%m%d-%H%M%S)-XXXXXX.log" 2>/dev/null)"
: > "$LOG" 2>/dev/null || { echo "VERDICT: UNSUPPORTED — cannot write the log file — log: none"; exit 3; }
[ ${#SCOPE[@]} -gt 0 ] || SCOPE=(impacted)

verdict() {
  # verdict <code> <exit> <details>
  echo "VERDICT: $1 — $3 — log: $LOG"
  exit "$2"
}

# run <label> <dir> <cmd...>: a step with a timeout, transcript to the log, returns the command's status.
run() {
  local label="$1" dir="$2"; shift 2
  echo "== $label: $*" | tee -a "$LOG"
  local start rc
  start=$(date +%s)
  if command -v timeout >/dev/null 2>&1; then
    (cd "$dir" && timeout "$((STEP_TIMEOUT * 60))" "$@") </dev/null >>"$LOG" 2>&1; rc=$?
  else
    (cd "$dir" && "$@") </dev/null >>"$LOG" 2>&1; rc=$?
  fi
  echo "== $label: exit $rc after $(( $(date +%s) - start ))s" | tee -a "$LOG"
  [ $rc -eq 124 ] && echo "== $label: TIMED OUT after ${STEP_TIMEOUT}m" | tee -a "$LOG"
  return $rc
}

excerpt() {
  tail -n +"$1" "$LOG" | grep -iE "error|fail|assert|expected|exception|traceback" | head -n 40
}

log_lines() { wc -l < "$LOG"; }

env_reason() {
  local t; t="$(tail -n 200 "$LOG")"
  case "$t" in
    *ENOSPC*|*"No space left"*) echo "ENOSPC (disk full)" ;;
    *EBUSY*) echo "EBUSY" ;;
    *"TIMED OUT"*) echo "step timeout" ;;
    *"parsy is not installed"*|*"No module named 'parsy'"*) echo "parsy missing" ;;
    *) ;;
  esac
}

kill_leftovers() {
  [ $KILL -eq 1 ] && [ -d /proc/self/cwd ] || return 0
  local keep=" $$ " p=$$ pid cwd name killed="" d
  while [ -n "$p" ] && [ "$p" != "0" ] && [ "$p" != "1" ]; do
    p="$(awk '/^PPid:/{print $2}' "/proc/$p/status" 2>/dev/null)"; keep="$keep$p "
  done
  for d in /proc/[0-9]*; do
    pid="${d#/proc/}"
    case "$keep" in *" $pid "*) continue ;; esac
    cwd="$(readlink "$d/cwd" 2>/dev/null)" || continue
    case "$cwd" in "$REPO"|"$REPO"/*) ;; *) continue ;; esac
    name="$(cat "$d/comm" 2>/dev/null)"
    case "$name" in node|npm|npx|vite|vitest|dotnet|sleep|chrome*|chromium*)
      kill "$pid" 2>/dev/null && killed="$killed $name($pid)" ;;
    esac
  done
  [ -n "$killed" ] && echo "== killed leftover processes:$killed" | tee -a "$LOG"
  return 0
}

check_patterns() {
  [ -n "$GREP_FILE" ] || return 0
  [ -f "$GREP_FILE" ] || { echo "== grep file not found: $GREP_FILE" | tee -a "$LOG"; return 1; }
  local bad=0 line pat
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    case "$line" in ''|'#'*) continue ;; esac
    if [ "${line#+}" != "$line" ]; then
      pat="${line#+}"
      if ! git -C "$REPO" grep -qE -- "$pat" -- . ':!*.lock' ':!package-lock.json' ':!docs/specs/**' 2>/dev/null; then
        echo "required pattern missing: $pat" | tee -a "$LOG"; bad=1
      fi
    else
      if git -C "$REPO" grep -nE -- "$line" -- . ':!*.lock' ':!package-lock.json' ':!docs/specs/**' >>"$LOG" 2>&1; then
        echo "forbidden pattern found: $line" | tee -a "$LOG"; bad=1
      fi
    fi
  done < "$GREP_FILE"
  return $bad
}

test_counts() {
  local ran status
  ran="$(grep -E "^Ran [0-9]+ tests?" "$LOG" | tail -n 3 | paste -sd ';' -)"
  status="$(grep -E "^(OK|FAILED)" "$LOG" | tail -n 3 | paste -sd ';' -)"
  [ -n "$ran$status" ] && echo "$ran ${status}" || echo "counts not detected"
}

# split_command <string>: word-split a command override into the global CMD array.
split_command() { read -r -a CMD <<< "$1"; }

run_tests_py() {
  # run_tests_py <label> <args...>
  local label="$1"; shift
  if [ -n "${BC16_VERIFY_RUN_TESTS:-}" ]; then split_command "$BC16_VERIFY_RUN_TESTS"; else CMD=("$PY" run_tests.py); fi
  run "$label" "$REPO" "${CMD[@]}" "$@"
}

unittest_run() {
  # unittest_run <dir> <module>
  if [ -n "${BC16_VERIFY_UNITTEST:-}" ]; then split_command "$BC16_VERIFY_UNITTEST"; else CMD=("$PY" -m unittest); fi
  run "tests $2" "$REPO/$1" "${CMD[@]}" "$2"
}

BUILD_PIPELINE='./buildos && ./buildtools && ./buildapps && ./makedisc'

syntax_check_script='
import subprocess, sys
import os
files = [n for n in subprocess.run(["git", "ls-files", "-z", "-co", "--exclude-standard", "--", "*.py"], capture_output=True, text=True, check=True).stdout.split("\0") if n and os.path.isfile(n)]
bad = 0
for name in files:
    try:
        with open(name, "rb") as handle:
            compile(handle.read(), name, "exec")
    except (SyntaxError, ValueError) as error:
        print("syntax error: %s: %s" % (name, error))
        bad = 1
sys.exit(bad)
'

verify_build() {
  local mark r
  mark=$(log_lines)
  run build "$REPO/src" bash -c "${BC16_VERIFY_BUILD:-$BUILD_PIPELINE}" || {
    r="$(env_reason)"; [ -n "$r" ] && verdict "ENV($r)" 2 "build"
    excerpt "$mark"; verdict "FAIL(build)" 1 "the pipeline build failed"; }
  mark=$(log_lines)
  run python-syntax "$REPO" "$PY" -c "$syntax_check_script" || {
    excerpt "$mark"; verdict "FAIL(build)" 1 "a Python file does not compile"; }
}

fail_tests() {
  # fail_tests <mark>
  local r; r="$(env_reason)"
  [ "$r" = "step timeout" ] && verdict "ENV($r)" 2 "tests"
  [ -n "$r" ] && verdict "ENV($r)" 2 "tests"
  excerpt "$1"; verdict "FAIL(tests)" 1 "$(test_counts)"
}

verify_impacted() {
  local mark
  git -C "$REPO" rev-parse --verify -q origin/master >/dev/null 2>&1 \
    || verdict "ENV(origin/master missing)" 2 "fetch origin master first"
  mark=$(log_lines)
  run_tests_py unit --group unit || fail_tests "$mark"
  mark=$(log_lines)
  run_tests_py e2e-changed --group e2e --changed origin/master --tier quick || fail_tests "$mark"
}

# resolve_module <scope value>: set MOD_KIND (e2e|unit), MOD_DIR (repo-relative cwd), MOD_NAME (module for that cwd).
resolve_module() {
  local value="$1" base file dir found=""
  base="${value%.py}"; base="${base##*/}"; base="${base##*.}"
  for dir in src/tests src/bc64/tests src/bc/tests src/bc81asmc/tests scripts/tests; do
    file="$REPO/$dir/$base.py"
    if [ -f "$file" ]; then
      # a path or a dotted name that names a directory must agree with where the file is
      case "$value" in
        */*) case "$value" in "$dir/"*|"./$dir/"*|"$REPO/$dir/"*) ;; *) continue ;; esac ;;
      esac
      found="$dir"; break
    fi
  done
  [ -n "$found" ] || return 1
  case "$found" in
    src/tests)
      case "$base" in
        test_e2e_*|test_bc64_smoke) MOD_KIND=e2e; MOD_DIR=src; MOD_NAME="tests.$base" ;;
        *) MOD_KIND=unit; MOD_DIR=src; MOD_NAME="tests.$base" ;;
      esac ;;
    src/bc64/tests) MOD_KIND=unit; MOD_DIR=src; MOD_NAME="bc64.tests.$base" ;;
    src/bc/tests) MOD_KIND=unit; MOD_DIR=src/bc; MOD_NAME="tests.$base" ;;
    src/bc81asmc/tests) MOD_KIND=unit; MOD_DIR=src/bc81asmc; MOD_NAME="tests.$base" ;;
    scripts/tests) MOD_KIND=unit; MOD_DIR=scripts; MOD_NAME="tests.$base" ;;
  esac
  return 0
}

verify_modules() {
  local value mark failed=0 e2e=()
  MOD_KIND=""; MOD_DIR=""; MOD_NAME=""
  for value in "${SCOPE[@]}"; do
    resolve_module "$value" || verdict "UNSUPPORTED" 3 "unknown scope or test module: $value"
  done
  mark=$(log_lines)
  for value in "${SCOPE[@]}"; do
    resolve_module "$value"
    if [ "$MOD_KIND" = e2e ]; then e2e+=("--module" "$MOD_NAME"); else
      unittest_run "$MOD_DIR" "$MOD_NAME" || failed=1
    fi
  done
  if [ ${#e2e[@]} -gt 0 ]; then
    run_tests_py e2e-modules --group e2e "${e2e[@]}" || failed=1
  fi
  [ $failed -eq 0 ] || fail_tests "$mark"
}

kill_leftovers

if ! "$PY" -c "import parsy" >/dev/null 2>&1; then
  verdict "ENV(parsy missing)" 2 "install it with: pip install -e ."
fi

if [ "${SCOPE[0]}" = build ] && [ ${#SCOPE[@]} -eq 1 ]; then
  verify_build
elif [ ${#SCOPE[@]} -eq 1 ] && { [ "${SCOPE[0]}" = full ] || [ "${SCOPE[0]}" = impacted ]; }; then
  verify_impacted
else
  verify_modules
fi

mark=$(log_lines)
check_patterns || { excerpt "$mark"; verdict "FAIL(grep)" 1 "pattern check failed"; }

kill_leftovers
verdict "PASS" 0 "$(test_counts)"
