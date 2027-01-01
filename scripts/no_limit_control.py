"""Control for max_tokens_test.py: the same runner and reply log, without a reply length limit.

Usage: python no_limit_control.py <replies.jsonl> [benchmark_runner.py options]
"""
import sys

log, options = sys.argv[1], sys.argv[2:]
sys.argv = ["max_tokens_test.py", "0", log]
import max_tokens_test

max_tokens_test.MAX_TOKENS = None  # None sends no limit, as in the baseline
sys.argv = ["benchmark_runner.py", *options]
max_tokens_test.benchmark_runner.main()
