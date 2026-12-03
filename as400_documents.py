"""Read-only QDOC document and anchor correlation, shared by all interfaces."""

from as400_dasd import QAOSSS14AnchorRecord, QAOSSS14_V2_RECORD_LENGTH

def _load_qaosss14_anchor_records(image, inventory, segments):
    """Return the best recovered V2R3 QAOSSS14 anchor-record set.

    The file/member relationship may still be partially unresolved, so search
    member cursors by file name globally and prefer the candidate with the most
    successfully decoded 193-byte records.
    """

    candidates = []
    for member in inventory.members(file_name="QAOSSS14"):
        try:
            storage = image.resolve_member_storage(
                member,
                inventory,
                segments,
            )
            record_set = image.read_data_space_records(storage)
        except (OSError, ValueError):
            record_set = None
        if (
            record_set is None
            or record_set.layout.record_length
            != QAOSSS14_V2_RECORD_LENGTH
        ):
            continue

        decoded = []
        for record in record_set.user_records:
            try:
                decoded.append(
                    QAOSSS14AnchorRecord.from_data_space_record(record)
                )
            except ValueError:
                continue
        if decoded:
            candidates.append(
                (
                    len(decoded),
                    member,
                    record_set,
                    tuple(decoded),
                )
            )

    if not candidates:
        return None, None, ()
    candidates.sort(
        key=lambda item: (
            item[0],
            item[1].segment.virtual_address,
        ),
        reverse=True,
    )
    _count, member, record_set, decoded = candidates[0]
    return member, record_set, decoded


def _qaosss14_key_index(records):
    """Index live observed QAOSSS14 identifiers used in recovered QDOC objects."""

    index = {}
    zero = b"\x00" * 8
    for record in records:
        # Deleted 0xC0 QAOSSS14 entries are not present in the ordinary QDDSI
        # access path on the real V2R3 image. Do not let stale deleted anchors
        # compete with live records when correlating recovered QDOC objects.
        if getattr(record, "is_deleted_hint", False):
            continue
        # Most PC Support records use the same value in the leading record
        # key and WOSEFILD. Other records (including the BULLET examples) do
        # not, and both values occur in their corresponding QDOC object.
        for key in (record.leading_key, record.record_key):
            if key == zero:
                continue
            bucket = index.setdefault(key, [])
            if record not in bucket:
                bucket.append(record)
    return index


def _qaosss14_link_index(records):
    """Index live leading 8-byte record keys used by observed parent links."""

    index = {}
    zero = b"\x00" * 8
    for record in records:
        if getattr(record, "is_deleted_hint", False):
            continue
        key = record.leading_key
        if key == zero:
            continue
        index.setdefault(key, []).append(record)
    return index


def _match_qdoc_anchor_record(image, obj, records, key_index=None):
    """Match a recovered QDOC object to one QAOSSS14 record by binary keys.

    Direct V2R3-image evidence shows both the leading eight-byte QAOSSS14
    record key and the WOSEFILD value in corresponding QDOC objects. They are
    identical for many PC Support records but differ for other DLOs such as
    BULLET1.RFT. WOSEPLDN is also present in the matched examples. Score these
    literal byte relationships without assigning meanings to the IBM names.
    """

    if obj is None or not records:
        return None, "QAOSSS14 anchor records are not recovered"

    try:
        data = image.read_segment_bytes(obj.segment)
    except (OSError, ValueError) as exc:
        return None, f"could not read QDOC object: {exc}"

    key_index = key_index or _qaosss14_key_index(records)
    candidates = {}
    for offset in range(0, max(0, len(data) - 7)):
        key = data[offset : offset + 8]
        for record in key_index.get(key, ()):
            candidates[record.rrn] = record

    if not candidates:
        return None, "no QAOSSS14 binary anchor key found in QDOC object"

    zero = b"\x00" * 8
    scored = []
    for record in candidates.values():
        score = 0
        if record.leading_key != zero and record.leading_key in data:
            score += 4
        if record.record_key != zero and record.record_key in data:
            score += 3
        if (
            record.parent_key != zero
            and record.parent_key in data
        ):
            score += 1
        if (
            record.secondary_key_raw != zero
            and record.secondary_key_raw in data
        ):
            score += 1
        scored.append((score, record))

    best_score = max(score for score, _record in scored)
    best = [
        record
        for score, record in scored
        if score == best_score
    ]
    if len(best) != 1:
        return None, (
            f"{len(best)} QAOSSS14 anchor candidates tie at "
            f"binary-evidence score {best_score}"
        )
    return best[0], ""


def _qaosss14_path(record, records, link_index=None):
    """Reconstruct the observed QAOSSS14 anchor hierarchy.

    On the real V2R3 image, a child's WOSEPLDN value matches the parent's
    leading eight-byte QAOSSS14 record key. It is *not* universally the
    parent's WOSEFILD value. Components use WOSEFDOC (falling back to
    WOSEDOCN); these are anchor-record names and are not assumed to be the
    user-facing folder name unless independently corroborated.
    """

    if record is None:
        return "", False

    link_index = link_index or _qaosss14_link_index(records)
    zero = b"\x00" * 8
    components = []
    current = record
    seen = set()
    complete = False

    while current is not None and current.rrn not in seen:
        seen.add(current.rrn)
        component = current.short_name or current.long_name
        if component:
            components.append(component)

        parent_key = current.parent_key
        if parent_key == zero:
            complete = True
            break

        parents = link_index.get(parent_key, ())
        if len(parents) != 1:
            break
        current = parents[0]

    components.reverse()
    if not components:
        return "", complete
    return "/".join(components), complete


def _qaosss14_object_info(
    image,
    obj,
    records,
    *,
    key_index=None,
    link_index=None,
):
    record, error = _match_qdoc_anchor_record(
        image,
        obj,
        records,
        key_index=key_index,
    )
    if record is None:
        return {
            "record": None,
            "anchor_path": "",
            "path_complete": False,
            "error": error,
        }
    anchor_path, complete = _qaosss14_path(
        record,
        records,
        link_index=link_index,
    )
    return {
        "record": record,
        "anchor_path": anchor_path,
        # Compatibility while callers transition from the earlier QDLS-path
        # wording. This value is the QAOSSS14 anchor hierarchy, not
        # automatically a user-facing QDLS path.
        "path": anchor_path,
        "path_complete": complete,
        "error": "",
    }

def _dlo_export_pair(inventory, obj):
    """Return a unique (QDOC *DOC, *DOCBSS) pair for a selected object.

    Selection may be either the QDOC document or its observed same-base
    SYSOBJNAM+"F" IBM *DOCBSS companion. The name relationship is an
    observed V2R3 convention; byte extraction is separately validated by
    DASDImage.read_document_byte_string().
    """

    if obj is None:
        return None, None, "no object selected"

    doc = None
    companion = None

    if (
        obj.object_type == 0x19
        and obj.object_subtype == 0x0E
        and (obj.library_name or "").upper() == "QDOC"
    ):
        doc = obj
        companion_name = obj.name.upper() + "F"
        companions = [
            candidate
            for candidate in inventory.objects
            if (
                candidate.object_type == 0x06
                and candidate.object_subtype == 0xC1
                and candidate.name.upper() == companion_name
            )
        ]
        if not companions:
            return doc, None, (
                f"no recovered *DOCBSS companion named {companion_name}"
            )
        if len(companions) != 1:
            return doc, None, (
                f"{len(companions)} *DOCBSS companions named "
                f"{companion_name}; export is ambiguous"
            )
        companion = companions[0]
        return doc, companion, ""

    if obj.object_type == 0x06 and obj.object_subtype == 0xC1:
        name = obj.name.upper()
        if not name.endswith("F") or len(name) < 2:
            return None, obj, (
                "selected *DOCBSS does not use the observed SYSOBJNAM+'F' "
                "name form"
            )
        sysobjnam = name[:-1]
        docs = [
            candidate
            for candidate in inventory.objects
            if (
                candidate.object_type == 0x19
                and candidate.object_subtype == 0x0E
                and (candidate.library_name or "").upper() == "QDOC"
                and candidate.name.upper() == sysobjnam
            )
        ]
        if not docs:
            return None, obj, (
                f"no recovered QDOC *DOC named {sysobjnam}"
            )
        if len(docs) != 1:
            return None, obj, (
                f"{len(docs)} QDOC *DOC objects named {sysobjnam}; "
                "export is ambiguous"
            )
        return docs[0], obj, ""

    return None, None, (
        "export applies to a QDOC *DOC or its IBM *DOCBSS companion"
    )
