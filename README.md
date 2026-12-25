# PDF Manager

Application de bureau autonome pour **gérer, fusionner, découper, optimiser,
imprimer et OCRiser des PDF**. Le moteur OCR **Tesseract** est embarqué dans
l'exécutable : l'utilisateur final n'installe rien.

**Exécution sans installation et sans dépendance tierce** : l'exécutable se lance
directement par double-clic, ne nécessite aucune installation et ne dépend
d'aucune application ou logiciel tiers pour fonctionner (Tesseract et toutes les
bibliothèques requises sont embarqués).

Ce que chaque version a changé : [CHANGELOG.md](CHANGELOG.md).

---

## 1. Fonctionnalités

### Bibliothèque (écran principal)

- **Ajout de PDF** par glisser-déposer, avec le bouton « Ajouter » ou `Ctrl+O`.
- **Ouverture depuis l'explorateur Windows** : clic droit sur un PDF →
  **« Ouvrir avec »** → `PDFManager.exe` (voir §5). Le document est ajouté à la
  bibliothèque et affiché aussitôt dans la visionneuse. Fonctionne aussi en
  déposant un PDF sur `PDFManager.exe`, ou en ligne de commande :
  `PDFManager.exe "C:\chemin\document.pdf"`.
- **Reprise de la dernière liste** : au démarrage, un bouton propose de retrouver
  les documents que vous aviez réunis la fois précédente. La fenêtre reprend sa
  place et sa taille.
- **Vignettes** de la première page de chaque document. La mention « sans texte »
  signale ceux qui sont à passer à l'OCR.
- **Sélection multiple numérotée** : un `1` apparaît sur le premier document
  sélectionné, puis `2`, `3`… ; recliquer sur un document le désélectionne et
  renumérote automatiquement les suivants.
- **Tout sélectionner / désélectionner** (bouton bascule).
- **Fusion (merge)** des documents sélectionnés dans l'ordre de sélection. Le
  résultat reçoit un **signet par document**, et garde les signets, liens et
  pièces jointes de chacun. À la fin, les documents d'origine peuvent être
  gardés ou mis à la corbeille.
- **OCR sur la sélection** : rend cherchables tous les documents sélectionnés,
  en remplaçant les originaux ou en créant des copies `_ocr`.
- **Optimisation de la sélection** (bouton « Optimiser », ou clic droit sur une
  vignette) : contrôle, réparation, nettoyage et compression en un seul passage
  (voir §1 « Optimisation »).
- **Impression de la sélection** (bouton imprimante ou `Ctrl+P`) : tous les
  documents sélectionnés partent en **un seul travail d'impression**.
- **Retirer** des documents : de la liste seulement, ou mise à la **corbeille**
  de Windows. **Renommer** un document, même ouvert dans un onglet.
- **Recherche plein texte** dans les documents sélectionnés, ou dans toute la
  liste si rien n'est sélectionné. Majuscules, accents, traits d'union et retours
  à la ligne ne comptent pas. Les résultats donnent chaque page avec le passage
  trouvé ; un double-clic ouvre le document sur ce passage, surligné, et la fenêtre
  reste ouverte pour passer au suivant. Un document ouvert est cherché tel qu'il est
  à l'écran.

Avant de traiter, d'imprimer ou de fermer un document modifié dans un onglet,
l'application propose de l'enregistrer. Le mot de passe d'un document protégé
est demandé au besoin, et la protection est conservée.

### Visionneuse (double-clic sur un document)

- **Pages en continu** (par défaut) ou en **vignettes**.
- **Annuler et rétablir** toute modification, des pages, des annotations ou de
  l'OCR : boutons ↶ ↷, ou `Ctrl+Z` et `Ctrl+Y`. Enregistrer n'empêche pas de revenir
  en arrière tant que le document reste ouvert.
- **Travail retrouvé après un arrêt brutal** (plantage, coupure de courant,
  redémarrage de Windows) : au démarrage suivant, l'application propose de rouvrir les
  documents qui n'étaient pas enregistrés. Chacun reprend son nom et reste à
  enregistrer ; seules les toutes dernières secondes peuvent manquer. Refuser efface
  ce travail, sans toucher à vos fichiers.
- **Recherche dans le document** : `Ctrl+F` ouvre une barre en bas. Les passages sont
  surlignés au fil de la saisie ; `Entrée` ou `F3` mène au suivant, `Maj` au
  précédent, `Échap` ferme la barre.
- **Numéro de page** en bas à droite : cliquez dessus ou faites `Ctrl+G`, tapez un
  numéro, puis `Entrée`.
- **Zoom** : boutons ➖ ➕, ou **`Ctrl`+molette**, qui agrandit autour de la souris.
  Le passage lu reste à l'écran. **« Ajuster »** donne aux pages la largeur de la
  fenêtre.
- **OCR** du document ouvert (bouton dédié).
- **Découpe (split)** : clic droit sur une page → découper **avant** ou
  **après** cette page.
- **Rotation** des pages (90° / 180°, sens horaire / anti-horaire) : pages
  sélectionnées, qui le restent, ou tout le document si rien n'est sélectionné.
- **Suppression** d'une ou plusieurs pages sélectionnées : bouton corbeille ou
  touche **`Suppr`** (une confirmation est demandée ; supprimer *toutes* les
  pages est refusé).
- **Réorganisation** des pages par glisser-déposer, dans les deux affichages.

#### Annotation

Les outils d'annotation sont réunis dans un **bloc unique** de la barre
d'outils (mode continu) : ils s'excluent mutuellement et se quittent par
**`Échap`**.

- **Reprise d'une annotation** (flèche) : **cliquer** un texte, un tracé ou un
  surlignage le **sélectionne** (cadre et poignées) ;
  - **glisser** le **déplace** ;
  - **double-clic** ouvre ses attributs (couleur, épaisseur, remplissage pour
    un tracé ; contenu et mise en forme pour un texte) ;
  - **`Suppr`** efface **cette seule** annotation, sans toucher aux autres.

  Le double-clic et le clic droit fonctionnent aussi **sans activer l'outil**.

- **Sélection de texte** (curseur `I`), dans les PDF contenant du texte :
  glisser sur le document sélectionne le texte **au fil de la lecture** (comme
  Acrobat), puis :
  - **`Ctrl+C`** (ou le menu du bouton, ou le clic droit) **copie** le texte
    dans le presse-papiers de Windows ;
  - **« Surligner le texte sélectionné »** pose un vrai surlignage sur la
    sélection.

  Sur un PDF **image**, la sélection est vide et l'application le signale :
  lancez l'**OCR**, ou utilisez le **marqueur** ci-dessous.

- **Cases à cocher** : sur un **formulaire PDF**, un clic sur une case la
  **coche / décoche** réellement (l'état est enregistré dans le document) ; sur
  une case **imprimée** (PDF scanné, sans champ de formulaire), le clic pose
  une **coche dessinée** — glisser permet de l'ajuster à la taille de la case.
  Cette coche est un tracé ordinaire : déplaçable et effaçable comme les autres.

- **Surlignage** (comme Acrobat), deux modes au choix dans la flèche du bouton
  surligneur :
  - **Sélection** : glisser sur du **texte** surligne chaque mot ; glisser sur
    une **image / zone sans texte** pose un aplat teinté.
  - **Marqueur** : trait de surligneur **à main levée**, qui suit la souris —
    il ne dépend d'aucune couche de texte et fonctionne donc aussi sur un
    **PDF image** (page scannée), comme le marqueur d'Acrobat. Épaisseur du
    trait réglable (fin / moyen / épais).

  Couleur au choix (jaune, vert, bleu, rose) ; effacement des surlignages
  (sélection ou tout le document) depuis le même menu.

- **Texte** (bouton `T`) : **cliquer** sur la page pour poser un texte ;
  saisie sur plusieurs lignes, avec **police** (Helvetica, Times, Courier, gras
  ou italique), **corps**, **couleur** et **fond blanc opaque** (pour masquer ce
  qu'il y a dessous). Le texte reste **modifiable** : **double-clic** dessus (à
  tout moment, même sans outil actif) rouvre la saisie avec sa mise en forme,
  et l'outil texte permet de le **déplacer** par glisser. Le menu du bouton
  efface les textes ajoutés (sélection ou tout le document).

- **Dessin** : main levée, **ligne droite**, **flèche**, **rectangle** ou
  **ellipse**, avec **couleur**, **épaisseur** et **remplissage** au choix dans
  le menu du bouton, qui permet aussi d'effacer les dessins.

- **Clic droit sur une page** (mode continu) : modifier, sélectionner (pour la
  déplacer) ou supprimer l'annotation sous le curseur ; copier ou surligner le
  texte sélectionné ; effacer les surlignages / dessins / textes de cette page.
  **Échap** lève la sélection en cours, puis quitte l'outil.

  Toutes ces annotations sont de **vraies annotations PDF** : elles sont
  conservées à l'enregistrement, relues par n'importe quel lecteur PDF, et
  restent modifiables lors d'une prochaine ouverture du document.

#### Pages

- **Copier / couper / coller de pages** : `Ctrl+C` / `Ctrl+X` / `Ctrl+V` (ou
  clic droit sur une vignette : copier, couper, coller **avant** ou **après**
  la page). Le collage fonctionne dans le **même document** ou dans **un autre
  document ouvert** (onglets). Les pages arrivent au **point d'insertion**, choisi
  d'un clic entre deux pages ; à défaut, après la sélection ; sinon à la fin.
- **Enregistrement** : bouton en tête de barre ou **`Ctrl+S`** ; « Enregistrer
  sous… » dans le menu du bouton ou **`Ctrl+Maj+S`**.
  - Le document est enregistré **entier** (signets, liens, pièces jointes,
    propriétés, mot de passe et restrictions) et **toujours compressé**.
  - Si le fichier est verrouillé par un autre programme, un message le dit et
    le travail reste à l'écran. S'il a été **modifié par un autre programme** depuis
    son ouverture, l'application prévient avant de le remplacer.
  - Un document **signé électroniquement** perdrait la validité de sa signature :
    l'application prévient et propose d'enregistrer une copie.

### Raccourcis clavier

Les mêmes touches agissent sur le volet où l'on travaille : la liste des documents,
ou le document ouvert.

| Touches | Liste des documents | Document ouvert |
|---|---|---|
| `Ctrl+P` | Imprimer la sélection | Imprimer le document |
| `Ctrl+A` | Tout sélectionner / désélectionner | Sélectionner toutes les pages |
| `Ctrl+F` | Rechercher dans les documents | Rechercher dans le document |
| `F3`, `Maj+F3` | | Passage suivant, précédent |
| `Ctrl+Z`, `Ctrl+Y` | | Annuler, rétablir |
| `Ctrl+G` | | Aller à une page |
| `Suppr` | Retirer ou mettre à la corbeille | Supprimer l'annotation reprise, sinon les pages sélectionnées |
| `Ctrl+C` / `Ctrl+X` / `Ctrl+V` | | Copier / couper / coller des pages, ou copier le texte sélectionné |
| Flèches, `Début`, `Fin` | Passer d'un document à l'autre | Faire défiler |
| `Espace`, `Entrée`, `F2` | Sélectionner, ouvrir, renommer | |
| `Ctrl`+molette, `Ctrl+plus`, `Ctrl+moins`, `Ctrl+0` | | Zoomer, ajuster à la largeur |
| `Échap` | | Lever la sélection, puis quitter l'outil, puis fermer la recherche |

Partout : `F1` ouvre « À propos », `Ctrl+O` ajoute des PDF, `Ctrl+S` et `Ctrl+Maj+S`
enregistrent le document affiché, `Ctrl+W` ferme son onglet, `Ctrl+Tab` passe au
suivant et `Ctrl+Maj+Tab` au précédent.

### Impression

Depuis la **visionneuse** (bouton imprimante ou `Ctrl+P`) ou depuis la
**bibliothèque** (impression de la sélection, en un seul travail) :

- **c'est le document affiché qui est imprimé**, pas le fichier du disque :
  pages réordonnées, pivotées, supprimées et annotations posées sont bien là,
  même sans enregistrement préalable ;
- la **boîte d'impression Windows** habituelle donne l'imprimante, le nombre de
  copies, le recto-verso, la couleur ou le noir et blanc, et l'étendue de pages ;
- pour une **impression partielle**, les champs « de … à … » arrivent déjà
  remplis de la **première à la dernière page**, et bornés au document : il n'y
  a qu'à corriger les deux nombres. « Tout » reste coché, donc ne rien toucher
  imprime bien tout le document ;
- si des pages sont **sélectionnées** dans la visionneuse, l'option
  « Sélection » de cette boîte les imprime seules — le clic droit sur une
  vignette propose aussi « Imprimer les pages sélectionnées » ;
- **aperçu avant impression** dans le menu du bouton imprimante ;
- les pages **paysage sont pivotées d'un quart de tour** pour remplir la
  feuille portrait au lieu d'occuper une bande au milieu ;
- une **progression annulable** s'affiche au-delà d'une page.

Chaque page est rendue en image à **400 ppp** avant d'être envoyée à
l'imprimante (Qt ne sait pas transmettre un PDF tel quel). La résolution est
abaissée automatiquement sur les très grands formats, pour qu'un plan A0 ne
réclame pas un gigaoctet de mémoire.

### Optimisation

Le bouton **« Optimiser »** traite les documents sélectionnés en un seul
passage. Chaque étape est réglable dans la boîte de dialogue :

1. **Contrôle** — diagnostic d'intégrité : structure endommagée, pages
   illisibles, document chiffré, absence de couche de texte, scripts
   JavaScript, fichiers joints. Le **contrôle approfondi** (optionnel) rend
   chaque page en miniature : c'est plus lent, mais c'est le seul moyen de
   repérer une page dont le contenu est corrompu.
2. **Réparation** — quand le contrôle a trouvé quelque chose : la table des
   objets est reconstruite, et le document est réassemblé page par page si des
   pages sont illisibles. Les pages irrécupérables sont écartées et **citées
   par leur numéro** dans le rapport.
3. **Nettoyage** — au choix : métadonnées (y compris XMP), scripts JavaScript,
   vignettes incorporées, flux de contenu des pages (cochés par défaut) ;
   fichiers joints, texte masqué, liens hypertexte, champs de formulaire et
   annotations (décochés — ce sont des données que l'on peut vouloir garder).
4. **Compression** — cinq niveaux, d'« aucune » à « maximale ». Les trois
   premiers sont **sans perte** (déduplication des objets, recompression des
   flux, réduction des polices au strict nécessaire). Les deux derniers
   ré-échantillonnent les images à 110 ou 96 ppp : le texte reste intact, les
   photos et les scans perdent en finesse.

Deux garde-fous : quand il n'y a rien à réparer ni à retirer, et rien à gagner,
**l'original est conservé** ; un document **signé électroniquement** n'est traité
que si vous le confirmez. Un document réparé ou nettoyé peut exceptionnellement
grossir de quelques octets : le rapport le dit. Le mot de passe d'un document
protégé est demandé, et sa protection conservée. Le résultat remplace les
fichiers d'origine ou crée des copies suffixées `_optimise`, au choix.

#### Le rapport

Un **rapport** final donne, par document, un état et une explication — c'est
lui qui dit si le traitement est allé jusqu'au bout :

| État | Signification |
|---|---|
| **✓ Terminé** | Le fichier a été écrit ; la taille avant/après et le gain sont indiqués |
| **= Inchangé** | Le traitement est allé au bout, mais **l'original a été conservé tel quel** — les raisons sont listées : rien à réparer, rien à retirer, aucun gain à la recompression |
| **✕ Échec** | Le traitement s'est arrêté ; l'étape et la cause sont indiquées (mot de passe, fichier illisible, fichier verrouillé par un autre programme…) |
| **⊘ Annulé** | Le document n'a pas été atteint avant l'annulation |

Dans tous les cas, **le fichier d'origine n'est modifié que dans l'état
« Terminé »**. Chaque ligne se déplie sur le parcours détaillé
(`Étapes : les 5 ont été exécutées`, ou `arrêt à « contrôle » (1 sur 5)`), les
constats du contrôle et la liste de ce qui a été fait. Tout document
sélectionné figure au rapport, y compris ceux qui n'ont pas été traités.

> **Un document qui ne change pas n'est pas un échec.** Un PDF déjà produit ou
> optimisé par l'application est déjà compressé et dépourvu de métadonnées : il
> ressort en « Inchangé », et le rapport dit précisément pourquoi.

### OCR

L'OCR rend cherchables les pages numérisées, plusieurs à la fois.

- **Seules les pages qui en ont besoin** sont lues : une page qui a déjà du texte
  reste telle quelle. Sur un scan où l'on a ajouté un tampon ou un numéro, le
  reste de la page est lu, sans doubler l'ajout.
- **Langue détectée automatiquement**. L'anglais et le français sont livrés avec
  l'application ; 36 autres langues sont téléchargées à la demande depuis le
  dépôt officiel de Tesseract, et contrôlées avant d'être installées. Sans
  connexion, le document est lu quand même, et l'application le signale.
- **Pages à l'envers ou de côté** : le texte est lu dans son sens, sans que la
  page soit tournée.
- **Texte à sa place** : la sélection et le surlignage tombent sur les mots, même
  sur une page numérisée de travers, dans tous les alphabets.

Dans la visionneuse, le texte est ajouté au document ouvert : rien n'est écrit
tant que vous n'enregistrez pas.

### Traitements longs

L'OCR, l'optimisation, la fusion et la recherche s'exécutent dans un **processus
séparé** : la fenêtre reste fluide, **« Annuler » agit tout de suite**, et un document qui
ferait planter le traitement n'arrête ni l'application ni les documents
suivants. Un compte rendu nomme chaque document qui n'a pas abouti, avec la
raison. Les pages à reconnaître sont transmises au moteur OCR sans fichier
temporaire.

### Confidentialité et journal

Tout se passe **sur l'ordinateur** : aucun document, aucun nom de fichier, aucune
statistique n'est envoyé. L'application ne se connecte à Internet que pour
télécharger un modèle de langue, quand l'OCR rencontre une langue nouvelle.

Elle n'écrit que dans vos dossiers, à votre demande, et dans
`%LOCALAPPDATA%\PDFManager` :

- `journal.log` : erreurs et plantages, avec des noms de fichiers mais jamais le
  contenu des documents (deux fichiers de 500 Ko au plus). Le bouton
  **« À propos »** (`F1`) l'ouvre ;
- `memoire.json` : place de la fenêtre, et chemins des documents de la dernière liste ;
- `recuperation-…` : **copie de chaque document modifié** et pas encore enregistré, pour
  le retrouver après un arrêt brutal. Elle est effacée dès qu'il est enregistré ou
  refermé ; après un arrêt brutal, elle attend là le démarrage suivant. Un document
  protégé par mot de passe le reste dans sa copie. Un autre y est lisible par qui
  accède à votre session Windows, même si l'original est sur une clé USB ;
- `tessdata` : modèles de langue téléchargés ;
- `plantage.log`, `fenetre.lock` et `demandes` : fichiers de service, vides dès qu'ils
  ont servi (détail d'un plantage avant sa copie dans le journal, documents confiés
  par « Ouvrir avec » à la fenêtre déjà ouverte).

Vous pouvez supprimer ce dossier : l'application repart comme au premier démarrage,
et aucun document n'est touché. Seul un travail interrompu, et pas encore rouvert,
serait perdu.

---

## 2. Préparer Tesseract (une seule fois, avant le build)

1. Installez Tesseract pour Windows (UB Mannheim) :
   https://github.com/UB-Mannheim/tesseract/wiki
2. Ouvrez le dossier d'installation (par défaut `C:\Program Files\Tesseract-OCR`).
3. **Copiez tout son contenu** dans le dossier **`tesseract\`** du projet
   (au minimum `tesseract.exe` + les `.dll`).

Les modèles de langue livrés avec l'application sont ceux du dossier `tessdata\`.
`build.bat` y télécharge l'anglais et le français s'ils manquent. Pour en livrer
d'autres, lancez avant la compilation, par exemple :

```
telecharger_langues.bat deu ita
```

Les langues rencontrées ensuite sont téléchargées par l'application dans
`%LOCALAPPDATA%\PDFManager\tessdata`.

> Repli : si `tesseract\` reste vide, l'application utilise un Tesseract
> installé sur la machine (`C:\Program Files\Tesseract-OCR` ou PATH).

---

## 3. Générer l'exécutable autonome

Pré-requis de build : **Python 3.10+** (uniquement pour fabriquer l'exe ; pas
nécessaire pour l'utilisateur final).

1. Vérifiez que `tesseract\tesseract.exe` est présent (étape 2).
2. Double-cliquez sur **`build.bat`** (ou `build.bat auto` pour un lancement
   sans pause).
3. Résultat : `dist\PDFManager\PDFManager.exe`.

Le script enchaîne cinq étapes et s'arrête à la première qui échoue, sans
toucher à la version déjà présente dans `dist\` :

1. **environnement** `.venv`, recréé seulement si `requirements.txt` a changé.
   Toutes les versions y sont figées, dépendances indirectes comprises ; chaque
   fichier téléchargé, bibliothèque ou modèle de langue, est contrôlé par son
   empreinte ;
2. **tests** de l'application ;
3. **génération** par PyInstaller, selon la recette `PDFManager.spec` ;
4. **autotest de l'exécutable** produit (`PDFManager.exe --autotest`) :
   document, optimisation, OCR, fenêtre et impression ;
5. **copie** vers `dist\`. Si PDF Manager est ouvert, sa fermeture est demandée
   normalement : il propose d'enregistrer les documents modifiés.

Copiez tout le dossier `dist\PDFManager` où vous voulez : lancement par
double-clic, **sans installation**.

---

## 4. Tester sans build (optionnel)

Double-cliquez sur **`lancer_sans_build.bat`** (nécessite `tesseract\` rempli ou
Tesseract installé sur le PC).

Tests automatisés, une vingtaine de secondes, sans fenêtre à l'écran :

```
.venv\Scripts\python tests\run.py                 toute la suite
.venv\Scripts\python tests\run.py viewer ocr      seulement ces modules
.venv\Scripts\python tests\run.py --couverture    avec les lignes exécutées
```

Les tests travaillent dans des dossiers temporaires et sur des PDF qu'ils
fabriquent : ils ne touchent ni à vos documents ni aux réglages de l'application.

GitHub les rejoue à chaque envoi sur `main` et sur chaque demande de fusion, sauf ceux
qui demandent Tesseract ou ses modèles (`.github/workflows/tests.yml`).

---

## 5. Associer les PDF à PDF Manager (« Ouvrir avec »)

L'exécutable accepte un chemin de PDF en argument : il apparaît donc dans le
menu **« Ouvrir avec »** de Windows dès qu'on le lui a désigné une fois.

1. Clic droit sur un fichier PDF → **Ouvrir avec** → **Choisir une autre
   application**.
2. **Plus d'applications** → **Rechercher une autre application sur ce PC**.
3. Sélectionnez `dist\PDFManager\PDFManager.exe`.
4. Cochez éventuellement *Toujours utiliser cette application* pour en faire le
   lecteur PDF par défaut.

Si PDF Manager est déjà ouvert, le document s'ajoute à sa fenêtre, dans un nouvel
onglet. Pour une seconde fenêtre, indépendante, relancez l'application sans document.

---

## 6. Structure du projet

```
PDFManager/
├─ run.py
├─ build.bat                Tests, génération de l'exe, autotest, copie
├─ env.bat                  Prépare .venv (appelé par les deux autres)
├─ lancer_sans_build.bat
├─ PDFManager.spec          Recette PyInstaller : ce qui est embarqué
├─ requirements.txt         Versions figées
├─ telecharger_langues.bat  Ajoute des langues à celles livrées
├─ README.md
├─ CHANGELOG.md             Ce que chaque version a changé
├─ assets\                  Icônes, et police invisible de l'OCR
├─ tesseract\               <-- y copier Tesseract-OCR (étape 2)
├─ tessdata\                Modèles de langue livrés avec l'application
├─ tests\                   Tests automatisés (run.py les lance)
└─ pdf_manager\
   ├─ main.py            Démarrage
   ├─ selftest.py        Autotest de l'exécutable
   ├─ core\              Documents, sans aucune fenêtre
   │  ├─ document.py     Ouvrir et enregistrer un document en mémoire
   │  ├─ history.py      États successifs d'un document : annuler, rétablir
   │  ├─ recovery.py     Copies de secours, retrouvées après un arrêt brutal
   │  ├─ files.py        Écriture sûre et noms des fichiers de l'utilisateur
   │  ├─ pages.py        Tourner, déplacer, supprimer, copier, découper, fusionner
   │  ├─ annotations.py  Textes, tracés et surlignages posés sur une page
   │  ├─ forms.py        Cases à cocher des formulaires
   │  ├─ text_layer.py   Texte des pages : sélection et recherche
   │  ├─ coords.py       Page affichée et page enregistrée (rotation)
   │  ├─ inspection.py   Contrôle d'un document
   │  ├─ optimize.py     Réparation, nettoyage et compression
   │  ├─ ocr.py          Lecture des pages numérisées par Tesseract
   │  ├─ ocr_layer.py    Texte invisible posé sur ces pages
   │  ├─ languages.py    Langues : détection, modèles et téléchargement
   │  ├─ jobs.py         Traitements longs, dans un processus séparé
   │  ├─ instance.py     Une seule fenêtre pour les documents de l'explorateur
   │  ├─ memory.py       Dernière liste et place de la fenêtre
   │  └─ log.py          Journal des erreurs et des plantages
   └─ ui\                Fenêtres
      ├─ theme.py        Couleurs et feuille de style
      ├─ icons.py        Icônes
      ├─ dialogs.py      Questions, erreurs, mot de passe
      ├─ rendering.py    Image d'une page
      ├─ flowlayout.py   Vignettes en lignes, selon la largeur
      ├─ tasks.py        Traitements longs : progression et annulation
      ├─ printing.py     Impression et aperçu
      ├─ library\        Écran principal
      │  ├─ window.py    Fenêtre, barre d'outils, menus
      │  ├─ gallery.py   Vignettes des documents et sélection numérotée
      │  ├─ tabs.py      Onglets, travail non enregistré
      │  ├─ batch.py     OCR, optimisation, fusion, impression et recherche
      │  ├─ file_actions.py  Retirer, mettre à la corbeille, renommer
      │  ├─ inbox.py     Documents reçus de l'explorateur
      │  └─ dialogs.py   Résultats de recherche, options et rapport d'optimisation
      └─ viewer\         Un document ouvert
         ├─ window.py    Onglet : enregistrement, zoom, raccourcis
         ├─ session.py   Document en cours de modification, annuler et rétablir
         ├─ toolbar.py   Barre d'outils
         ├─ find_bar.py  Recherche dans le document
         ├─ page_box.py  Numéro de la page affichée
         ├─ continuous.py     Pages en continu, gestes de souris
         ├─ thumbnails.py     Vignettes des pages
         ├─ page_actions.py   Tourner, déplacer, couper, coller, découper
         ├─ page_drag.py      Glisser-déposer de pages
         ├─ tools.py          Outils : curseur, réglages, aperçu
         ├─ annotator.py      Gestes d'annotation et menus
         ├─ previews.py       Tracé affiché pendant un geste
         └─ dialogs.py        Attributs d'un texte ou d'un tracé
```

---

## 7. Composants embarqués

| Composant | Rôle | Licence |
|---|---|---|
| Qt et PySide6 | Fenêtres, impression | LGPL 3 |
| MuPDF et PyMuPDF | Lecture, rendu et modification des PDF | AGPL 3, ou licence commerciale Artifex |
| Tesseract, ses modèles de langue et sa police invisible (`assets\glyphless.ttf`) | Reconnaissance de texte | Apache 2.0 |
| langdetect, six | Détection de la langue | Apache 2.0, MIT |
| Python | Exécution | PSF |

---

## 8. Développement

Application développée avec **Claude Opus 4.8** (Anthropic).

