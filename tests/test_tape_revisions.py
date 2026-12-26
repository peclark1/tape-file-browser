from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from tape_library import TapeLibrary, SearchRoot
from tape_revisions import RevisionNotes, compare_revisions
from test_ibm_tape import labeled, write


class RevisionTests(unittest.TestCase):
    def test_scoped_index_comparison_duplicates_and_annotations(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            collection=root/"collection"
            collection.mkdir()
            base=collection/"G1749-base.tap"
            donor=collection/"G1749-donor.tap"
            copy=collection/"G1749-copy.tap"
            short=collection/"G1749-short.tap"
            outside=root/"G1749-outside.tap"
            other=collection/"other.tap"
            data=(b"aaa",b"bbb",b"ccc",b"ddd")
            write(base,labeled("LIC",data=data),error={(1,1),(1,2)})
            write(donor,labeled("LIC",data=data),error={(1,0),(1,2)})
            shutil.copyfile(donor,copy)
            write(short,labeled("LIC",data=data[:2]))
            write(outside,labeled("LIC"))
            write(other,labeled("LIC"))
            library=TapeLibrary(root/"cache.sqlite3")
            scope=[SearchRoot(str(collection))]
            library.refresh(scope)
            with patch("tape_library.discover",side_effect=AssertionError("no rescan")):
                paths,errors=library.indexed_paths(scope,"g1749")
            self.assertEqual(set(paths),{str(base),str(donor),str(copy),str(short)})
            self.assertFalse(errors)
            notes=RevisionNotes(root/"notes.sqlite3")
            report=compare_revisions(paths,base,notes)
            self.assertFalse(report["errors"])
            rows={Path(row["path"]).name:row for row in report["rows"]}
            a=rows[donor.name]
            self.assertEqual(a["copies"],2)
            self.assertEqual(a["complementary"],1)
            self.assertEqual(a["lost"],1)
            self.assertEqual(rows[short.name]["complementary"],0)
            self.assertFalse(rows[short.name]["files"][0]["evidence"]["aligned_review"])
            notes.save(a["sha256"],"Working baseline","IPL passed","V1R1M2","Tested in Solstice")
            renamed=collection/"G1749-old-renamed.tap"
            donor.rename(renamed)
            report=compare_revisions([renamed,copy],base,RevisionNotes(notes.path))
            self.assertEqual(len(report["rows"]),3)
            for row in report["rows"]:
                if row["path"]!=str(base):
                    self.assertEqual(row["annotation"]["test"],"IPL passed")
            paths,errors=library.indexed_paths(scope,"G1749")
            self.assertNotIn(str(donor),paths)
            self.assertTrue(errors)
            write(copy,labeled("LIC",data=(b"changed",)))
            report=compare_revisions([copy],None,notes)
            self.assertEqual(report["rows"][0]["annotation"]["test"],"Not recorded")
            self.assertFalse(report["rows"][0]["comparable"])

    def test_incompatible_volume_does_not_compare_and_unreadable_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            base,other,bad=[root/name for name in ("base.tap","other.tap","bad.tap")]
            write(base,labeled())
            sections=labeled()
            sections[0][0]="VOL1VOL002".ljust(80).encode("cp037")
            write(other,sections)
            bad.write_bytes(b"broken image")
            r=compare_revisions([base,other,bad],base,RevisionNotes(root/"notes.sqlite3"))
            self.assertEqual(len(r["rows"]),2)
            self.assertTrue(r["errors"])
            self.assertFalse(next(x for x in r["rows"] if x["path"]==str(other))["comparable"])
