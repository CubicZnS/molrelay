"""Extract a small offline index from the pinned chemicals data wheel, without importing it."""

import hashlib
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from molrelay.planner import valid_cas

DIGEST = "f85ef7f36e77fee634686c26562929ee61026cd548d89cebd57b2251ca843d6e"


def build(wheel: Path, dest: Path):
    if hashlib.sha256(wheel.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected chemicals wheel")
    with ZipFile(wheel) as data, closing(sqlite3.connect(dest / "catalog.sqlite")) as db, db:
        (dest / "chemicals-LICENSE.txt").write_bytes(
            data.read("chemicals-1.5.2.dist-info/licenses/LICENSE.txt")
        )
        db.execute(
            "CREATE TABLE molecules(cas TEXT PRIMARY KEY, name TEXT, smiles TEXT, inchi_key TEXT) WITHOUT ROWID"
        )
        for name in (
            "chemical identifiers pubchem large",
            "chemical identifiers pubchem small",
            "chemical identifiers example user db",
            "Inorganic db",
            "Anion db",
            "Cation db",
        ):
            with data.open("chemicals/Identifiers/" + name + ".tsv") as stream:
                for line in stream:
                    row = line.decode("utf-8").strip("\r\n").split("\t")
                    cas, smiles, key = row[1], row[4], row[6]
                    if not valid_cas(cas) or not smiles or len(key) != 27:
                        continue
                    db.execute(
                        """INSERT INTO molecules VALUES (?,?,?,?)
                        ON CONFLICT(cas) DO UPDATE SET inchi_key=NULL
                        WHERE inchi_key!=excluded.inchi_key""",
                        (cas, row[8] or row[7] or row[2], smiles, key),
                    )
        db.execute("DELETE FROM molecules WHERE inchi_key IS NULL")
        print(
            "Indexed CAS numbers:", db.execute("SELECT count(*) FROM molecules").fetchone()[0]
        )


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
