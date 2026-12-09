"""Entry point for ``python -m beancount_gocardless``."""

from beancount_openbanking.cli import gocardless_main

if __name__ == "__main__":
    raise SystemExit(gocardless_main())
