# Versions

## 1.8.0 (25.12.2026)

- Travail retrouvé après un plantage ou une coupure de courant : au démarrage suivant,
  l'application propose de rouvrir les documents qui n'étaient pas enregistrés.
- Pour cela, une copie de chaque document modifié est gardée dans le dossier de données
  de l'application, protégée comme l'original, et effacée dès qu'il est enregistré ou
  refermé.

## 1.7.0 (24.12.2026)

- Annuler et rétablir (`Ctrl+Z`, `Ctrl+Y`) : pages, annotations et OCR, même après un
  enregistrement.
- Recherche dans le document ouvert (`Ctrl+F`), passages surlignés, `F3` pour le
  suivant ; les résultats de la recherche dans la liste s'ouvrent de la même façon.
- Numéro de la page affichée ; `Ctrl+G` mène à une autre.
- « Ouvrir avec » ajoute le document à la fenêtre déjà ouverte.
- La fenêtre retrouve sa place, et propose de reprendre la dernière liste.
- Barre d'outils plus serrée et liste d'une colonne : tous les boutons sont visibles
  dans une fenêtre de 1500 points de large.
- La liste signale les documents sans texte, à passer à l'OCR.
- Avertissement avant d'écraser un fichier qu'un autre programme a modifié.

## 1.6.0 (24.12.2026)

- « À propos » (`F1`) : version, confidentialité, composants embarqués, accès au
  journal.
- Compilation : chaque bibliothèque téléchargée est contrôlée par son empreinte, et
  le résultat va dans le dossier `dist` du projet, où qu'il soit placé.

## 1.5.0 (24.12.2026)

- OCR exact dans tous les alphabets : aucun caractère perdu, texte posé sur les
  mots même si la page est de travers, pivotée ou rognée.
- Une page qui a déjà du texte reste telle quelle ; sur un scan tamponné, seul le
  reste est lu. Un document déjà cherchable n'est pas réécrit.
- Pages numérisées à l'envers ou de côté lues dans leur sens.
- Jusqu'à huit pages lues à la fois : 24 pages en 4 s au lieu de 27 s.
- Modèles de langue contrôlés par leur empreinte avant d'être installés.

## 1.4.0 (24.12.2026)

- Impression placée au bon endroit et entière.
- `Ctrl`+molette agrandit autour de la souris, « Ajuster » donne la largeur de la
  fenêtre, le passage lu reste à l'écran.
- Pages, vignettes et icônes nettes sur les écrans à 125 et 150 %.
- Recherche dans la sélection ou toute la liste, sans égard aux accents ni aux
  césures, avec un extrait par page et ouverture à la bonne page.
- Raccourcis selon le volet, liste utilisable au clavier, meilleurs contrastes.
- Optimiser garde l'original quand il n'y a rien à gagner.

## 1.3.0 (24.12.2026)

- Code réorganisé en deux couches, sans changement d'usage.
- Un document dont une page est détruite s'optimise : la page est écartée, le reste
  gardé. Les scripts JavaScript sont retirés où qu'ils soient.

## 1.2.0 (24.12.2026)

- Déplacer, découper, copier et fusionner gardent signets, liens, pièces jointes,
  champs, étiquettes de page et protection.
- OCR, optimisation et fusion dans un processus séparé : fenêtre réactive,
  annulation immédiate, un document défectueux n'arrête pas les suivants.
- Corbeille de Windows au lieu de la suppression définitive ; renommer un document
  ouvert ; avertissement avant de modifier un document signé.
- `Ctrl+S` et `Ctrl+Maj+S` où que l'on soit ; journal des erreurs.
- Le contenu des pages supprimées ne reste plus dans le fichier. **La version 1.1.0
  pouvait l'y laisser** : pour un document enregistré avec elle après une
  suppression de pages confidentielles, repartez de l'original.

## 1.1.0 (24.12.2026)

- Enregistrement du document entier, protection comprise ; un enregistrement
  impossible laisse le travail à l'écran.
- L'application propose d'enregistrer avant de fermer un document modifié.
- Ouverture immédiate des longs documents ; distribution cinq fois plus légère.

## 1.0.0 (19.10.2026)

Première version numérotée : bibliothèque, fusion, OCR, optimisation, impression,
annotations et édition des pages.
