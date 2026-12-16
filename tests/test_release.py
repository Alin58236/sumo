import re
import unittest
from pathlib import Path

import sumo

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "installer" / "windows" / "Sumo.iss"
WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
NOTES = ROOT / ".github" / "release-notes.md"
SPEC = ROOT / "sumo.spec"


class TestVersion(unittest.TestCase):
    def test_version_is_semantic(self):
        self.assertRegex(sumo.__version__, r"^\d+\.\d+\.\d+$")


class TestInstallerScript(unittest.TestCase):
    def setUp(self):
        self.script = INSTALLER.read_text(encoding="ascii")

    def test_installs_per_user_without_admin(self):
        self.assertIn("PrivilegesRequired=lowest", self.script)
        self.assertIn(r"DefaultDirName={autopf}\Sumo", self.script)

    def test_desktop_shortcut_is_offered_and_ticked_by_default(self):
        task = re.search(r'^Name: "desktopicon";.*$', self.script, re.MULTILINE)
        self.assertIsNotNone(task)
        self.assertNotIn("unchecked", task.group(0))
        self.assertRegex(self.script, r'Name: "\{autodesktop\}\\Sumo"; Filename: "\{app\}\\Sumo\.exe"; Tasks: desktopicon')

    def test_start_menu_entry_and_launch_option(self):
        self.assertIn(r'Name: "{autoprograms}\Sumo"; Filename: "{app}\Sumo.exe"', self.script)
        self.assertRegex(self.script, r'Filename: "\{app\}\\Sumo\.exe";.*Flags: nowait postinstall skipifsilent')

    def test_ships_the_unpacked_build_and_uses_the_app_icon(self):
        self.assertIn(r'Source: "..\..\dist\Sumo\*"', self.script)
        self.assertIn(r"SetupIconFile=..\..\sumo\gui\sumo.ico", self.script)
        self.assertIn("OutputBaseFilename=Sumo-{#AppVersion}-Windows-Setup", self.script)
        self.assertTrue((ROOT / "sumo" / "gui" / "sumo.ico").is_file())
        self.assertTrue((ROOT / "LICENSE").is_file())


class TestBuildSpec(unittest.TestCase):
    def test_builds_portable_exe_and_unpacked_folder(self):
        spec = SPEC.read_text(encoding="utf-8")
        self.assertIn("COLLECT(", spec)
        self.assertIn("exclude_binaries=True", spec)
        self.assertEqual(spec.count('name="Sumo"'), 2)
        self.assertEqual(spec.count('name="Sumo-Portable"'), 1)


class TestReleaseNotesTemplate(unittest.TestCase):
    def test_links_both_downloads_for_the_version(self):
        notes = NOTES.read_text(encoding="utf-8")
        base = "https://github.com/Alin58236/sumo/releases/download/v{{VERSION}}/"
        self.assertIn(base + "Sumo-{{VERSION}}-Windows-Setup.exe", notes)
        self.assertIn(base + "Sumo-{{VERSION}}-Windows-Portable.exe", notes)
        self.assertIn("raw.githubusercontent.com/Alin58236/sumo/main/docs/assets/download-windows.svg", notes)
        self.assertTrue((ROOT / "docs" / "assets" / "download-windows.svg").is_file())


class TestReleaseWorkflow(unittest.TestCase):
    def setUp(self):
        self.workflow = WORKFLOW.read_text(encoding="utf-8")

    def test_runs_on_version_tags_and_checks_the_version(self):
        self.assertRegex(self.workflow, r'tags:\s*\n\s*- "v\*"')
        self.assertIn("sumo.__version__", self.workflow)

    def test_tests_build_smoke_test_and_draft_release(self):
        for step in (
            "unittest discover",
            "pyinstaller",
            r"installer\windows\Sumo.iss",
            "/VERYSILENT",
            "Sumo.lnk",
            "gh release create",
            "--draft",
            "--generate-notes",
        ):
            with self.subTest(step=step):
                self.assertIn(step, self.workflow)


if __name__ == "__main__":
    unittest.main()
