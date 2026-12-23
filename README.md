# Prifus

Prifus 0.14 est une application Windows pour comparer le prix d’achat d’un objet dans Dofus 3 avec le coût de sa fabrication.

## Choix du thème

Dans **Paramètres → Choix du thème**, survolez un cercle pour lire son nom. Cliquez sur un cercle ou utilisez Tab puis les flèches gauche et droite. L’aperçu change immédiatement. **Valider** enregistre le thème pour tous les serveurs. **Annuler** ou **Échap** rétablit le thème actif à l’ouverture des paramètres. Brakmar est le thème par défaut.

## Catalogue et copie des noms

Le catalogue complet reste chargé pour identifier les objets. La recherche affiche les objets fabricables par défaut. Cochez **Ingrédient de recette** pour inclure les ressources. Un objet à la fois fabricable et ingrédient apparaît dès que l’un des deux filtres est coché. Décochez les deux pour vider la liste.

Dans le catalogue, la liste **À fabriquer** et les tableaux d’ingrédients, le bouton à droite du nom copie le nom complet sans la quantité. Une confirmation « Copié » apparaît. Le collage et la recherche dans Dofus restent manuels.

Pendant la lecture, une barre animée signale une identification en attente. L’actualisation manuelle du catalogue redevient disponible après l’arrêt de la lecture. Si le premier import échoue, cliquez sur **Actualiser** pour réessayer.

## Comparer les coûts

Le **Prix** affiche en blanc le coût calculé à partir des offres en hôtel de vente (HDV) relevées sur le serveur sélectionné. Quand aucune offre n'est connue, le prix moyen relevé dans le jeu apparaît en gris s'il est disponible. Survolez un prix pour voir l'âge de son dernier relevé. Pour un total, l'âge correspond au relevé le plus récent parmi les prix utilisés.

Le calcul achète la quantité requise lorsqu'une combinaison de lots le permet. Si un surplus est nécessaire, il choisit la plus petite quantité possible. À quantité égale, il retient la combinaison la moins chère. Sur la fiche, cochez **Afficher les meilleurs prix** pour calculer chaque ingrédient au tarif unitaire le plus bas, arrondi au kama supérieur après multiplication par la quantité. Ce calcul suppose la revente du surplus au même tarif, hors taxes. Il modifie le craft, le restant et l’économie. Dans **À fabriquer → Objets**, le coût de fabrication apparaît en vert s’il est inférieur ou égal au prix HDV observé et en rouge s’il est supérieur. Sans offre HDV ou si le coût est incomplet, il garde sa couleur habituelle. Les onglets **Objets** et **À acheter** partagent une coche **Afficher les meilleurs prix** indépendante de celle de la fiche.

Cliquez sur **Voir les prix** pour consulter les lots de l’objet ou double-cliquez sur une ligne d’ingrédient de la fiche ou de la liste **À acheter** pour consulter ses lots. Cliquez à l’extérieur pour fermer le détail.

Le **Prix du craft** couvre la recette complète. Le **Prix du craft restant** déduit le stock saisi dans la colonne **Possédé**. Cochez **Tout** pour renseigner directement la quantité requise. L'économie compare le prix d'achat au prix du craft complet. Le total est marqué **Incomplet** dès qu'un prix nécessaire est inconnu.

Sur la fiche d’un objet **fabricable**, cliquez sur **Fabriquer** pour l’ajouter à **À fabriquer** (quantité initiale 1, modifiable dans la colonne **Qté**). Seuls les objets avec recette peuvent y figurer. Le catalogue reste trié par dernière lecture, de la plus récente à la plus ancienne. À partir de 24 h, les infobulles indiquent le nombre de jours entiers. Dans le catalogue et la liste **Objets**, un clic sélectionne la ligne et un double-clic ouvre la fiche. Échap ramène à la liste d’origine. Les totaux par ligne tiennent compte de la **quantité à produire** (fabrications successives selon le rendu de la recette). Cochez **Exclure** pour retirer l'objet des totaux et ses ingrédients de l'onglet **À acheter**. Le **Total craft** dans **Objets** et le **Total à acheter** dans **À acheter** couvrent les quantités requises regroupées. Le **Total restant** déduit le stock une fois par ingrédient. La liste et le stock sont conservés par serveur.

Le catalogue français de la version stable publiée par [Dofusdude](https://github.com/dofusdude/dofus3-main) fournit les objets, les recettes et les quantités. Le premier lancement nécessite Internet : Prifus contacte uniquement GitHub (releases Dofusdude), [Dofusdu](https://docs.dofusdu.de/dofus3/v1/) et les serveurs d’images Ankama pour le catalogue et les icônes. Aucune autre donnée n’est envoyée. Les lancements suivants peuvent utiliser le catalogue enregistré localement. Les icônes sont mises en cache à leur premier affichage. Les données et les illustrations du jeu appartiennent à Ankama.

## Lancement sous Windows

Il faut Windows 10 ou 11 et Python 3.10 ou plus récent avec Tcl/Tk. Ajoutez le français (France) et l’option **Reconnaissance optique de caractères** dans les paramètres de langue de Windows si l’OCR français est absent.

Double-cliquez sur **Lancer Prifus.cmd** ou exécutez la commande suivante depuis le dossier du projet.

```powershell
py -m prifus
```

Pour ajouter le raccourci **Prifus** et son icône au Bureau Windows, exécutez cette commande depuis le dossier du projet.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ".\Creer le raccourci Prifus.ps1"
```

Au lancement, la fenêtre retrouve la position et les dimensions enregistrées à sa dernière fermeture. Si elle était maximisée, elle s’ouvre maximisée.

## Relever les prix

1. Gardez Dofus ouvert sur votre écran. Cliquez sur l’épingle à côté de l’engrenage pour garder Prifus au premier plan. Cliquez à nouveau pour le détacher. Ce choix vaut pour la session. Ouvrez les paramètres avec l’engrenage, choisissez votre serveur enregistré ou ajoutez-le, puis cliquez sur **Démarrer la lecture**.
2. Affichez une infobulle ou ouvrez le panneau **Recettes**. Le nom et le niveau identifient l’objet dans le catalogue. Le panneau de Prifus affiche la recette et les icônes des ingrédients dès l’identification.
3. Survolez les ingrédients pour relever leur **prix moyen unitaire**, puis consultez leurs offres en HDV pour compléter la comparaison avec les prix par lot. L’objet fabriqué reste affiché pendant la lecture des ingrédients de sa recette. Gardez chaque information visible jusqu’à ce que deux lectures concordent. En HDV, la barre d’état indique quand un relevé est en attente.
4. Cliquez sur **Arrêter la lecture** pour mettre fin aux captures. Le **Catalogue** liste en premier les objets déjà lus sur ce serveur, de la lecture la plus récente à la plus ancienne. Les autres objets correspondant aux filtres suivent par ordre alphabétique. Recherchez un objet par son nom, puis double-cliquez sur sa ligne ou appuyez sur Entrée pour ouvrir sa fiche.

Le tutoriel reste disponible dans les paramètres. Ce panneau permet aussi de sélectionner, d'ajouter ou de supprimer un serveur. Lorsqu'il contient des prix, des favoris ou du stock, sa suppression demande une confirmation.

Le prix moyen et chaque offre sont confirmés indépendamment, lorsque deux des trois dernières captures concordent. Lors d'une consultation en HDV, Prifus retient le prix le plus bas lu pour chaque taille de lot disponible. Si le panneau est détecté mais qu'une offre reste illisible, la barre d'état indique que le relevé est en attente. Une ligne **Aucune offre** remplace le prix précédent du lot correspondant lorsqu'elle est lue. Cliquez sur le nom d'un ingrédient pour consulter ses lots et leurs dates de lecture. Les valeurs inconnues s'affichent sous la forme `- - -`.

L’application conserve l’historique dans `%LOCALAPPDATA%\Prifus\historique.sqlite3`, le catalogue dans `catalogue.json` et les icônes dans le dossier `icones` du même emplacement. Le dossier de données de la version précédente est repris automatiquement au lancement. Les captures restent en mémoire pendant l’analyse.

## Périmètre

L’application observe l’affichage du jeu en lecture seule pendant une session. Elle analyse jusqu’à deux images par seconde, selon le temps de traitement, et suspend les relevés si la fenêtre de Dofus est réduite ou masquée par Windows. Lorsqu’une application se superpose au jeu, Prifus demande directement à Windows l’image de Dofus. Si le jeu renvoie une image noire ou indisponible, la lecture reprend automatiquement dès qu’une image exploitable est disponible. Le joueur conserve la maîtrise de toutes les actions dans Dofus 3.

## Polices

[Montserrat](https://github.com/JulietaUla/Montserrat) et [Open Sans](https://github.com/googlefonts/opensans) sont fournies sous licence SIL Open Font License. Windows les charge uniquement pour le processus de Prifus.
