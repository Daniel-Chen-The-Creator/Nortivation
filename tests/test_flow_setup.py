"""Cloud folder hints never derive from a username, drive letter or arbitrary prefix."""

import json
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

from nortivation import flow_setup as setup

BUNDLES = Path(__file__).resolve().parents[1] / "integrations" / "power-automate"


class CloudFolder(unittest.TestCase):
    def test_native_and_provider_parent_aliases_preserve_the_cloud_boundary(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder).resolve()
            school = base / "Account" / "School"
            path = school / "Courses" / "Mail"
            path.mkdir(parents=True)
            short = base / "ACC~1" / "School"
            # Simulate a Windows short path even on runners without symlink rights.
            with (
                patch.object(setup, "roots") as roots,
                patch.object(Path, "resolve", return_value=school) as resolve,
            ):
                roots.return_value = [(short, True), (school, True)]
                self.assertEqual(setup.suggest(path), "/Courses/Mail")
                resolve.assert_called_with(strict=True)
                with self.assertRaises(setup.InvalidFolder):
                    setup.suggest(school)
                with self.assertRaises(setup.InvalidFolder):
                    setup.target(path, "/Wrong/Mail")
                roots.return_value = [(short, False)]
                with self.assertRaises(setup.InvalidFolder):
                    setup.suggest(path)
                resolve.side_effect = PermissionError
                self.assertEqual(setup.suggest(path), "")

    @unittest.skipIf(sys.platform == "win32", "POSIX parent alias")
    def test_picker_and_root_agree_after_resolving_an_actual_parent_alias(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            parent = base / "real"
            alias = base / "alias"
            parent.mkdir()
            alias.symlink_to(parent, target_is_directory=True)
            short = alias / "School"
            path = short / "Courses" / "Mail"
            path.mkdir(parents=True)
            with patch.object(setup, "roots", return_value=[(short, True)]):
                self.assertEqual(setup.suggest(path.resolve()), "/Courses/Mail")
                self.assertEqual(
                    setup.target(path.resolve(), "/Courses/Mail"), "/Courses/Mail"
                )
                with self.assertRaises(setup.InvalidFolder):
                    setup.suggest(short.resolve())

    def test_dialog_starts_only_at_a_single_known_school_drive(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            base = home / "Library/CloudStorage"
            drive = base / "OneDrive-School"
            second = base / "OneDrive-Other"
            (base / "OneDrive-Personal").mkdir(parents=True)
            (base / "Other").mkdir()
            with (
                patch.object(setup, "sys", SimpleNamespace(platform="darwin")),
                patch.object(setup.Path, "home", return_value=home),
            ):
                self.assertEqual(setup.picker_start(), "")
                drive.mkdir()
                self.assertEqual(setup.picker_start(), str(drive))
                second.mkdir()
                self.assertEqual(setup.picker_start(), "")
            with (
                patch.object(setup, "sys", SimpleNamespace(platform="win32")),
                patch.object(setup, "windows_roots") as roots,
            ):
                roots.return_value = [(drive, True), (drive, True), (second, False)]
                self.assertEqual(setup.picker_start(), str(drive))
                roots.return_value = [(drive, True), (second, True)]
                self.assertEqual(setup.picker_start(), "")
                roots.return_value = [(drive, True), (drive, False)]
                self.assertEqual(setup.picker_start(), "")
                roots.side_effect = PermissionError
                self.assertEqual(setup.picker_start(), "")

    def test_windows_business_roots_and_localized_names(self):
        root = PureWindowsPath(r"C:\Users\private-account\OneDrive - School")
        other = PureWindowsPath(r"D:\OneDrive - Campus")
        personal = root.parent / "OneDrive"
        with patch.object(
            setup,
            "roots",
            return_value=[(root, True), (other, True), (personal, False)],
        ):
            self.assertEqual(
                setup.suggest(root / "课表" / "期末 2027"), "/课表/期末 2027"
            )
            self.assertEqual(setup.suggest(other / "Class mail"), "/Class mail")
            self.assertEqual(
                setup.suggest(root.with_name(root.name + "2") / "Mail"), ""
            )
            self.assertEqual(setup.suggest(root.parent / "Other" / "Mail"), "")
            for item in (root, other, personal, personal / "Mail"):
                with self.assertRaises(setup.InvalidFolder):
                    setup.suggest(item)
            with self.assertRaises(setup.InvalidFolder):
                setup.target(root / "A" / "Mail", "/SomethingElse/Mail")
            self.assertEqual(setup.target(root / "A" / "Mail", "/A/Mail"), "/A/Mail")

    def test_windows_queries_only_sync_root_values(self):
        registry = MagicMock()
        registry.REG_SZ = 1
        registry.QueryInfoKey.return_value = (4, 0, 0)
        registry.EnumKey.side_effect = ["Personal", "Business1", "Other", "Business2"]
        registry.QueryValueEx.side_effect = [("a", 1), ("b", 1), OSError("denied")]
        with (
            patch.dict(sys.modules, {"winreg": registry}),
            patch.dict(
                setup.os.environ, {"OneDriveCommercial": "c", "OneDriveConsumer": "d"}
            ),
        ):
            self.assertEqual(
                list(setup.windows_roots()),
                [
                    (Path("c"), True),
                    (Path("d"), False),
                    (Path("a"), False),
                    (Path("b"), True),
                ],
            )
        self.assertEqual(
            [call.args[1] for call in registry.QueryValueEx.call_args_list],
            ["UserFolder"] * 3,
        )

    def test_macos_only_known_provider_location_and_unicode(self):
        home = PurePosixPath("/Users/private")
        provider = home / "Library/CloudStorage"
        school = provider / "OneDrive-UniversityofToronto"
        with (
            patch.object(setup, "sys", SimpleNamespace(platform="darwin")),
            patch.object(setup.Path, "home", return_value=home),
        ):
            self.assertEqual(
                setup.suggest(school / "Winter" / "Cafe\u0301"), "/Winter/Café"
            )
            self.assertEqual(
                setup.suggest(home / "Downloads" / school.name / "Mail"), ""
            )
            self.assertEqual(
                setup.suggest(provider / "Dropbox" / school.name / "Mail"), ""
            )
            for path in (
                school,
                provider / "OneDrive-Personal" / "Mail",
                provider / "OneDrive" / "Mail",
                provider / "OneDrive-个人" / "Mail",
            ):
                with self.assertRaises(setup.InvalidFolder):
                    setup.suggest(path)

    def test_ambiguous_layout_or_manual_override(self):
        root = PurePosixPath("/home/not-a-claim/OneDrive")
        with patch.object(
            setup, "roots", return_value=[(root, True), (root / "nested", True)]
        ):
            with self.assertRaises(setup.InvalidFolder):
                setup.suggest(root / "nested" / "Mail")
        with patch.object(setup, "roots", return_value=[]):
            self.assertEqual(setup.suggest(root / "Mail"), "")
            self.assertEqual(
                setup.target(root / "Mail", "/Courses/Mail"), "/Courses/Mail"
            )
            with self.assertRaises(setup.InvalidFolder):
                setup.target(root / "Mail", "/Courses/Other")

    def test_invalid_paths_are_not_in_errors(self):
        for path in (
            "",
            "/",
            "C:/Course",
            "//server/data",
            "/x/..",
            "/./Course",
            "/x\\y",
            "/x ",
            "/a//b",
            "/a/CON",
            "/a%2fb",
            "/foo\u202dname",
            "/a/desktop.ini",
            "/a/\x00",
            "/@{triggerOutputs()}",
            "/a\tb",
            "/~$name",
            "/" + "x" * 256,
            "/" + "a" * 230 + "/" + "a" * 130,
        ):
            with self.assertRaises(setup.InvalidFolder) as exc:
                setup.cloud_name(path)
            self.assertFalse(str(exc.exception))


class QuickPackage(unittest.TestCase):
    def test_empty_and_invalid_filters_do_not_silently_broaden(self):
        for rows, all_mail in [
            ([], False),
            (["child@campus.example"], True),
            ([""], False),
            (["ok@campus.example", "bad"], False),
            (["a@b@c.com"], False),
            (["*@campus.example"], False),
            (["@{item()}@campus.example"], False),
            (["a@b..edu"], False),
            (["a" * 65 + "@campus.example"], False),
            (["a@b.com;c@d.com"], False),
            (["o@b.com"] * 41, False),
        ]:
            with self.assertRaises(ValueError):
                setup.addresses(rows, all_mail)
        self.assertEqual(
            setup.addresses(
                ["TA@Campus.example", "ta@campus.example", "a+b@uni.edu"], False
            ),
            ["ta@campus.example", "a+b@uni.edu"],
        )
        self.assertEqual(setup.addresses([], True), [])

    def test_only_local_flow_fields_change_with_user_choice(self):
        for senders in (["a@example.org", "b@example.org"], []):
            folder = "/课程/2027 春季"
            payload = setup.package(BUNDLES, folder, senders)
            with ZipFile(BUNDLES / setup.LEGACY) as z:
                expected = {f: json.loads(z.read(f)) for f in z.namelist()}
            with ZipFile(BytesIO(payload)) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(len(z.namelist()), 5)
                received = {f: json.loads(z.read(f)) for f in z.namelist()}
            key = next(k for k in expected if k.endswith("/definition.json"))
            definition = expected[key]["properties"]["definition"]
            if senders:
                trigger = next(iter(definition["triggers"].values()))
                trigger["inputs"]["parameters"]["from"] = ";".join(senders)
            create = definition["actions"]["Without_attachments"]["actions"][
                "Create_file"
            ]
            create["inputs"]["parameters"]["folderPath"] = folder
            expected["manifest.json"]["details"].pop("description")
            desc = received["manifest.json"]["details"].pop("description")
            self.assertNotIn("@example.org", desc)
            self.assertEqual("all senders" in desc, not senders)
            self.assertEqual(expected, received)
