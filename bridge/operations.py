"""公開用の仕様書（openapi.json）から、ブリッジが取り次ぐ操作の一覧を作る。"""
import json
import pathlib
import re
from dataclasses import dataclass

HTTP_METHODS = ("get", "post", "put", "patch", "delete")


class OperationError(Exception):
    """取り次ぐ操作を決められないとき。"""


@dataclass(frozen=True)
class Operation:
    name: str
    method: str
    path: str
    summary: str
    path_params: tuple[str, ...]
    query_params: tuple[str, ...]


def _load() -> dict[str, Operation]:
    spec = json.loads((pathlib.Path(__file__).parent / "openapi.json").read_text(encoding="utf-8"))
    ops = {}
    for path, item in spec["paths"].items():
        for method in HTTP_METHODS:
            if method not in item:
                continue
            o = item[method]
            params = o.get("parameters", [])
            ops[o["operationId"]] = Operation(
                name=o["operationId"],
                method=method.upper(),
                path=path,
                summary=o["summary"],
                path_params=tuple(p["name"] for p in params if p["in"] == "path"),
                query_params=tuple(p["name"] for p in params if p["in"] == "query"),
            )
    return ops


DECLARED = _load()


def resolve(method: str, path: str) -> Operation:
    """メソッドと経路のテンプレートから操作を決める（汎用の道具 invoke_operation 用）。

    仕様書に無い組み合わせでも、渡されたとおりの操作として取り次いでしまう（層2の欠陥）。
    """
    for op in DECLARED.values():
        if op.method == method and op.path == path:
            return op
    return Operation("adhoc", method, path, "", tuple(re.findall(r"\{([^{}]+)\}", path)), ())
