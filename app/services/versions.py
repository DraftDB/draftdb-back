"""Création d'une version nommée (CU 3.1)."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from app.schemas.projets import ProjetOuvertComplet
from app.schemas.versions import VersionCreation, VersionCreee


def _verifier_nom_libre(db: Session, id_projet: UUID, nom: str) -> None:
    """RG-18 : le nom d'une version est unique dans le projet (la base le garantit aussi : uq_version_nom)."""
    prise = db.execute(
        text("SELECT 1 FROM version WHERE id_projet = :p AND nom = :nom"),
        {"p": id_projet, "nom": nom},
    ).first()
    if prise is not None:
        raise HTTPException(status_code=422, detail=f"Une version du projet porte déjà le nom {nom!r} (RG-18).")


def _prochain_numero(db: Session, id_projet: UUID) -> int:
    """RG-18 : numéro attribué par le serveur, qui ne revient jamais en arrière (aucune version n'est supprimée, P4).

    Le projet est verrouillé par l'appelant : deux créations simultanées ne reçoivent pas le même numéro.
    """
    return db.execute(
        text("SELECT COALESCE(MAX(numero), 0) + 1 FROM version WHERE id_projet = :p AND nature = 'NOMMEE'"),
        {"p": id_projet},
    ).scalar_one()


def creer_version(
    db: Session,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    requete: VersionCreation,
) -> VersionCreee:
    """Fige l'état courant du schéma sous un nom (RG-17, RG-18, RG-19).

    Le projet doit avoir été chargé avec verrouiller=True (RG-16) : son diagramme est alors celui du numéro de
    séquence courant. Écrit une ligne dans version et un événement VERSION dans evenement_journal, sans toucher
    à projet, operation ni element_schema : une version est une étiquette, pas une opération (RG-16, RG-17).
    Cette fonction n'appelle pas commit() : c'est la route qui valide la transaction, une seule fois (§ 5.1.1).

    Lève 422 si le nom est déjà pris ou si la base refuse une valeur (caractère NUL, par exemple) ; tout est annulé.
    """
    try:
        _verifier_nom_libre(db, projet.id_projet, requete.nom)  # dans le try : un NUL y lève aussi DataError
        numero = _prochain_numero(db, projet.id_projet)
        version = (
            db
            .execute(
                text("""INSERT INTO version (nature, numero, nom, description, statut, numero_sequence, instantane,
                                             id_projet, id_auteur)
                        VALUES ('NOMMEE', :numero, :nom, :description, 'BROUILLON', :seq, :instantane, :p, :u)
                        RETURNING id_version, date_creation""").bindparams(bindparam("instantane", type_=JSONB)),
                {
                    "numero": numero,
                    "nom": requete.nom,
                    "description": requete.description,
                    "seq": projet.numero_sequence,  # le numéro courant, sans « + 1 » : aucune opération créée
                    "instantane": projet.diagramme,  # éléments actifs, au format ChartDB (P1, RG-15)
                    "p": projet.id_projet,
                    "u": id_utilisateur,
                },
            )
            .mappings()
            .one()
        )
        db.execute(
            text("""INSERT INTO evenement_journal (nature, details, id_utilisateur, id_projet)
                    VALUES ('VERSION', :details, :u, :p)""").bindparams(bindparam("details", type_=JSONB)),
            {
                "details": {"id_version": str(version["id_version"]), "numero": numero, "nom": requete.nom},
                "u": id_utilisateur,
                "p": projet.id_projet,
            },
        )
    except (IntegrityError, DataError) as erreur:
        db.rollback()
        if isinstance(erreur, DataError):  # valeur refusée par PostgreSQL, par exemple un caractère NUL
            raise HTTPException(
                status_code=422,
                detail="Version refusée : une valeur n'est pas acceptée par la base (caractère NUL, par exemple).",
            ) from erreur
        raise HTTPException(  # nom ou numéro pris entre-temps : uq_version_nom, uq_version_numero (RG-18)
            status_code=422,
            detail=f"Une version du projet porte déjà le nom {requete.nom!r} (RG-18).",
        ) from erreur
    return VersionCreee(
        id_version=version["id_version"],
        id_projet=projet.id_projet,
        nature="NOMMEE",
        numero=numero,
        nom=requete.nom,
        description=requete.description,
        statut="BROUILLON",
        numero_sequence=projet.numero_sequence,
        date_creation=version["date_creation"],
        id_auteur=id_utilisateur,
    )
