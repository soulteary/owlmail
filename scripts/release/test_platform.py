"""Offline release filename and Go metadata checks using synthetic build records."""

from pathlib import Path
import runpy
import unittest

from bundle import BINARIES


PROGRAM = Path(__file__).resolve().parents[1] / "verify-binary-vcs.py"
CHECKS = runpy.run_path(str(PROGRAM))
REVISION = "1" * 40
MAIN = "github.com/soulteary/owlmail/cmd/owlmail"


def info(name):
    os_name, arch = name.removesuffix(".exe").split("-")[1:]
    return (f"\tpath\t{MAIN}\n\tbuild\tGOOS={os_name}\n\tbuild\tGOARCH={arch}\n"
            f"\tbuild\tvcs=git\n\tbuild\tvcs.revision={REVISION}\n\tbuild\tvcs.modified=false\n")


class ReleasePlatforms(unittest.TestCase):
    def test_exact_names_and_all_swapped_pairs(self):
        self.assertEqual(set(CHECKS["RELEASE_PLATFORMS"]), set(BINARIES))
        for name in BINARIES:
            for actual in BINARIES:
                with self.subTest(filename=name, actual=actual):
                    target = Path("accepted") / name
                    if name == actual:
                        CHECKS["verify"](target, info(actual), REVISION)
                    else:
                        with self.assertRaisesRegex(ValueError, "GOOS|GOARCH"):
                            CHECKS["verify"](target, info(actual), REVISION)

    def test_wrong_main_missing_or_ambiguous_metadata(self):
        name = "owlmail-linux-arm64"
        original = info(name)
        for data in [original.replace(MAIN, MAIN + "/fixture"), original.replace("\tpath\t", "\tmod\t"),
                     original + f"\tpath\t{MAIN}\n", original + "\tbuild\tGOARCH=arm64\n",
                     original.replace("GOOS=", "OTHER="), original.replace("GOARCH=", "OTHER=")]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                CHECKS["verify"](name, data, REVISION)

    def test_custom_filename_keeps_original_vcs_checks(self):
        custom = "owlmail-linux-arm64-local"
        data = info("owlmail-darwin-amd64").replace(MAIN, "example.test/local")
        CHECKS["verify"](custom, data, REVISION)
        for name in [custom, "owlmail-darwin-amd64"]:
            original = info("owlmail-darwin-amd64")
            for bad in [original.replace("false", "true"), original.replace(REVISION, "2" * 40),
                        original.replace("vcs=git", "vcs=other")]:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    CHECKS["verify"](name, bad, REVISION)


if __name__ == "__main__":
    unittest.main()
