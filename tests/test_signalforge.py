"""The AlphaBox Terminal page (signalforge/ source, built flat into web/)."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
SRC = ROOT / "signalforge"


def test_built_page_and_its_assets_are_in_web():
    html = (WEB / "signalforge.html").read_text()
    refs = re.findall(r'(?:src|href)="(/[^"]+)"', html)
    assets = [ref for ref in refs if ref.startswith("/signalforge-")]
    assert any(ref.endswith(".js") for ref in assets)
    assert any(ref.endswith(".css") for ref in assets)
    for ref in refs:
        if ref == "/favicon.svg":
            continue
        assert (WEB / ref.lstrip("/")).is_file(), ref
    for asset in assets:
        assert (WEB / asset.lstrip("/")).is_file(), asset


def test_published_manifest_matches_web():
    manifest = json.loads((SRC / ".published-files.json").read_text())
    assert "signalforge.html" in manifest
    assert any(name.startswith("signalforge-") and name.endswith(".js") for name in manifest)
    for name in manifest:
        assert (WEB / name).is_file(), name


def test_stylesheet_fonts_exist_in_web():
    css = next(WEB.glob("signalforge-*.css")).read_text()
    for ref in re.findall(r"url\((/[^)]+)\)", css):
        assert (WEB / ref.lstrip("/")).is_file(), ref


def test_terminal_is_a_static_page_without_server_dependencies():
    assert not (SRC / "api").exists()
    assert not (SRC / "db").exists()
    assert not (SRC / "src" / "lib" / "market-data.ts").exists()
    package = json.loads((SRC / "package.json").read_text())
    deps = set(package.get("dependencies", {})) | set(package.get("devDependencies", {}))
    for forbidden in ("hono", "@hono/node-server", "@trpc/server", "drizzle-orm", "mysql2", "jose", "@aws-sdk/client-s3", "kimi-plugin-inspect-react"):
        assert forbidden not in deps, forbidden
    assert "vite-plugin-pwa" not in deps


def test_site_navigation_links_to_the_terminal():
    ui = (WEB / "ui.js").read_text()
    assert 'href="signalforge.html"' in ui
    assert '"signalforge.html"' in ui
