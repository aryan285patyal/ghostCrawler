"""A web page that watches the real mouse and confirms that Actions did what was asked."""

from ghostcrawler.bench.page import BenchError
from ghostcrawler.bench.run import BenchReport, CheckReport, run_bench

__all__ = ["BenchError", "BenchReport", "CheckReport", "run_bench"]
