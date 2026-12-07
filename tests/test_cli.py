import json
import urllib.error

from click.testing import CliRunner

from conftest import FIXTURES, ROOT
from paved import rightsize
from paved.cli import main


def run(*args):
    return CliRunner().invoke(main, list(args))


def test_check_passes_on_example_and_fails_on_bad_fixture():
    ok = run("check", str(ROOT / "examples" / "orders-consumer" / "deploy"))
    assert ok.exit_code == 0, ok.output
    assert ok.output.strip().endswith("0 waived")
    bad = run("check", str(FIXTURES / "bad-deployment.yaml"))
    assert bad.exit_code == 1
    assert "PR005 no-privileged-or-host-namespaces" in bad.output


def test_check_json_and_rule_filter():
    res = run("check", str(FIXTURES / "bad-deployment.yaml"), "--format", "json", "--rule", "PR009")
    doc = json.loads(res.output)
    assert {f["rule_id"] for f in doc["findings"]} <= {"PR009", "PR000"}


def test_check_sarif_to_file(tmp_path):
    out = tmp_path / "paved.sarif"
    res = run("check", str(FIXTURES / "bad-deployment.yaml"), "--format", "sarif", "-o", str(out))
    assert res.exit_code == 1
    assert json.loads(out.read_text())["version"] == "2.1.0"


def test_new_dry_run_lists_files():
    res = run("new", "refunds", "--team", "payments", "--topic", "refunds", "--dry-run")
    assert res.exit_code == 0
    assert ".github/workflows/ci.yml" in res.output.splitlines()


def test_new_rejects_bad_name():
    res = run("new", "Refunds_Svc", "--team", "payments", "--topic", "refunds", "--dry-run")
    assert res.exit_code != 0 and "DNS label" in res.output


def test_runbook_triage_and_search():
    res = run("runbook", "triage", "NodeNotReady", "--label", "node=ip-10-0-1-23.ec2.internal")
    assert res.exit_code == 0
    assert "kubectl describe node ip-10-0-1-23.ec2.internal" in res.output
    assert "kafka" in run("runbook", "search", "consumer", "lag").output
    assert run("runbook", "triage", "NoSuchAlert").exit_code != 0


def test_runbook_triage_names_unfilled_placeholders():
    res = run("runbook", "triage", "KafkaConsumerLagHigh", "--label", "namespace=payments")
    assert res.exit_code == 0
    assert "{{consumergroup}}" in res.stdout
    assert "unfilled placeholders:" in res.stderr and "consumergroup" in res.stderr
    assert "namespace" not in res.stderr.split("(")[0]


def test_runbook_triage_suggests_close_runbooks():
    res = run("runbook", "triage", "ConsumerLagWeird")
    assert res.exit_code == 1
    assert "closest: kafka-consumer-lag" in res.output


def test_runbook_label_needs_a_key():
    res = run("runbook", "show", "node-not-ready", "--label", "=ip-10-0-1-23")
    assert res.exit_code == 2 and "expected key=value" in res.output


def test_rightsize_table():
    res = run("rightsize", "--usage", str(ROOT / "examples" / "usage.json"))
    assert res.exit_code == 0, res.output
    assert "payments/orders-consumer:app" in res.output
    assert run("rightsize").exit_code != 0


def test_rightsize_bad_usage_file_is_a_clean_error(tmp_path):
    bad = tmp_path / "usage.json"
    bad.write_text('{"workloads": [{"workload": "orders"}]}')
    res = run("rightsize", "--usage", str(bad))
    assert res.exit_code == 1
    assert "workload orders: missing field 'usage'" in res.output
    assert "Traceback" not in res.output


def test_rightsize_prometheus_errors_are_clean(monkeypatch):
    def unreachable(url):
        raise urllib.error.URLError("connection refused")

    args = ("rightsize", "--prometheus", "http://prom:9090", "--namespace", "payments")
    monkeypatch.setattr(rightsize, "_http_fetch", unreachable)
    res = run(*args, "--deployment", "orders-consumer")
    assert res.exit_code == 1
    assert "cannot reach Prometheus at http://prom:9090: connection refused" in res.output

    monkeypatch.setattr(
        rightsize, "_http_fetch", lambda url: {"status": "success", "data": {"result": []}}
    )
    res = run(*args, "--deployment", "orders-consumer")
    assert res.exit_code == 1
    assert "no CPU usage for payments/orders-consumer over 7d" in res.output


def test_policy_list():
    res = run("policy", "list")
    assert "PR001" in res.output and "PR017" in res.output
