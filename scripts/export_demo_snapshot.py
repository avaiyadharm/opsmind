"""Export only replay fields from the recorder's disposable synthetic SQLite database."""

from __future__ import annotations

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def snapshot(database: Path, evaluation: Path) -> dict:
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN")

        def rows(sql: str, args: tuple = ()) -> list[dict]:
            return [dict(row) for row in connection.execute(sql, args)]

        if rows("SELECT name FROM organizations") != [{"name": "OpsMind Demo"}]:
            raise ValueError("Expected the recorder's isolated OpsMind Demo organization")
        hosts = rows("SELECT id, hostname, is_simulated FROM servers ORDER BY hostname")
        if {host["hostname"] for host in hosts} != {"web-01", "worker-01", "cache-01", "db-01"} or not all(
            host["is_simulated"] for host in hosts
        ):
            raise ValueError("Expected only the four built-in synthetic hosts")
        series = {}
        for host in hosts:
            series[host["hostname"]] = {
                "metrics": rows(
                    """SELECT cpu_usage AS cpu, memory_usage AS memory, disk_usage AS disk,
                              network_received AS network, is_anomaly AS anomaly
                       FROM metrics WHERE server_id = ? ORDER BY timestamp DESC LIMIT 180""",
                    (host["id"],),
                )[::-1],
                "processes": rows(
                    """SELECT process_name AS name, cpu_usage AS cpu, memory_usage AS memory
                       FROM process_snapshots WHERE server_id = ? AND timestamp =
                           (SELECT MAX(timestamp) FROM process_snapshots WHERE server_id = ?)
                       ORDER BY cpu_usage DESC LIMIT 6""",
                    (host["id"], host["id"]),
                ),
            }
        incidents = rows(
            """SELECT incidents.id, hostname AS host, title, severity, incidents.status
               FROM incidents JOIN servers ON servers.id = incidents.server_id
               WHERE incidents.is_simulated = 1 ORDER BY detected_at LIMIT 20"""
        )
        for incident in incidents:
            diagnosis = rows(
                """SELECT model_name, report, evidence FROM ai_diagnoses WHERE incident_id = ?
                   AND model_name = 'deterministic-rules' ORDER BY created_at DESC LIMIT 1""",
                (incident.pop("id"),),
            )
            if diagnosis:
                report = json.loads(diagnosis[0]["report"])
                evidence = json.loads(diagnosis[0]["evidence"])
                incident["diagnosis"] = {
                    "observations": report.get("observed_symptoms", []),
                    "hypotheses": [
                        {"cause": item["cause"], "refs": item["supporting_evidence"]}
                        for item in report.get("potential_root_causes", [])
                    ],
                    "sources": [
                        {"id": item["id"], "title": item["title"], "kind": item["kind"]}
                        for item in evidence
                    ],
                }
        if not any(incident.get("diagnosis") for incident in incidents):
            raise ValueError("Wait for a synthetic incident and deterministic diagnosis")
        graph = rows(
            """SELECT source.name AS source, target.name AS target FROM service_dependencies
               JOIN service_nodes AS source ON source.id = source_id
               JOIN service_nodes AS target ON target.id = target_id ORDER BY source.name, target.name"""
        )
        queues = [
            {"kind": label, **rows(f"""SELECT count(completed_at) AS completed, count(failed_at) AS failed,
                    sum(CASE WHEN completed_at IS NULL AND failed_at IS NULL THEN 1 ELSE 0 END) AS pending
                    FROM {table}""")[0]}
            for label, table in (("Analysis", "analysis_outbox"), ("Diagnosis and indexing", "ai_outbox"))
        ]
    result = json.loads(evaluation.read_text())
    if result["dataset_source"] != "synthetic:opsmind-generator-v1":
        raise ValueError("Expected a synthetic detector evaluation")
    models = [
        {"name": name, **{metric: stats[metric] for metric in ("precision", "recall", "f1")}}
        for name, stats in result["models"].items()
    ]
    return {"mode": "recorded-synthetic", "hosts": series, "incidents": incidents,
            "dependencies": graph, "models": models, "jobs": queues}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("evaluation", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(snapshot(args.database, args.evaluation), separators=(",", ":"), allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
