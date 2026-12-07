import os

import pyodbc
from sqlalchemy import create_engine

CONNECTION_STRING = os.environ.get("RETAIL_DB", "")


def connect() -> pyodbc.Connection:
    return pyodbc.connect(CONNECTION_STRING, autocommit=False)


engine = create_engine("mssql+pyodbc:///?odbc_connect=" + CONNECTION_STRING)
