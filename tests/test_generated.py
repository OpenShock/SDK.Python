"""The generated package matches the committed OpenAPI document."""

import importlib
import importlib.util
import json
import pkgutil
import sys
from pathlib import Path

import openshock.rest.api

ROOT = Path(__file__).resolve().parent.parent
SPEC = json.loads((ROOT / "openapi" / "openapi.json").read_text(encoding="utf-8"))
METHODS = {"get", "put", "post", "delete", "patch", "head", "options", "trace"}


def operation_modules():
    for tag in pkgutil.iter_modules(openshock.rest.api.__path__):
        package = importlib.import_module(f"openshock.rest.api.{tag.name}")
        for module in pkgutil.iter_modules(package.__path__):
            yield importlib.import_module(f"{package.__name__}.{module.name}")


def test_every_operation_has_a_module_with_sync_and_async_variants():
    operations = [op for item in SPEC["paths"].values() for method, op in item.items() if method in METHODS]
    modules = list(operation_modules())
    assert len(operations) > 0
    assert len(modules) == len(operations)
    for module in modules:
        # Operations without a response body only get the *_detailed pair.
        for variant in ("sync_detailed", "asyncio_detailed"):
            assert callable(getattr(module, variant, None)), f"{module.__name__}.{variant}"
        assert hasattr(module, "sync") == hasattr(module, "asyncio")


def test_every_schema_has_a_model():
    import openshock.rest.models as models

    assert len(models.__all__) >= len(SPEC["components"]["schemas"])


def test_spec_preparation():
    spec = importlib.util.spec_from_file_location("generate", ROOT / "scripts" / "generate.py")
    assert spec and spec.loader
    generate = importlib.util.module_from_spec(spec)
    sys.modules["generate"] = generate
    spec.loader.exec_module(generate)

    document = {
        "openapi": "3.2.0",
        "paths": {
            "/x": {
                "parameters": [],
                "post": {
                    "requestBody": {
                        "content": {"application/json": {"a": 1}, "text/json": {}, "application/*+json": {}}
                    },
                    "responses": {
                        "200": {"content": {"application/json": {"b": 2}, "text/plain": {}}},
                        "201": {"content": {"text/plain": {"c": 3}}},
                        "204": {},
                    },
                },
            }
        },
    }
    post = generate.prepare(document)["paths"]["/x"]["post"]
    assert document["openapi"] == "3.1.0"
    assert post["requestBody"]["content"] == {"application/json": {"a": 1}}
    assert post["responses"]["200"]["content"] == {"application/json": {"b": 2}}
    assert post["responses"]["201"]["content"] == {"text/plain": {"c": 3}}
