"""High-impact staff roles can only be changed by a Super Admin."""
import unittest

from role_admin_policy import SUPER_ADMIN_CONTROLLED_ROLES, roles_requiring_super_admin


class RoleAdminPolicyTests(unittest.TestCase):
    def test_non_super_admin_cannot_grant_or_remove_privileged_roles(self):
        self.assertEqual(roles_requiring_super_admin([], ["finance_manager"], ["admin"]), {"finance_manager"})
        self.assertEqual(roles_requiring_super_admin(["admin"], [], ["admin"]), {"admin"})
        self.assertEqual(roles_requiring_super_admin(["super_admin"], [], ["admin"]), {"super_admin"})

    def test_super_admin_can_change_privileged_roles_and_other_role_changes_are_open(self):
        self.assertEqual(roles_requiring_super_admin([], list(SUPER_ADMIN_CONTROLLED_ROLES), ["super_admin"]), set())
        self.assertEqual(roles_requiring_super_admin(["sales_rep"], ["sales_manager"], ["admin"]), set())
