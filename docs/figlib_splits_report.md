# FIgLib splits: no-leakage report

Generated 2026-11-13 18:01 UTC from configs/temporal_detection/figlib_sequences.txt (seed 0).

How the split is built:

1. Sequences are grouped by fire: at most 1 day apart (any name, since many fires
   are filed as a generic "FIRE"), same fire name within 7 days, or same
   camera viewpoint within 3 days. A whole group always goes to one split.
2. Whole camera viewpoints (site + direction, any camera model) are held out for test,
   so that test measures generalisation to cameras never seen in training (WP 1.8).
3. The remaining groups fill test, then val, then train.

**Result: no leakage**

| Split | Sequences | Dates | Fire names | Viewpoints | Viewpoints also in train | Sequences from new viewpoints |
| --- | --- | --- | --- | --- | --- | --- |
| train | 345 | 174 | 211 | 87 | - | - |
| val | 74 | 50 | 54 | 41 | 39 | 2 |
| test | 74 | 38 | 54 | 40 | 27 | 32 |

Held-out viewpoints (test only, 32 test sequences): `buff-s`, `ch-s`, `cp-w`, `dwpgm-w`, `mg-w`, `rm-e`, `sjh-w`, `so-n`, `syp-n`, `syp-w`, `tdlln-s`, `tp-e`, `ws-s`.

Groups spanning several days, kept in one split (39):

- `20170519_FIRE_rm-w-mobo-c`, `20170520_FIRE_lp-s-iqeye`, `20170520_FIRE_om-s-mobo-c`, `20170520_FIRE_pi-s-mobo-c`, `20170520_FIRE_pi-w-mobo-c`
- `20171016_FIRE_sdsc-e-mobo-c`, `20171017_FIRE_smer-tcs3-mobo-c`
- `20180602_Alison_sp-s-mobo-c`, `20180602_Alison_sp-w-mobo-c`, `20180602_FIRE_rm-n-mobo-c`, `20180602_FIRE_smer-tcs8-mobo-c`, `20180602_FIRE_smer-tcs9-mobo-c`, `20180603_FIRE_bl-s-mobo-c`, `20180603_FIRE_rm-w-mobo-c`, `20180603_FIRE_sm-n-mobo-c`, `20180603_FIRE_sm-w-mobo-c`, `20180603_FIRE_smer-tcs8-mobo-c`, `20180603_FIRE_smer-tcs9-mobo-c`, `20180605_FIRE_rm-w-mobo-c`, `20180605_FIRE_smer-tcs9-mobo-c`, `20180606_FIRE_lo-s-mobo-c`, `20180606_FIRE_ml-s-mobo-c`, `20180606_FIRE_pi-e-mobo-c`
- `20180611_fallbrook_rm-w-mobo-c`, `20180612_FIRE_rm-w-mobo-c`, `20180612_FIRE_smer-tcs9-mobo-c`
- `20180717_otay_om-s-mobo-c`, `20180718_FIRE_syp-w-mobo-c`, `20180719_Skyline_sp-n-mobo-c`, `20180720_Cinnamon_wc-e-mobo-c`, `20180720_FIRE_syp-w-mobo-c`
- `20180725_Cranston_hp-n-mobo-c`, `20180725_Cranston_sp-e-mobo-c`, `20180725_FIRE_smer-tcs10-mobo-c`, `20180726_FIRE_so-n-mobo-c`, `20180726_FIRE_so-w-mobo-c`, `20180727_FIRE_bh-n-mobo-c`, `20180727_FIRE_bh-s-mobo-c`, `20180727_FIRE_bl-e-mobo-c`, `20180727_FIRE_mg-w-mobo-c`, `20180727_FIRE_wc-n-mobo-c`, `20180728_FIRE_rm-w-mobo-c`, `20180728_FIRE_smer-tcs9-mobo-c`
- `20190714_MLOSouth_lo-s-mobo-c`, `20190714_PinosSouth_pi-s-mobo-c`, `20190715_MLOSouth1_lo-s-mobo-c`, `20190715_MLOSouth2_lo-s-mobo-c`, `20190715_MLOSouth3_lo-s-mobo-c`, `20190716_FIRE_bl-s-mobo-c`, `20190716_FIRE_mg-n-mobo-c`, `20190716_FIRE_so-w-mobo-c`, `20190716_Meadowfire_hp-n-mobo-c`, `20190716_Riverfire_rm-w-mobo-c`, `20190717_FIRE_lp-n-mobo-c`, `20190717_FIRE_pi-w-mobo-c`
- `20190809_PinosSouth_pi-s-mobo`, `20190810_SantaFire_rm-w-mobo`
- `20190813_FIRE_69bravo-e-mobo-c`, `20190813_Topanga_69bravo-n-mobo`, `20190814_Border_lp-s-mobo`, `20190814_FIRE-pi-s-mobo-c`, `20190814_FIRE_om-e-mobo-c`
- `20190825_FIRE-smer-tcs8-mobo-c`, `20190825_FIRE_sm-w-mobo-c`, `20190826_FIRE_pi-s-mobo-c`, `20190826_FIRE_rm-w-mobo-c`, `20190826_FIRE_smer-tcs9-mobo-c`, `20190827_FIRE_so-w-mobo-c`, `20190829_FIRE_bl-n-mobo-c`, `20190829_FIRE_pi-e-mobo-c`, `20190829_FIRE_rm-w-mobo-c`, `20190829_FIRE_smer-tcs8-mobo-c`
- `20190922_FIRE_ml-w-mobo-c`, `20190924_FIRE_bl-s-mobo-c`, `20190924_FIRE_hp-s-mobo-c`, `20190924_FIRE_lo-w-mobo-c`, `20190924_FIRE_lp-n-mobo-c`, `20190924_FIRE_ml-w-mobo-c`, `20190924_FIRE_pi-w-mobo-c`, `20190924_FIRE_sm-n-mobo-c`, `20190924_FIRE_wc-e-mobo-c`, `20190924_FIRE_wc-s-mobo-c`, `20190925_FIRE_wc-e-mobo-c`, `20190925_FIRE_wc-s-mobo-c`
- `20190930_FIRE_om-s-mobo-c`, `20191001_FIRE_bh-w-mobo-c`, `20191001_FIRE_lp-s-mobo-c`, `20191001_FIRE_om-e-mobo-c`, `20191001_FIRE_om-s-mobo-c`, `20191001_FIRE_rm-w-mobo-c`, `20191001_FIRE_smer-tcs9-mobo-c`, `20191003_FIRE_om-s-mobo-c`, `20191003_FIRE_rm-w-mobo-c`, `20191003_FIRE_smer-tcs9-mobo-c`, `20191005_FIRE_bm-e-mobo-c`, `20191005_FIRE_hp-s-mobo-c`, `20191005_FIRE_vo-n-mobo-c`, `20191005_FIRE_wc-e-mobo-c`, `20191005_FIRE_wc-n-mobo-c`, `20191006_FIRE_lo-s-mobo-c`, `20191006_FIRE_lo-w-mobo-c`, `20191006_FIRE_lp-e-mobo-c`, `20191006_FIRE_lp-n-mobo-c`, `20191006_FIRE_lp-s-mobo-c`, `20191006_FIRE_ml-w-mobo-c`, `20191006_FIRE_om-n-mobo-c`, `20191006_FIRE_om-s-mobo-c`, `20191006_FIRE_pi-s-mobo-c`, `20191007_FIRE_lp-s-mobo-c`, `20191007_FIRE_om-s-mobo-c`, `20191007_FIRE_sm-s-mobo-c`
- `20200202_FIRE_hp-w-mobo-c`, `20200205_FIRE_hp-w-mobo-c`, `20200206_FIRE_ml-s-mobo-c`
- `20200614_DrumCanyon_syp-w-mobo-c`, `20200615_Rainbow_rm-e-mobo-c`
- `20200806_BorderFire_lp-s-mobo-c`, `20200806_BorderFire_om-e-mobo-c`, `20200806_SpringsFire_lp-w-mobo-c`, `20200806_SpringsFire_om-n-mobo-c`, `20200806_SpringsFire_sm-e-mobo-c`, `20200807_AppleFire-backfire-operation_hp-n-mobo-c`, `20200808_OliveFire_wc-e-mobo-c`
- `20200812_LakeFire_dwpgm-n-mobo-c`, `20200813_Ranch2Fire_marconi-n-mobo-c`, `20200813_Ranch2Fire_sjh-n-mobo-c`, `20200813_Ranch2Fire_wilson-e-mobo-c`, `20200813_SkylineFire_sp-n-mobo-c`, `20200813_VictoriaFire_lp-n-mobo-c`
- `20200822_BrattonFire_lp-e-mobo-c`, `20200822_BrattonFire_lp-s-mobo-c`, `20200822_SloaneFire_lp-n-mobo-c`, `20200822_SloaneFire_lp-w-mobo-c`, `20200823_OakFire_pi-e-mobo-c`
- `20200828_BorderFire_om-w-mobo-c`, `20200828_BorderFire_sm-s-mobo-c`, `20200829_inside-Mexico_cp-s-mobo-c`, `20200829_inside-Mexico_mlo-s-mobo-c`, `20200829_inside-Mexico_om-e-mobo-c`, `20200829_inside-Mexico_pi-s-mobo-c`
- `20200905_ValleyFire_lp-n-mobo-c`, `20200905_ValleyFire_pi-w-mobo-c`, `20200905_ValleyFire_sm-e-mobo-c`, `20200906-BobcatFire-wilson-e-mobo-c`
- `20201205_typical-range-fire_sclm-e-mobo-c`, `20201206_JEEP-ON-FIRE_om-w-mobo-c`, `20201207_La_bh-s-mobo-c`, `20201208_FIRE_om-s-mobo-c`
- `20210110_Borderfire_lp-s-mobo-c`, `20210113_Borderfire_mlo-s-mobo-c`, `20210113_Borderfire_pi-s-mobo-c`
- `20230716-FIRE-bh-w-mobo-c`, `20230718.131911-FIRE-bh-w-mobo-c`, `20230718.134211-FIRE-bh-w-mobo-c`
- `20230725.143718-FIRE-sm-n-mobo-c`, `20230726.153347-FIRE-mg-s-mobo-c`, `20230727.144836-BonnyFire-hp-e-mobo-c`, `20230727.144837-BonnyFire-hp-n-mobo-c`
- `20231026.103052-prescribed-vo-w-mobo-c`, `20231026.103121-prescribed-bm-s-mobo-c`, `20231026.103933-prescribed-cp-w-mobo-c`, `20231026.104748-prescribed-mg-s-mobo-c`, `20231027.095419-prescribed-bm-s-mobo-c`, `20231027.095451-prescribed-vo-w-mobo-c`, `20231027.095514-prescribed-bi-s-mobo-c`, `20231027.095548-prescribed-mg-s-mobo-c`, `20231027.145511-FIRE-bh-s-mobo-c`
- `20240130.091751-FIRE-wilson-e-mobo-c`, `20240131.113006-FIRE-rm-s-mobo-c`, `20240201.061849-FIRE-ml-s-mobo-c`, `20240201.062350-FIRE-ml-w-mobo-c`, `20240201.064352-FIRE-mlo-n-mobo-c`
- `20240512.193835-FIRE-hp-n-mobo-c`, `20240514.123936-FIRE-hp-n-mobo-c`, `20240515.100834-prescribedFIRE-hp-e-mobo-c`
- `20240718_EggStructureFire_bm-s-mobo-c`, `20240719_ForkFire_wilson-e-mobo-c`
- `20240727_Fire_bh-s-mobo-c`, `20240728_Border65Fire_lp-s-mobo-c`, `20240728_Border65Fire_om-e-mobo-c`, `20240728_Border65Fire_pi-s-mobo-c`, `20240729_NixonFire_hp-n-mobo-c`
- `20240802_WarnersFire_sojr-s-mobo-c`, `20240803_RangeFire_rm-w-mobo-c`
- `20240812_AnitaFire_sm-n-mobo-c`, `20240813_PapaFire_rm-w-mobo-c`
- `20240902_GabrielFire_wilson-e-mobo-c`, `20240903_NavajoFire_cp-n-mobo-c`
- `20240907_ChurchFire_ws-w-mobo-c`, `20240907_FIRE_ws-s-mobo-c`, `20240908_BridgeFire_wilson-e-mobo-c`, `20240908_RiceFire_rm-e-mobo-c`, `20240909_BridgeFire_marconi-n-mobo-c`, `20240909_BridgeFire_starr-n-mobo-c`, `20240909_BridgeFire_stgo-e-mobo-c`
- `20241006_SaddlebackFire_stgo-w-mobo-c`, `20241007_Posta3Fire_pi-e-mobo-c`, `20241007_Posta3Fire_ws-n-mobo-c`, `20241007_Posta3Fire_ws-w-mobo-c`
- `20250121_LiliacFire_rm-s-mobo-c`, `20250121_PalaFire_rm-s-mobo-c`, `20250122_BernardoFire_ch-s-mobo-c`, `20250123_Border2Fire_om-w-mobo-c`, `20250123_GilmanFire_tdlln-s-mobo-c`
- `20250616_MissionFire_rm-s-mobo-c`, `20250617_MonteFire_cp-w-mobo-c`
- `20250709_SteeleFire_lp-w-mobo-c`, `20250709_SteeleFire_om-n-mobo-c`, `20250709_SteeleFire_sm-n-mobo-c`, `20250710_SpringsFire_lp-n-mobo-c`
- `20250905_LodgeFire_sm-n-mobo-c`, `20250908_CochesFire_sm-n-mobo-c`
- `20260816_SorrentoFire_sdsc-e-mobo-c`, `20260817_Church2Fire_mlo-s-mobo-c`
- `20261015_HendersonFire_buff-s-mobo-c`, `20261016_NorteFire_sjh-w-mobo-c`

Excluded before splitting: 26 monochrome, 4 night, 2 empty, 0 iqeye.

Empty sequences (no labelled frame, left out): `20200831_FIRE_wc-n-mobo-c` (frames named <timestamp>.jpg without smoke offset, so no label), `20250123_GilmanFire_tdllns-mobo-c` (no frame on HPWREN, duplicate of tdlln-s-mobo-c).

Camera name corrected: `tdllns-mobo-c` is read as `tdlln-s-mobo-c` (same site, day and
fire as `20250123_GilmanFire_tdlln-s-mobo-c`; probably a duplicate upload).

Old site codes merged with the new ones (same tower): `sp` = `stgo` (Santiago Peak),
`ml` = `mp` (Monument Peak), `lo` = `mlo` (Mount Laguna Observatory).

Known limits:

- Held-out cameras are new viewpoints, not always new sites: another direction of the
  same tower can be in train. `unseen_viewpoints()` gives the list used by the
  unseen-camera metrics.
- Groups only use names, dates and viewpoints. Two fires with different names more than
  7 days apart can still share a camera (for example `20200727_Border11Fire`
  and `20200806_BorderFire`, numbered CAL FIRE incidents 10 days apart): they are
  treated as different fires.
