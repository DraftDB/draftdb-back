"""Disposition des tables (position, largeur, couleur) : requête et réponse de PATCH /api/projets/{id}/disposition."""

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.chartdb import Coordonnee, IdChartDB

Couleur = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
PROPRIETES_DISPOSITION = ("x", "y", "width", "color")


class _Corps(BaseModel):
    # Un champ inconnu est refusé : une faute de frappe ne doit pas être ignorée en silence.
    model_config = ConfigDict(extra="forbid")


class DeplacementTable(_Corps):
    """Une table et les seules propriétés à changer. `width` à null retire la largeur."""

    id: IdChartDB
    x: Coordonnee | None = None
    y: Coordonnee | None = None
    width: Coordonnee | None = None
    color: Couleur | None = None

    @model_validator(mode="after")
    def verifier_proprietes(self) -> Self:
        envoyees = self.model_fields_set - {"id"}
        if not envoyees:
            raise ValueError("Aucune propriété à modifier : envoyer au moins x, y, width ou color.")
        for nom in ("x", "y", "color"):
            if nom in envoyees and getattr(self, nom) is None:
                raise ValueError(f"La propriété {nom!r} ne peut pas être nulle.")
        return self

    def changements(self) -> dict:
        """Les propriétés envoyées, nombres arrondis comme la base les enregistre (NUMERIC(8,2))."""
        envoyees = self.model_dump(include=set(PROPRIETES_DISPOSITION), exclude_unset=True)
        return {nom: round(v, 2) if isinstance(v, float) else v for nom, v in envoyees.items()}


class DispositionModification(_Corps):
    """Corps de la requête : un geste sur une ou plusieurs tables, enregistré en une seule opération."""

    tables: list[DeplacementTable] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def verifier_doublons(self) -> Self:
        if len({t.id for t in self.tables}) != len(self.tables):
            raise ValueError("Une table ne doit figurer qu'une fois.")
        return self


class DispositionTable(BaseModel):
    """État complet de la disposition d'une table."""

    id: str
    x: float
    y: float
    width: float | None
    color: str | None


class DispositionModifiee(BaseModel):
    numero_sequence: int
    tables: list[DispositionTable]  # les tables touchées, dans l'ordre de la requête
