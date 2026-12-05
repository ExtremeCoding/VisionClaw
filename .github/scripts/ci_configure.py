#!/usr/bin/env python3
"""Prepare samples/CameraAccess for a signed CI build.

1. Writes CameraAccess/Secrets.swift from Secrets.swift.example, using values from
   environment variables (only the ones that are set and non-empty are replaced).
2. Switches the app target (the build configurations that use
   CameraAccess/Info.plist) to manual signing with your team, bundle ID and
   provisioning profile, and sets the build number.

Usage: python3 ci_configure.py <path to samples/CameraAccess>
Signing env vars: TEAM_ID, BUNDLE_ID, PROFILE_NAME, BUILD_NUMBER (required)
                  META_APP_ID, META_CLIENT_TOKEN (optional)
"""
import os
import re
import sys
from pathlib import Path

# env var -> (Swift property, kind)
SECRETS = {
    "GEMINI_API_KEY": ("geminiAPIKey", "str"),
    "CLOUD_GATEWAY_URL": ("cloudGatewayURL", "str"),
    "OPENCLAW_HOST": ("openClawHost", "str"),
    "OPENCLAW_PORT": ("openClawPort", "int"),
    "OPENCLAW_HOOK_TOKEN": ("openClawHookToken", "str"),
    "OPENCLAW_GATEWAY_TOKEN": ("openClawGatewayToken", "str"),
}
REQUIRED_SECRETS = {"GEMINI_API_KEY"}
APP_INFOPLIST = "INFOPLIST_FILE = CameraAccess/Info.plist;"


def fail(msg):
    print(f"::error::{msg}")
    sys.exit(1)


def env(name):
    return os.environ.get(name, "").strip()


def swift_string(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def pbx_string(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_secrets(project_dir):
    src = project_dir / "CameraAccess" / "Secrets.swift.example"
    dst = project_dir / "CameraAccess" / "Secrets.swift"
    if not src.exists():
        fail(f"{src} not found")
    text = src.read_text(encoding="utf-8")

    for var, (prop, kind) in SECRETS.items():
        value = env(var)
        if not value:
            if var in REQUIRED_SECRETS:
                fail(f"Secret {var} is required but empty")
            continue
        if kind == "int":
            if not value.isdigit():
                fail(f"{var} must be a whole number, got {value!r}")
            literal = value
        else:
            literal = swift_string(value)
        pattern = re.compile(rf"(static\s+let\s+{prop}\b[^=\n]*=\s*)[^\n]*")
        text, n = pattern.subn(lambda m: m.group(1) + literal, text)
        if n != 1:
            fail(f"Expected one '{prop}' in Secrets.swift.example, found {n}; "
                 "the upstream file changed, update ci_configure.py")
        print(f"Secrets.swift: set {prop}")

    dst.write_text(text, encoding="utf-8", newline="\n")


def set_setting(block, key, value):
    # Drop SDK-qualified variants such as "CODE_SIGN_IDENTITY[sdk=iphoneos*]".
    block = re.sub(rf'\n\s*"{key}\[[^\]]*\]" = [^\n]*;', "", block)
    line_re = re.compile(rf"(\n(\s*){key} = )[^\n]*;")
    if line_re.search(block):
        return line_re.sub(lambda m: m.group(1) + value + ";", block, count=1)
    indent = re.search(r"\n(\s*)\w", block).group(1)
    return f"\n{indent}{key} = {value};" + block


def configure_signing(project_dir):
    pbx = project_dir / "CameraAccess.xcodeproj" / "project.pbxproj"
    text = pbx.read_text(encoding="utf-8")

    required = {k: env(k) for k in ("TEAM_ID", "BUNDLE_ID", "PROFILE_NAME", "BUILD_NUMBER")}
    missing = [k for k, v in required.items() if not v]
    if missing:
        fail(f"Missing env vars: {', '.join(missing)}")

    settings = {
        "CODE_SIGN_STYLE": "Manual",
        "CODE_SIGN_IDENTITY": pbx_string("Apple Distribution"),
        "DEVELOPMENT_TEAM": required["TEAM_ID"],
        "PRODUCT_BUNDLE_IDENTIFIER": pbx_string(required["BUNDLE_ID"]),
        "PROVISIONING_PROFILE_SPECIFIER": pbx_string(required["PROFILE_NAME"]),
        "CURRENT_PROJECT_VERSION": pbx_string(required["BUILD_NUMBER"]),
    }
    # Info.plist reads these as $(META_APP_ID) and $(CLIENT_TOKEN).
    if env("META_APP_ID"):
        settings["META_APP_ID"] = pbx_string(env("META_APP_ID"))
    if env("META_CLIENT_TOKEN"):
        settings["CLIENT_TOKEN"] = pbx_string(env("META_CLIENT_TOKEN"))

    count = 0

    def patch(m):
        nonlocal count
        body = m.group(2)
        if APP_INFOPLIST not in body:
            return m.group(0)
        count += 1
        for key, value in settings.items():
            body = set_setting(body, key, value)
        return m.group(1) + body + m.group(3)

    text = re.sub(r"(buildSettings = \{)(.*?)(\n\s*\};)", patch, text, flags=re.S)
    if count == 0:
        fail(f"No build configuration with '{APP_INFOPLIST}' found in project.pbxproj")
    pbx.write_text(text, encoding="utf-8", newline="\n")
    print(f"project.pbxproj: signing configured in {count} app build configuration(s)")


def main():
    if len(sys.argv) != 2:
        fail("usage: ci_configure.py <samples/CameraAccess>")
    project_dir = Path(sys.argv[1])
    write_secrets(project_dir)
    configure_signing(project_dir)


if __name__ == "__main__":
    main()
