"""Dependency-light tests for technician skill normalization and eligibility."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tuning_skills import (
    normalize_technician_skills,
    order_skill_configuration_error,
    technician_is_qualified,
)


class TechnicianSkillTests(unittest.TestCase):
    def test_skill_tags_are_casefolded_deduplicated_and_sorted(self):
        self.assertEqual(
            normalize_technician_skills([' ECU Calibration ', 'bench work', 'ECU CALIBRATION']),
            ['bench work', 'ecu calibration'],
        )

    def test_skill_tags_reject_invalid_values_and_more_than_thirty_tags(self):
        with self.assertRaises(ValueError):
            normalize_technician_skills(['invalid; tag'])
        with self.assertRaises(ValueError):
            normalize_technician_skills([f'skill {index}' for index in range(31)])

    def test_qualification_requires_every_configured_skill(self):
        self.assertTrue(technician_is_qualified(['ecu calibration', 'bench work'],
            ['ECU calibration', 'bench work']))
        self.assertFalse(technician_is_qualified(['ecu calibration', 'bench work'], ['ecu calibration']))
        self.assertFalse(technician_is_qualified([], ['ecu calibration'], configured=True))
        self.assertFalse(technician_is_qualified(['ecu calibration'], ['ecu calibration'], configured=False))

    def test_unconfigured_orders_are_for_manager_assignment(self):
        order = {'technician_skills_configured': False}
        self.assertEqual(
            order_skill_configuration_error(order, {'technician_skills': ['ecu calibration']}),
            'TECHNICIAN_SKILLS_UNCONFIGURED',
        )


if __name__ == '__main__':
    unittest.main()

