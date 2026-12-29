"""Offline contracts for the two import formats. No tenant or credentials required."""

import json
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1] / "integrations" / "power-automate"
BASE = "Nortivation-Outlook-OneDrive"
SCHEMA = "Nortivation OneDrive folder (nvt_MailFolder)"
OUTLOOK = "shared_office365"
DRIVE = "shared_onedriveforbusiness"
API = "/providers/Microsoft.PowerApps/apis/"
TRIGGER = "When_a_new_email_arrives_(V3)"
EXPORT = "Export_email_(V2)"


class PowerAutomateTests(unittest.TestCase):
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
