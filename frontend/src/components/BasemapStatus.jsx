import { useEffect, useState } from 'react';
import L from 'leaflet';
import { useMap } from 'react-leaflet';

// The basemap tiles come from Internet (Esri). Without Internet the map turns blank; say it,
// and say that the alert stays usable: markers, positions, evidence frames and decisions come
// from the Saher server, not from the tile server. The message goes when a tile loads again.
export const BASEMAP_OFFLINE =
  "Fond de carte indisponible (pas d'accès à Internet). Les alertes, leurs positions, les images de preuve et les décisions restent utilisables.";

export default function BasemapStatus() {
  const map = useMap();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let errors = 0;
    const onError = () => {
      errors += 1;
      if (errors >= 3) setFailed(true);
    };
    const onLoad = () => {
      errors = 0;
      setFailed(false);
    };
    const watch = (layer) => {
      if (layer instanceof L.TileLayer) layer.on({ tileerror: onError, tileload: onLoad });
    };
    map.eachLayer(watch);
    const onAdd = (e) => watch(e.layer);
    map.on('layeradd', onAdd);
    return () => {
      map.off('layeradd', onAdd);
      map.eachLayer((layer) => {
        if (layer instanceof L.TileLayer) layer.off({ tileerror: onError, tileload: onLoad });
      });
    };
  }, [map]);
  if (!failed) return null;
  return (
    <div className="map-offline" role="status">
      {BASEMAP_OFFLINE}
    </div>
  );
}
