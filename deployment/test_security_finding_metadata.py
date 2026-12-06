"""Verify diagnostic output never emits secret payloads or raw paths."""
import unittest
from security_finding_metadata import rows

class MetadataTests(unittest.TestCase):
    def test_secret_fields_are_not_emitted(self):
        record = {'Commit':'a'*40,'RuleID':'api-key','StartLine':7,'File':'private/secret-name','Secret':'NEVER-PRINT','Match':'NEVER-PRINT','Description':'NEVER-PRINT'}
        out = list(rows('secrets',[record]))
        self.assertEqual(len(out),1)
        self.assertIn('commit='+'a'*40,out[0])
        self.assertIn('line=7',out[0])
        self.assertNotIn('NEVER-PRINT',out[0])
        self.assertNotIn('private/secret-name',out[0])

    def test_yarn_patch_identifiers(self):
        record = {'type':'auditAdvisory','data':{'advisory':{'id':123,'module_name':'example','severity':'critical','vulnerable_versions':'<2.0.0','patched_versions':'>=2.0.0','overview':'private details'}}}
        self.assertEqual(list(rows('yarn',[record])),['example critical 123 <2.0.0 >=2.0.0'])
        record['data']['advisory']['severity']='low'
        self.assertEqual(list(rows('yarn',[record])),[])

if __name__ == '__main__':
    unittest.main()
