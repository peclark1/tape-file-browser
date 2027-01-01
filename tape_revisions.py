"""Read-only revision inventory. Explicit content-keyed notes are not cache data."""
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import json
import sqlite3

from ibm_tape import catalog_ibm
from tape_formats import open_tape_image
from tape_library import signature, _record_hashes, _evidence
from tape_preferences import config_dir

CLASSES=("Unclassified","Original capture","Reconstruction candidate","Best recovered copy",
         "Working baseline","Superseded","Experimental","Duplicate")
TESTS=("Not recorded","IPL passed","Install passed","Restore passed","Partial success","Failed")
WARNING=("Capture and positional evidence only; fewer flags do not prove completeness, "
         "same software release or restoreability. No archive/delete recommendations. "
         "Complementary records are relative to the selected baseline, not proof of uniqueness.")


class RevisionNotes:
    def __init__(self,path=None):
        self.path=Path(path or config_dir()/"revision-notes.sqlite3")

    def _connect(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        db=sqlite3.connect(self.path,timeout=30)
        db.execute("""CREATE TABLE IF NOT EXISTS revision_notes(
            sha TEXT PRIMARY KEY, classification TEXT NOT NULL, test TEXT NOT NULL,
            family TEXT NOT NULL, note TEXT NOT NULL, updated TEXT NOT NULL)""")
        return db

    def get(self,sha):
        default=dict(classification=CLASSES[0],test=TESTS[0],family="",note="",updated="")
        if not self.path.exists():
            return default
        with closing(self._connect()) as db:
            row=db.execute("SELECT classification,test,family,note,updated FROM revision_notes WHERE sha=?",(sha,)).fetchone()
        return dict(zip(default,row)) if row else default

    def save(self,sha,classification,test,family,note):
        if (not isinstance(sha,str) or len(sha)!=64 or any(c not in "0123456789abcdef" for c in sha)
                or classification not in CLASSES or test not in TESTS):
            raise ValueError("Invalid revision annotation")
        if not isinstance(family,str) or not isinstance(note,str):
            raise ValueError("Invalid annotation text")
        with closing(self._connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO revision_notes VALUES(?,?,?,?,?,?)",
                       (sha,classification,test,family,note,datetime.now(timezone.utc).isoformat()))
        return self.get(sha)


def _sha(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()


def _volume(cat):
    return tuple(label.text[4:10].strip() for label in cat.volumes if not label.error)


def _key(item):
    return (item.name,item.sequence,item.section)


def _baseline(path):
    stamp=signature(path)
    image=open_tape_image(path)
    cat=catalog_ibm(image)
    keys=Counter(_key(item) for item in cat.files)
    slots={_key(item):(item,_record_hashes(image,item)) for item in cat.files
           if keys[_key(item)]==1 and item.data_index is not None and item.sequence is not None and item.section is not None}
    if signature(path)!=stamp:
        raise ValueError("Baseline changed during scan")
    return (image,cat,slots,stamp)


def _lineage(path,sha):
    """Recognize our own sidecar only when associated output digest matches."""
    sidecar=Path(path+".json")
    try:
        if not sidecar.is_file() or sidecar.stat().st_size>4*1024*1024:
            return None
        data=json.loads(sidecar.read_text(encoding="utf-8"))
        if data.get("output",{}).get("sha256")!=sha:
            return None
        base=data.get("base",{})
        sources=[c.get("source",{}) for c in data.get("replacements",[])]
        return {"base":base,"donors":sources}
    except (OSError,ValueError,AttributeError,TypeError):
        return None


def compare_revisions(paths,baseline=None,notes=None,progress=None):
    """Compare explicitly chosen paths. No directory walk, writes or changes."""
    paths=sorted({os.path.realpath(p) for p in paths})
    baseline=os.path.realpath(baseline) if baseline else None
    if baseline and baseline not in paths:
        paths.insert(0,baseline)
    reference=_baseline(baseline) if baseline else None
    rows,errors=[],[]
    for index,path in enumerate(paths,1):
        if progress:
            progress(index,len(paths),path)
        try:
            stamp=signature(path)
            if path==baseline:
                image,cat,_,old_stamp=reference
                if old_stamp!=stamp:
                    raise ValueError("Baseline changed")
            else:
                image=open_tape_image(path)
                cat=catalog_ibm(image)
            sha=_sha(path)
            vol=_volume(cat)
            comparable=bool(reference and len(vol)==1 and vol==_volume(reference[1]))
            counts=Counter(_key(item) for item in cat.files)
            slots=reference[2] if comparable else {}
            files=[]
            for item in cat.files:
                detail={"entry":item.ordinal,"name":item.name,"sequence":item.sequence,
                        "section":item.section,"status":item.status,
                        "records":item.observed_records,"declared":item.declared_blocks,
                        "flags":item.error_records+item.label_errors,"issues":item.issues,"evidence":None}
                key=_key(item)
                if key in slots and counts[key]==1 and item.data_index is not None:
                    target,hashes=slots[key]
                    ev=_evidence(reference[0],target,hashes,image,item)
                    # Neither differing layout nor a readable conflict can be
                    # presented as a confirmed complementary observation.
                    ev["aligned_review"]=(ev["same_lengths"] and ev["matching_hdr2"]
                        and ev["matched"]>0 and not ev["mismatched"] and not item.issues
                        and not target.issues and not item.label_errors and not target.label_errors
                        and not image.gaps and not reference[0].gaps
                        and item.trailer_kind==target.trailer_kind
                        and item.trailer_kind in ("EOF1","EOV1"))
                    detail["evidence"]=ev
                files.append(detail)
            if signature(path)!=stamp:
                raise ValueError("Image changed during comparison")
            compared=sum(f["evidence"] is not None for f in files)
            fills=sum(len(f["evidence"]["recoverable_positions"]) for f in files
                      if f["evidence"] and f["evidence"]["aligned_review"])
            lost=sum(len(f["evidence"]["lost_readable_positions"]) for f in files
                      if f["evidence"] and f["evidence"]["aligned_review"])
            rows.append(dict(path=path,sha256=sha,signature=stamp,volume=", ".join(vol) or "Unknown",
                format=image.format_name,records=image.total_records,bytes=image.total_bytes,
                flags=image.total_errors,marks=image.tape_mark_count,gaps=len(image.gaps),eom=image.eom_found,
                files=files,structural=sum(f["status"] in ("incomplete","structural warning") or
                         bool(f["issues"]) for f in files),
                warnings=cat.warnings,unassigned=len(cat.unassigned_sections),
                compared=compared,complementary=fills,lost=lost,comparable=comparable,
                missing_slots=[str(key) for key in slots if key not in counts],
                lineage=_lineage(path,sha),
                annotation=notes.get(sha) if notes else RevisionNotes().get(sha)))
        except (OSError,ValueError,sqlite3.Error) as exc:
            errors.append(f"{path}: {exc}")
    if reference and signature(baseline)!=reference[3]:
        raise ValueError("Baseline changed during comparison; repeat scan")
    copies=Counter(row["sha256"] for row in rows)
    for row in rows:
        row["copies"]=copies[row["sha256"]]
    return dict(baseline=baseline,rows=rows,errors=errors,warning=WARNING)
