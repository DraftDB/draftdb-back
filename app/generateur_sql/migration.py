"""Script de migration d'une version à une autre (CU 3.6) : renommer, créer, modifier, supprimer.

Un élément est reconnu par son identifiant ChartDB (P3) : renommé, il garde ses données. L'ordre des instructions évite
les dépendances : les clés étrangères et les clés touchées partent d'abord, puis reviennent à la fin.
"""

from collections.abc import Callable, Iterable
from dataclasses import replace
from itertools import starmap

from app.generateur_sql.construction import construire
from app.generateur_sql.creation import (
    COMMENTAIRE_MAX_MYSQL,
    colonnes_cle,
    creer_cle_etrangere,
    creer_index,
    creer_schemas,
    creer_table,
    creer_type,
    definition_colonne,
    entete,
    nom_table,
)
from app.generateur_sql.modele import Cle, CleEtrangere, Colonne, Schema, Script, Table, TypePersonnalise
from app.generateur_sql.pertes import perte_de_type
from app.generateur_sql.valeurs import identifiant, texte_sql
from app.schemas.avertissements import Avertissement

_NOMBRES = {"entier", "decimal", "flottant"}
_UUID_MYSQL = "(UUID())"


class _Migration:  # pylint: disable=too-many-instance-attributes  # la comparaison, calculée une fois
    """Comparaison de deux schémas construits pour le même SGBD."""

    def __init__(self, avant: Schema, apres: Schema) -> None:
        self.avant, self.apres = avant, apres
        self.dialecte = apres.dialecte
        self.anciennes = {table.id: table for table in avant.tables}
        self.nouvelles = {table.id: table for table in apres.tables}
        self.supprimees = [table for table in avant.tables if table.id not in self.nouvelles]
        self.ajoutees = [table for table in apres.tables if table.id not in self.anciennes]
        self.gardees = [(table, self.nouvelles[table.id]) for table in avant.tables if table.id in self.nouvelles]
        self.types_refaits = self._types_refaits()
        # Colonnes gardées, avant et après, et celles dont le type change vraiment.
        self.colonnes = {
            ancienne.id: (ancienne, nouvelle)
            for a, b in self.gardees
            for ancienne in a.colonnes
            for nouvelle in b.colonnes
            if ancienne.id == nouvelle.id
        }
        self.retypees = {id_ for id_, (a, b) in self.colonnes.items() if self._type_change(a, b)}
        self.cles_gardees = self._cles_gardees()

    def nom(self, valeur: str) -> str:
        return identifiant(valeur, self.dialecte)

    # --- Comparaisons ------------------------------------------------------------------------------

    def _types_refaits(self) -> set[str]:
        """Textes SQL des types personnalisés de PostgreSQL à refaire, y compris ceux qui en contiennent un autre."""
        anciens = {_nom_type(type_): type_ for type_ in self.avant.types}
        refaits = {_nom_type(t) for t in self.apres.types if anciens.get(_nom_type(t), t) != t}
        while True:
            liens = {
                _nom_type(t)
                for t in (*self.avant.types, *self.apres.types)
                if any(sql in refaits for _, sql in t.champs) and _nom_type(t) in anciens
            }
            if liens <= refaits:
                return refaits
            refaits |= liens

    def _type_change(self, a: Colonne, b: Colonne) -> bool:
        return (a.type.texte, a.interclassement) != (b.type.texte, b.interclassement) or (
            b.type.texte in self.types_refaits
        )

    def _cles_gardees(self) -> set[str]:
        """Clés et index identiques des deux côtés, sur des colonnes dont le type ne change pas."""
        gardees = set()
        for a, b in self.gardees:
            nouvelles = {cle.id: cle for cle in _cles(b)}
            for cle in _cles(a):
                meme = nouvelles.get(cle.id)
                if meme is None or {id_ for id_, _ in cle.colonnes} & self.retypees:
                    continue
                # La clé primaire de MySQL n'a pas de nom.
                sans_nom = self.dialecte == "mysql" and cle.id == f"{a.id}:pk"
                if meme == cle or (sans_nom and meme.colonnes == cle.colonnes):
                    gardees.add(cle.id)
        return gardees

    def _fk_gardee(self, cle: CleEtrangere) -> bool:
        """Une clé étrangère reste en place si ni ses colonnes ni les clés qui la portent ne changent."""
        if cle not in self.apres.cles_etrangeres:
            return False
        bouts = {cle.id_colonne, cle.id_colonne_cible}
        if self.dialecte == "mysql" and any(self._definition_changee(*self.colonnes[id_]) for id_ in bouts):
            return False
        porteuses = {
            index.id
            for table in (self.anciennes[cle.id_table], self.anciennes[cle.id_table_cible])
            for index in _cles(table)
            if bouts & {id_ for id_, _ in index.colonnes}
        }
        return not bouts & self.retypees and porteuses <= self.cles_gardees

    @staticmethod
    def _definition_changee(a: Colonne, b: Colonne) -> bool:
        return definition_colonne(a, "mysql") != definition_colonne(b, "mysql")

    # --- Instructions communes ---------------------------------------------------------------------

    def _supprimer_cles_etrangeres(self) -> list[str]:
        mot = "FOREIGN KEY" if self.dialecte == "mysql" else "CONSTRAINT"
        return [
            f"ALTER TABLE {nom_table(self.anciennes[cle.id_table], self.dialecte)} DROP {mot} {self.nom(cle.nom)};"
            for cle in self.avant.cles_etrangeres
            if not self._fk_gardee(cle)
        ]

    def _creer_cles_etrangeres(self) -> list[str]:
        gardees = {cle.id for cle in self.avant.cles_etrangeres if self._fk_gardee(cle)}
        return [creer_cle_etrangere(self.apres, cle) for cle in self.apres.cles_etrangeres if cle.id not in gardees]

    def _renommer_tables(self) -> list[str]:
        """Renomme les tables gardées, en passant par un nom provisoire quand le nouveau nom est encore pris."""
        lignes, suite = [], []
        pris = {nom_table(a, self.dialecte).lower() for a, _ in self.gardees}
        for rang, (a, b) in enumerate(self.gardees, start=1):
            actuel, voulu = nom_table(a, self.dialecte), nom_table(b, self.dialecte)
            provisoire = Table(a.id, b.schema, f"draftdb_provisoire_{rang}", (), None, (), "")
            if a.schema != b.schema:  # le nom peut être pris dans le schéma d'arrivée : provisoire là aussi
                depart = nom_table(replace(provisoire, schema=a.schema), self.dialecte)
                lignes += [
                    f"ALTER TABLE {actuel} RENAME TO {self.nom(provisoire.nom)};",
                    f"ALTER TABLE {depart} SET SCHEMA {self.nom(b.schema or 'public')};",
                ]
                suite.append(f"ALTER TABLE {nom_table(provisoire, self.dialecte)} RENAME TO {self.nom(b.nom)};")
            elif actuel != voulu and voulu.lower() in pris:
                lignes.append(f"ALTER TABLE {actuel} RENAME TO {self.nom(provisoire.nom)};")
                suite.append(f"ALTER TABLE {nom_table(provisoire, self.dialecte)} RENAME TO {self.nom(b.nom)};")
            elif actuel != voulu:
                lignes.append(f"ALTER TABLE {actuel} RENAME TO {self.nom(b.nom)};")
        return lignes + suite

    # --- MySQL : une seule instruction ALTER par table -----------------------------------------------

    def _modifier_mysql(self, a: Table, b: Table) -> list[str]:
        """Tout dans un ALTER : MySQL refuse, entre deux instructions, une colonne AUTO_INCREMENT sans clé."""
        gardees = {colonne.id for colonne in b.colonnes}
        clauses, defauts = self._colonnes_mysql(b)
        retraits = [
            "DROP PRIMARY KEY" if cle == a.cle_primaire else f"DROP INDEX {self.nom(cle.nom)}"
            for cle in _cles(a)
            if cle.id not in self.cles_gardees
        ]
        retraits += [f"DROP COLUMN {self.nom(c.nom)}" for c in a.colonnes if c.id not in gardees]
        for cle in _cles(b):
            if cle.id not in self.cles_gardees:
                nature = f"{'UNIQUE ' if cle.unique else ''}KEY {self.nom(cle.nom)}"
                nature = "PRIMARY KEY" if cle == b.cle_primaire else nature
                clauses.append(f"ADD {nature} ({colonnes_cle(b, cle, self.dialecte)})")
        if a.commentaire != b.commentaire:
            clauses.append(f"COMMENT = {texte_sql(b.commentaire[: COMMENTAIRE_MAX_MYSQL['table']], self.dialecte)}")
        table = f"ALTER TABLE {nom_table(b, self.dialecte)}\n    "
        return [table + ",\n    ".join(partie) + ";" for partie in (retraits + clauses, defauts) if partie]

    def _colonnes_mysql(self, table: Table) -> tuple[list[str], list[str]]:
        """(clauses, défauts à part) : MySQL refuse UUID() par défaut dans un ALTER qui ajoute une colonne."""
        ajout = any(colonne.id not in self.colonnes for colonne in table.colonnes)
        clauses, defauts = [], []
        for colonne in table.colonnes:
            ancienne = self.colonnes[colonne.id][0] if colonne.id in self.colonnes else None
            if ancienne and not self._definition_changee(ancienne, colonne):
                continue
            a_part = ajout and colonne.defaut == _UUID_MYSQL
            if a_part:
                defauts.append(f"MODIFY {definition_colonne(colonne, self.dialecte)}")
            definition = definition_colonne(replace(colonne, defaut=None) if a_part else colonne, self.dialecte)
            clauses.append(f"CHANGE {self.nom(ancienne.nom)} {definition}" if ancienne else f"ADD COLUMN {definition}")
        return clauses, defauts

    def mysql(self) -> list[list[str]]:
        return [
            self._supprimer_cles_etrangeres(),
            [f"DROP TABLE {nom_table(table, self.dialecte)};" for table in self.supprimees],
            self._renommer_tables(),
            *starmap(self._modifier_mysql, self.gardees),
            *([creer_table(table, self.dialecte)] for table in self.ajoutees),
            self._creer_cles_etrangeres(),
        ]

    # --- PostgreSQL --------------------------------------------------------------------------------

    def _supprimer_cles(self) -> list[str]:
        lignes = []
        for a, _ in self.gardees:
            prefixe = f"{self.nom(a.schema)}." if a.schema else ""
            for cle in _cles(a):
                if cle.id in self.cles_gardees:
                    continue
                if cle.contrainte:
                    lignes.append(f"ALTER TABLE {nom_table(a, self.dialecte)} DROP CONSTRAINT {self.nom(cle.nom)};")
                else:
                    lignes.append(f"DROP INDEX {prefixe}{self.nom(cle.nom)};")
        return lignes

    def _creer_cles(self) -> list[str]:
        lignes = []
        for _, b in self.gardees:
            for cle in _cles(b):
                if cle.id in self.cles_gardees:
                    continue
                if not cle.contrainte:
                    lignes.append(creer_index(b, cle))
                    continue
                nature = "PRIMARY KEY" if cle == b.cle_primaire else "UNIQUE"
                lignes.append(
                    f"ALTER TABLE {nom_table(b, self.dialecte)} ADD CONSTRAINT {self.nom(cle.nom)} "
                    f"{nature} ({colonnes_cle(b, cle, self.dialecte)});",
                )
        return lignes

    def _colonnes_postgresql(self, a: Table, b: Table) -> list[str]:
        """Supprime, renomme, modifie puis ajoute les colonnes. La table porte encore son ancien nom."""
        table = f"ALTER TABLE {nom_table(a, self.dialecte)}"
        gardees = {colonne.id for colonne in b.colonnes}
        lignes = [f"{table} DROP COLUMN {self.nom(c.nom)};" for c in a.colonnes if c.id not in gardees]
        pris = {c.nom for c in a.colonnes if c.id in gardees}
        suite = []
        for rang, colonne in enumerate(a.colonnes, start=1):
            if colonne.id not in gardees or self.colonnes[colonne.id][1].nom == colonne.nom:
                continue
            actuel, voulu = self.nom(colonne.nom), self.colonnes[colonne.id][1].nom
            if voulu in pris:
                provisoire = self.nom(f"draftdb_provisoire_{rang}")
                lignes.append(f"{table} RENAME COLUMN {actuel} TO {provisoire};")
                suite.append(f"{table} RENAME COLUMN {provisoire} TO {self.nom(voulu)};")
            else:
                lignes.append(f"{table} RENAME COLUMN {actuel} TO {self.nom(voulu)};")
        lignes += suite
        for colonne in b.colonnes:
            if colonne.id in self.colonnes:
                lignes += self._colonne_postgresql(table, *self.colonnes[colonne.id])
            else:
                lignes.append(f"{table} ADD COLUMN {definition_colonne(colonne, self.dialecte)};")
        return lignes

    def _colonne_postgresql(self, table: str, a: Colonne, b: Colonne) -> list[str]:
        """La valeur par défaut est retirée avant un changement de type : elle ne se convertit pas toujours."""
        colonne = f"{table} ALTER COLUMN {self.nom(b.nom)}"
        retypee = a.id in self.retypees
        lignes = []
        if a.auto and (retypee or not b.auto):
            lignes.append(f"{colonne} DROP IDENTITY;")
        if a.defaut is not None and (retypee or b.defaut is None):
            lignes.append(f"{colonne} DROP DEFAULT;")
        if retypee:
            classement = f" COLLATE {self.nom(b.interclassement)}" if b.interclassement else ""
            lignes.append(f"{colonne} TYPE {b.type.texte}{classement}{self._conversion(a, b)};")
        if a.nullable != b.nullable:
            lignes.append(f"{colonne} {'DROP' if b.nullable else 'SET'} NOT NULL;")
        if b.auto and (retypee or not a.auto):
            lignes.append(f"{colonne} ADD GENERATED BY DEFAULT AS IDENTITY;")
        if b.defaut is not None and (retypee or a.defaut != b.defaut):
            lignes.append(f"{colonne} SET DEFAULT {b.defaut};")
        return lignes

    def _conversion(self, a: Colonne, b: Colonne) -> str:
        """USING : comment lire les anciennes valeurs. Entre textes, rien : trop longues, elles sont refusées."""
        nom = self.nom(b.nom)
        if a.type.famille == b.type.famille == "texte":
            return ""
        if {a.type.famille, b.type.famille} <= _NOMBRES:
            return f" USING {nom}::numeric::{b.type.texte}"
        if a.type.famille == b.type.famille and a.type.famille in {"date_heure", "heure", "json"}:
            return f" USING {nom}::{b.type.texte}"
        return f" USING {nom}::text::{b.type.texte}"

    def _commentaires(self) -> list[str]:
        lignes = []
        for a, b in self.gardees:
            nom = nom_table(b, self.dialecte)
            if a.commentaire != b.commentaire:
                lignes.append(f"COMMENT ON TABLE {nom} IS {self._commentaire(b.commentaire)};")
            for colonne in b.colonnes:
                ancien = self.colonnes[colonne.id][0].commentaire if colonne.id in self.colonnes else ""
                if ancien != colonne.commentaire:
                    texte = self._commentaire(colonne.commentaire)
                    lignes.append(f"COMMENT ON COLUMN {nom}.{self.nom(colonne.nom)} IS {texte};")
        return lignes

    def _commentaire(self, texte: str) -> str:
        return texte_sql(texte, self.dialecte) if texte else "NULL"

    def _types(self) -> tuple[list[str], list[str]]:
        """(avant les tables, après les tables). Un type modifié est mis de côté, recréé, puis l'ancien est supprimé."""
        anciens = {_nom_type(type_): type_ for type_ in self.avant.types}
        nouveaux = {_nom_type(type_) for type_ in self.apres.types}
        debut, supprimes = [], []
        for rang, (nom, type_) in enumerate(anciens.items(), start=1):
            if nom in self.types_refaits and nom in nouveaux:
                provisoire = self.nom(f"draftdb_provisoire_{rang}")
                debut.append(f"ALTER TYPE {nom} RENAME TO {provisoire};")
                supprimes.append(f"{self.nom(type_.schema)}.{provisoire}" if type_.schema else provisoire)
            elif nom not in nouveaux:
                supprimes.append(nom)
        debut += [
            creer_type(type_)
            for type_ in self.apres.types
            if _nom_type(type_) not in anciens or _nom_type(type_) in self.types_refaits
        ]
        # Les types composites, écrits en dernier, peuvent contenir les énumérations : ordre inverse.
        return debut, [f"DROP TYPE {nom};" for nom in reversed(supprimes)]

    def postgresql(self) -> list[list[str]]:
        types_avant, types_apres = self._types()
        nouveaux_schemas = [ligne for ligne in creer_schemas(self.apres) if ligne not in creer_schemas(self.avant)]
        blocs = [
            nouveaux_schemas,
            types_avant,
            self._supprimer_cles_etrangeres(),
            self._supprimer_cles(),
            [f"DROP TABLE {nom_table(table, self.dialecte)};" for table in self.supprimees],
            *starmap(self._colonnes_postgresql, self.gardees),
            self._renommer_tables(),
            *([creer_table(table, self.dialecte)] for table in self.ajoutees),
            self._creer_cles(),
            self._creer_cles_etrangeres(),
            self._commentaires(),
            types_apres,
        ]
        return [["BEGIN;"], *blocs, ["COMMIT;"]] if any(blocs) else []

    # --- Ce que le responsable doit savoir ---------------------------------------------------------

    def pertes(self) -> list[Avertissement]:
        """Opérations destructrices (EX-04, RG-23)."""
        pertes = [
            Avertissement(
                code="TABLE_SUPPRIMEE",
                id_element=table.id,
                message=f"La table {table.nom!r} et toutes ses données sont supprimées.",
            )
            for table in self.supprimees
        ]
        for a, _ in self.gardees:
            for colonne in a.colonnes:
                nom = f"{a.nom}.{colonne.nom}"
                if colonne.id not in self.colonnes:
                    perte = ("COLONNE_SUPPRIMEE", f"La colonne {nom} et ses données sont supprimées.")
                else:
                    trouvee = perte_de_type(nom, *self.colonnes[colonne.id], self.dialecte)
                    if trouvee is None:
                        continue
                    perte = trouvee
                pertes.append(Avertissement(code=perte[0], id_element=colonne.id, message=perte[1]))
        return pertes

    def risques(self) -> list[Avertissement]:
        """Instructions que les données en place peuvent faire échouer. Le script n'en lit ni n'en écrit aucune."""
        risques = []
        for a, b in self.gardees:
            for colonne in b.colonnes:
                ancienne = self.colonnes.get(colonne.id, (None,))[0]
                nom = f"{b.nom}.{colonne.nom}"
                deja_obligatoire = ancienne is not None and not ancienne.nullable
                sans_defaut = colonne.defaut in {None, _UUID_MYSQL} and not colonne.auto
                sans_valeur = ancienne is not None or sans_defaut
                if not colonne.nullable and not deja_obligatoire and sans_valeur:
                    message = f"{nom} devient obligatoire : le script échoue si une ligne n'a pas de valeur."
                    risques.append(Avertissement(code="VALEUR_OBLIGATOIRE", id_element=colonne.id, message=message))
                if colonne.auto and ancienne is not None and not ancienne.auto and self.dialecte == "postgresql":
                    message = f"{nom} devient auto-incrémentée : sa séquence part de 1, à recaler si besoin."
                    risques.append(Avertissement(code="SEQUENCE_A_RECALER", id_element=colonne.id, message=message))
            risques += self._unicites(a, b)
        return risques

    def _unicites(self, a: Table, b: Table) -> Iterable[Avertissement]:
        noms = {colonne.id: colonne.nom for colonne in b.colonnes}
        deja = {frozenset(id_ for id_, _ in cle.colonnes) for cle in _cles(a) if cle.unique}
        for cle in _cles(b):
            colonnes = [id_ for id_, _ in cle.colonnes]
            if cle.unique and frozenset(colonnes) not in deja and set(colonnes) & self.colonnes.keys():
                liste = ", ".join(noms[id_] for id_ in colonnes)
                message = f"{b.nom} ({liste}) devient unique : le script échoue si des lignes se répètent."
                yield Avertissement(code="UNICITE_AJOUTEE", id_element=cle.id.partition(":")[0], message=message)


def _cles(table: Table) -> list[Cle]:
    return [cle for cle in (table.cle_primaire, *table.index) if cle]


def _nom_type(type_: TypePersonnalise) -> str:
    """Le type tel que les colonnes l'écrivent."""
    prefixe = f"{identifiant(type_.schema, 'postgresql')}." if type_.schema else ""
    return prefixe + identifiant(type_.nom, "postgresql")


def migration(avant: dict, apres: dict, dialecte: str, titre: str) -> Script:
    """Script qui fait passer la base de `avant` à `apres`, avec les pertes qu'il entraîne (EX-03, EX-04)."""
    ecart = _Migration(construire(avant, dialecte), construire(apres, dialecte))
    ecrire: Callable[[], list[list[str]]] = ecart.mysql if dialecte == "mysql" else ecart.postgresql
    blocs = ["\n".join(bloc) for bloc in ecrire() if bloc]
    pertes = ecart.pertes()
    debut = entete(titre, dialecte)
    if pertes:
        debut += "-- ATTENTION, opérations destructrices :\n"
        debut += "".join(f"-- * {' '.join(perte.message.split())}\n" for perte in pertes)
    if not blocs:
        debut += "-- Aucune différence de structure entre les deux versions.\n"
    contenu = "\n\n".join([debut.rstrip(), *blocs]) + "\n"
    return Script(contenu, [*ecart.apres.avertissements, *ecart.risques()], pertes)
