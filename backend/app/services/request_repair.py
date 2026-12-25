"""One-shot, request-local corrections for an invalid structured interpretation."""
from copy import deepcopy
from dataclasses import dataclass

from app.services.diagnostics import InvalidChoice, issue


@dataclass
class RequestRepair:
    original: dict
    paths: set[tuple]
    missing_item: tuple | None = None

    @classmethod
    def capture(cls, data, error):
        """Use the full error locations, never the truncated diagnostic log."""
        original = deepcopy(data)
        paths = set()
        for item in error.errors(include_input=False, include_url=False):
            loc = item["loc"]
            if item["type"] == "extra_forbidden":
                # An unknown key has no valid replacement. Remove only that key.
                node = original
                for key in loc[:-1]:
                    node = node[key]
                node.pop(loc[-1], None)
                continue
            targets = item.get("ctx", {}).get("repair_paths")
            if targets:
                paths.update(loc + tuple(target) for target in targets)
            elif loc:
                paths.add(loc)
            else:
                # Model validators can report a relationship across several fields.
                label = issue(item["msg"].removeprefix("Value error, "))["field"]
                if label == "$":
                    # No safe target. Do not authorize an unrestricted rewrite.
                    continue
                paths.update(tuple(name.split(".")) for name in label.split(","))
        return cls(original, paths)

    def merge(self, candidate):
        if not isinstance(candidate, dict):
            raise InvalidChoice("Correction must be a JSON object")
        result = deepcopy(self.original)
        if self.missing_item:
            field, key, value = self.missing_item
            items = candidate.get(field)
            if not isinstance(items, list):
                raise InvalidChoice("Correction omitted a required field")
            matching = [item for item in items if isinstance(item,dict) and item.get(key)==value]
            if len(matching)!=1:
                raise InvalidChoice("Correction must identify a single missing constraint")
            if result.get(field) is None:
                result[field] = []
            result[field].append(matching[0])
        for path in self.paths:
            old, new = result, candidate
            for key in path[:-1]:
                if isinstance(key, int):
                    if not isinstance(new, list) or len(new) != len(old):
                        raise InvalidChoice("Correction must preserve the ordered list of constraints")
                elif not isinstance(new, dict) or key not in new:
                    raise InvalidChoice("Correction omitted a required field")
                old, new = old[key], new[key]
            field = path[-1]
            if isinstance(field, int):
                if not isinstance(new, list) or len(new) != len(old):
                    raise InvalidChoice("Correction must preserve the ordered list of constraints")
                old[field] = new[field]
            elif isinstance(new, dict) and field in new:
                old[field] = new[field]
            elif not isinstance(new,dict):
                raise InvalidChoice("Correction must retain the original object structure")
            else:
                # Missing optional fields revert to their schema defaults. A required
                # field or an incomplete pair must still pass the complete validator.
                old.pop(field, None)
        return result
