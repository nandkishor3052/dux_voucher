"""Who may read the Ledger, Cash & Bank Book, Day Book, Party Ledger and
Party Trial Balance data (api/reports_api.py) and their Excel exports
(api/reports_export.py).

These endpoints read any company's GL. They were whitelisted with no check
at all, so any signed-in session could call them directly, whatever the
pages' roles said. reports_api.require_gl_report_access now admits:

* who:   report permission on GL Entry (Accounts User, Accounts Manager and
         Auditor in stock ERPNext), System Manager, or a Trial Balance
         reader (the Trial Balance opens an account's ledger from its row);
* where: a company the caller's Company User Permissions allow.

The users, their roles and their Company User Permissions are real records,
so the checks run against the site's real permission tables, not mocks.
They are made in setUpClass and deleted in tearDownClass.

Run with ``bench --site <site> run-tests --module
dux_voucher.dux_voucher.tests.test_reports_access``.
"""

import json
import os
import unittest

import frappe
from frappe.utils import today

from dux_voucher.dux_voucher.api import reports_api, reports_export

PAGE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "page")
GL_PAGES = ("dux_ledger", "dux_cashbook", "dux_daybook", "dux_party_trial_balance")
TB_ROLES = {"Dux Trial Balance", "Dux Trial Balance Manager"}
GL_PAGE_ROLES = {"System Manager", "Accounts Manager", "Accounts User", "Auditor"} | TB_ROLES

PREFIX = "_test_dux_gl_access_"
NO_GL_ROLE = "_Test Dux No GL Access"
# Used as "another company" when the site has only one.
UNPERMITTED_COMPANY = "_Test Dux Unpermitted Company"

# Every whitelisted method in the two modules is either guarded by
# require_gl_report_access, and called below, or answers to another rule.
GUARDED = {
    "get_ledger_statement", "search_ledger", "get_party_trial_balance",
    "get_day_book", "get_bank_cash_accounts",
    "export_ledger_xlsx", "export_cash_bank_book_xlsx",
    "export_day_book_xlsx", "export_party_trial_balance_xlsx",
}
OTHER_RULE = {
    "get_permitted_companies": "the caller's own company names, for the pickers",
    "get_student_ledger": "_require_student_access",
    "search_students": "_require_student_access",
    "export_student_ledger_xlsx": "get_student_ledger, so _require_student_access",
    "export_trial_balance_xlsx": "the Trial Balance's own access rule",
}


def _calls(company, account, cash_account, day):
    """One call per guarded endpoint, all for ``company``."""
    ra, rx = reports_api, reports_export
    return {
        "get_ledger_statement": lambda: ra.get_ledger_statement(company, account, day, day),
        "search_ledger": lambda: ra.search_ledger(company, "zz-no-such-ledger"),
        "get_party_trial_balance": lambda: ra.get_party_trial_balance(company, "Supplier", day, day),
        "get_day_book": lambda: ra.get_day_book(company, day, day),
        "get_bank_cash_accounts": lambda: ra.get_bank_cash_accounts(company),
        "export_ledger_xlsx": lambda: rx.export_ledger_xlsx(company, account, day, day),
        "export_cash_bank_book_xlsx": lambda: rx.export_cash_bank_book_xlsx(company, cash_account, day, day),
        "export_day_book_xlsx": lambda: rx.export_day_book_xlsx(company, day, day),
        "export_party_trial_balance_xlsx": lambda: rx.export_party_trial_balance_xlsx(
            company, "Supplier", day, day),
    }


class TestGLReportAccess(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        frappe.set_user("Administrator")
        companies = frappe.get_all("Company", filters={"is_group": 0}, pluck="name",
                                   order_by="name", limit=2)
        if not companies:
            raise unittest.SkipTest("needs a company")
        cls.company = companies[0]
        cls.other_company = companies[1] if len(companies) > 1 else UNPERMITTED_COMPANY
        cls.account = frappe.db.get_value("Account", {"company": cls.company, "is_group": 0}, "name")
        if not cls.account:
            raise unittest.SkipTest(f"needs an account in {cls.company}")
        cls.cash_account = frappe.db.get_value(
            "Account", {"company": cls.company, "is_group": 0,
                        "account_type": ["in", ["Bank", "Cash"]]}, "name") or cls.account
        cls.day = today()

        cls._made = []
        try:
            cls._role(NO_GL_ROLE)
            cls.no_gl_user = cls._user("no_gl", [NO_GL_ROLE])
            cls.website_user = cls._user("website", [])
            cls.accountant = cls._user("accountant", ["Accounts User"], company=cls.company)
            cls.system_manager = cls._user("system_manager", ["System Manager"])
            cls._role("Dux Trial Balance")  # seeded by patch v1_5 on a migrated site
            cls.tb_reader = cls._user("tb_reader", ["Dux Trial Balance"], company=cls.company)
        except Exception:
            cls.tearDownClass()  # unittest skips it when setUpClass raises
            raise

    @classmethod
    def tearDownClass(cls):
        frappe.set_user("Administrator")
        for doctype, name in reversed(cls._made):
            if doctype == "User":
                # A test run makes the user's Contact; deleting the user only unlinks it.
                for contact in frappe.get_all("Contact", filters={"user": name}, pluck="name"):
                    frappe.delete_doc("Contact", contact, force=True, ignore_permissions=True)
            if frappe.db.exists(doctype, name):
                frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)

    @classmethod
    def _role(cls, name):
        if not frappe.db.exists("Role", name):
            frappe.get_doc({"doctype": "Role", "role_name": name, "desk_access": 1}).insert(
                ignore_permissions=True)
            cls._made.append(("Role", name))

    @classmethod
    def _user(cls, tag, roles, company=None):
        email = f"{PREFIX}{tag}@example.com"
        if frappe.db.exists("User", email):  # left behind by an interrupted run
            frappe.delete_doc("User", email, force=True, ignore_permissions=True)
        frappe.get_doc({
            "doctype": "User",
            "email": email,
            "first_name": f"GL access test {tag}",
            "send_welcome_email": 0,
            "roles": [{"role": r} for r in roles],
        }).insert(ignore_permissions=True)
        cls._made.append(("User", email))
        if company:
            frappe.get_doc({
                "doctype": "User Permission",
                "user": email,
                "allow": "Company",
                "for_value": company,
                "apply_to_all_doctypes": 1,
            }).insert(ignore_permissions=True)
        return email

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.local.message_log = []

    # ── helpers ──────────────────────────────────────────────────────

    def _calls(self, company):
        return _calls(company, self.account, self.cash_account, self.day)

    def assert_refused(self, user, company):
        frappe.set_user(user)
        for name, call in self._calls(company).items():
            with self.subTest(endpoint=name, user=user, company=company):
                frappe.local.response = frappe._dict()
                with self.assertRaises(frappe.PermissionError):
                    call()
                # Refused before any work: no workbook was streamed back.
                self.assertNotIn("filecontent", frappe.local.response)

    def assert_allowed(self, user, company):
        frappe.set_user(user)
        for name, call in self._calls(company).items():
            with self.subTest(endpoint=name, user=user, company=company):
                frappe.local.response = frappe._dict()
                out = call()
                if name.startswith("export_"):
                    self.assertEqual(frappe.local.response.get("type"), "binary")
                    self.assertTrue(frappe.local.response.get("filecontent"))
                else:
                    self.assertIsNotNone(out)

    # ── refused ──────────────────────────────────────────────────────

    def test_desk_user_without_gl_report_access_is_refused(self):
        self.assertFalse(frappe.has_permission("GL Entry", "report", user=self.no_gl_user))
        self.assert_refused(self.no_gl_user, self.company)

    def test_website_user_is_refused(self):
        self.assertEqual(frappe.db.get_value("User", self.website_user, "user_type"), "Website User")
        self.assert_refused(self.website_user, self.company)

    def test_accountant_restricted_to_another_company_is_refused(self):
        self.assertNotIn(self.other_company, self._permitted(self.accountant))
        self.assert_refused(self.accountant, self.other_company)

    # ── allowed ──────────────────────────────────────────────────────

    def test_accountant_of_the_company_is_allowed(self):
        self.assertEqual(self._permitted(self.accountant), [self.company])
        self.assert_allowed(self.accountant, self.company)

    def test_system_manager_is_allowed(self):
        # On a site that withholds GL Entry report from System Manager (the
        # RGI one does) this passes on the role alone.
        self.assert_allowed(self.system_manager, self.company)

    def test_trial_balance_reader_is_allowed(self):
        # The Trial Balance opens an account's row in the Ledger page
        # (page/dux_trial_balance _drill -> dux-ledger -> get_ledger_statement),
        # for people who may hold no accounting role at all.
        self.assertFalse(frappe.has_permission("GL Entry", "report", user=self.tb_reader))
        self.assert_allowed(self.tb_reader, self.company)

    def test_trial_balance_reader_restricted_to_another_company_is_refused(self):
        self.assert_refused(self.tb_reader, self.other_company)

    def test_trial_balance_role_names_match_the_trial_balance(self):
        from dux_voucher.dux_voucher.api.trial_balance import TB_MANAGER_ROLE, TB_ROLE

        self.assertEqual({TB_ROLE, TB_MANAGER_ROLE}, TB_ROLES)
        self.assertLessEqual(TB_ROLES, reports_api._GL_REPORT_ROLES)

    # ── nothing slips through ────────────────────────────────────────

    def test_every_whitelisted_method_is_guarded_or_named(self):
        self.assertEqual(set(self._calls(self.company)), GUARDED)
        for module in (reports_api, reports_export):
            for name, fn in vars(module).items():
                if not (callable(fn) and getattr(fn, "__module__", None) == module.__name__):
                    continue
                if fn not in frappe.whitelisted:
                    continue
                with self.subTest(method=f"{module.__name__}.{name}"):
                    self.assertTrue(
                        name in GUARDED or name in OTHER_RULE,
                        f"{name} is whitelisted but neither calls require_gl_report_access "
                        "(add it to GUARDED and _calls) nor names its own rule (OTHER_RULE)")

    def _permitted(self, user):
        frappe.set_user(user)
        try:
            return reports_api.get_permitted_companies()
        finally:
            frappe.set_user("Administrator")


def _page_roles(page):
    with open(os.path.join(PAGE_DIR, page, f"{page}.json"), encoding="utf-8") as f:
        return {r["role"] for r in json.load(f)["roles"]}


class TestGLReportPageRoles(unittest.TestCase):
    """A Page's roles decide who sees it in the desk. The four GL pages list
    the roles their endpoints admit on a stock site, and none the endpoints
    would refuse: a page whose every call fails is worse than a hidden one."""

    def test_gl_pages_list_the_roles_their_endpoints_admit(self):
        for page in GL_PAGES:
            with self.subTest(page=page):
                self.assertEqual(_page_roles(page), GL_PAGE_ROLES)

    def test_every_page_role_passes_the_endpoint_rule_on_this_site(self):
        gl_report = {p.role for p in frappe.get_meta("GL Entry").permissions
                     if not p.permlevel and p.report}
        admitted = gl_report | reports_api._GL_REPORT_ROLES
        for page in GL_PAGES:
            with self.subTest(page=page):
                self.assertLessEqual(_page_roles(page), admitted)

    def test_party_ledger_page_stays_system_manager_only(self):
        self.assertEqual(_page_roles("dux_party_ledger"), {"System Manager"})
