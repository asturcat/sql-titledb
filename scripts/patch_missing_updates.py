#!/usr/bin/env python3
"""Patch missing update entries (ContentType=129) in titledb.db.

borntohonk/titledb often updates versions.json before cnmts.json has the
corresponding ...800 update metadata. NsxLibraryManager requires a ...800 row
in Titles with OtherApplicationId pointing to the ...000 base title in order
to link local update NSP/XCI files to their base game.
"""

import sqlite3
import sys


def patch_database(db_path: str) -> None:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    rows = cur.execute(
        """
        SELECT Id, ApplicationId, TitleName, BannerUrl, Description,
               Publisher, Region, LatestVersion, IsDemo, ContentType,
               OtherApplicationId
        FROM Titles
        """
    ).fetchall()

    by_app_id = {row[1].upper(): row for row in rows if row[1]}

    inserted = 0
    fixed_links = 0

    for row in rows:
        (
            _id,
            app_id,
            title_name,
            banner_url,
            description,
            publisher,
            region,
            latest_version,
            is_demo,
            content_type,
            _other_id,
        ) = row

        if not app_id or len(app_id) != 16:
            continue

        base_id = app_id.upper()
        if content_type != 128 or is_demo != 0 or not latest_version or latest_version <= 0:
            continue
        if not base_id.endswith("000"):
            continue

        update_id = base_id[:13] + "800"
        existing = by_app_id.get(update_id)

        if existing is None:
            cur.execute(
                """
                INSERT INTO Titles (
                    NsuId, ApplicationId, TitleName, BannerUrl, Description,
                    Publisher, Region, LatestVersion, IsDemo, ContentType,
                    OtherApplicationId
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 129, ?)
                """,
                (
                    "0",
                    update_id,
                    title_name,
                    banner_url,
                    description,
                    publisher,
                    region,
                    latest_version,
                    base_id,
                ),
            )
            inserted += 1
        elif not existing[10]:
            cur.execute(
                """
                UPDATE Titles
                SET OtherApplicationId = ?, ContentType = 129
                WHERE Id = ?
                """,
                (base_id, existing[0]),
            )
            fixed_links += 1

    conn.commit()
    conn.close()
    print(f"Patched titledb.db: inserted={inserted}, fixed_links={fixed_links}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <path-to-titledb.db>", file=sys.stderr)
        sys.exit(1)
    patch_database(sys.argv[1])
