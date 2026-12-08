import json
import sys
from pathlib import Path

import duckdb

from app.database.connection import open_readonly
from app.database.queries import scalar

def main():
    try:
        with open_readonly(Path(sys.argv[1])) as connection:
            cursor = connection.execute(sys.stdin.read())
            columns = [column[0] for column in cursor.description]
            raw = cursor.fetchmany(501)
            rows = []
            size = 0
            for record in raw[:500]:
                row = dict(zip(columns, map(scalar, record)))
                size += len(json.dumps(row, allow_nan=False, ensure_ascii=True))
                if size > 2_000_000:
                    break
                rows.append(row)
            print(json.dumps({"columns": columns, "rows": rows, "truncated": len(rows) < len(raw)}, allow_nan=False))
    except (duckdb.BinderException, duckdb.ParserException):
        return 2
    except duckdb.Error:
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())

