"""Versions du schéma : création d'une version nommée (CU 3.1), liste et consultation (CU 3.2).

Premier service écrit avec les modèles ORM (DRAFTDB-130) : les requêtes passent par select() et les classes de
app/modeles au lieu de text(). Le comportement de l'API est inchangé.
"""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.modeles import EvenementJournal, Version
from app.schemas.projets import ProjetOuvertComplet
from app.schemas.versions import VersionConsultee, VersionCreation, VersionCreee, VersionResume
from app.services.ecritures import refuser_valeur_rejetee

# Colonnes de la liste : jamais l'instantané, environ 1 Mo par version (§ 4.10.10). La consultation lit en plus
# l'instantané. Les noms des attributs sont ceux des champs de VersionResume.
_COLONNES_RESUME = (
    Version.id_version,
    Version.id_projet,
    Version.nature,
    Version.numero,
    Version.nom,
    Version.description,
    Version.statut,
    Version.numero_sequence,
    Version.date_creation,
    Version.id_auteur,
)


def _verifier_nom_libre(db: Session, id_projet: UUID, nom: str) -> None:
    """RG-18 : le nom d'une version est unique dans le projet (la base le garantit aussi : uq_version_nom)."""
    prise = db.scalar(select(Version.id_version).where(Version.id_projet == id_projet, Version.nom == nom).limit(1))
    if prise is not None:
        raise HTTPException(status_code=422, detail=f"Une version du projet porte déjà le nom {nom!r} (RG-18).")


def _prochain_numero(db: Session, id_projet: UUID) -> int:
    """RG-18 : numéro attribué par le serveur, qui ne revient jamais en arrière (aucune version n'est supprimée, P4).

    Le projet est verrouillé par l'appelant : deux créations simultanées ne reçoivent pas le même numéro.
    """
    dernier = db.scalar(
        select(func.max(Version.numero)).where(Version.id_projet == id_projet, Version.nature == "NOMMEE"),
    )
    return (dernier or 0) + 1  # aucune version nommée : la première porte le numéro 1


def _inserer_version(
    db: Session,
    projet: ProjetOuvertComplet,
    id_utilisateur: UUID,
    requete: VersionCreation,
    numero: int,
) -> Version:
    """Écrit la version nommée, au statut brouillon, puis l'événement VERSION du journal (RG-17, RG-19).

    Chaque écriture est envoyée tout de suite (flush) : un refus de la base remonte chez l'appelant, dans son try.
    """
    version = Version(
        nature="NOMMEE",
        numero=numero,
        nom=requete.nom,
        description=requete.description,
        statut="BROUILLON",
        numero_sequence=projet.numero_sequence,  # le numéro courant, sans « + 1 » : aucune opération créée
        instantane=projet.diagramme,  # éléments actifs, au format ChartDB (P1, RG-15)
        id_projet=projet.id_projet,
        id_auteur=id_utilisateur,
    )
    db.add(version)
    db.flush()  # INSERT … RETURNING : la base fournit id_version et date_creation, et refuse ici, dans le try
    db.add(
        EvenementJournal(
            nature="VERSION",
            details={"id_version": str(version.id_version), "numero": numero, "nom": requete.nom},
            id_utilisateur=id_utilisateur,
            id_projet=projet.id_projet,
        ),
    )
    db.flush()
    return version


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
        version = _inserer_version(db, projet, id_utilisateur, requete, numero)
    except (IntegrityError, DataError) as erreur:
        refuser_valeur_rejetee(db, erreur, "Version refusée")  # valeur refusée par PostgreSQL (NUL)
        raise HTTPException(  # nom ou numéro pris entre-temps : uq_version_nom, uq_version_numero (RG-18)
            status_code=422,
            detail=f"Une version du projet porte déjà le nom {requete.nom!r} (RG-18).",
        ) from erreur
    return VersionCreee(
        id_version=version.id_version,
        id_projet=projet.id_projet,
        nature="NOMMEE",
        numero=numero,
        nom=requete.nom,
        description=requete.description,
        statut="BROUILLON",
        numero_sequence=projet.numero_sequence,
        date_creation=version.date_creation,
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
            select(*_COLONNES_RESUME)
            .where(Version.id_projet == id_projet)
            .order_by(Version.numero_sequence.desc(), Version.date_creation.desc()),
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
            select(*_COLONNES_RESUME, Version.instantane).where(
                Version.id_version == id_version,
                Version.id_projet == id_projet,
            ),
        )
        .mappings()
        .first()
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Version introuvable.")
    try:
        db.add(
            EvenementJournal(
                nature="CONSULTATION",
                details={"id_version": str(id_version), "numero": version["numero"], "nom": version["nom"]},
                id_utilisateur=id_utilisateur,
                id_projet=id_projet,
            ),
        )
        db.flush()  # l'INSERT part ici, dans le try : un refus annule la lecture et sa trace ensemble
    except SQLAlchemyError:
        db.rollback()  # la lecture et sa trace forment une seule transaction : rien ne reste
        raise
    donnees = dict(version)
    diagramme = donnees.pop("instantane")  # l'instantané devient le diagramme de la réponse (P1)
    return VersionConsultee(**donnees, diagramme=diagramme)
