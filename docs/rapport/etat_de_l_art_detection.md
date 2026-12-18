# État de l'art : détection précoce de la fumée par caméras fixes

Brouillon de la partie « état de l'art » du membre 1 (détection, modules M1 à M3). Les chiffres des
travaux cités viennent des articles eux-mêmes ; ils ne sont pas directement comparables entre eux ni avec les
nôtres (jeux de données, découpages et définitions du délai différents), sauf mention contraire.

## 1. Pourquoi des caméras fixes

La revue de Barmpoutis et al. (2020) compare les systèmes de détection précoce par satellites, par avions et
drones, et au sol. Les satellites couvrent de grandes surfaces, mais avec une résolution ou une fréquence de
passage souvent insuffisantes pour un départ de feu ; les caméras au sol voient de plus près, en continu, au
prix d'un champ de vision limité par le relief. En Californie, les réseaux HPWREN et ALERTWildfire ont d'abord servi à suivre des feux signalés par
d'autres moyens. Govil et al. (2020) ont montré un prototype qui analyse des centaines de ces caméras chaque
minute par apprentissage profond : il détecte la fumée en général dans les 15 minutes après l'ignition, avec
en moyenne moins d'une fausse alarme par jour et par caméra, et a parfois devancé les appels du public et les
satellites GOES. Ces deux ordres de grandeur, un délai de quelques minutes et environ une fausse alarme par
jour-caméra, résument la difficulté : un système utile doit être à la fois rapide et sobre en fausses alertes.

## 2. Méthodes classiques

Avant l'apprentissage profond, la fumée était détectée par des caractéristiques construites à la main :
couleur grisâtre, mouvement lent vers le haut, flou et baisse de contraste du fond, texture, souvent après une
soustraction du fond (revues de Gaur et al., 2020 ; Barmpoutis et al., 2020). Ces méthodes sont rapides, mais
les nuages, la brume, le brouillard et les reflets ont les mêmes signatures, ce qui donne beaucoup de fausses
alarmes et des réglages propres à chaque caméra.

## 3. Apprentissage profond sur une image

- **Classification et détection d'objets.** Les réseaux convolutifs (ResNet, EfficientNet, MobileNet)
  classent une image ou des tuiles ; les détecteurs (Faster R-CNN, RetinaNet, YOLO) donnent aussi une boîte.
  **D-Fire** (de Venâncio et al., 2022) fournit 21 527 images annotées en boîtes de feu et de fumée et vise des
  détecteurs légers ; c'est la base d'entraînement du détecteur M2 du projet.
- **Transformeurs.** **Nemo** (Yazdi et al., 2022) adapte DETR à la fumée naissante et le teste sur 95
  séquences de départs de feu HPWREN : le transformeur fait mieux que les réseaux convolutifs, quelle que soit
  la taille de la fumée.
- **Petits objets.** Une fumée lointaine fait quelques pixels dans une image de plusieurs mégapixels. Le
  découpage en tuiles résout une partie du problème ; SAHI (Akyon et al., 2022) l'applique à l'inférence de
  n'importe quel détecteur, avec 5 à 7 points d'AP gagnés sur des images aériennes. M2 l'utilise.

Limite commune : une seule image ne dit pas si un panache grandit ou s'il s'agit d'un nuage immobile.

## 4. Modèles spatio-temporels et le jeu FIgLib

**FIgLib et SmokeyNet** (Dewangan et al., 2022) sont la référence directe de ce travail. FIgLib rassemblait
alors 315 départs de feu filmés par 101 caméras de 30 stations HPWREN (24 800 images), environ 81 images par
séquence, de 40 minutes avant à 40 minutes après l'ignition, à une image par minute environ, avec une étiquette
par image. SmokeyNet redimensionne chaque image en 1392 × 1856, retire les 352 lignes du haut et découpe le
reste en 45 tuiles de 224 pixels qui se recouvrent de 20 pixels — le prétraitement repris tel quel ici. Un
ResNet-34 pré-entraîné décrit chaque tuile, un LSTM suit chaque tuile entre l'image courante et la précédente,
puis un ViT combine les 45 tuiles avec un jeton de classe. Résultats sur leur test (62 feux), par image :

| Modèle (Dewangan et al., 2022) | Précision | F1 | Rappel | Délai moyen |
|---|---|---|---|---|
| ResNet-34, image seule | 81,6 % | 78,9 % | 76,6 % | 2,81 min |
| ResNet-34 + LSTM | 82,0 % | 79,2 % | 76,7 % | 2,64 min |
| ResNet-34 + ViT, image seule | 88,6 % | 81,3 % | 75,2 % | 2,95 min |
| **SmokeyNet** (ResNet-34 + LSTM + ViT, 2 images) | 89,8 % | 82,6 % | 76,5 % | 3,12 min |
| SmokeyNet, 3 images | 90,9 % | 82,8 % | 76,1 % | 2,94 min |
| Humains (3 personnes, 62 images) | 93,5 % | 82,8 % | 74,4 % | – |

Deux points comptent pour nous. D'abord, **l'essentiel du gain vient du contexte spatial** (le ViT sur les
tuiles fait passer le F1 de 78,9 à 81,3 %), beaucoup moins du LSTM (79,2 % seul) ; une troisième image n'ajoute
presque rien. Ensuite, les auteurs signalent les mêmes échecs que nous : fausses alarmes sur les nuages bas,
les nuages et la brume, fumées faibles au début du feu manquées, une fumée cachée derrière un pylône.

**Ajouter d'autres sources.** Bhamra et al. (2023) intègrent à SmokeyNet des mesures de stations
météorologiques et des détections satellitaires : la météo améliore le F1 et le délai de détection par rapport
aux caméras seules.

**PyroNear-2025** (Lostanlen et al., 2026) est le jeu le plus récent : 4 228 images de 640 feux (France,
Espagne, Chili, États-Unis) et une partie vidéo de 1 049 séquences. Un détecteur YOLOv8 léger y atteint un F1
d'environ 70 %, et un CNN-LSTM placé après lui, sur les séquences, augmente le rappel d'environ 10 % (relatif)
sans baisser la précision et détecte un peu plus tôt (de 18 à 35 secondes selon la section de l'article).

## 5. Jeux de données

| Jeu | Contenu | Annotation | Usage dans le projet |
|---|---|---|---|
| FIgLib (HPWREN) | séquences de caméras fixes autour de départs de feu, Californie du Sud ; 315 feux en 2021, 493 séquences utilisées ici | une étiquette par image (avant ou après l'ignition) | M1, M3 (entraînement et évaluation), M2 (évaluation) |
| D-Fire | 21 527 images variées | boîtes feu et fumée | M2 (entraînement) |
| Nemo | images de fumée naissante (caméras du Nevada), test sur 95 séquences HPWREN | boîtes, densité de fumée | non utilisé |
| PyroNear-2025 | images et vidéos de 4 pays | boîtes | non utilisé ; piste pour tester d'autres régions |

## 6. Position d'EmberWatch

Le modèle M3 reprend l'idée de SmokeyNet (tuiles, LSTM par tuile, transformeur sur les tuiles) avec quatre
différences de démarche :

1. **Évaluation par séquence et par alerte.** SmokeyNet est évalué image par image. Nous évaluons ce que
   verrait un opérateur : une règle d'alerte (k sur n, avec hystérésis et calibration), le taux de feux
   détectés, le délai et les **fausses alarmes par jour-caméra**, avec des courbes de compromis (chapitre M3,
   sections 1 et 5). Nos chiffres ne se comparent donc pas à ceux du tableau ci-dessus : découpage différent
   (493 séquences, découpage par feu et par caméra), délai compté seulement sur les feux détectés par la règle.
2. **Partie temporelle sur un cache d'embeddings** : l'encodeur passe une fois sur les images, ce qui permet de
   tester 1, 2, 3 et 5 images et plusieurs graines en quelques minutes. Comme pour SmokeyNet, le gain du
   temporel est faible : l'AUC augmente avec le nombre d'images, mais pas les métriques de séquence, et les
   différences d'embeddings n'apportent rien de mesurable (chapitre M3, section 3).
3. **Généralisation et déploiement** : caméras jamais vues à l'entraînement, export ONNX et INT8 pour un
   processeur sans GPU, test à 10 caméras et robustesse aux pannes (sections 6 à 8).
4. **Analyse des échecs et des étiquettes** : fumée visible avant l'heure FIgLib, feux ratés (sections 10
   et 11).

Pistes ouvertes par la littérature : données météorologiques (Bhamra et al., 2023), données d'autres régions
(PyroNear-2025), détecteurs à transformeur pour les petites fumées (Nemo).

## Références

- Akyon, F. C., Altinuc, S. O., Temizel, A. (2022). Slicing Aided Hyper Inference and Fine-Tuning for Small
  Object Detection. *IEEE ICIP 2022*, 966–970. <https://doi.org/10.1109/ICIP46576.2022.9897990>
- Barmpoutis, P., Papaioannou, P., Dimitropoulos, K., Grammalidis, N. (2020). A Review on Early Forest Fire
  Detection Systems Using Optical Remote Sensing. *Sensors*, 20(22), 6442. <https://doi.org/10.3390/s20226442>
- Bhamra, J. K. et al. (2023). Multimodal Wildland Fire Smoke Detection. *Remote Sensing*, 15(11), 2790.
  <https://doi.org/10.3390/rs15112790>
- de Venâncio, P. V. A. B., Lisboa, A. C., Barbosa, A. V. (2022). An automatic fire detection system based on
  deep convolutional neural networks for low-power, resource-constrained devices. *Neural Computing and
  Applications*, 34(18), 15349–15368. <https://doi.org/10.1007/s00521-022-07467-z>
- Dewangan, A. et al. (2022). FIgLib & SmokeyNet: Dataset and Deep Learning Model for Real-Time Wildland Fire
  Smoke Detection. *Remote Sensing*, 14(4), 1007. <https://doi.org/10.3390/rs14041007>
- Gaur, A. et al. (2020). Video Flame and Smoke Based Fire Detection Algorithms: A Literature Review. *Fire
  Technology*, 56, 1943–1980. <https://doi.org/10.1007/s10694-020-00986-y>
- Govil, K., Welch, M. L., Ball, J. T., Pennypacker, C. R. (2020). Preliminary Results from a Wildfire
  Detection System Using Deep Learning on Remote Camera Images. *Remote Sensing*, 12(1), 166.
  <https://doi.org/10.3390/rs12010166>
- Lostanlen, M. et al. (2026). A Real-World Benchmark for Early Wildfire Detection Using Sequential Data with
  the PyroNear Dataset. *Electronics*, 15(12), 2652. <https://doi.org/10.3390/electronics15122652>
- Yazdi, A., Qin, H., Jordan, C. B., Yang, L., Yan, F. (2022). Nemo: An Open-Source Transformer-Supercharged
  Benchmark for Fine-Grained Wildfire Smoke Detection. *Remote Sensing*, 14(16), 3979.
  <https://doi.org/10.3390/rs14163979>
