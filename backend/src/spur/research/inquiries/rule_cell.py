"""Run one original or perturbed input in a fresh offline container. No host evaluation."""

import contextlib
import io
import json
import sys


def main():
    request = json.load(sys.stdin)
    missing = set()

    class Record(dict):
        """Record ordinary missing-key reads, including dict.get with a default."""

        def __init__(self, row, position):
            super().__init__(row)
            self.position = position

        def __missing__(self, key):
            if isinstance(key, str) and len(missing) < 64:
                missing.add((self.position, key[:64]))
            raise KeyError(key)

        def get(self, key, default=None, /):
            try:
                return self[key]
            except KeyError:
                return default

    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            namespace = {"__name__": "__main__"}
            exec(compile(request["code"], "transform.py", "exec"), namespace)
            transform = namespace["transform"]
            values = [transform(Record(row, i)) for i, row in enumerate(request["rows"])]
            output = json.dumps({"values": values, "missing": sorted(missing)}, ensure_ascii=False, allow_nan=False)
    except Exception as exc:
        output = json.dumps({"error": f"{type(exc).__name__} {str(exc)[:300]}"})
    print(output)


if __name__ == "__main__":
    main()
