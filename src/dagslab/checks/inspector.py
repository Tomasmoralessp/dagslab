"""Runs INSIDE the learner's Airflow container (piped to `python -`).

Loads the DagBag and prints one JSON document between markers, describing every DAG:
timetable, catchup, tags and each task's class, TaskFlow-ness and edges. Nothing here
imports dagslab: the container only has Airflow.
"""

import json
import sys

START, END = "<<<DAGSLAB_JSON", "DAGSLAB_JSON>>>"


def main() -> None:
    from airflow.models.dagbag import DagBag

    folder = sys.argv[1] if len(sys.argv) > 1 else "/opt/airflow/dags"
    bag = DagBag(folder)
    out = {"import_errors": {str(k): str(v) for k, v in bag.import_errors.items()}, "dags": {}}
    for dag_id, dag in bag.dags.items():
        timetable = dag.timetable
        tasks = {}
        for t in dag.tasks:
            cls = type(t)
            tasks[t.task_id] = {
                "class": cls.__name__,
                "module": cls.__module__,
                "taskflow": "Decorated" in cls.__name__,
                "trigger_rule": str(getattr(t.trigger_rule, "value", t.trigger_rule)),
                "downstream": sorted(t.downstream_task_ids),
                "upstream": sorted(t.upstream_task_ids),
                "retries": getattr(t, "retries", None),
            }
        out["dags"][dag_id] = {
            "fileloc": dag.fileloc,
            "timetable": type(timetable).__name__,
            "timetable_summary": getattr(timetable, "summary", None),
            "catchup": dag.catchup,
            "tags": sorted(dag.tags or []),
            "start_date": dag.start_date.isoformat() if dag.start_date else None,
            "tasks": tasks,
        }
    print(START)
    print(json.dumps(out))
    print(END)


main()
