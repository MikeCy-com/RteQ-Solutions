"""Pure offline regressions for security report acceptance."""
import json
import unittest
from security_scan_summary import evaluate


def counts(**changes):
    return {"info": 0, "low": 0, "moderate": 0, "high": 0, "critical": 0, **changes}


def yarn_report(**changes):
    return json.dumps({"type": "auditSummary", "data": {"vulnerabilities": counts(**changes)}})


def npm_report(**changes):
    return json.dumps({"auditReportVersion": 2, "metadata": {"vulnerabilities": counts(**changes)}})


def grype_report(*severities):
    return json.dumps({"descriptor": {"name": "grype"}, "matches": [
        {"vulnerability": {"severity": level}} for level in severities]})


class ScanSummaryTests(unittest.TestCase):
    def test_yarn_low_and_moderate_exit_mask_allowed(self):
        self.assertTrue(evaluate("yarn", yarn_report(low=1, moderate=2), 6)[0])

    def test_yarn_high_and_critical_block(self):
        self.assertFalse(evaluate("yarn", yarn_report(high=1), 8)[0])
        self.assertFalse(evaluate("yarn", yarn_report(critical=1), 16)[0])

    def test_yarn_clean_requires_success(self):
        self.assertTrue(evaluate("yarn", yarn_report(), 0)[0])
        self.assertFalse(evaluate("yarn", yarn_report(), 1)[0])

    def test_yarn_error_duplicate_or_missing_summary_block(self):
        for report in ("", yarn_report()+"\n"+yarn_report(),
                       yarn_report()+'\n{"type":"error"}'):
            self.assertFalse(evaluate("yarn", report, 0)[0])

    def test_npm_high_and_critical_block_even_if_exit_zero(self):
        for severity in ("high", "critical"):
            self.assertFalse(evaluate("npm", npm_report(**{severity:1}), 0)[0])

    def test_npm_clean_and_low_allowed_only_on_success(self):
        self.assertTrue(evaluate("npm", npm_report(low=1), 0)[0])
        self.assertFalse(evaluate("npm", npm_report(), 1)[0])

    def test_npm_missing_summary_and_error_block(self):
        for report in ('{}', '{"auditReportVersion":2,"error":{}}'):
            self.assertFalse(evaluate("npm", report, 0)[0])

    def test_invalid_severity_counts_block(self):
        for value in (-1, True, "0", None):
            self.assertFalse(evaluate("npm", npm_report(high=value), 0)[0])

    def test_bandit_findings_or_errors_block(self):
        for result in ({"results":[{"code":"sensitive snippet"}],"errors":[]},
                       {"results":[],"errors":[{"reason":"sensitive detail"}]}):
            passed, summary = evaluate("bandit", json.dumps(result), 0)
            self.assertFalse(passed)
            self.assertNotIn("sensitive", summary)

    def test_bandit_clean_report(self):
        self.assertTrue(evaluate("bandit", '{"results":[],"errors":[]}', 0)[0])
        self.assertFalse(evaluate("bandit", '{"results":[],"errors":[]}', 2)[0])

    def test_grype_high_critical_and_scanner_failure_block(self):
        self.assertTrue(evaluate("grype", grype_report("Medium"), 0)[0])
        for level in ("High", "Critical"):
            self.assertFalse(evaluate("grype", grype_report(level), 0)[0])
        self.assertFalse(evaluate("grype", grype_report(), 2)[0])

    def test_invalid_reports_never_pass(self):
        for tool in ("bandit", "npm", "grype", "yarn"):
            for report in ("", "not json", "null", "{}", "[]"):
                self.assertFalse(evaluate(tool, report, 0)[0])

    def test_unknown_scanner_blocks(self):
        self.assertFalse(evaluate("other", "{}", 0)[0])


if __name__ == "__main__":
    unittest.main()
