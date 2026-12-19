"""Tests of the configuration guard (sdkconfig_guard.py).

Run with the ESP-IDF Python environment, from the repository's root:
    python -m unittest discover -s devices/companion/tools -p "test_*.py"
"""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import sdkconfig_guard as guard


class Tree:
    """A project folder and a build folder, made in a temporary folder."""

    def __init__(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        root = Path(self._dir.name)
        self.project = root / "project"
        self.build = root / "build"
        self.project.mkdir()
        self.build.mkdir()
        self.sdkconfig = self.build / "sdkconfig"

    def close(self) -> None:
        self._dir.cleanup()

    def write(self, path: Path, text: str) -> Path:
        path.write_text(text, encoding="utf-8")
        return path

    def run(self, args: list[str], configured: bool = False) -> tuple[int, str]:
        argv = ["--project", str(self.project), "--build-dir", str(self.build),
                "--sdkconfig", str(self.sdkconfig)]
        if configured:
            argv.append("--configured")
        out = io.StringIO()
        with redirect_stdout(out):
            code = guard.main([*argv, "--", *args])
        return code, out.getvalue()


class ReadingSettings(unittest.TestCase):
    def test_settings_are_read_as_esp_idf_writes_them(self) -> None:
        text = (
            "# A comment\n"
            "CONFIG_A=y\r\n"
            "CONFIG_B=n\n"
            "# CONFIG_C is not set\n"
            'CONFIG_D="esp32s3"\n'
            "CONFIG_E=4096\n"
            "\n"
        )
        self.assertEqual(
            guard.read_settings(text),
            {"CONFIG_A": "y", "CONFIG_B": "n", "CONFIG_C": "n", "CONFIG_D": '"esp32s3"',
             "CONFIG_E": "4096"},
        )

    def test_a_later_file_overrides_an_earlier_one(self) -> None:
        tree = Tree()
        self.addCleanup(tree.close)
        first = tree.write(tree.project / "one", "CONFIG_A=y\nCONFIG_B=y\n")
        second = tree.write(tree.project / "two", "CONFIG_B=n\n")
        self.assertEqual(guard.settings_of([first, second]), {"CONFIG_A": "y", "CONFIG_B": "n"})


class WhichDefaults(unittest.TestCase):
    def test_the_list_comes_from_the_command_then_the_build_then_the_default(self) -> None:
        tree = Tree()
        self.addCleanup(tree.close)
        cache = tree.build / "CMakeCache.txt"
        self.assertEqual(guard.defaults_list([], cache, {}), ["sdkconfig.defaults"])
        self.assertEqual(guard.defaults_list([], cache, {"SDKCONFIG_DEFAULTS": "env"}), ["env"])
        tree.write(cache, "X:BOOL=ON\nSDKCONFIG_DEFAULTS:UNINITIALIZED=sdkconfig.defaults;C:/f\n")
        self.assertEqual(guard.defaults_list([], cache, {"SDKCONFIG_DEFAULTS": "env"}),
                         ["sdkconfig.defaults", "C:/f"])
        self.assertEqual(guard.defaults_list(["-D", "SDKCONFIG_DEFAULTS=a;b", "build"], cache, {}),
                         ["a", "b"])
        self.assertEqual(guard.defaults_list(["-DSDKCONFIG_DEFAULTS=c", "build"], cache, {}), ["c"])
        self.assertEqual(
            guard.defaults_list(["--define-cache-entry", "SDKCONFIG_DEFAULTS=d"], cache, {}), ["d"])
        self.assertEqual(guard.defaults_list(["-D", "OTHER=x", "build"], cache, {}),
                         ["sdkconfig.defaults", "C:/f"])

    def test_files_are_found_as_esp_idf_finds_them(self) -> None:
        tree = Tree()
        self.addCleanup(tree.close)
        base = tree.write(tree.project / "sdkconfig.defaults", "")
        variant = tree.write(tree.project / "sdkconfig.defaults.esp32s3", "")
        fragment = tree.write(tree.build / "fragment", "")
        found, missing = guard.defaults_files(
            tree.project, ["sdkconfig.defaults", str(fragment), "gone"], "esp32s3")
        # Each file then its target's variant, before the next file; a relative name is the
        # project's; a file listed and absent is missing (its variant is only tried).
        self.assertEqual(found, [base, variant, fragment])
        self.assertEqual(missing, [tree.project / "gone"])


class WhenTheGuardStands(unittest.TestCase):
    def test_a_build_or_a_flash_is_guarded(self) -> None:
        for args in (["build"], ["-p", "COM8", "flash"], ["flash", "monitor"], [],
                     ["-D", "SDKCONFIG_DEFAULTS=x", "build"], ["app-flash"], ["size-components"]):
            with self.subTest(args=args):
                self.assertTrue(guard.guard_applies(args))

    def test_a_command_that_never_builds_is_not_stopped(self) -> None:
        for args in (["monitor"], ["-p", "COM8", "monitor"], ["menuconfig"], ["fullclean"],
                     ["coredump-info"], ["--help"], ["build", "-h"], ["erase-flash"]):
            with self.subTest(args=args):
                self.assertFalse(guard.guard_applies(args))


class TheGuard(unittest.TestCase):
    def setUp(self) -> None:
        self.tree = Tree()
        self.addCleanup(self.tree.close)
        self.tree.write(self.tree.project / "sdkconfig.defaults",
                        'CONFIG_IDF_TARGET="esp32s3"\nCONFIG_PM_ENABLE=y\nCONFIG_OFF=n\n')

    def held(self, text: str) -> None:
        self.tree.write(self.tree.sdkconfig, 'CONFIG_IDF_TARGET="esp32s3"\n' + text)

    def test_a_configuration_that_has_not_seen_the_defaults_is_made_first(self) -> None:
        self.assertEqual(self.tree.run(["build"])[0], guard.EXIT_CONFIGURE_FIRST)  # no sdkconfig
        self.held("CONFIG_PM_ENABLE=y\n# CONFIG_OFF is not set\n")
        self.assertEqual(self.tree.run(["build"])[0], guard.EXIT_CONFIGURE_FIRST)  # never checked
        self.assertEqual(self.tree.run(["build"], configured=True)[0], guard.EXIT_OK)
        self.assertEqual(self.tree.run(["build"])[0], guard.EXIT_OK)  # the same defaults: checked
        self.tree.write(self.tree.project / "sdkconfig.defaults.esp32s3", "CONFIG_NEW=y\n")
        self.assertEqual(self.tree.run(["build"])[0], guard.EXIT_CONFIGURE_FIRST)

    def test_a_setting_not_held_stops_everything_and_says_the_fix(self) -> None:
        self.held("# CONFIG_PM_ENABLE is not set\n# CONFIG_OFF is not set\n")
        code, said = self.tree.run(["-p", "COM8", "flash"], configured=True)
        self.assertEqual(code, guard.EXIT_STOPPED)
        self.assertIn("CONFIG_PM_ENABLE: asked y, held n", said)
        self.assertIn(f'Remove-Item "{self.tree.sdkconfig}"', said)  # a path may hold a space
        self.assertIn("Nothing was built or flashed", said)
        self.assertFalse((self.tree.build / guard.STAMP_NAME).exists())

    def test_a_name_esp_idf_does_not_know_stops_too(self) -> None:
        self.held("CONFIG_PM_ENABLE=y\n")  # CONFIG_OFF absent: unknown, or its dependencies off
        code, said = self.tree.run(["build"], configured=True)
        self.assertEqual(code, guard.EXIT_STOPPED)
        self.assertIn("CONFIG_OFF: asked n, absent", said)

    def test_a_change_made_in_the_build_after_its_check_stops_it(self) -> None:
        self.held("CONFIG_PM_ENABLE=y\n# CONFIG_OFF is not set\n")
        self.assertEqual(self.tree.run(["build"], configured=True)[0], guard.EXIT_OK)
        self.held("# CONFIG_PM_ENABLE is not set\n# CONFIG_OFF is not set\n")  # a menuconfig
        self.assertEqual(self.tree.run(["build"])[0], guard.EXIT_STOPPED)

    def test_a_defaults_file_listed_and_absent_stops(self) -> None:
        self.held("CONFIG_PM_ENABLE=y\n# CONFIG_OFF is not set\n")
        code, said = self.tree.run(["-D", "SDKCONFIG_DEFAULTS=sdkconfig.defaults;gone", "build"],
                                   configured=True)
        self.assertEqual(code, guard.EXIT_STOPPED)
        self.assertIn(str(self.tree.project / "gone"), said)

    def test_a_command_that_never_builds_passes_whatever_the_configuration(self) -> None:
        self.held("# CONFIG_PM_ENABLE is not set\n")
        self.assertEqual(self.tree.run(["monitor"])[0], guard.EXIT_OK)


if __name__ == "__main__":
    unittest.main()
