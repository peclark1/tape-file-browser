import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from ibm_tape import catalog_ibm
from tape_formats import open_tape_image
from tape_payload import PayloadStream, prepare_viewer_copy, viewer_argv, search_bytes
from test_ibm_tape import labeled, write


class PayloadTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def stream(self, data, error=None, name="a"):
        p = self.root/(name+".tap")
        write(p,labeled(data=data),error=error)
        i = open_tape_image(str(p))
        return PayloadStream([(i,catalog_ibm(i).files[0])])

    def test_pages_search_and_provenance_across_volumes(self):
        a = self.stream((b"abc",b"def"),error=(1,1))
        b = self.stream((b"ghi",b"jkl"),name="b")
        stream = PayloadStream(a.parts+b.parts)
        self.assertEqual(stream.size,12)
        self.assertEqual(stream.errors,1)
        self.assertEqual(stream.read(2,7),b"cdefghi")
        self.assertEqual(stream.read(12,10),b"")
        self.assertEqual(stream.find(b"efgh",chunk_size=2),4)
        self.assertIsNone(stream.find(b"efgh",start=5))
        self.assertEqual(stream.location(6)[:3],(str(self.root/"b.tap"),1,1))
        before = [(p,hashlib.sha256(p.read_bytes()).hexdigest()) for p in self.root.glob("*.tap")]
        result = prepare_viewer_copy(stream,"../../test","binary",root=self.root)
        path = Path(result["output_path"])
        self.assertEqual(path.read_bytes(),b"abcdefghijkl")
        self.assertEqual(result["output_sha256"],hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(len(json.loads((path.parent/"provenance.json").read_text())["sources"]),2)
        path.write_bytes(b"edited working copy")
        for p,h in before:
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),h)

    def test_ebcdic_text_signatures_and_bounds(self):
        data = bytearray(512)
        data[:4] = b"\xff"*4
        data[4:14] = "QSRDSSPC.1".encode("cp037")
        data[0x96:0xab] = "L/D OBJECT DESCRIPTOR".encode("cp037")
        stream = self.stream((bytes(data), "TEST".encode("cp037")))
        self.assertEqual(len(stream.summary()),2)
        self.assertEqual(stream.find(search_bytes("TEST","EBCDIC")),512)
        result = prepare_viewer_copy(stream,"TEST","text",root=self.root)
        self.assertIn("TEST",Path(result["output_path"]).read_text())
        for a,b in ((-1,2),(0,-1),(stream.size+1,1)):
            with self.assertRaises(ValueError):
                stream.read(a,b)
        self.assertEqual(self.stream((b"x",),name="short").summary(),[])
        self.assertEqual(self.stream((),name="empty").read(0,9),b"")

    def test_stale_source_and_safe_argv(self):
        stream = self.stream((b"abc",))
        with open(self.root/"a.tap","ab") as f:
            f.write(b"changed")
        with self.assertRaises(ValueError):
            stream.read(0,1)
        with self.assertRaises(ValueError):
            prepare_viewer_copy(stream,"test","binary",root=self.root)
        self.assertEqual(viewer_argv('subl --new-window {file}',"/tmp/a b; c"),["subl","--new-window","/tmp/a b; c"])
        self.assertEqual(viewer_argv('ghex',"/tmp/a b"),["ghex","/tmp/a b"])
        with self.assertRaises(ValueError):
            viewer_argv("", "test")
