from .reports import accounting_export, outstanding


def run() -> None:
    for row in outstanding(30):
        print(row)
    accounting_export()
