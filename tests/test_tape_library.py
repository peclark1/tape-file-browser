import os
from pathlib import Path
import tempfile
import unittest

from tape_library import LibrarySettings, SearchRoot, TapeLibrary, evaluate_donors
from test_ibm_tape import labeled, write


class TapeLibraryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.library = TapeLibrary(self.root/"cache"/"library.sqlite3")
        self.collection = self.root/"collection"
        self.collection.mkdir()

    def test_config_and_nonrecursive_recursive_incremental_scope(self):
        cfg = self.root/"config"
        settings = LibrarySettings((SearchRoot(str(self.collection),False),), True)
        settings.save(cfg)
        self.assertEqual(LibrarySettings.load(cfg),settings)
        direct = self.collection/"direct.tap"
        sub = self.collection/"nested"
        sub.mkdir()
        nested = sub/"deeper.TAP"
        outside = self.root/"outside.tap"
        write(direct,labeled("COBOL"))
        write(nested,labeled("COBOL"))
        write(outside,labeled("COBOL"))
        (self.collection/"symlink.tap").symlink_to(outside)
        (self.collection/"cycle").symlink_to(self.collection, target_is_directory=True)
        result = self.library.refresh(settings.roots)
        self.assertEqual(result["indexed"],1)
        self.assertEqual(self.library.find("COBOL"),[(str(direct),1)])
        result = self.library.refresh((SearchRoot(str(self.collection)),))
        self.assertEqual((result["indexed"],result["reused"]),(1,1))
        self.assertEqual(set(self.library.find("COBOL")), {(str(direct),1),(str(nested),1)})
        write(direct,labeled("NEW"))
        self.assertEqual(self.library.find("COBOL"),[(str(nested),1)])
        self.library.refresh(settings.roots)
        self.assertEqual(self.library.find("NEW"),[(str(direct),1)])
        self.assertEqual(self.library.find("COBOL"),[])
        self.library.refresh(())
        self.assertEqual(self.library.find("NEW"),[])

    def test_malformed_unavailable_and_deleted_sources(self):
        good = self.collection/"good.tap"
        bad = self.collection/"bad.tap"
        write(good,labeled("TEST"))
        bad.write_bytes(b"broken")
        roots = (SearchRoot(str(self.collection)),SearchRoot(str(self.root/"missing")))
        result = self.library.refresh(roots)
        self.assertEqual(result["indexed"],1)
        self.assertEqual(len(result["errors"]),2)
        good.unlink()
        self.assertEqual(self.library.find("TEST"),[])
        self.assertEqual(self.library.refresh(roots)["files"],0)

    def test_rank_matching_good_records_and_disagreement(self):
        target = self.root/"target.tap"
        good = self.collection/"good.tap"
        different = self.collection/"different.tap"
        partial = self.collection/"partial.tap"
        shifted = self.collection/"shifted.tap"
        later = self.collection/"later.tap"
        write(target,labeled("COBOL",data=(b"aaa",b"bad",b"ccc")),error=(1,1))
        write(good,labeled("COBOL",data=(b"aaa",b"bbb",b"ccc")))
        write(different,labeled("COBOL",data=(b"aaa",b"bbb",b"ddd")))
        write(partial,labeled("COBOL",data=(b"aaa",b"bbb",b"ccc")),error=(1,0))
        write(shifted,labeled("COBOL",data=(b"aaa",b"ccc")))
        write(later,labeled("COBOL",sec=2,data=(b"aaa",b"bbb",b"ccc")))
        os.link(target,self.collection/"same-inode.tap")
        self.library.refresh((SearchRoot(str(self.collection)),))
        r = evaluate_donors(str(target),1,"COBOL",[str(target),str(different)],self.library)
        self.assertFalse(r["errors"])
        candidates = r["candidates"]
        self.assertEqual(len(candidates),5)
        self.assertEqual(candidates[0]["path"],str(good))
        self.assertEqual(candidates[0]["rank"],"strong positional match")
        self.assertEqual(candidates[0]["matched"],2)
        self.assertEqual(candidates[0]["flagged_positions_with_readable_same_length_donor"],1)
        self.assertFalse(candidates[0]["loaded"])
        self.assertTrue(all(not x["strong"] for x in candidates[1:]))
        self.assertTrue(next(x for x in candidates if x["path"]==str(different))["loaded"])
        self.assertEqual(target.read_bytes(),(self.collection/"same-inode.tap").read_bytes())

    def test_all_flagged_and_joined_never_strong(self):
        target = self.root/"target.tap"
        donor = self.collection/"good.tap"
        write(target,labeled("TEST",data=(b"bad",)),error=(1,0))
        write(donor,labeled("TEST",data=(b"new",)))
        for ordinal in (1,None):
            r = evaluate_donors(str(target),ordinal,"TEST",[str(donor)])
            self.assertFalse(r["candidates"][0]["strong"])
