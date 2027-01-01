"""Strict local verification without depending on Django's console formatting."""
from django.test.runner import DiscoverRunner


class VerificationRunner(DiscoverRunner):
    def suite_result(self, suite, result, **kwargs):
        failures = super().suite_result(suite, result, **kwargs)
        print(f"Verification ran {result.testsRun} tests, skipped {len(result.skipped)}.")
        return failures or len(result.skipped) or int(result.testsRun == 0)
