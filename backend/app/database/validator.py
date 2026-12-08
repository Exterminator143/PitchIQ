import sqlglot
from sqlglot import exp
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import traverse_scope

class UnsafeSQL(ValueError):
    pass

NODES = set("""
Select From With CTE Table TableAlias Identifier Column Star Alias Subquery Join Where Group Having
Order Ordered Limit Offset Distinct Literal Null Boolean Paren And Or Not EQ NEQ GT GTE LT LTE Is
Between In Like ILike Add Sub Mul Div IntDiv Mod Neg Case If Filter Window WindowSpec
DataType DataTypeParam Tuple
""".split())

FUNCTIONS = set("""
ABS AVG CAST TRY_CAST CEIL FLOOR ROUND COALESCE IF NULLIF COUNT SUM MIN MAX MEDIAN
STDDEV STDDEV_POP STDDEV_SAMP VARIANCE VAR_POP VAR_SAMP LOWER UPPER LENGTH TRIM
CONCAT SUBSTRING REPLACE DATE_TRUNC TIMESTAMP_TRUNC EXTRACT YEAR MONTH DAY DATE_PART
ROW_NUMBER RANK DENSE_RANK LAG LEAD FIRST_VALUE LAST_VALUE PERCENT_RANK NTILE
GREATEST LEAST STRFTIME TIME_TO_STR STRING_AGG GROUP_CONCAT COUNT_IF
""".split())

DATE_UNITS = set('YEAR QUARTER MONTH WEEK DAY HOUR MINUTE SECOND MILLISECOND MICROSECOND DOW DOY'.split())

def validate_sql(sql, schema):
    try:
        statements = sqlglot.parse(sql, read="duckdb")
        if len(statements) != 1 or not isinstance(statements[0], exp.Select):
            raise UnsafeSQL("Only one SELECT statement is permitted.")
        tree = statements[0]
        if any(with_.args.get("recursive") for with_ in tree.find_all(exp.With)):
            raise UnsafeSQL("Recursive CTEs are disabled.")
        for node in tree.walk():
            if type(node).__name__ in NODES:
                continue
            if isinstance(node, exp.Var) and node.name.upper() in DATE_UNITS:
                continue
            if isinstance(node, exp.Func):
                name = node.name.upper() if isinstance(node, exp.Anonymous) else node.sql_name()
                if name not in FUNCTIONS:
                    raise UnsafeSQL("The query uses an unapproved function.")
            else:
                raise UnsafeSQL("The query uses an unapproved SQL construct.")
        for table in tree.find_all(exp.Table):
            if table.db or table.catalog or not isinstance(table.this, exp.Identifier):
                raise UnsafeSQL("Only named tables in the selected dataset are allowed.")
        for scope in traverse_scope(tree):
            for source in scope.sources.values():
                if isinstance(source, exp.Table) and source.name.casefold() not in schema:
                    raise UnsafeSQL("The query references a table outside the selected dataset.")
        qualify(tree, dialect="duckdb", schema=schema, validate_qualify_columns=True,
                allow_partial_qualification=False)
        return f'SELECT * FROM ({tree.sql(dialect="duckdb", comments=False)}) AS result LIMIT 501'
    except UnsafeSQL:
        raise
    except sqlglot.errors.OptimizeError as exc:
        raise UnknownColumn("A query column could not be resolved.") from exc
    except (sqlglot.errors.SqlglotError, RecursionError) as exc:
        raise QuerySyntax("The query could not be parsed.") from exc

class UnknownColumn(ValueError):
    pass

class QuerySyntax(ValueError):
    pass

