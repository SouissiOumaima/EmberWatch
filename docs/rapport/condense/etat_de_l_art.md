# État de l'art : détection précoce de la fumée par caméras fixes

Version condensée pour le rapport (environ 3 pages). Version complète, avec le détail des jeux de données :
annexe, `docs/rapport/etat_de_l_art_detection.md`. Les chiffres cités viennent des articles ; ils ne se
comparent ni entre eux ni avec les nôtres (jeux, découpages et définitions du délai différents).

## Caméras fixes et méthodes classiques

Les satellites couvrent de grandes surfaces, mais leur résolution ou leur fréquence de passage suffit rarement
pour un départ de feu ; les caméras au sol voient de plus près et en continu, avec un champ limité par le relief
(Barmpoutis et al., 2020). En Californie, Govil et al. (2020) ont fait analyser des centaines de caméras HPWREN
et ALERTWildfire chaque minute par un réseau profond : la fumée est détectée en général dans les 15 minutes
après l'ignition, avec en moyenne moins d'une fausse alarme par jour et par caméra. Ces deux ordres de grandeur
résument la difficulté : il faut être à la fois rapide et sobre en fausses alertes.

Avant l'apprentissage profond, la fumée était reconnue par des caractéristiques construites à la main : couleur
grisâtre, mouvement lent vers le haut, perte de contraste du fond, texture, souvent après une soustraction du
fond (Gaur et al., 2020). Les nuages, la brume et les reflets ont les mêmes signatures : beaucoup de fausses
alarmes et des réglages propres à chaque caméra.

## Apprentissage profond sur une image

Les réseaux convolutifs (ResNet, EfficientNet) classent une image ou ses tuiles ; les détecteurs (Faster
R-CNN, YOLO) donnent aussi une boîte. **D-Fire** (de Venâncio et al., 2022, 21 527 images annotées) vise des
détecteurs légers et sert à entraîner notre détecteur M2. **Nemo** (Yazdi et al., 2022) adapte un transformeur
(DETR) à la fumée naissante, testé sur 95 séquences HPWREN. Une fumée lointaine ne fait que quelques pixels :
le découpage en tuiles, généralisé par **SAHI** (Akyon et al., 2022), aide les petits objets ; M2 l'utilise.
Limite commune : une image seule ne dit pas si un panache grandit ou si c'est un nuage immobile.

## Modèles spatio-temporels : FIgLib et SmokeyNet

**FIgLib et SmokeyNet** (Dewangan et al., 2022) sont notre référence directe. FIgLib rassemblait alors 315
départs de feu filmés par 101 caméras HPWREN, environ 81 images par séquence (40 min avant et après
l'ignition), une étiquette par image. SmokeyNet découpe chaque image en 45 tuiles de 224 pixels (prétraitement
repris ici), décrit chaque tuile avec un ResNet-34, suit chaque tuile dans le temps avec un LSTM et combine les
tuiles avec un transformeur (ViT).

| Modèle (Dewangan et al., 2022, par image) | Précision | F1 | Rappel | Délai moyen |
|---|---|---|---|---|
| ResNet-34, image seule | 81,6 % | 78,9 % | 76,6 % | 2,81 min |
| ResNet-34 + LSTM | 82,0 % | 79,2 % | 76,7 % | 2,64 min |
| ResNet-34 + ViT, image seule | 88,6 % | 81,3 % | 75,2 % | 2,95 min |
| **SmokeyNet** (2 images) | 89,8 % | 82,6 % | 76,5 % | 3,12 min |
| Humains (3 personnes) | 93,5 % | 82,8 % | 74,4 % | – |

L'essentiel du gain vient du **contexte spatial** (ViT : F1 de 78,9 à 81,3 %), très peu du LSTM (79,2 %).
Les auteurs signalent les mêmes échecs que nous : nuages bas et brume, fumées faibles au début, fumée cachée.
Bhamra et al. (2023) ajoutent la météo et des détections satellitaires, qui améliorent F1 et délai.
**PyroNear-2025** (Lostanlen et al., 2026 ; 640 feux, 4 pays, 1 049 séquences vidéo) montre qu'un CNN-LSTM
placé après un YOLOv8 augmente le rappel d'environ 10 % (relatif) et détecte de 18 à 35 s plus tôt.

## Position d'EmberWatch

M3 reprend l'idée de SmokeyNet (tuiles, LSTM par tuile, transformeur sur les tuiles), avec quatre différences :

1. **Évaluation par séquence et par alerte**, comme la verrait un opérateur : règle k sur n avec hystérésis et
   calibration, feux détectés, délai et **fausses alarmes par jour-caméra**, courbes de compromis. Nos chiffres
   ne se comparent donc pas au tableau ci-dessus.
2. **Partie temporelle sur un cache d'embeddings**, pour tester 1 à 5 images et plusieurs graines en quelques
   minutes. Comme pour SmokeyNet, le gain du temporel est faible.
3. **Généralisation et mise en service** : caméras jamais vues, export ONNX et INT8 sur CPU, test à 10 caméras,
   robustesse aux pannes.
4. **Analyse des échecs et des étiquettes** : fumée visible avant l'heure FIgLib, feux ratés.

Pistes ouvertes : météo (Bhamra et al., 2023), autres régions (PyroNear-2025), transformeurs pour les petites
fumées (Nemo).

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
