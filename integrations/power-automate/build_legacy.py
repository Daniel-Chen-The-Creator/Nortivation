"""Maintainer tool. Derive the Legacy package from the editable solution flow."""

import base64
import json
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid5
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent
BASE = "Nortivation-Outlook-OneDrive"
NAME = "Nortivation - Outlook to OneDrive"
FOLDER = "/Nortivation-Inbox"
VERSION_DATE = "2026-12-29T01:16:00Z"
FLOW_ID = UUID("adff8663-1928-4f94-82ed-bf77f8b7fa0c")
API = "/providers/Microsoft.PowerApps/apis/"
CONNECTORS = {
    "shared_office365": (
        "Office 365 Outlook",
        "v1.0.1813/1.0.1813.4756/office365",
    ),
    "shared_onedriveforbusiness": (
        "OneDrive for Business",
        "v1.0.1814/1.0.1814.4751/onedriveforbusiness",
    ),
}


def resource_id(label):
    # Stable package identifiers. The importer binds real connections separately.
    return str(uuid5(FLOW_ID, label))


def package_files():
    (source,) = (ROOT / "solution" / "Workflows").glob("*.json")
    definition = json.loads(source.read_bytes())["properties"]["definition"]
    del definition["parameters"]["Nortivation OneDrive folder (nvt_MailFolder)"]
    actions = definition["actions"]["Without_attachments"]["actions"]
    actions["Create_file"]["inputs"]["parameters"]["folderPath"] = FOLDER
    for step in (*definition["triggers"].values(), *actions.values()):
        step["inputs"]["authentication"] = "@parameters('$authentication')"

    flow = resource_id("flow")
    apis = {}
    connections = {}
    refs = {}
    dependencies = []
    resources = {
        flow: {
            "type": "Microsoft.Flow/flows",
            "suggestedCreationType": "New",
            "creationType": "Existing, New, Update",
            "details": {"displayName": NAME},
            "configurableBy": "User",
            "hierarchy": "Root",
            "dependsOn": dependencies,
        }
    }
    for alias, (title, icon) in CONNECTORS.items():
        api = apis[alias] = resource_id("api/" + alias)
        connection = connections[alias] = resource_id("connection/" + alias)
        dependencies.extend((api, connection))
        details = {
            "displayName": title,
            "iconUri": f"https://static.powerapps.com/resource/ppcr/releases/{icon}/icon.png",
        }
        resources[api] = {
            "id": API + alias,
            "name": alias,
            "type": "Microsoft.PowerApps/apis",
            "suggestedCreationType": "Existing",
            "details": details,
            "configurableBy": "System",
            "hierarchy": "Child",
            "dependsOn": [],
        }
        resources[connection] = {
            "type": "Microsoft.PowerApps/apis/connections",
            "suggestedCreationType": "Existing",
            "creationType": "Existing",
            "details": details,
            "configurableBy": "User",
            "hierarchy": "Child",
            "dependsOn": [api],
        }
        prefix = alias.replace("_", "-")[:20]
        refs[alias] = {
            "connectionName": f"{prefix}-{resource_id('placeholder/' + alias)}",
            "source": "Embedded",
            "id": API + alias,
            "tier": "NotSpecified",
            "apiName": alias.removeprefix("shared_"),
        }

    prefix = f"Microsoft.Flow/flows/{flow}"
    return {
        "manifest.json": {
            "schema": "1.0",
            "details": {
                "displayName": NAME,
                "description": (
                    "Copies new Inbox mail from all senders to /Nortivation-Inbox as full EML. "
                    "Skips messages marked as having attachments. Use a private school folder."
                ),
                "createdTime": VERSION_DATE,
                "packageTelemetryId": resource_id("package"),
                "creator": "Nortivation",
                "sourceEnvironment": "Template",
            },
            "resources": resources,
        },
        "Microsoft.Flow/flows/manifest.json": {
            "packageSchemaVersion": "1.0",
            "flowAssets": {"assetPaths": [flow]},
        },
        f"{prefix}/definition.json": {
            "name": str(FLOW_ID),
            "id": f"/providers/Microsoft.Flow/flows/{FLOW_ID}",
            "type": "Microsoft.Flow/flows",
            "properties": {
                "apiId": API + "shared_logicflows",
                "displayName": NAME,
                "definition": definition,
                "connectionReferences": refs,
                "flowFailureAlertSubscribed": False,
                "isManaged": False,
            },
        },
        f"{prefix}/apisMap.json": apis,
        f"{prefix}/connectionsMap.json": connections,
    }


def offline_page(files, standard, solution):
    # Share the actual desktop UI and logic. The HTML can be opened offline
    # without module imports, a server, cookies or any runtime network access.
    web = ROOT.parents[1] / "nortivation" / "web"
    js = (web / "power-automate.js").read_text(encoding="utf-8")
    css = (web / "power-automate.css").read_text(encoding="utf-8")
    shell = (ROOT / "offline.html.in").read_text(encoding="utf-8")
    payload = {
        "legacy": files,
        "standard": base64.b64encode(standard).decode("ascii"),
        "solution": base64.b64encode(solution).decode("ascii"),
    }
    data = json.dumps(payload, separators=(",", ":")).replace("<", r"\u003c")
    return (
        shell.replace("/* FLOW_STYLES */", css.rstrip())
        .replace(
            "/* FLOW_SCRIPT */", js.replace("export function ", "function ", 1).rstrip()
        )
        .replace("FLOW_RESOURCES", data)
    )


def build():
    files = package_files()
    stamp = datetime.fromisoformat(VERSION_DATE).timetuple()[:6]
    with ZipFile(ROOT / f"{BASE}.zip", "w") as package:
        for name, data in files.items():
            info = ZipInfo(name, date_time=stamp)
            info.create_system = 0
            info.external_attr = 0x20
            package.writestr(info, json.dumps(data, indent=2), ZIP_DEFLATED)

    standard = (ROOT / f"{BASE}.zip").read_bytes()
    solution = (ROOT / f"{BASE}-Solution.zip").read_bytes()
    page = ROOT / "Nortivation-Power-Automate.html"
    page.write_text(offline_page(files, standard, solution), encoding="utf-8")


if __name__ == "__main__":
    build()
