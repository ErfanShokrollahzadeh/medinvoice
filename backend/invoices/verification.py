"""Strict verification independent of Django's console formatting."""
import json
from pathlib import Path
from django.test.runner import DiscoverRunner


class VerificationRunner(DiscoverRunner):
    def suite_result(self, suite, result, **kwargs):
        failures = super().suite_result(suite, result, **kwargs)
        counts = {"total": result.testsRun, "skipped": len(result.skipped),
                  "failed": failures, "expected_failures": len(result.expectedFailures)}
        print("Django", counts)
        Path("/tmp/backend-counts.json").write_text(json.dumps(counts))
        return failures or counts["skipped"] or counts["expected_failures"] or int(not result.testsRun)
