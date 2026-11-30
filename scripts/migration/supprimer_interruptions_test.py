#!/usr/bin/env python3
"""Supprime les interruptions saisies directement dans SIRV2 (tests) sur une période.

Interruption de test = apparue depuis --depuis et absente de la table de correspondance des
interruptions reprises de SIR v1 (id_maps/interruptions.json). Les lignes qui en dépendent
sont supprimées aussi (clés étrangères lues dans SQL Server : colonne obligatoire → ligne
supprimée, colonne facultative → mise à NULL ; les clés en cascade suivent seules).

Simulation par défaut (liste des interruptions et des lignes liées) ; --execute supprime
(sauvegarder la base avant).

Usage (poste SENELEC) :
    python scripts/migration/supprimer_interruptions_test.py --depuis 2026-11-01
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import scripts.migration._bootstrap  # noqa: F401,E402

# Clés étrangères vers dbo.interruptions qui ne sont pas en cascade (action 0 = NO ACTION)
FK_VERS_INTERRUPTIONS = """
SELECT OBJECT_SCHEMA_NAME(fk.parent_object_id), OBJECT_NAME(fk.parent_object_id), c.name, c.is_nullable
FROM sys.foreign_keys fk
JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id = fk.object_id
JOIN sys.columns c ON c.object_id = fkc.parent_object_id AND c.column_id = fkc.parent_column_id
WHERE fk.referenced_object_id = OBJECT_ID('dbo.interruptions') AND fk.delete_referential_action = 0
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--depuis", required=True, type=lambda s: datetime.strptime(s, "%Y-%m-%d"))
    parser.add_argument("--execute", action="store_true", help="supprimer (sauvegarder la base avant)")
    args = parser.parse_args()

    from sqlalchemy import bindparam, text

    from scripts.migration.db_session import get_session
    from scripts.migration.id_maps import IdMapStore

    reprises = {int(v) for v in IdMapStore().load("interruptions").values()}
    print(f"Interruptions reprises de SIR v1 (correspondance) : {len(reprises)}")

    with get_session() as session:
        candidates = session.execute(text(
            "SELECT i.id, i.numero_interruption, i.type_direction, i.statut, i.date_apparition,"
            " s.libelle AS service, u.login AS saisi_par, i.created_at"
            " FROM dbo.interruptions i LEFT JOIN dbo.services s ON s.id = i.service_id"
            " LEFT JOIN dbo.utilisateurs u ON u.id = i.created_by_id"
            " WHERE i.date_apparition >= :d ORDER BY i.date_apparition"), {"d": args.depuis}).all()
        tests = [r for r in candidates if int(r.id) not in reprises]
        print(f"Interruptions depuis le {args.depuis:%d/%m/%Y} : {len(candidates)}, "
              f"dont {len(tests)} saisies dans SIRV2 :")
        for r in tests:
            print(f"  id {r.id} · {r.numero_interruption} · {r.type_direction} · {r.statut} · "
                  f"apparue {r.date_apparition:%d/%m/%Y %H:%M} · {r.service or '—'} · "
                  f"saisie par {r.saisi_par or '—'} le {r.created_at:%d/%m/%Y %H:%M}")
        if not tests:
            return 0
        ids = [int(r.id) for r in tests]

        liens = session.execute(text(FK_VERS_INTERRUPTIONS)).all()
        for schema, table, colonne, nullable in liens:
            n = session.execute(text(
                f"SELECT COUNT(*) FROM [{schema}].[{table}] WHERE [{colonne}] IN :ids").bindparams(
                    bindparam("ids", expanding=True)), {"ids": ids}).scalar_one()
            if n:
                action = "mise à NULL" if nullable else "suppression"
                print(f"  lié : {schema}.{table}.{colonne} → {n} lignes ({action})")
                if args.execute:
                    sql = (f"UPDATE [{schema}].[{table}] SET [{colonne}] = NULL WHERE [{colonne}] IN :ids"
                           if nullable else f"DELETE FROM [{schema}].[{table}] WHERE [{colonne}] IN :ids")
                    session.execute(text(sql).bindparams(bindparam("ids", expanding=True)), {"ids": ids})

        if not args.execute:
            print(f"SIMULATION : {len(ids)} interruptions seraient supprimées. Relancer avec --execute après sauvegarde.")
            return 0
        session.execute(text("DELETE FROM dbo.interruptions WHERE id IN :ids").bindparams(
            bindparam("ids", expanding=True)), {"ids": ids})
        session.commit()
        print(f"{len(ids)} interruptions de test supprimées.")
    return 0


if __name__ == "__main__":
    from scripts.migration._bootstrap import terminer

    terminer(main())
