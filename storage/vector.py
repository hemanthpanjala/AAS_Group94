"""Vector / document store for JDs, rubrics, modules, PoC guides, Week-1 notes and ad-hoc documents.

This version uses TF-IDF vectors (scikit-learn), so it needs no model download and no network.
The interface (build, search, remove_employee) is small, so a real embedding model
or ChromaDB can replace it without touching the rest of the pipeline.
"""
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer


class VectorStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.docs = []       # {"doc_id", "text", "meta"}
        self.vec = None
        self.matrix = None

    def build(self, docs):
        self.docs = list(docs)
        self._fit()
        self.save()

    def _fit(self):
        if not self.docs:
            self.vec, self.matrix = None, None
            return
        self.vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
        self.matrix = self.vec.fit_transform([d["text"] for d in self.docs])

    def search(self, query, k=3, category=None):
        if self.vec is None:
            return []
        scores = (self.matrix @ self.vec.transform([query]).T).toarray().ravel()
        order = scores.argsort()[::-1]
        out = []
        for i in order:
            if scores[i] <= 0:
                break
            d = self.docs[i]
            if category and d["meta"].get("category") != category:
                continue
            out.append({"doc_id": d["doc_id"], "score": round(float(scores[i]), 3),
                        "meta": d["meta"], "text": d["text"]})
            if len(out) == k:
                break
        return out

    def remove_employee(self, employee_id):
        before = len(self.docs)
        self.docs = [d for d in self.docs if d["meta"].get("employee_id") != employee_id]
        self._fit()
        self.save()
        return before - len(self.docs)

    def save(self):
        joblib.dump({"docs": self.docs, "vec": self.vec, "matrix": self.matrix}, self.path)

    @classmethod
    def load(cls, path):
        s = cls(path)
        data = joblib.load(path)
        s.docs, s.vec, s.matrix = data["docs"], data["vec"], data["matrix"]
        return s
