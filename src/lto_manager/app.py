from __future__ import annotations

from .db import Database
from .ui import LTOManagerApp


def main() -> None:
    db = Database()
    app = LTOManagerApp(db)
    try:
        app.mainloop()
    finally:
        db.close()
