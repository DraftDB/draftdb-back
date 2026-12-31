"""Le schéma tel qu'il existera dans la base : ce que `construction` produit et que les scripts écrivent.

Les `id` sont ceux de ChartDB (P3) : ils permettent de reconnaître un élément renommé.
"""

from dataclasses import dataclass, field

from app.schemas.avertissements import Avertissement


@dataclass(frozen=True)
class TypeSql:
    texte: str  # tel qu'écrit dans le script : « varchar(50) »
    famille: str
    taille: int | None = None  # nombre de caractères ou d'octets
    fraction: int | None = None  # chiffres après la seconde
    valeurs: tuple[str, ...] = ()  # énumération
    auto: bool = False  # serial et ses variantes
    remplace: bool = False  # pas d'équivalent exact dans le SGBD choisi

    @property
    def base(self) -> str:
        return self.texte.partition("(")[0]


@dataclass(frozen=True)
class Colonne:  # pylint: disable=too-many-instance-attributes
    id: str
    nom: str
    type: TypeSql
    nullable: bool
    auto: bool
    defaut: str | None
    interclassement: str | None
    commentaire: str


@dataclass(frozen=True)
class Cle:
    """Clé primaire, contrainte d'unicité ou index. `colonnes` : couples (identifiant, longueur du préfixe MySQL)."""

    id: str
    nom: str
    colonnes: tuple[tuple[str, int | None], ...]
    unique: bool = False
    contrainte: bool = False
    methode: str | None = None


@dataclass(frozen=True)
class Table:
    id: str
    schema: str | None
    nom: str
    colonnes: tuple[Colonne, ...]
    cle_primaire: Cle | None
    index: tuple[Cle, ...]
    commentaire: str


@dataclass(frozen=True)
class CleEtrangere:
    id: str
    nom: str
    id_table: str
    id_colonne: str
    id_table_cible: str
    id_colonne_cible: str


@dataclass(frozen=True)
class TypePersonnalise:
    """Énumération (`valeurs`) ou type composite (`champs` : couples nom, type SQL) de PostgreSQL."""

    schema: str | None
    nom: str
    valeurs: tuple[str, ...] | None
    champs: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Schema:
    dialecte: str
    types: tuple[TypePersonnalise, ...]
    tables: tuple[Table, ...]
    cles_etrangeres: tuple[CleEtrangere, ...]
    avertissements: tuple[Avertissement, ...]


@dataclass(frozen=True)
class Script:
    contenu: str
    avertissements: list[Avertissement] = field(default_factory=list)
    pertes: list[Avertissement] = field(default_factory=list)  # opérations destructrices (migration)
