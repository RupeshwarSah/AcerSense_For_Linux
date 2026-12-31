"""Check local BOMs against reviewed CycloneDX 1.6 data, with no HTTP resolver."""
import hashlib
import json
from pathlib import Path
import sys
import jsonschema
from referencing import Registry, Resource

PINS = {
    "bom-1.6.schema.json": "3e92dddbc30cf7f6a02b80f0942b1a4cfd4fb1c26f1dfc4310afa9d613cafb93",
    "jsf-0.82.schema.json": "8bae002c25e723db7ee1f26afde680ae1a2b1a8f6b4b4b0fd65dc3becb090aae",
    "spdx.schema.json": "baa9d3bd1ed57b6751b0887edead6b5063ff53ff7429cf85d476c6c94af0166e",
}


def validate(directory, reports):
    registry = Registry()
    schemas = {}
    for name, expected in PINS.items():
        data = (directory / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("Unreviewed schema")
        schema = schemas[name] = json.loads(data)
        registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))
    validator = jsonschema.Draft7Validator(schemas["bom-1.6.schema.json"], registry=registry)
    for report in reports:
        validator.validate(json.loads(report.read_bytes()))
        print("Schema passed", report.name)


if __name__ == "__main__":
    validate(Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]])
