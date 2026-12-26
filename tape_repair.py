"""Guided, explicit single-volume repair planning over the verified writer."""
import json
import os
from tape_formats import open_tape_image
from ibm_tape import catalog_ibm
from tape_builder import check_base, check_target, check_replacement, plan_tape, build_tape
from tape_library import signature, _record_hashes, _evidence, WARNING


def suspect(item):
    return bool(item.error_records or item.label_errors or item.issues or item.status == "incomplete")


def assess_base(image, catalog):
    """A volume continuation is not in itself corruption; explicitly selected
    blocked entries remain visible rather than being silently ignored."""
    check_base(image,catalog)
    result = []
    for item in catalog.files:
        blocked = None
        try:
            check_target(image,catalog,item)
        except ValueError as exc:
            blocked = str(exc)
        result.append({"entry": item.ordinal, "name": item.name, "suspect": suspect(item),
                       "summary": item.summary(), "blocked": blocked,
                       "records": item.observed_records, "bytes": item.data_bytes,
                       "flagged_records": item.error_records + item.label_errors})
    return result


def search_repair(base_path, selected, loaded_paths, library=None, roots=(), expected=None,
                  progress=None):
    """Search selected slots in one pass; open each candidate image once.

    Explicit cached collection scope, not a recursive rescan. Source identities
    are checked across the operation. EOV chains remain review/retain only.
    """
    base_path = os.path.realpath(base_path)
    base_stamp = signature(base_path)
    base = open_tape_image(base_path)
    cat = catalog_ibm(base)
    inventory = assess_base(base,cat)
    if expected is not None and [f.to_dict() for f in cat.files] != expected:
        raise ValueError("Base catalog changed; reopen base image")
    selected = sorted(set(selected))
    if not selected or any(type(i) is not int or not 1 <= i <= len(inventory) for i in selected):
        raise ValueError("Choose valid base catalog entries")
    groups = {i: {"target": inventory[i-1], "candidates": []} for i in selected}
    active = {i: cat.files[i-1] for i in selected if not inventory[i-1]["blocked"]}
    names = {item.name for item in active.values()}
    by_name = {}
    for ordinal,item in active.items():
        by_name.setdefault(item.name,[]).append(ordinal)
    hashes = {i:_record_hashes(base,item) for i,item in active.items()}
    paths = {os.path.realpath(p) for p in loaded_paths}
    indexed = {}
    errors = []
    if library and names and roots:
        try:
            for name, matches in library.find_many(names,roots).items():
                for path, ordinal in matches:
                    indexed.setdefault(os.path.realpath(path),set()).add((name,ordinal))
        except (OSError, ValueError, RuntimeError) as exc:
            errors.append(f"Index search unavailable: {exc}")
        except Exception as exc:
            errors.append(f"Index search error: {exc}")
    candidates = sorted((paths | set(indexed)) - {base_path}) if names else []
    for index,path in enumerate(candidates,1):
        if progress:
            progress(index,len(candidates),path)
        try:
            stamp = signature(path)
            if json.loads(stamp)[:2] == json.loads(base_stamp)[:2]:
                continue
            image = open_tape_image(path)
            donor_cat = catalog_ibm(image)
            found = []
            for donor in donor_cat.files:
                if donor.name not in names or (path not in paths and (donor.name,donor.ordinal) not in indexed[path]):
                    continue
                for i in by_name[donor.name]:
                    target = active[i]
                    blocked = None
                    strategy = None
                    evidence = _evidence(base,target,hashes[i],image,donor)
                    try:
                        strategy = check_replacement(base,cat,target,image,donor_cat,donor,
                                                     allow_progressive=True,evidence=evidence)
                    except ValueError as exc:
                        blocked = str(exc)
                    strong = evidence["strong"] and not blocked
                    if strategy == "improved replacement":
                        evidence["rank"] = "improved replacement / review"
                    found.append((i,dict(evidence,path=path,entry=donor.ordinal,strategy=strategy,
                        summary=donor.summary(),signature=stamp,blocked=blocked,strong=strong,
                        donor=donor.to_dict())))
            if signature(path) != stamp:
                raise ValueError("Source changed during comparison")
            for i,candidate in found:
                groups[i]["candidates"].append(candidate)
        except (OSError, ValueError) as exc:
            errors.append(f"{path}: {exc}")
    if signature(base_path) != base_stamp:
        raise ValueError("Base changed during comparison")
    for group in groups.values():
        observations = {}
        for c in group["candidates"]:
            observations.setdefault(c["observation_fingerprint"],[]).append(c)
        for copies in observations.values():
            for c in copies:
                c["equivalent_observations"] = len(copies)
        group["candidates"].sort(key=lambda c: (bool(c["blocked"]),not c["strong"],
            c["strategy"] != "improved replacement", c["mismatched"],
            -len(c["recoverable_positions"]), c["donor_flagged"],
            -c["matched"],c["path"],c["entry"]))
    return {"base":base_path,"signature":base_stamp,"groups":list(groups.values()),
            "inventory":inventory,"base_flagged_records":base.total_errors,
            "errors":errors,"warning":WARNING,"candidate_images":len(candidates)}


def preview_repair(search, choices, acknowledge_review=False):
    """Choices map selected base ordinal to (donor path, donor ordinal).
    Every omission means explicitly retained; review-only requires consent.
    """
    if signature(search["base"]) != search["signature"]:
        raise ValueError("Base changed since donor search; search again")
    groups = {g["target"]["entry"]: g for g in search["groups"]}
    if not choices or not set(choices) <= set(groups):
        raise ValueError("Select at least one replacement from the searched targets")
    replacements, decisions = [], []
    checked = {search["base"]:search["signature"]}
    retained = []
    for entry, group in groups.items():
        if entry not in choices:
            retained.append(group["target"])
            continue
        path, ordinal = choices[entry]
        matches = [c for c in group["candidates"] if c["path"] == path and c["entry"] == ordinal]
        if len(matches) != 1 or matches[0]["blocked"]:
            raise ValueError("Selected donor is not writer-eligible")
        c = matches[0]
        if not c["strong"] and not acknowledge_review:
            raise ValueError("Review-only donor requires explicit acknowledgment")
        if signature(path) != c["signature"]:
            raise ValueError("Donor changed since search; search again: " + path)
        checked[path] = c["signature"]
        replacements.append((entry,path,ordinal))
        decisions.append({"target": group["target"], "donor_path":path, "donor_entry":ordinal,
                          "evidence":{k:c[k] for k in ("rank","strong","matched","target_readable",
                              "mismatched","same_count","matching_hdr2",
                              "flagged_positions_with_readable_same_length_donor",
                              "strategy","donor_flagged","target_flagged","same_lengths",
                              "recoverable_positions","lost_readable_positions","equivalent_observations")},
                          "review_acknowledged":not c["strong"]})
    builder = plan_tape(search["base"], replacements, allow_progressive=True)
    if any(signature(path) != stamp for path, stamp in checked.items()):
        raise ValueError("Source changed during preview; search again")
    unselected = [i for i in search["inventory"] if i["suspect"] and i["entry"] not in groups]
    predicted = builder["base_flagged_records"] - sum(c["target"]["flagged_records"] - c["donor"]["flagged_records"] for c in builder["replacements"])
    context = {"decisions":decisions,"selected_retained":retained,"unselected_suspect":unselected,
               "predicted_remaining_flagged_records":predicted,"search_issues":search["errors"],
               "warning":WARNING}
    return {"builder_plan":builder,"repair":context}


def build_repair(review, output, acknowledge_unresolved=False):
    r = review["repair"]
    if (r["selected_retained"] or r["unselected_suspect"] or r["predicted_remaining_flagged_records"]) and not acknowledge_unresolved:
        raise ValueError("Acknowledge the retained/unresolved damage before building")
    return build_tape(review["builder_plan"],output,
                      repair_context=dict(r,unresolved_acknowledged=bool(acknowledge_unresolved)))
