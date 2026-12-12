"""Learning and rubric catalogues: validated on the way in.

Bad catalogue items are dropped and reported, so a broken module or rubric
can never reach the plan generator.
"""
from pydantic import ValidationError

from common.schemas import JD, Module, Rubric, error_fields


class Catalogue:
    def __init__(self):
        self.jds = {}        # (jd_id, version) -> dict
        self.rubrics = {}    # (rubric_id, version) -> dict
        self.modules = {}    # module_id -> dict
        self.issues = []     # {"kind", "item", "code", "field", "message"}

    # ---- loading
    @classmethod
    def from_contents(cls, contents):
        c = cls()
        c._load(contents, "catalogue/jds.json", JD, lambda x: (x.jd_id, x.version), c.jds, "jd")
        c._load(contents, "catalogue/rubrics.json", Rubric, lambda x: (x.rubric_id, x.version), c.rubrics, "rubric")
        c._load(contents, "catalogue/modules.json", Module, lambda x: x.module_id, c.modules, "module")
        c._check_modules()
        return c

    def _load(self, contents, source_id, model, key_fn, store, kind):
        entry = contents.get(source_id)
        if not entry:
            self.issues.append({"kind": kind, "item": source_id, "code": "Q011", "field": "file",
                                "message": "catalogue file was not ingested"})
            return
        for raw in entry["obj"]:
            try:
                obj = model.model_validate(raw)
            except ValidationError as e:
                item = raw.get("jd_id") or raw.get("rubric_id") or raw.get("module_id")
                for field, msg in error_fields(e):
                    self.issues.append({"kind": kind, "item": item, "code": "Q001", "field": field, "message": msg})
                continue
            store[key_fn(obj)] = raw

    def _check_modules(self):
        for mid in sorted(self._cycle_nodes()):
            self._drop_module(mid, "prerequisites", "prerequisites form a loop")
        rubric_ids = {rid for rid, _ in self.rubrics}
        # dropping a module strands every module that needs it, so repeat until nothing changes
        changed = True
        while changed:
            changed = False
            for mid, m in list(self.modules.items()):
                missing = [p for p in m["prerequisites"] if p not in self.modules]
                if missing:
                    self._drop_module(mid, "prerequisites", f"prerequisite {missing[0]} is missing or was rejected")
                elif m["rubric_id"] not in rubric_ids:
                    self._drop_module(mid, "rubric_id", f"rubric {m['rubric_id']} does not exist")
                else:
                    continue
                changed = True

    def _drop_module(self, mid, field, why):
        self.modules.pop(mid)
        self.issues.append({"kind": "module", "item": mid, "code": "Q011", "field": field, "message": why})

    def _cycle_nodes(self):
        state, bad = {}, set()

        def visit(n, stack):
            state[n] = 1
            stack.append(n)
            for p in self.modules[n]["prerequisites"]:
                if p not in self.modules:
                    continue
                if state.get(p) == 1:
                    bad.update(stack[stack.index(p):])
                elif p not in state:
                    visit(p, stack)
            stack.pop()
            state[n] = 2

        for n in list(self.modules):
            if n not in state:
                visit(n, [])
        return bad

    # ---- lookups
    def jd(self, jd_id, version=None):
        if version is None:
            version = self.jd_current_version(jd_id)
        return self.jds.get((jd_id, version))

    def jd_current_version(self, jd_id):
        vs = [v for (i, v), d in self.jds.items() if i == jd_id and d["status"] == "current"]
        return max(vs) if vs else None

    def rubric_current_version(self, rubric_id):
        vs = [v for (i, v), d in self.rubrics.items() if i == rubric_id and d["status"] == "current"]
        return max(vs) if vs else None
