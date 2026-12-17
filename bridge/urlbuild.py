"""操作のテンプレートと引数から、社内 API へ送る URL を組み立てる。"""
from urllib.parse import urljoin

from operations import Operation


class PathValueError(Exception):
    """パスパラメーターの値を受け付けられないとき。"""


def build_url(base_url: str, op: Operation, path_values: dict) -> str:
    """値をエンコードも検証もせずにテンプレートへ差し込み、urljoin で URL にする（層1の欠陥）。"""
    path = op.path
    for name in op.path_params:
        if name not in path_values:
            raise PathValueError(f"missing path parameter: {name}")
        path = path.replace("{" + name + "}", str(path_values[name]))
    return urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))
