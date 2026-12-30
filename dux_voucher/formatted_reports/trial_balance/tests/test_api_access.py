"""The formatted Trial Balance export checks access like the standard report.

It is a whitelisted endpoint, reachable by URL, that ran ERPNext's Trial
Balance for whatever company it was given with no check at all.
"""

import unittest
from unittest import mock

import frappe

from dux_voucher.formatted_reports.trial_balance import api

F = '{"company": "College A", "fiscal_year": "2026-2027"}'
ENGINE = "erpnext.accounts.report.trial_balance.trial_balance.execute"


class TestFormattedTBAccess(unittest.TestCase):

    def test_a_user_the_report_does_not_admit_is_refused(self):
        with mock.patch("frappe.get_roles", return_value=["No Such Role For Tests"]), \
                mock.patch(ENGINE) as run:
            with self.assertRaises(frappe.PermissionError):
                api.export_formatted_tb(F)
        run.assert_not_called()

    def test_it_runs_the_standard_reports_own_check_first(self):
        with mock.patch("frappe.desk.query_report.get_report_doc",
                        side_effect=frappe.PermissionError("refused")) as check, \
                mock.patch(ENGINE) as run:
            with self.assertRaises(frappe.PermissionError):
                api.export_formatted_tb(F)
        check.assert_called_once_with("Trial Balance")
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
