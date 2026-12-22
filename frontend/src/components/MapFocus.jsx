import { useEffect } from 'react';
import { useMap } from 'react-leaflet';

// Chrome puts every vector shape that has a hover tooltip (forecast cells, camera markers) in the
// Tab order: a keyboard user needed about 200 Tab presses to cross the map and reach the alert
// queue. The shapes leave the Tab order; the tooltips still show on hover, the same information
// is in the queue, the legend and the alert card, and the map itself stays focusable (arrows
// move it, + and − zoom).
function skip(layer) {
  layer.getElement?.()?.setAttribute('tabindex', '-1');
}

export default function MapFocus() {
  const map = useMap();
  useEffect(() => {
    map.eachLayer(skip);
    const onAdd = (e) => skip(e.layer);
    map.on('layeradd', onAdd);
    return () => {
      map.off('layeradd', onAdd);
    };
  }, [map]);
  return null;
}
