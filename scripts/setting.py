"""Print one value from settings.toml, for the shell scripts: python scripts/setting.py bucket"""
import pathlib
import sys
import tomllib

print(tomllib.loads((pathlib.Path(__file__).resolve().parents[1] / "settings.toml").read_text())[sys.argv[1]])
