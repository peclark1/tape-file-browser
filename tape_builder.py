"""Conservative SIMH derivative builder; never modifies archival input images."""
from pathlib import Path
import hashlib
import json
import os
import struct
import tempfile

from ibm_tape import catalog_ibm
from tape_formats import ERR, EOM, TMK, SIMH_MAX_RECORD, open_tape_image

WARNING = ("Experimental derivative: compatible labels and unflagged records do not "
           "prove saved-object integrity or release/restore compatibility. "
           "Base file identity and dates are retained; only data and EOF1 block count change.")


def _sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _source(path):
    path = str(Path(path).resolve(strict=True))
    identity = {"path": path, "sha256": _sha(path)}
    image = open_tape_image(path)
    cat = catalog_ibm(image)
    check_source(image, cat)
    return identity, image, cat


def check_source(image, cat):
    if image.gaps or len(cat.volumes) != 1 or cat.volumes[0].error:
        raise ValueError("Source requires one unflagged VOL1 and no gap markers: " + image.path)


def _entry(cat, ordinal):
    if type(ordinal) is not int or not 1 <= ordinal <= len(cat.files):
        raise ValueError(f"Invalid catalog entry: {ordinal}")
    return cat.files[ordinal - 1]


def _label(item, kind):
    return next(label for label in item.labels if label.kind == kind)


def _slot(image, cat, item, *, donor, allow_flagged=False):
    allowed = {"Trailer block count differs from observed records or is invalid"}
    if (item.trailer_kind != "EOF1" or item.data_index is None
            or item.trailer_index is None or item.label_errors
            or set(item.issues) - (set() if donor else allowed)):
        raise ValueError(f"{item.name}: requires intact HDR/EOF labels and data boundaries")
    kinds = [label.kind for label in item.labels if label.kind != "VOL1"]
    if kinds != ["HDR1", "HDR2", "EOF1", "EOF2"]:
        raise ValueError(f"{item.name}: unsupported additional label records")
    if (item.block_format not in ("U", "F", "V") or not item.block_length
            or item.record_length is None):
        raise ValueError(f"{item.name}: unknown or invalid HDR2 block attributes")
    if cat.volumes[0].raw_section > item.header_index:
        raise ValueError("VOL1 must precede the file")
    # A leading section >1 may be the tail of a previous volume. Later files
    # can use that volume's section number; require positive local evidence.
    if item.section != 1:
        previous = cat.files[item.ordinal - 2] if item.ordinal > 1 else None
        if (previous is None or previous.trailer_kind != "EOF1"
                or previous.sequence is None or item.sequence != previous.sequence + 1
                or previous.trailer_index + 1 != item.header_index):
            raise ValueError(f"{item.name}: possible multi-volume continuation")
    if donor and ((item.error_records and not allow_flagged) or not item.observed_records):
        raise ValueError(f"{item.name}: donor must contain unflagged data")
    if any(not 0 < r.length <= min(SIMH_MAX_RECORD, item.block_length)
           for r in image.files[item.data_index].records):
        raise ValueError("Unsupported record length")


def _description(item):
    return {"entry": item.ordinal, "name": item.name, "sequence": item.sequence,
            "section": item.section, "creation_raw": item.creation_raw,
            "records": item.observed_records, "bytes": item.data_bytes,
            "flagged_records": item.error_records, "issues": item.issues}


def check_base(base, cat):
    check_source(base, cat)
    if base.format_name != "SIMH":
        raise ValueError("Initial builder requires a SIMH base image")
    expected_size = (sum(8 + r.length + (r.length & 1) for f in base.files for r in f.records)
                     + 4 * (base.tape_mark_count + int(base.eom_found)))
    if expected_size != os.path.getsize(base.path):
        raise ValueError("Base contains bytes outside the indexed SIMH record stream")
    if any(not 0 < r.length <= SIMH_MAX_RECORD for f in base.files for r in f.records):
        raise ValueError("Unsupported record length in base")


def check_target(base, cat, target):
    _slot(base, cat, target, donor=False)


def check_replacement(base, cat, target, image, donor_cat, donor, *, allow_progressive=False, evidence=None):
    """Shared structural eligibility; no payload compatibility claim."""
    check_source(image, donor_cat)
    check_target(base, cat, target)
    _slot(image, donor_cat, donor, donor=True, allow_flagged=allow_progressive)
    if target.name != donor.name:
        raise ValueError(f"{target.name}: donor filename differs")
    if _label(target, "HDR2").text[4:] != _label(donor, "HDR2").text[4:]:
        raise ValueError(f"{target.name}: HDR2 attributes differ")
    if donor.observed_records > 999999:
        raise ValueError("Donor block count cannot fit EOF1")
    if not donor.error_records:
        return "complete replacement"
    # Progressive whole-file repair is deliberately a strict superset:
    # no readable base record may be lost or changed. A complementary
    # donor belongs in a future record-level reconstruction, not here.
    if evidence is None:
        from tape_library import _evidence, _record_hashes
        evidence = _evidence(base,target,_record_hashes(base,target),image,donor)
    if target.status != "complete section" or donor.status != "complete section":
        raise ValueError("Progressive replacement requires complete section boundaries and counts")
    if (not evidence["same_lengths"] or not evidence["matching_hdr2"]
            or evidence["mismatched"] or not evidence["matched"]):
        raise ValueError("Progressive replacement requires aligned equal-length records and matching readable anchors")
    if evidence["lost_readable_positions"]:
        raise ValueError("Partial donor would lose readable base records; record reconstruction only")
    if donor.error_records >= target.error_records or not evidence["recoverable_positions"]:
        raise ValueError("Partial donor does not reduce flagged records")
    return "improved replacement"


def _prepare(base_path, replacements, *, allow_progressive=False):
    base_id, base, cat = _source(base_path)
    check_base(base, cat)
    if not replacements:
        raise ValueError("Choose at least one explicit replacement")
    sources = {base_id["path"]: (base_id, base, cat)}
    changes, jobs, seen = [], {}, set()
    for ordinal, donor_path, donor_entry in replacements:
        target = _entry(cat, ordinal)
        if ordinal in seen:
            raise ValueError(f"Duplicate replacement of entry {ordinal}")
        seen.add(ordinal)
        path = str(Path(donor_path).resolve(strict=True))
        if path not in sources:
            sources[path] = _source(path)
        identity, image, donor_cat = sources[path]
        donor = _entry(donor_cat, donor_entry)
        if identity == base_id and ordinal == donor_entry:
            raise ValueError("Cannot replace an entry with itself")
        strategy = check_replacement(base, cat, target, image, donor_cat, donor,
                                     allow_progressive=allow_progressive)
        change = {"target": _description(target), "donor": _description(donor),
                  "source": identity}
        if allow_progressive:
            change["strategy"] = strategy
        changes.append(change)
        jobs[target.data_index] = (image, donor)
        jobs[target.trailer_index] = (base, target, donor.observed_records)
    for identity, _, _ in sources.values():
        if _sha(identity["path"]) != identity["sha256"]:
            raise ValueError("Source changed during preflight: " + identity["path"])
    plan = {"schema_version": 1, "base": base_id, "replacements": changes,
            "base_records": base.total_records, "base_flagged_records": base.total_errors,
            "base_tape_marks": base.tape_mark_count, "warning": WARNING}
    if allow_progressive:
        plan["allow_progressive"] = True
    return plan, base, jobs, sources


def plan_tape(base_path, replacements, *, allow_progressive=False):
    """Read-only preview; ordinals are catalog entries (not IBM sequence)."""
    return _prepare(base_path, replacements, allow_progressive=allow_progressive)[0]


def _events(base, jobs):
    for index, section in enumerate(base.files):
        job = jobs.get(index)
        if job and len(job) == 2:
            image, item = job
            records = image.files[item.data_index].records
        else:
            image, records = base, section.records
        for record in records:
            data = image.read_record(record)
            if job and len(job) == 3 and data[:4] == "EOF1".encode("cp037"):
                data = data[:54] + f"{job[2]:06d}".encode("cp037") + data[60:]
            yield data, record.error
        if index < base.tape_mark_count:
            yield None, False


def _verify(path, base, jobs):
    from itertools import zip_longest
    image = open_tape_image(str(path))
    if image.eom_found != base.eom_found or image.gaps:
        raise ValueError("Output end marker differs")
    sentinel = object()
    actual = ((image.read_record(r), r.error) if kind == "record" else (None, False)
              for kind, r in image.iter_events())
    for expected, observed in zip_longest(_events(base, jobs), actual, fillvalue=sentinel):
        if expected != observed:
            raise ValueError("Output verification failed: record, error flag or mark differs")
    return image


def build_tape(plan, output_path, *, repair_context=None):
    """Revalidate plan and write verified SIMH image plus provenance JSON.

    No existing file may be replaced. The report is published first; if output
    publication fails, the just-created report is removed.
    """
    try:
        requests = [(c["target"]["entry"], c["source"]["path"], c["donor"]["entry"])
                    for c in plan["replacements"]]
        current, base, jobs, sources = _prepare(plan["base"]["path"], requests,
                                                allow_progressive=plan.get("allow_progressive") is True)
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError("Invalid builder plan") from exc
    if current != plan:
        raise ValueError("Plan has changed or a source no longer matches; preview again")
    output = Path(output_path).absolute()
    if output.suffix.lower() != ".tap":
        raise ValueError("New SIMH derivative must use a .tap extension")
    report = Path(str(output) + ".json")
    if os.path.lexists(output) or os.path.lexists(report):
        raise FileExistsError("Output image or provenance report already exists")
    with tempfile.TemporaryDirectory(prefix=".tape-builder-", dir=output.parent) as work:
        temp = Path(work) / "derivative.tap"
        with temp.open("xb") as handle:
            for data, error in _events(base, jobs):
                if data is None:
                    handle.write(struct.pack("<I", TMK))
                else:
                    if not 0 < len(data) <= SIMH_MAX_RECORD:
                        raise ValueError("Unsupported record length in base")
                    word = struct.pack("<I", len(data) | (ERR if error else 0))
                    handle.write(word + data + (b"\x00" if len(data) & 1 else b"") + word)
            if base.eom_found:
                handle.write(struct.pack("<I", EOM))
            handle.flush()
            os.fsync(handle.fileno())
        image = _verify(temp, base, jobs)
        for identity, _, _ in sources.values():
            if _sha(identity["path"]) != identity["sha256"]:
                raise ValueError("Source changed during build: " + identity["path"])
        result = dict(plan, output={"path": str(output), "sha256": _sha(temp),
                      "verified_logical_records": image.total_records,
                      "flagged_records": image.total_errors,
                      "tape_marks": image.tape_mark_count})
        if repair_context is not None:
            result["repair"] = repair_context
        report_temp = Path(work) / "provenance.json"
        with report_temp.open("x", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.link(report_temp, report)
        try:
            os.link(temp, output)
        except OSError:
            if os.path.samestat(report.stat(), report_temp.stat()):
                report.unlink()
            raise
    return result
