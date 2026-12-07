import sys
import unittest

sys.path.insert(0, "src")


class PackageTest(unittest.TestCase):
    def test_the_package_imports(self):
        import healthsvc

        self.assertTrue(healthsvc.__doc__)


if __name__ == "__main__":
    unittest.main()
