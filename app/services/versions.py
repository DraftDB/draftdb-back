"""Versions du schéma : création d'une version nommée (CU 3.1), liste et consultation (CU 3.2)."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.projets import ProjetOuvertComplet
from app.schemas.versions import VersionConsultee, VersionCreation, VersionCreee, VersionResume
from app.services.ecritures import refuser_valeur_rejetee

# Mêmes colonnes pour la liste et la consultation ; jamais l'instantané dans la liste (§ 4.10.10). Textes fixes :
# aucune partie de la requête n'est construite à l'exécution.
_LISTER_VERSIONS = """SELECT id_version, id_projet, nature, numero, nom, description, statut, numero_sequence,
                             date_creation, id_auteur
                      FROM version WHERE id_projet = :p
                      ORDER BY numero_sequence DESC, date_creation DESC"""
_LIRE_VERSION = """SELECT id_version, id_projet, nature, numero, nom, description, statut, numero_sequence,
                          date_creation, id_auteur, instantane
                   FROM version WHERE id_version = :v AND id_projet = :p"""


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
        refuser_valeur_rejetee(db, erreur, "Version refusée")  # valeur refusée par PostgreSQL (NUL)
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


def lister_versions(db: Session, id_projet: UUID) -> list[VersionResume]:
    """Liste toutes les versions du projet, nommées et automatiques, sans leur instantané (CU 3.2).

    Triées de la plus récente à la plus ancienne : numéro de séquence, puis date (§ 4.10.10). Liste vide si le
    projet n'a aucune version. La participation est contrôlée par l'appelant (EX-08). Ne lit pas la colonne
    instantane (environ 1 Mo par version) et n'écrit rien : la liste n'est pas inscrite au journal.
    """
    lignes = (
        db
        .execute(
            text(_LISTER_VERSIONS),
            {"p": id_projet},
        )
        .mappings()
        .all()
    )
    return [VersionResume(**ligne) for ligne in lignes]


def consulter_version(db: Session, id_projet: UUID, id_version: UUID, id_utilisateur: UUID) -> VersionConsultee:
    """Lit une version et son instantané, et inscrit la consultation au journal d'activité (CU 3.2).

    La version est cherchée par son identifiant ET son projet : celle d'un autre projet répond 404, comme une
    version inexistante, sans révéler son existence (§ 4.10.10). La participation est contrôlée par l'appelant.
    L'instantané est lu tel quel (RG-17) ; le schéma courant, version, operation et projet ne sont pas écrits.
    Une seule écriture : un événement CONSULTATION dans evenement_journal. Cette fonction n'appelle pas commit() :
    c'est la route qui valide la transaction, une seule fois (§ 5.1.1). Si l'inscription échoue, tout est annulé.
    """
    version = (
        db
        .execute(
            text(_LIRE_VERSION),
            {"v": id_version, "p": id_projet},
        )
        .mappings()
        .first()
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Version introuvable.")
    try:
        db.execute(
            text("""INSERT INTO evenement_journal (nature, details, id_utilisateur, id_projet)
                    VALUES ('CONSULTATION', :details, :u, :p)""").bindparams(bindparam("details", type_=JSONB)),
            {
                "details": {
                    "id_version": str(id_version),
                    "numero": version["numero"],
                    "nom": version["nom"],
                },
                "u": id_utilisateur,
                "p": id_projet,
            },
        )
    except SQLAlchemyError:
        db.rollback()  # la lecture et sa trace forment une seule transaction : rien ne reste
        raise
    donnees = dict(version)
    diagramme = donnees.pop("instantane")  # l'instantané devient le diagramme de la réponse (P1)
    return VersionConsultee(**donnees, diagramme=diagramme)
