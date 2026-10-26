#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Detect candidate attribute conflicts and persist them in Neo4j."""

import argparse
import json
import os
import re

from neo4j import GraphDatabase


BASE = os.path.dirname(os.path.abspath(__file__))
URI = "neo4j://127.0.0.1:7687"
USER = "neo4j"
PASSWORD = "bencao123"


def normalize(value):
    return re.sub(r"[\s，、；;。．。]", "", value).strip()


def collect_property_conflicts(session):
    query = """
    MATCH (h:Herb)-[:HAS_PROPERTY]->(p:Property)
    WITH h, collect(DISTINCT p.name) AS values
    WHERE size(values) > 1
    RETURN h.name AS subject, values
    ORDER BY h.name
    """
    conflicts = []
    for record in session.run(query):
        values = record["values"]
        normalized = {normalize(value) for value in values}
        if len(normalized) <= 1:
            continue
        conflicts.append({
            "id": f"PROPERTY:{record['subject']}",
            "type": "PROPERTY_VALUE_CONFLICT",
            "subject": record["subject"],
            "attribute": "PROPERTY",
            "values": values,
            "status": "NEEDS_REVIEW",
            "reason": "同一药物存在多个不同性味/毒性属性值",
        })
    return conflicts


def persist_conflicts(session, conflicts):
    session.run(
        "CREATE CONSTRAINT conflict_id IF NOT EXISTS "
        "FOR (n:Conflict) REQUIRE n.id IS UNIQUE"
    ).consume()
    for conflict in conflicts:
        session.run(
            """
            MATCH (h:Herb {name: $subject})
            MERGE (c:Conflict {id: $id})
            SET c.type = $type,
                c.attribute = $attribute,
                c.values = $values,
                c.status = $status,
                c.reason = $reason
            MERGE (h)-[:HAS_CONFLICT]->(c)
            """,
            **conflict,
        ).consume()


def main():
    parser = argparse.ArgumentParser(description="Detect candidate KG conflicts")
    parser.add_argument("--report", default="kg_conflicts.json", help="JSON report path")
    parser.add_argument("--no-persist", action="store_true", help="Do not write Conflict nodes")
    args = parser.parse_args()

    driver = GraphDatabase.driver(URI, auth=(USER, PASSWORD))
    try:
        driver.verify_connectivity()
        with driver.session() as session:
            conflicts = collect_property_conflicts(session)
            if not args.no_persist:
                persist_conflicts(session, conflicts)
    finally:
        driver.close()

    report_path = args.report
    if not os.path.isabs(report_path):
        report_path = os.path.join(BASE, report_path)
    with open(report_path, "w", encoding="utf-8") as output:
        json.dump(conflicts, output, ensure_ascii=False, indent=2)

    print(f"候选属性冲突: {len(conflicts)}")
    print(f"冲突报告: {report_path}")
    print("状态: NEEDS_REVIEW（需领域专家审核）")


if __name__ == "__main__":
    main()