from types import SimpleNamespace
from time import perf_counter
import pytest

from api.infrastructure import payluk_monitoring as monitoring
from verification.test_telemetry import signals  # noqa: F401
from verification.test_payluk_reconciliation import execution, account, work, create  # noqa: F401


def test_payluk_exporter_only_emits_closed_nonprivate_dimensions(signals):
    runtime, _, _, reader = signals
    runtime.payluk_work = {key: (2, 10) for key in monitoring.BUCKETS}
    runtime.payluk_work[("private_customer", "private_bank")] = (99, 99)
    runtime.payluk_collection_ok, runtime.payluk_updated_at = True, perf_counter()
    metrics = [m for r in reader.get_metrics_data().resource_metrics for s in r.scope_metrics for m in s.metrics if m.name.startswith("martsplaza.payluk.")]
    assert {m.name for m in metrics} == {"martsplaza.payluk.records", "martsplaza.payluk.oldest", "martsplaza.payluk.collection_up", "martsplaza.payluk.collection_age", "martsplaza.payluk.collection_interval"}
    for metric in metrics:
        for point in metric.data.data_points:
            assert set(point.attributes) <= {"operation", "outcome"}
            assert "private" not in str(point.attributes)


@pytest.mark.integration
def test_payluk_collection_reads_real_state_and_never_private_facts(execution):
    create(execution)
    runtime = SimpleNamespace()
    assert monitoring.refresh(execution[0], runtime, execution[2])
    assert runtime.payluk_collection_ok is True
    assert runtime.payluk_work["intake", "pending"][0] == 1
    assert runtime.payluk_work["verification", "queued"][0] == 1
    assert set(runtime.payluk_work) == set(monitoring.BUCKETS)


def test_payluk_monitoring_failure_clears_stale_counts_without_private_error():
    class Offline:
        def begin(self):
            raise RuntimeError("PRIVATE_SQL_BANK_CONFIG")

    runtime = SimpleNamespace(payluk_work={"stale": 10})
    config = SimpleNamespace(PAYLUK_STAGING_WEBHOOK_ENABLED=True, PAYLUK_STAGING_RECONCILIATION_ENABLED=True)
    assert not monitoring.refresh(Offline(), runtime, config)
    assert runtime.payluk_collection_ok is False and runtime.payluk_work == {}
