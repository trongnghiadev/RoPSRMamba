"""tools/update_labels.py: chỉ đổi nhãn của ảnh khác seed, không ghi đè thay đổi đồng thời."""
import json
import os
import re
from datetime import datetime, timezone

import pytest

from spark.labels.mapping import load
from tools.update_labels import apply, changed_fields, plan, read_seed

OLD = {"treated": True, "plus_status": "normal", "mapping_version": "lm-a"}
NEW = {"treated": None, "plus_status": "normal", "mapping_version": "lm-b"}


def test_plan_only_changed_and_keeps_images_not_in_seed():
    changes = plan({"b": NEW, "a": NEW, "c": NEW}, {"a": OLD, "b": OLD, "c": NEW, "ngoai_seed": OLD})
    assert changes == [("a", OLD, NEW), ("b", OLD, NEW)]
    assert changed_fields(changes) == {("treated", True, None): 2, ("mapping_version", "lm-a", "lm-b"): 2}
    assert plan({"a": NEW}, {"a": NEW}) == []


def test_missing_image_stops():
    with pytest.raises(SystemExit):
        plan({"a": NEW}, {})


def test_image_without_labels_yet():
    assert changed_fields(plan({"a": NEW}, {"a": None}))[("mapping_version", None, "lm-b")] == 1


def test_apply_filters_by_old_value_and_touches_only_labels():
    pytest.importorskip("pymongo")

    class Images:
        ops = []

        def bulk_write(self, ops, ordered):
            self.ops += ops
            return type("R", (), {"modified_count": len(ops) - 1})      # một document đã đổi trong lúc chạy
    im, now = Images(), datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert apply(im, plan({"a": NEW, "b": NEW}, {"a": OLD, "b": OLD}), lambda: now, batch=2) == 1
    assert im.ops[0]._filter == {"_id": "a", "labels.unified": OLD}
    assert im.ops[0]._doc == {"$set": {"labels.unified": NEW, "updated_at": now}}


def test_every_batch_gets_its_own_time():
    pytest.importorskip("pymongo")
    times = []

    class Images:
        def bulk_write(self, ops, ordered):
            times.extend(op._doc["$set"]["updated_at"] for op in ops)
            return type("R", (), {"modified_count": len(ops)})
    n = iter(range(10))
    assert apply(Images(), plan({"a": NEW, "b": NEW, "c": NEW}, {"a": OLD, "b": OLD, "c": OLD}), lambda: next(n), batch=2) == 3
    assert times == [0, 0, 1]


def test_seed_builder_uses_the_same_mapping_version():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(os.path.join(root, "tools", "build_seed.py"), encoding="utf-8") as f:
        assert re.search(r'^MAPPING_VERSION = "([^"]+)"', f.read(), re.M).group(1) == load()["mapping_version"]


def test_read_seed(tmp_path):
    p = tmp_path / "images.ndjson"
    p.write_text(json.dumps({"_id": "a", "labels": {"raw": {}, "unified": NEW}}) + "\n", encoding="utf-8")
    assert read_seed(str(p)) == {"a": NEW}
