"""Offline contracts for the two import formats. No tenant or credentials required."""

import base64
import json
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from test_mail_workflow import MailCase

from nortivation import outlook

ROOT = Path(__file__).resolve().parents[1] / "integrations" / "power-automate"
BASE = "Nortivation-Outlook-OneDrive"
SCHEMA = "Nortivation OneDrive folder (nvt_MailFolder)"
OUTLOOK = "shared_office365"
DRIVE = "shared_onedriveforbusiness"
API = "/providers/Microsoft.PowerApps/apis/"
TRIGGER = "When_a_new_email_arrives_(V3)"
EXPORT = "Export_email_(V2)"


class PowerAutomateAPI(MailCase):
    def test_kit_uses_only_bundled_files_and_never_opens_the_profile(self):
        with patch.object(outlook, "db", side_effect=AssertionError):
            kit = self.call("power-automate")
        self.assertEqual(set(kit), {"standard", "legacy", "solution", "tool"})
        for key, suffix in (("standard", ""), ("solution", "-Solution")):
            self.assertEqual(
                base64.b64decode(kit[key], validate=True),
                (ROOT / f"{BASE}{suffix}.zip").read_bytes(),
            )
        with ZipFile(ROOT / f"{BASE}.zip") as archive:
            self.assertEqual(
                kit["legacy"],
                {name: json.loads(archive.read(name)) for name in archive.namelist()},
            )
        self.assertEqual(
            kit["tool"],
            (ROOT / "Nortivation-Power-Automate.html").read_text(encoding="utf-8"),
        )
        self.assertNotIn("Nortivation-Outlook-OneDrive", json.dumps(self.state()))

    def test_no_external_origin_paths_or_sender_data(self):
        url = "/api/outlook/power-automate"
        for headers in ({"Origin": "https://example.org"}, {"X-Nortivation": "0"}):
            self.assertEqual(
                self.client.post(url, headers=headers, json={}).status_code, 403
            )
        self.assertIn(self.client.get(url).status_code, {404, 405})
        for key in ("path", "folder", "from", "filename"):
            response = self.client.post(url, json={key: "private@example.org"})
            self.assertEqual(response.status_code, 422)
            self.assertNotIn("private", response.text)
        with patch.object(outlook, "FLOW_FILES", self.home / "missing"):
            error = self.call("power-automate", code=503)
            self.assertNotIn(str(self.home), json.dumps(error))


class PowerAutomateTests(unittest.TestCase):
    def test_offline_page_embeds_only_the_distributed_packages(self):
        html = (ROOT / "Nortivation-Power-Automate.html").read_text(encoding="utf-8")
        _, data = html.split('<script type="application/json" id="package">')
        bundled = json.loads(data.split("</script>", 1)[0])
        self.assertEqual(set(bundled), {"legacy", "standard", "solution"})
        standard = (ROOT / f"{BASE}.zip").read_bytes()
        solution = (ROOT / f"{BASE}-Solution.zip").read_bytes()
        self.assertEqual(base64.b64decode(bundled["standard"], validate=True), standard)
        builder = runpy.run_path(str(ROOT / "build_legacy.py"))
        self.assertEqual(
            html,
            builder["offline_page"](bundled["legacy"], standard, solution),
            "Rebuild the offline page after changing the desktop configurator.",
        )
        self.assertIn("connect-src 'none'", html)
        self.assertNotIn("<script src=", html)
        with ZipFile(ROOT / f"{BASE}.zip") as package:
            self.assertEqual(
                bundled["legacy"],
                {name: json.loads(package.read(name)) for name in package.namelist()},
            )
        self.assertEqual(
            base64.b64decode(bundled["solution"], validate=True),
            (ROOT / f"{BASE}-Solution.zip").read_bytes(),
        )

    def check_package(self, package, names):
        self.assertIsNone(package.testzip())
        self.assertCountEqual(package.namelist(), names)

    def check_flow(self, definition, folder):
        self.assertEqual(list(definition["triggers"]), [TRIGGER])
        trigger = definition["triggers"][TRIGGER]
        self.assertEqual(trigger["type"], "OpenApiConnectionNotification")
        self.assertEqual(trigger["splitOn"], "@triggerOutputs()?['body/value']")
        self.assertEqual(
            trigger["inputs"]["parameters"],
            {
                "folderPath": "Inbox",
                "includeAttachments": False,
                "importance": "Any",
                "fetchOnlyWithAttachment": False,
            },
        )
        self.assertEqual(list(definition["actions"]), ["Without_attachments"])
        branch = definition["actions"]["Without_attachments"]
        self.assertEqual(branch["type"], "If")
        self.assertEqual(
            branch["expression"],
            {"and": [{"equals": ["@triggerOutputs()?['body/hasAttachments']", False]}]},
        )
        self.assertEqual(branch["else"], {"actions": {}})
        self.assertEqual(set(branch["actions"]), {EXPORT, "Create_file"})
        export = branch["actions"][EXPORT]
        create = branch["actions"]["Create_file"]
        self.assertEqual(export["runAfter"], {})
        self.assertEqual(create["runAfter"], {EXPORT: ["Succeeded"]})
        self.assertEqual(
            export["inputs"]["parameters"],
            {"messageId": "@triggerOutputs()?['body/id']"},
        )
        self.assertEqual(
            create["inputs"]["parameters"],
            {
                "folderPath": folder,
                "name": "@concat(guid(), '.eml')",
                "body": "@body('Export_email_(V2)')",
            },
        )
        for step, connector, operation in (
            (trigger, OUTLOOK, "OnNewEmailV3"),
            (export, OUTLOOK, "ExportEmail_V2"),
            (create, DRIVE, "CreateFile"),
        ):
            self.assertEqual(
                step["inputs"]["host"],
                {
                    "apiId": API + connector,
                    "connectionName": connector,
                    "operationId": operation,
                },
            )
            self.assertIn(
                "outputs", step["runtimeConfiguration"]["secureData"]["properties"]
            )
            if step is not trigger:
                self.assertEqual(step["type"], "OpenApiConnection")
                self.assertIn(
                    "inputs", step["runtimeConfiguration"]["secureData"]["properties"]
                )

    def test_solution_package(self):
        source = ROOT / "solution"
        (workflow,) = (source / "Workflows").glob("*.json")
        name = workflow.relative_to(source).as_posix()
        env = "environmentvariabledefinitions/nvt_MailFolder/environmentvariabledefinition.xml"
        with ZipFile(ROOT / f"{BASE}-Solution.zip") as package:
            self.check_package(
                package,
                {
                    "solution.xml",
                    "customizations.xml",
                    "[Content_Types].xml",
                    name,
                    env,
                },
            )
            data = json.loads(package.read(name))
            self.assertEqual(data, json.loads(workflow.read_bytes()))
            variable = ET.fromstring(package.read(env))
            manifest = ET.fromstring(package.read("solution.xml")).find(
                "SolutionManifest"
            )
            components = ET.fromstring(package.read("customizations.xml"))
        self.assertEqual(manifest.findtext("Managed"), "0")
        (flow,) = components.findall("Workflows/Workflow")
        self.assertEqual(
            manifest.find("RootComponents/RootComponent[@type='29']").get("id"),
            flow.get("WorkflowId"),
        )
        self.assertEqual(flow.findtext("JsonFileName"), "/" + name)
        self.assertEqual(flow.findtext("Category"), "5")
        self.assertEqual(flow.findtext("StateCode"), "0")
        self.assertEqual(variable.get("schemaname"), "nvt_MailFolder")
        self.assertEqual(variable.findtext("isrequired"), "1")
        self.assertIsNone(variable.find("defaultvalue"))
        connectors = {
            c.get("connectionreferencelogicalname"): c.findtext("connectorid")
            for c in components.findall("connectionreferences/connectionreference")
        }
        self.assertCountEqual(connectors.values(), [API + OUTLOOK, API + DRIVE])
        props = data["properties"]
        self.assertEqual(set(props["connectionReferences"]), {OUTLOOK, DRIVE})
        for alias, ref in props["connectionReferences"].items():
            self.assertEqual(ref["api"], {"name": alias})
            self.assertEqual(set(ref["connection"]), {"connectionReferenceLogicalName"})
            logical = ref["connection"]["connectionReferenceLogicalName"]
            self.assertEqual(connectors[logical], API + alias)
        definition = props["definition"]
        self.assertEqual(
            set(definition["parameters"]), {"$authentication", "$connections", SCHEMA}
        )
        param = definition["parameters"][SCHEMA]
        self.assertEqual(param["metadata"]["schemaName"], variable.get("schemaname"))
        self.assertNotIn("defaultValue", param)
        self.check_flow(definition, f"@parameters('{SCHEMA}')")

    def test_legacy_package(self):
        with ZipFile(ROOT / f"{BASE}.zip") as package:
            manifest = json.loads(package.read("manifest.json"))
            index = json.loads(package.read("Microsoft.Flow/flows/manifest.json"))
            (flow,) = index["flowAssets"]["assetPaths"]
            prefix = f"Microsoft.Flow/flows/{flow}"
            self.check_package(
                package,
                {
                    "manifest.json",
                    "Microsoft.Flow/flows/manifest.json",
                    f"{prefix}/definition.json",
                    f"{prefix}/apisMap.json",
                    f"{prefix}/connectionsMap.json",
                },
            )
            files = {p: json.loads(package.read(p)) for p in package.namelist()}

        # Building from the solution must produce the same flow and bindings.
        builder = runpy.run_path(str(ROOT / "build_legacy.py"))
        self.assertEqual(files, builder["package_files"]())
        self.assertEqual(index["packageSchemaVersion"], "1.0")
        self.assertEqual(manifest["schema"], "1.0")
        resources = manifest["resources"]
        apis = files[f"{prefix}/apisMap.json"]
        connections = files[f"{prefix}/connectionsMap.json"]
        props = files[f"{prefix}/definition.json"]["properties"]
        self.assertEqual(set(apis), {OUTLOOK, DRIVE})
        self.assertEqual(set(connections), set(apis))
        self.assertEqual(set(props["connectionReferences"]), set(apis))
        self.assertEqual(resources[flow]["suggestedCreationType"], "New")
        self.assertEqual(resources[flow]["type"], "Microsoft.Flow/flows")
        dependencies = [*apis.values(), *connections.values()]
        self.assertCountEqual(resources, [flow, *dependencies])
        self.assertCountEqual(resources[flow]["dependsOn"], dependencies)
        for alias, api in apis.items():
            self.assertEqual(resources[api]["id"], API + alias)
            self.assertEqual(props["connectionReferences"][alias]["id"], API + alias)
            connection = resources[connections[alias]]
            self.assertEqual(connection["type"], "Microsoft.PowerApps/apis/connections")
            self.assertEqual(connection["configurableBy"], "User")
            self.assertEqual(connection["dependsOn"], [api])
            self.assertNotIn("id", connection)
        definition = props["definition"]
        self.assertEqual(
            set(definition["parameters"]), {"$authentication", "$connections"}
        )
        self.check_flow(definition, "/Nortivation-Inbox")
        actions = definition["actions"]["Without_attachments"]["actions"]
        for step in (*definition["triggers"].values(), *actions.values()):
            self.assertEqual(
                step["inputs"]["authentication"], "@parameters('$authentication')"
            )
