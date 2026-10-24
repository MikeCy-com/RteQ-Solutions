"""Server-side access contract for the remote accountant POS role."""
import asyncio
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_accountant_access_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core
from core import permissions
from role_admin_policy import SUPER_ADMIN_CONTROLLED_ROLES, roles_requiring_super_admin


class AccountantAccessTests(unittest.TestCase):
    def test_accountant_role_is_read_only_even_with_other_roles_and_direct_grants(self):
        effective = permissions({
            'roles': ['accountant_read_only', 'finance', 'admin'],
            'grants': ['finance.write', 'pos.sell', 'users.write', 'customer.write'],
        })
        self.assertEqual(effective, {'finance.read', 'pos.read', 'pos.report.read'})

    def test_explicit_denials_still_remove_allowed_read_capabilities(self):
        effective = permissions({
            'roles': ['accountant_read_only'],
            'denials': ['finance.read'],
        })
        self.assertEqual(effective, {'pos.read', 'pos.report.read'})

    def test_finance_scope_is_global_for_this_read_only_role(self):
        calls = []
        original_require = core.require

        async def capture_require(user, permission):
            calls.append((user['id'], permission))

        core.require = capture_require
        try:
            scope = asyncio.run(core.customer_scope(
                {'id': 'accountant-1', 'roles': ['accountant_read_only']}, 'finance.read'))
        finally:
            core.require = original_require

        self.assertEqual(scope, {})
        self.assertEqual(calls, [('accountant-1', 'finance.read')])

    def test_role_assignment_and_revocation_are_super_admin_controlled(self):
        self.assertIn('accountant_read_only', SUPER_ADMIN_CONTROLLED_ROLES)
        self.assertEqual(
            roles_requiring_super_admin([], ['accountant_read_only'], ['admin']),
            {'accountant_read_only'},
        )
        self.assertEqual(
            roles_requiring_super_admin(['accountant_read_only'], [], ['admin']),
            {'accountant_read_only'},
        )
        self.assertEqual(
            roles_requiring_super_admin([], ['accountant_read_only'], ['super_admin']),
            set(),
        )


if __name__ == '__main__':
    unittest.main()
