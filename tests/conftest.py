import os

# The shipped default is lenient (only objective problems stop a build). The older tests exercise each
# opinionated rule on its own, so they run in strict mode; tests/test_simple_mode.py covers the default.
os.environ.setdefault("TPT_STRICT_CHECKS", "1")
