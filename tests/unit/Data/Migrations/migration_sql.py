"""Helpers for the migration tests: the offline (MySQL) SQL of a revision and the schema a list of statements builds.

The migrations are rendered offline as MySQL SQL (Alembic "as_sql" mode into a buffer) and compared with the DDL
that Base.metadata produces for MySQL. No database is contacted and env.py is not used.
"""
import re
from pathlib import Path

from Models.Entities import Base

PROJECT_ROOT = Path(__file__).resolve().parents[4]
MIGRATIONS_DIR = PROJECT_ROOT / "Data" / "Migrations"
TABLE_NAMES = [table.name for table in Base.metadata.sorted_tables]

CREATE_TABLE = re.compile(r"CREATE TABLE `(\w+)` \((.*)\)$")
CREATE_INDEX = re.compile(r"CREATE (?:UNIQUE )?INDEX `\w+` ON `(\w+)`")
CREATE_TRIGGER = re.compile(r"CREATE TRIGGER `\w+` BEFORE UPDATE ON `(\w+)`")
ADD_COLUMN = re.compile(r"ALTER TABLE `(\w+)` ADD COLUMN ((`\w+`) .*)$")
DROP_COLUMN = re.compile(r"ALTER TABLE `(\w+)` DROP COLUMN (`\w+`)$")
MODIFY_COLUMN = re.compile(r"ALTER TABLE `(\w+)` MODIFY (`\w+`) (.*)$")
ADD_CONSTRAINT = re.compile(r"ALTER TABLE `(\w+)` ADD (CONSTRAINT `\w+` .*)$")
DROP_CONSTRAINT = re.compile(r"ALTER TABLE `(\w+)` DROP (?:FOREIGN KEY|CHECK|INDEX) `(\w+)`$")
DROP_INDEX = re.compile(r"DROP INDEX `(\w+)` ON `(\w+)`$")
DROP_TABLE = re.compile(r"DROP TABLE `(\w+)`$")
DATA_STATEMENT = re.compile(r"(?:INSERT INTO|UPDATE) `(\w+)`")
REFERENCES = re.compile(r"REFERENCES `(\w+)`")


def normalise(statement):
    return " ".join(statement.split()).rstrip(";").strip()


def split_clauses(body):
    """The clauses of a CREATE TABLE body: split at the commas outside parentheses, so a column type such as
    DECIMAL(18, 2) or a constraint over several columns stays one clause."""
    clauses, depth, start = [], 0, 0
    for position, character in enumerate(body):
        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
        elif character == "," and depth == 0:
            clauses.append(body[start:position].strip())
            start = position + 1
    clauses.append(body[start:].strip())
    return clauses


def apply_to_schema(statements, schema=None):
    """Apply DDL statements to a schema description and return it:
    {table: {"definition": {column / constraint clauses}, "indexes": {...}, "triggers": {...}}}.

    Understands the statements the migrations emit: CREATE TABLE / INDEX / TRIGGER, DROP TABLE / INDEX, and ALTER
    TABLE ... ADD / DROP / MODIFY COLUMN, ADD CONSTRAINT and DROP FOREIGN KEY / CHECK / INDEX. Data statements (INSERT,
    UPDATE) do not change the schema and are skipped; the tests of a revision check them themselves. Any other
    statement fails the test, so a migration cannot do something these tests do not check.
    """
    schema = {} if schema is None else {table: {part: set(items) for part, items in parts.items()}
                                        for table, parts in schema.items()}
    for statement in map(normalise, statements):
        if match := CREATE_TABLE.match(statement):
            schema.setdefault(match.group(1), {"definition": set(), "indexes": set(), "triggers": set()})
            schema[match.group(1)]["definition"] = set(split_clauses(match.group(2)))
        elif match := CREATE_INDEX.match(statement):
            schema[match.group(1)]["indexes"].add(statement)
        elif match := CREATE_TRIGGER.match(statement):
            schema[match.group(1)]["triggers"].add(statement)
        elif match := ADD_COLUMN.match(statement):
            schema[match.group(1)]["definition"].add(match.group(2))
        elif match := DROP_COLUMN.match(statement):
            definition = schema[match.group(1)]["definition"]
            dropped = {clause for clause in definition if clause.startswith(f"{match.group(2)} ")}
            assert dropped, f"{statement}: no such column"
            definition -= dropped
        elif match := MODIFY_COLUMN.match(statement):
            definition = schema[match.group(1)]["definition"]
            modified = {clause for clause in definition if clause.startswith(f"{match.group(2)} ")}
            assert modified, f"{statement}: no such column"
            definition -= modified
            definition.add(f"{match.group(2)} {match.group(3)}")
        elif match := ADD_CONSTRAINT.match(statement):
            schema[match.group(1)]["definition"].add(match.group(2))
        elif match := DROP_CONSTRAINT.match(statement):
            # MySQL drops a unique constraint with DROP INDEX: the name is looked up among both.
            table = schema[match.group(1)]
            constraints = {clause for clause in table["definition"]
                           if clause.startswith(f"CONSTRAINT `{match.group(2)}` ")}
            indexes = {index for index in table["indexes"] if f"INDEX `{match.group(2)}` " in index}
            assert constraints or indexes, f"{statement}: no such constraint"
            table["definition"] -= constraints
            table["indexes"] -= indexes
        elif match := DROP_INDEX.match(statement):
            indexes = schema[match.group(2)]["indexes"]
            dropped = {index for index in indexes if f"INDEX `{match.group(1)}` " in index}
            assert dropped, f"{statement}: no such index"
            indexes -= dropped
        elif match := DROP_TABLE.match(statement):
            assert schema.pop(match.group(1), None) is not None, f"{statement}: no such table"
        elif DATA_STATEMENT.match(statement):
            continue
        elif statement:
            raise AssertionError(f"unexpected statement: {statement}")
    return schema


def column_clause(schema, table_name, column_name):
    """The definition clause of one column, e.g. "`Active` BOOL NOT NULL DEFAULT true"."""
    clauses = [clause for clause in schema[table_name]["definition"] if clause.startswith(f"`{column_name}` ")]
    assert len(clauses) == 1, schema[table_name]["definition"]
    return clauses[0]
