
import sqlite3
from pathlib import Path
from datetime import datetime

# Project folder
BASE_DIR = Path(__file__).resolve().parent

# Original database
DATABASE_PATH = BASE_DIR / "school.db"

# Backup folder
BACKUP_DIR = BASE_DIR / "backups"


def create_backup():

    if not DATABASE_PATH.exists():
        print("ERROR: school.db file not found!")
        return False

    BACKUP_DIR.mkdir(exist_ok=True)

    # One backup per day
    today = datetime.now().strftime("%Y-%m-%d")
    backup_path = BACKUP_DIR / f"SchoolDesk_{today}.db"

    if backup_path.exists():
        print("Today's backup already exists.")
        return True

    source = None
    destination = None

    try:
        source = sqlite3.connect(str(DATABASE_PATH))
        destination = sqlite3.connect(str(backup_path))

        # Safe SQLite database backup
        source.backup(destination)

        print("Database backup created successfully!")
        print(f"Backup location: {backup_path}")

        return True

    except Exception as error:
        print(f"Backup failed: {error}")

        if backup_path.exists():
            backup_path.unlink()

        return False

    finally:
        if destination:
            destination.close()

        if source:
            source.close()


if __name__ == "__main__":
    create_backup()
