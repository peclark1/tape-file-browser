"""Member counts distinguish recovered inventory from native observations."""
from types import SimpleNamespace
import unittest

from as400_guest_catalog import GuestCatalog
from as400_semantics import Interpreter


class MemberCountTests(unittest.TestCase):
    def status(self, recovered, observed=None):
        obj = SimpleNamespace(name="ZQSRC", library_name="QGPL", external_type_hint="*FILE")
        browser = SimpleNamespace(disks=None, by_library={"QGPL": [obj]})
        catalog = None
        if observed is not None:
            rows = [dict(library="QGPL", name="ZQSRC", type="*FILE", display="DSPFD",
                         fields={"observed_member_count": observed})]
            catalog = GuestCatalog("V2R3", GuestCatalog.object_entries(
                rows, "V2R3", "OS/400 {command} on the fingerprinted capture"))
        return Interpreter(browser, guest_catalog=catalog).member_inventory_status(obj, recovered)

    def test_unknown_is_never_empty_or_complete(self):
        self.assertEqual(self.status(0), "No members recovered. Actual member count unknown.")
        self.assertIn("Actual member count unknown", self.status(1))

    def test_native_empty(self):
        self.assertIn("No members in file", self.status(0, 0))

    def test_native_count_matches(self):
        self.assertIn("1 of 1 members recovered", self.status(1, 1))

    def test_native_count_shortfall(self):
        self.assertIn("incomplete inventory", self.status(3, 5))

    def test_native_count_excess(self):
        self.assertIn("Inventory discrepancy", self.status(2, 1))

    def test_invalid_observed_count(self):
        for invalid in (-1, True, "1"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.status(0, invalid)


if __name__ == "__main__":
    unittest.main()
