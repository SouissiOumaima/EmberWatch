# Étude de cas Tunisie : incendies de juillet 2023 (nord-ouest)

Étude **qualitative** de la propagation de deux feux de forêt documentés, à partir des détections
VIIRS 375 m de la NASA FIRMS, et analyse de ce qui sépare ces feux des données de l'ouest des États-Unis
(WildfireSpreadTS) sur lesquelles nos modèles sont entraînés. Aucun score du modèle n'est
rapporté : les produits VIIRS de réflectance et de végétation (VNP09GA, VNP13A1), qui alimentent les
7 canaux « végétation » utilisés par nos modèles du pli 1, n'ont pas été téléchargés (compte NASA Earthdata
nécessaire, non créé ; section 3).

## 1. Les feux étudiés

Juillet 2023 : canicule sur l'Afrique du Nord, jusqu'à 49 °C relevés dans certaines villes tunisiennes
(activation 832 de la Charte internationale Espace et catastrophes majeures, 25 juillet 2023).

| Feu | Localisation | Ce que disent les sources |
|---|---|---|
| **Melloula / Tabarka** | Gouvernorat de Jendouba, frontière algérienne, pinède de pin maritime | Environ 450 ha de pin maritime détruits sur une pinède de 5 000 ha (chef de l'arrondissement des forêts de Tabarka) ; 470 ha et village de Melloula évacué le 25 juillet (Charte) ; 83 bâtiments touchés dans la zone de Ras Rajel (UNOSAT, image Sentinel-2 du 27 juillet) |
| **El Krib** | Gouvernorat de Siliana | Cité par le ministère de l'Agriculture parmi les feux les plus graves avec Melloula, Aïn Sobh (Jendouba), Ouchteta (Béja) et Zaghdoud (Kairouan) ; tous les feux déclarés « maîtrisés » du 24 au 26 juillet |

Les dates de départ ne concordent pas entre sources : la presse tunisienne parle du 12 juillet pour
Melloula, la Charte d'un feu né en Algérie le 17 juillet et passé en Tunisie sous l'effet du vent. Dans
notre fenêtre, les premières détections VIIRS à Tabarka datent du 19 juillet (nous avons téléchargé à
partir du 15) : rien dans les données ne confirme le 12 juillet. Le bilan des surfaces varie aussi
(450 contre 470 ha) : on s'en tient à un ordre de grandeur de 450 ha pour Melloula et on ne cite pas de
surface précise pour El Krib.

Sources :

- Charte internationale, activation 832, « Wildfires in Tunisia » : <https://disasterscharter.org/activations/fire-in-tunisia-activation-832->
- UNOSAT / ReliefWeb, « Damage assessment over Ras Rajel, Tabarka delegation », 27 juillet 2023 : <https://reliefweb.int/report/tunisia/damage-assessment-over-ras-rajel-tabarka-delegation-jendouba-governorate-tunisia-27-july-2023>
- L'Économiste Maghrébin, « 450 hectares de pin maritime partis en fumée à Melloula », 25 juillet 2023 : <https://www.leconomistemaghrebin.com/2023/07/25/tunisie-450-hectares-de-pin-maritime-partis-en-fumee-a-melloula/>
- AllAfrica (TAP), 26 et 28 juillet 2023 : <https://allafrica.com/stories/202307260124.html>, <https://allafrica.com/stories/202307280074.html>
- Le bilan UNOSAT des zones de Tabarka et d'El Krib (28 juillet) est listé sur la page de la Charte ci-dessus ; nous n'en avons pas lu le PDF et ne reprenons pas ses surfaces.

## 2. Propagation observée (VIIRS 375 m)

**Données.** NASA FIRMS, produit VIIRS 375 m (traitement standard), satellites Suomi NPP et NOAA-20,
du 15 juillet au 3 août 2023, dans deux fenêtres autour des feux (265 et 112 détections avant tri).
Nous gardons les détections dans la zone du feu et retirons les foyers isolés d'autres feux (7 et 2 détections).
Les niveaux de confiance faible sont conservés (16 % et 22 %). Le jour est la date UTC.

**Séparation des foyers.** Toutes dates confondues, les détections d'une fenêtre sont regroupées par DBSCAN
(rayon 1,5 km, un seul point suffit à former un groupe). Le plus gros groupe est le feu étudié, les autres sont des
« autres foyers » (triangles sur les cartes). À Melloula on obtient quatre groupes : le foyer principal
(208 détections, 8,69 à 8,77 °E, 7,6 km d'ouest en est sur 4,5 km), un foyer à 8,82-8,86 °E (39 détections,
24 et 25 juillet, à 4 km à l'est du principal), une détection isolée à 8,98 °E (24 juillet) et un foyer à
8,98-9,00 °E (10 détections, 24 et 25 juillet). Aucun n'a pu être rattaché à un nom : les sources citées signalent
des feux dans les délégations de Nefza, d'Aïn Draham et de Tabarka sans les localiser, d'où « autre foyer ». À
El Krib, un seul groupe (110 détections). Le foyer principal (208 détections) est le même pour tout seuil de 0,75 à
4 km ; à 5 km il absorbe le foyer de 8,82-8,86 °E, à 0,5 km il perd 22 détections. La liste est dans `foyers.csv`. Script :
`scripts/forecasting/download_tunisia_firms.py` ; figures et tableau : `scripts/forecasting/tunisia_case_study.py`.
Le fond de carte est un relief ombré du Copernicus DEM 30 m.

| Date (UTC) | Détections | Cellules 375 m | Emprise des pixels (km²) | FRP total (MW) |
|---|---|---|---|---|
| **Melloula, foyer principal** 19 juil. | 18 | 16 | 2,6 | 490 |
| 20 juil. | 4 | 4 | 0,9 | 11 |
| 24 juil. | 139 | 94 | 42,0 | 9 615 |
| 25 juil. | 46 | 34 | 8,0 | 448 |
| 26 juil. | 1 | 1 | 0,2 | 1 |
| **El Krib** 25 juil. | 108 | 83 | 32,1 | 7 412 |
| 26 juil. | 2 | 2 | 0,4 | 13 |

Melloula : foyer principal seul. Les autres foyers (50 détections les 24 et 25 juillet, environ 1 900 MW)
sont dans `foyers.csv`, pas dans ce tableau.

![Melloula, jour par jour](figures/melloula_tabarka_jours.png)

![El Krib, cumul](figures/el_krib_siliana_cumul.png)

**Lecture.**

- *Melloula.* Un petit foyer les 19 et 20 juillet (moins de 3 km² de pixels, 1,5 km sur 1,8 km) près de la
  frontière, puis une flambée le 24 juillet : 139 détections sur 7,3 km d'ouest en est et 4,0 km du sud au nord,
  l'extension se faisant vers l'est depuis le foyer des 19-20 juillet. Le 25 juillet, la puissance radiative
  tombe d'un facteur environ 21 (9 615 à 448 MW), l'emprise est de 4,6 km sur 4,3 km et les détections restent
  dans l'enveloppe de la veille. Séparés du foyer principal de 4 à 19 km, trois autres groupes s'allument les
  mêmes jours ; nous ne pouvons pas dire s'il s'agit de sautes de feu, de départs distincts ou de feux sans lien
  (pas de météo, pas de périmètres).
- *El Krib.* Un seul jour exploitable (25 juillet, environ 7 400 MW), sur des collines à 587 m d'altitude et
  15,6° de pente médians, contre 411 m et 4,2° pour la fenêtre : le feu est dans le relief, entouré de cultures.
- *Persistance jour à jour* (seule paire de jours consécutifs avec assez de détections : Melloula, foyer principal,
  24 vers 25 juillet). Précision 0,14 et rappel 0,38 pour le masque de la veille, mais 85 % des détections du 25
  sont à moins d'une cellule (375 m) de celles du 24 (distance médiane 0,4 km, 90e centile 0,5 km). Les détections marquent le front actif et non la surface brûlée : un pixel actif un jour
  ne l'est plus le lendemain. Même difficulté que sur la cible de WildfireSpreadTS (pixels actifs du jour suivant).
  C'est un **descripteur**, pas un score : une paire de jours par feu, fenêtre et agrégation différentes de notre
  protocole d'évaluation. Pour mémoire, la persistance atteint F1 = 0,53 et AP = 0,29 sur le fold 1 de
  WildfireSpreadTS (`reports/forecasting/wildfirespreadts_fold1_baselines.csv`), mais les deux chiffres ne sont pas comparables.
- *Surfaces.* La somme des empreintes de pixels du foyer principal (42 km² le 24 juillet) est environ neuf fois
  supérieure aux 450 ha officiels (4,5 km²) : un pixel de 375 m ne mesure pas une surface brûlée, et ce foyer
  peut regrouper plusieurs départs. On ne tire donc **aucune erreur de surface** de ce tableau.

## 3. Ce que nos modèles pourraient utiliser en Tunisie

Les modèles du pli 1 (ConvLSTM sur 5 jours, U-Net, régression logistique) utilisent uniquement le groupe
« végétation » de WildfireSpreadTS (Gerard et al., NeurIPS 2023, ouest des États-Unis, 2018 à 2021, pixels de
375 m) : **7 canaux** en entrée, M11, I2, I1, NDVI, EVI2, un masque de végétation manquante et le masque de feu
actif. Aucun canal GRIDMET n'y figure. Le pipeline de données conserve par ailleurs 22 des 23 canaux de
WildfireSpreadTS : le canal d'indice 17, la pluie prévue, est écarté parce que son régime change au cours de la
période (la définition passe de « somme » à « dernière valeur » le 8 novembre 2019, puis les valeurs retombent
presque à zéro le 23 mars 2021). Les 22 canaux ne servent qu'à des jeux de variables plus riches, qui n'ont pas été
entraînés pour le pli 1.

| Canaux WildfireSpreadTS | Source d'origine | Tunisie |
|---|---|---|
| Feu actif | VIIRS 375 m | **Disponible** (FIRMS, téléchargé) |
| Réflectances I1, I2, M11 ; NDVI, EVI2 | VIIRS (VNP09GA, VNP13A1) | **Reconstructible** (produits mondiaux), mais nécessite un compte NASA Earthdata : non fait |
| Altitude, pente, exposition | SRTM | **Remplaçable** : Copernicus DEM GLO-30 (téléchargé, altitude et pente utilisées) |
| Occupation du sol (IGBP, 17 classes) | MODIS annuel | **Remplaçable** : ESA WorldCover 2021, 10 m (téléchargé). Légende différente (11 classes) : table de correspondance à définir |
| Prévisions météo (vent, température, humidité ; la pluie prévue, indice 17, est écartée) | GFS | **Reconstructible** : GFS est mondial ; il faut reproduire les mêmes conventions (direction du vent de −90° à 90°) |
| Météo observée (pluie, vent, Tmin, Tmax, humidité spécifique) | GRIDMET | **Impossible tel quel** (États-Unis seulement). **Remplaçable** par ERA5 ou ERA5-Land (compte Copernicus CDS requis, non fait), à 9 à 31 km contre 4 km pour GRIDMET : distributions différentes |
| ERC (energy release component) | GRIDMET, modèles de combustible américains | **Sans équivalent direct.** Indice de substitution possible : FWI calculé à partir d'ERA5, qui n'a pas la même échelle |
| PDSI | GRIDMET | **Remplaçable** par un indice de sécheresse global (par exemple PDSI de TerraClimate, ou SPEI/ERA5-Land) |

Conséquence : les modèles du pli 1 n'ont besoin que des 7 canaux « végétation », tous issus de VIIRS : le masque
de feu actif est disponible (FIRMS), mais les réflectances et les indices de végétation (VNP09GA, VNP13A1) ne sont
pas téléchargés, faute de compte NASA Earthdata. **Nous n'avons donc fait tourner aucun modèle sur la Tunisie et
n'annonçons aucun AP ni F1.** La météo (GRIDMET, remplaçable par ERA5) n'importe que pour des jeux de variables plus
riches que le groupe « végétation ». Étape suivante réaliste : récupérer VNP09GA et VNP13A1, tester la
configuration végétation seule, puis ajouter ERA5 pour un jeu de variables plus riche, en ré-entraînant ou en
recalibrant les statistiques de normalisation.

## 4. Écart de domaine

![Altitude, pente et occupation du sol aux détections](figures/terrain_occupation_sol.png)

*Détections : foyer principal. « Zone » : fenêtre du modèle numérique de terrain **sans les pixels d'eau**
(WorldCover classe 80, mer et plans d'eau), qui ajoutaient un pic à 0 m et 0° (21 % de la fenêtre de Melloula,
0 % à El Krib). Quelques détections tombent sur un pixel « eau » (5 % à Melloula) : le pixel VIIRS de 375 m
déborde sur la côte ou un lac, la carte WorldCover est à 10 m.*

- **Végétation.** Aux détections, WorldCover donne 75 % d'arbres à Melloula et 62 % d'arbres plus 23 % d'arbustes
  à El Krib (la fenêtre d'El Krib est à 65 % de cultures). Il s'agit de pinèdes et de maquis méditerranéens ; la
  base de l'ouest des États-Unis est dominée par conifères, prairies et chaparral. La Californie de WildfireSpreadTS est
  l'analogue le plus proche (été chaud et sec) : c'est une hypothèse, que nous n'avons pas testée.
- **Climat.** Une canicule à 49 °C est un cas extrême ; il se peut que les températures et humidités de ces jours
  sortent de la plage vue à l'entraînement. À vérifier une fois les entrées ERA5 construites.
- **Relief.** Collines de la Kroumirie et de la Dorsale : médiane de 175 m et 11° à Melloula (312 m et 8° pour la zone hors eau), 587 m et 16° à
  El Krib (411 m et 4° pour la zone). Nous n'avons pas calculé les statistiques équivalentes pour WildfireSpreadTS : pas de comparaison chiffrée.
- **Taille et durée des feux.** Ces feux durent un à trois jours de détection, alors que nos modèles reçoivent
  cinq jours d'historique : l'essentiel de l'entrée serait vide. Les fenêtres de 128 × 128 pixels de l'entraînement
  couvrent 48 km de côté, bien plus que l'emprise de ces feux (au plus 7,6 km sur 4,5 km pour le foyer principal de Melloula, toutes dates confondues).
- **Observation.** Deux satellites seulement ont été téléchargés (Suomi NPP, NOAA-20). Les détections dépendent de
  l'heure de passage, de la fumée et des nuages : l'absence de détection le 21 ou le 23 juillet ne prouve pas l'absence de feu.

## 5. Limites

Détections et non périmètres de feu ; séparation des foyers par un seuil de distance (1,5 km), qui ne distingue pas plusieurs départs à l'intérieur d'un même groupe ; une seule paire de jours
consécutifs exploitable par feu ; aucune météo ni vérité terrain (périmètres UNOSAT non utilisés). Cette étude
montre que le pipeline géospatial (FIRMS, DEM, occupation du sol, cartes quotidiennes) se transpose ; elle ne
montre pas que le modèle se généralise.

## Références

- Schroeder, W., Oliva, P., Giglio, L., Csiszar, I. (2014). The New VIIRS 375 m active fire detection data product. *Remote Sensing of Environment*, 143, 85-96. Données : NASA FIRMS, <https://firms.modaps.eosdis.nasa.gov/>
- Gerard, S., Zhao, Y., Sullivan, J. (2023). WildfireSpreadTS: A dataset of multi-modal time series for wildfire spread prediction. NeurIPS Datasets and Benchmarks. Données : <https://doi.org/10.5281/zenodo.8006177> (CC BY 4.0)
- Zanaga, D. et al. (2022). ESA WorldCover 10 m 2021 v200. <https://doi.org/10.5281/zenodo.7254221>
- Copernicus DEM GLO-30, ESA / Union européenne : <https://registry.opendata.aws/copernicus-dem/>
