# Liste de fabrication (ex-Favoris)

## Objectif

Liste par serveur d’objets **fabricables** avec **quantité cible**, agrégat d’ingrédients et totaux HDV / craft. Ajout depuis la fiche uniquement (bouton dédié). Pas d’étoile catalogue.

## Décisions

| Sujet | Choix |
|--------|--------|
| Ligne | Objet avec recette, quantité cible ≥ 1 |
| Ajout | Bouton fiche ; pas d’étoile catalogue |
| Quantité initiale | 1 ; édition sur la ligne |
| Panier ingrédients | Case « exclure » indépendante de la quantité |
| Sans recette | Non ajoutable ; legacy purgé au chargement |

## Calcul

- `batches = ceil(wanted / output)` où `output` = `resultQuantity`.
- Ingrédients : `sum(recipe_qty * batches)` par ligne non exclue.
- Prix HDV ligne : `quote(wanted)`.
- Prix craft ligne : coût d’une fabrication × `batches` (option meilleurs prix sur l’onglet liste).

## Libellés UI

- Onglet : **À fabriquer**
- Sous-onglets : **Objets** | **À acheter**
- Fiche : **Ajouter à fabriquer** / **Retirer de la liste**

## Persistance

Table `favorites` : colonne `quantity INTEGER NOT NULL DEFAULT 1`. Cache coût catalogue : coût pour **une** fabrication ; multiplicateur `batches` appliqué dans `draw_favorites`.