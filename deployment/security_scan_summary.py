"""Validate scanner reports; output counts only, never source snippets or secrets."""
import json
import sys
from pathlib import Path


def nonnegative_int(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid scanner count")
    return value


def vulnerability_counts(value):
    if not isinstance(value, dict):
        raise ValueError("Missing vulnerability summary")
    keys = ("info", "low", "moderate", "high", "critical")
    counts = {key: nonnegative_int(value.get(key, 0)) for key in keys}
    if not {"high", "critical"}.issubset(value):
        raise ValueError("Missing severity counts")
    return counts


def evaluate(tool, report, exit_code):
    """Return (pass, summary). Treat malformed and incomplete reports as errors."""
    try:
        if tool == "yarn":
            records = [json.loads(line) for line in report.splitlines() if line.strip()]
            if not all(isinstance(row, dict) for row in records):
                raise ValueError("Invalid Yarn report")
            if any(row.get("type") == "error" for row in records):
                raise ValueError("Yarn audit error")
            summaries = [row.get("data") for row in records if row.get("type") == "auditSummary"]
            if len(summaries) != 1:
                raise ValueError("Missing or duplicate Yarn audit summary")
            counts = vulnerability_counts(summaries[0]["vulnerabilities"])
            mask = sum(bit for key, bit in zip(counts, (1, 2, 4, 8, 16)) if counts[key])
            passed = exit_code == mask and not (counts["high"] or counts["critical"])
            return passed, f"Yarn audit: high={counts['high']}, critical={counts['critical']}"
        data = json.loads(report)
        if not isinstance(data, dict):
            raise ValueError("Invalid report")
        if tool == "npm":
            if "error" in data or data.get("auditReportVersion") != 2:
                raise ValueError("Invalid npm audit report")
            counts = vulnerability_counts(data["metadata"]["vulnerabilities"])
            passed = exit_code == 0 and not (counts["high"] or counts["critical"])
            return passed, f"npm audit: high={counts['high']}, critical={counts['critical']}"
        if tool == "bandit":
            if not isinstance(data["errors"], list) or not isinstance(data["results"], list):
                raise ValueError("Invalid Bandit report")
            count = len(data["results"])
            errors = len(data["errors"])
            return exit_code == 0 and count == 0 and errors == 0, f"Bandit: findings={count}, scan_errors={errors}"
        if tool == "grype":
            matches = data["matches"]
            if not isinstance(matches, list) or not isinstance(data["descriptor"], dict):
                raise ValueError("Invalid Grype report")
            high = critical = 0
            for match in matches:
                severity = match["vulnerability"]["severity"]
                if not isinstance(severity, str):
                    raise ValueError("Invalid severity")
                high += severity.lower() == "high"
                critical += severity.lower() == "critical"
            return exit_code == 0 and high == 0 and critical == 0, f"Grype: high={high}, critical={critical}"
        raise ValueError("Unknown scanner")
    except (ValueError, KeyError, TypeError, AttributeError):
        return False, "Scanner report missing, invalid or incomplete. Check privately."


def main():
    if len(sys.argv) != 4:
        return 2
    tool, path, code = sys.argv[1:]
    try:
        passed, summary = evaluate(tool, Path(path).read_text(encoding="utf-8"), int(code))
    except (OSError, ValueError):
        passed, summary = False, "Scanner report unavailable."
    print(summary)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
