#!/bin/sh
# Starts a hook with whichever Python this machine has: sh hooks/run.sh claude/outward_guard.py
# Both agents' settings call it as a git alias, because git brings its own sh to Windows. So one command works from sh,
# Git Bash and PowerShell. A python3 that does not run, such as the Microsoft Store's stand-in, is passed over.
unset GIT_DIR GIT_WORK_TREE GIT_PREFIX
for py in python3 "py -3" python; do
  if $py -c 'import sys; sys.exit(sys.version_info < (3, 9))' </dev/null >/dev/null 2>&1; then exec $py "${0%/*}/$1"; fi
done
echo "Program OS needs Python 3.9 or later, and none was found, so hooks/$1 did not run. Install it from python.org." >&2
case $1 in
  claude/outward_guard.py|copilot/guard.py) exit 2;;      # nothing goes out unchecked
esac
exit 1
